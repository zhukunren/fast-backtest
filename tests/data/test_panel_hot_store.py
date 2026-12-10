from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from core.exceptions import DataValidationError
from core.frames.invariants import PANEL_SORTED_ATTR
from core.panel.identity import (
    canonical_manifest_hash,
    dataset_id_for_manifest,
    semantic_fingerprint,
    source_config_hash,
)
from core.panel.snapshot import publish_panel_snapshot
from core.panel.snapshot_paths import panel_manifest_path
from core.runtime.output import write_json_atomic
from data.market_panel import read_price_panel_from_hot
from data.panel_hot_store import PanelHotStore, PanelHotStoreError
from data.panel_hot_store_support import (
    _as_storage_array,
    _canonical_json,
    _canonical_value,
    _load_json,
    _normalise_pit_identity,
    _normalise_sidecar_identity,
    _normalise_stock_codes,
    _panel_to_frame,
    _safe_child,
    _source_content_hash,
    _source_identity,
    _source_stat_signature,
    _validate_hex_id,
    _verify_source_content,
)

pytestmark = pytest.mark.unit


def _frame() -> pd.DataFrame:
    return (
        pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-04", "2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"],
                "open": [10.0, 11.0, 20.0, 21.0],
                "high": [11.0, 12.0, 21.0, 22.0],
                "low": [9.0, 10.0, 19.0, 20.0],
                "close": [10.5, 11.5, 20.5, 21.5],
                "volume": [100.0, 110.0, 200.0, 210.0],
                "amount": [1000.0, 1200.0, 4000.0, 4300.0],
            }
        )
        .sort_values(["stock_code", "trade_date"], kind="mergesort")
        .reset_index(drop=True)
    )


def _source(tmp_path: Path) -> tuple[Path, SimpleNamespace]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    panel_path = tmp_path / "stock_daily.parquet"
    frame = _frame()
    frame.to_parquet(panel_path, index=False)
    stock_basic = tmp_path / "stock_basic.csv"
    trade_calendar = tmp_path / "trade_calendar.csv"
    stock_basic.write_text("stock_code,stock_name\nAAA.SZ,AAA\nBBB.SZ,BBB\n", encoding="utf-8")
    trade_calendar.write_text("cal_date,is_open\n20240102,1\n20240103,1\n20240104,1\n", encoding="utf-8")
    payload: dict[str, object] = {
        "format": "parquet",
        "schema_version": 3,
        "created_at_utc": "2026-09-09T00:00:00+00:00",
        "dataset_type": "daily_a_share_price_panel",
        "source": "test",
        "source_table": "test_panel",
        "source_db": "test",
        "source_config": {
            "source": "test",
            "source_table": "test_panel",
            "source_db": "test",
            "columns": list(frame.columns),
        },
        "output": str(panel_path),
        "file_sha256": hashlib.sha256(panel_path.read_bytes()).hexdigest(),
        "rows": len(frame),
        "stocks": int(frame["stock_code"].nunique()),
        "min_trade_date": "2024-01-02",
        "max_trade_date": "2024-01-04",
        "duplicate_keys": 0,
        "columns": list(frame.columns),
        "sidecars": {
            "stock_basic": {
                "file": stock_basic.name,
                "file_sha256": hashlib.sha256(stock_basic.read_bytes()).hexdigest(),
                "rows": 2,
            },
            "trade_calendar": {
                "file": trade_calendar.name,
                "file_sha256": hashlib.sha256(trade_calendar.read_bytes()).hexdigest(),
                "rows": 3,
            },
        },
    }
    payload["source_config_hash"] = source_config_hash(payload)
    payload["semantic_fingerprint"] = semantic_fingerprint(payload)
    payload["dataset_id"] = dataset_id_for_manifest(payload)
    payload["canonical_manifest_sha256"] = canonical_manifest_hash(payload)
    panel_path.with_suffix(".manifest.json").write_text(json.dumps(payload, ensure_ascii=True), encoding="utf-8")
    cfg = SimpleNamespace(
        repo_root=tmp_path,
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(
            source="parquet",
            path=str(panel_path),
            incomplete_ohlcv_policy="drop_warn",
            pit_snapshot_root="",
            pit_snapshot_id="",
            pit_snapshot_version="",
        ),
    )
    return panel_path, cfg


def test_cold_build_and_mapped_reload_are_exact_and_keep_extra_columns(tmp_path: Path) -> None:
    panel_path, cfg = _source(tmp_path)
    root = tmp_path / "hot"
    store = PanelHotStore(root)
    columns = ["open", "high", "low", "close", "volume", "amount"]

    with store.open(
        panel_path,
        cfg=cfg,
        stock_codes=["AAA.SZ", "BBB.SZ"],
        start_date="20240102",
        end_date="20240104",
        columns=columns,
        window_key={"name": "full"},
        universe_key="all",
    ) as cold:
        assert cold.snapshot.content_verified is True
        assert cold.panel.columns["close"].flags.writeable is False
        assert type(cold.panel.columns["close"]).__name__ == "memmap"
        expected = cold.panel.quote_store().to_frame(columns=["stock_code", "trade_date", *columns])

    import data.panel_hot_store as hot_module

    original = hot_module._read_cold_frame
    hot_module._read_cold_frame = lambda *args, **kwargs: pytest.fail("cold reader called on hit")
    try:
        with store.open(
            panel_path,
            cfg=cfg,
            stock_codes=["AAA.SZ", "BBB.SZ"],
            start_date="20240102",
            end_date="20240104",
            columns=columns,
            window_key={"name": "full"},
            universe_key="all",
        ) as warm:
            actual = warm.panel.quote_store().to_frame(columns=["stock_code", "trade_date", *columns])
            pd.testing.assert_frame_equal(actual, expected, check_dtype=True)
    finally:
        hot_module._read_cold_frame = original
        store.close()


def test_projected_view_preserves_text_dtype_nulls_and_external_views(tmp_path: Path) -> None:
    panel_path, cfg = _source(tmp_path / "source")
    frame = _frame().assign(stock_name=["A", None, "*ST B", ""])
    store = PanelHotStore(tmp_path / "mapped")
    options = {"cfg": cfg, "columns": ["stock_name"], "preserve_text": True}
    with store.open(panel_path, **options, panel_frame=frame) as lease:
        assert lease.panel.columns["stock_code"].dtype == np.dtype(object)
        assert lease.panel.columns["stock_name"].dtype == np.dtype(object)
        assert lease.panel.columns["stock_name"].tolist() == ["A", None, "*ST B", ""]
        close_values = lease.panel.columns["close"][:]
    store.close()
    np.testing.assert_array_equal(close_values, frame["close"].to_numpy())
    reloaded = PanelHotStore(tmp_path / "mapped")
    with reloaded.open(panel_path, **options, build=False) as lease:
        assert lease.panel.columns["stock_name"].tolist() == ["A", None, "*ST B", ""]
    reloaded.close()


def test_fresh_store_uses_trusted_readonly_receipt_and_checks_modified_content(tmp_path: Path, monkeypatch) -> None:
    from data import panel_hot_store_mapping as mapping

    panel_path, cfg = _source(tmp_path / "source")
    root = tmp_path / "hot"
    publisher = PanelHotStore(root, trust_readonly_publication=True)
    published = publisher.build(panel_path, cfg=cfg)
    publisher.close()
    assert "readonly_file_revisions" in published.ready
    array_path = published.version_dir / published.manifest["arrays"]["close"]["file"]
    old_stat = array_path.stat()
    assert not old_stat.st_mode & 0o222

    calls = []
    hash_file = mapping.snapshot_file_sha256

    def hash_with_record(path):
        if path.suffix == ".npy":
            calls.append(path.name)
        return hash_file(path)

    monkeypatch.setattr(mapping, "snapshot_file_sha256", hash_with_record)
    reader = PanelHotStore(root, trust_readonly_publication=True)
    with reader.open(panel_path, cfg=cfg, build=False) as lease:
        assert not lease.snapshot.content_verified
        np.testing.assert_array_equal(lease.panel.columns["close"], _frame()["close"])
    reader.close()
    assert not calls

    array_path.chmod(old_stat.st_mode | 0o200)
    with array_path.open("r+b") as stream:
        stream.seek(-1, os.SEEK_END)
        byte = stream.read(1)[0]
        stream.seek(-1, os.SEEK_END)
        stream.write(bytes([byte ^ 1]))
    os.utime(array_path, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
    array_path.chmod(old_stat.st_mode)
    with pytest.raises(PanelHotStoreError, match="content hash mismatch"):
        PanelHotStore(root, trust_readonly_publication=True).open(panel_path, cfg=cfg, build=False)
    assert calls


def test_readonly_receipt_rejects_a_file_changed_before_sealing(tmp_path: Path, monkeypatch) -> None:
    panel_path, cfg = _source(tmp_path / "source")
    store = PanelHotStore(tmp_path / "hot", trust_readonly_publication=True)
    record = store._record_readonly_publication

    def change_before_record(snapshot):
        array_path = snapshot.version_dir / snapshot.manifest["arrays"]["close"]["file"]
        with array_path.open("r+b") as stream:
            stream.seek(-1, os.SEEK_END)
            byte = stream.read(1)[0]
            stream.seek(-1, os.SEEK_END)
            stream.write(bytes([byte ^ 1]))
        return record(snapshot)

    monkeypatch.setattr(store, "_record_readonly_publication", change_before_record)
    with pytest.raises(PanelHotStoreError, match="changed while being sealed"):
        store.build(panel_path, cfg=cfg)
    assert not any(store.views_root.glob("*/current.json"))


def test_window_and_universe_keys_are_part_of_the_hot_identity(tmp_path: Path) -> None:
    panel_path, cfg = _source(tmp_path)
    store = PanelHotStore(tmp_path / "hot")
    first = store.build(
        panel_path,
        cfg=cfg,
        stock_codes=["AAA.SZ"],
        start_date="20240102",
        end_date="20240104",
        window_key="window-a",
        universe_key="universe-a",
    )
    second = store.build(
        panel_path,
        cfg=cfg,
        stock_codes=["BBB.SZ"],
        start_date="20240102",
        end_date="20240103",
        window_key="window-b",
        universe_key="universe-b",
    )
    assert first.view_id != second.view_id
    assert first.manifest["view"]["window_key"] == "window-a"
    assert second.manifest["view"]["universe_key"] == "universe-b"
    store.close()


def test_corrupt_or_wrong_dtype_array_is_rejected(tmp_path: Path) -> None:
    panel_path, cfg = _source(tmp_path)
    root = tmp_path / "hot"
    store = PanelHotStore(root)
    snapshot = store.build(panel_path, cfg=cfg, stock_codes=["AAA.SZ"])
    store.close()
    array_path = snapshot.version_dir / snapshot.manifest["arrays"]["close"]["file"]
    array_path.write_bytes(b"corrupt")

    with pytest.raises(PanelHotStoreError, match="hash mismatch|cannot mmap|incomplete"):
        PanelHotStore(root).open(panel_path, cfg=cfg, stock_codes=["AAA.SZ"])


def test_market_panel_hot_facade_returns_canonical_frame(tmp_path: Path) -> None:
    panel_path, cfg = _source(tmp_path)
    result = read_price_panel_from_hot(
        ["BBB.SZ"],
        root=tmp_path / "hot",
        path=panel_path,
        start_date="20240102",
        end_date="20240103",
        columns=["amount"],
        cfg=cfg,
        window_key="w",
        universe_key="u",
    )
    assert result["stock_code"].tolist() == ["BBB.SZ", "BBB.SZ"]
    assert result["trade_date"].tolist() == [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    assert result.attrs[PANEL_SORTED_ATTR] is True


def test_warm_hit_reuses_mapped_index_and_does_not_read_cold_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel_path, cfg = _source(tmp_path)
    store = PanelHotStore(tmp_path / "hot")
    kwargs = {
        "cfg": cfg,
        "stock_codes": ["AAA.SZ", "BBB.SZ"],
        "start_date": "20240102",
        "end_date": "20240104",
        "columns": ["close"],
        "window_key": "w",
        "universe_key": "u",
    }
    with store.open(panel_path, **kwargs) as first:
        assert first.panel.row_count == 4

    import core.panel_native as panel_native
    import data.panel_hot_store as hot_module

    monkeypatch.setattr(hot_module, "_read_cold_frame", lambda *args, **kwargs: pytest.fail("cold read"))
    monkeypatch.setattr(
        panel_native.PanelIndex, "build", classmethod(lambda cls, *args, **kwargs: pytest.fail("index rebuild"))
    )
    with store.open(panel_path, **kwargs) as second:
        assert second.panel.index.stock_offsets.tolist() == [0, 2, 4]
    store.close()


def test_active_lease_prevents_collection_until_mapping_is_released(tmp_path: Path) -> None:
    first_path, cfg = _source(tmp_path / "first")
    second_path, second_cfg = _source(tmp_path / "second")
    changed = pd.read_parquet(second_path)
    changed.loc[0, "close"] = float(changed.loc[0, "close"]) + 1.0
    changed.to_parquet(second_path, index=False)
    second_manifest_path = second_path.with_suffix(".manifest.json")
    second_manifest = json.loads(second_manifest_path.read_text(encoding="utf-8"))
    second_manifest["file_sha256"] = hashlib.sha256(second_path.read_bytes()).hexdigest()
    second_manifest["source_config_hash"] = source_config_hash(second_manifest)
    second_manifest["semantic_fingerprint"] = semantic_fingerprint(second_manifest)
    second_manifest["dataset_id"] = dataset_id_for_manifest(second_manifest)
    second_manifest["canonical_manifest_sha256"] = canonical_manifest_hash(second_manifest)
    second_manifest_path.write_text(json.dumps(second_manifest), encoding="utf-8")
    store = PanelHotStore(tmp_path / "hot")
    kwargs = {"cfg": cfg, "stock_codes": ["AAA.SZ"], "window_key": "same-window", "universe_key": "same-universe"}
    first = store.open(first_path, **kwargs)
    first_dir = first.snapshot.version_dir
    second = store.open(second_path, **{**kwargs, "cfg": second_cfg})
    assert second.snapshot.view_id == first.snapshot.view_id
    assert second.snapshot.version_id != first.snapshot.version_id
    assert first_dir.exists()
    assert first_dir not in store.collect()
    first.close()
    second.close()
    assert first_dir in store.collect()
    store.close()


def test_hot_store_accepts_an_immutable_panel_snapshot_root(tmp_path: Path) -> None:
    panel_path, cfg = _source(tmp_path / "source")
    snapshot_root = tmp_path / "snapshots"
    publish_panel_snapshot(panel_path, panel_path.with_suffix(".manifest.json"), snapshot_root)
    snapshot_cfg = SimpleNamespace(
        repo_root=tmp_path,
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(
            source="parquet",
            path=str(snapshot_root),
            incomplete_ohlcv_policy="drop_warn",
            pit_snapshot_root="",
            pit_snapshot_id="",
            pit_snapshot_version="",
        ),
    )
    with PanelHotStore(tmp_path / "hot").open(
        snapshot_root, cfg=snapshot_cfg, stock_codes=["AAA.SZ"], columns=["close"]
    ) as lease:
        assert lease.panel.row_count == 2


def test_hot_store_support_helpers_are_deterministic_and_safe(tmp_path: Path) -> None:
    assert _normalise_stock_codes([" bbb.sz ", "AAA.SZ", "", None, "aaa.sz"]) == ["AAA.SZ", "BBB.SZ"]
    cfg = SimpleNamespace(
        panel=SimpleNamespace(pit_snapshot_root="pit-root", pit_snapshot_id="pit-id", pit_snapshot_version="v1")
    )
    assert _normalise_pit_identity(None, cfg) == {
        "snapshot_root": "pit-root",
        "snapshot_id": "pit-id",
        "snapshot_version": "v1",
    }
    assert _normalise_pit_identity("legacy", cfg) == {"value": "legacy"}
    assert _normalise_sidecar_identity(None, {"sidecars": {"calendar": 1}}) == {"calendar": 1}
    assert _normalise_sidecar_identity({"calendar": 2}, {}) == {"calendar": 2}
    assert panel_manifest_path(tmp_path / "panel.parquet").name == "panel.manifest.json"
    assert panel_manifest_path(tmp_path / "panel").name == "panel.manifest.json"
    assert panel_manifest_path(tmp_path / "panel.v2.PARQUET").name == "panel.v2.manifest.json"
    assert panel_manifest_path(tmp_path / "panel.v2").name == "panel.v2.manifest.json"
    assert _canonical_value({"b": {2, 1}, "a": pd.Timestamp("2024-01-01")}) == {"a": "2024-01-01T00:00:00", "b": [1, 2]}
    assert _canonical_value(Path("relative")) == "relative"
    assert _canonical_value(np.int64(3)) == 3
    assert _canonical_value([1, 2]) == [1, 2]
    assert _canonical_value(object()).startswith("<object object")
    assert _canonical_json({"b": 2, "a": 1}) == '{"a":1,"b":2}'

    dataset_id = "a" * 64
    assert _validate_hex_id(dataset_id.upper(), label="dataset") == dataset_id
    with pytest.raises(PanelHotStoreError, match="invalid dataset"):
        _validate_hex_id("bad", label="dataset")
    root = tmp_path / "managed"
    child = root / "child" / "file"
    assert _safe_child(root, child, label="child") == child.resolve()
    with pytest.raises(PanelHotStoreError, match="escapes"):
        _safe_child(root, tmp_path / "outside", label="child")

    array = _as_storage_array("text", np.asarray(["a", None], dtype=object))
    assert array.dtype.kind == "U"
    assert array.tolist() == ["a", ""]
    with pytest.raises(PanelHotStoreError, match="one-dimensional"):
        _as_storage_array("matrix", np.zeros((2, 2)))
    with pytest.raises(PanelHotStoreError, match="object dtype"):
        _as_storage_array("objects", np.asarray([["x"], [object()]], dtype=object).reshape(-1))

    source_file = tmp_path / "source.bin"
    source_file.write_bytes(b"source")
    digest_file = _source_content_hash(source_file)
    assert len(digest_file) == 64
    source_dir = tmp_path / "source-dir"
    (source_dir / "z").mkdir(parents=True)
    (source_dir / "z" / "b.txt").write_text("b", encoding="utf-8")
    (source_dir / "a.txt").write_text("a", encoding="utf-8")
    assert _source_content_hash(source_dir) == _source_content_hash(source_dir)
    with pytest.raises(PanelHotStoreError, match="does not exist"):
        _source_content_hash(tmp_path / "missing")
    signature = _source_stat_signature(source_file)
    assert signature["path_kind"] == "file"
    assert _source_stat_signature(source_dir)["path_kind"] == "directory"

    json_path = tmp_path / "payload.json"
    write_json_atomic(json_path, {"value": 1})
    assert _load_json(json_path, label="payload") == {"value": 1}
    json_path.write_text("[]", encoding="utf-8")
    with pytest.raises(PanelHotStoreError, match="JSON object"):
        _load_json(json_path, label="payload")
    json_path.write_text("not json", encoding="utf-8")
    with pytest.raises(PanelHotStoreError, match="cannot read"):
        _load_json(json_path, label="payload")


def test_hot_store_lease_and_source_validation_edges(tmp_path: Path) -> None:
    panel_path, cfg = _source(tmp_path / "source")
    store = PanelHotStore(tmp_path / "hot")
    lease = store.open(panel_path, cfg=cfg, stock_codes=["AAA.SZ"], columns=["close"])
    assert lease.panel.row_count == 2
    lease.close()
    lease.close()
    with pytest.raises(PanelHotStoreError, match="closed"):
        _ = lease.panel
    with pytest.raises(PanelHotStoreError, match="closed"):
        lease.__enter__()
    assert _normalise_stock_codes(None) == []
    store.close()

    with pytest.raises(PanelHotStoreError, match="manifest does not exist"):
        _source_identity(tmp_path / "missing.parquet")
    with pytest.raises(PanelHotStoreError, match="no content identity"):
        _verify_source_content(panel_path, {})
    with pytest.raises(PanelHotStoreError, match="hash mismatch"):
        _verify_source_content(panel_path, {"content_sha256": "0" * 64})
    _verify_source_content(panel_path, {"content_sha256": _source_content_hash(panel_path)})
    with pytest.raises(PanelHotStoreError, match="unsupported dtype"):
        _as_storage_array("void", np.array([b"aa"], dtype="V2"))

    fake_panel = SimpleNamespace(
        columns={"bytes": np.asarray([b"a", b"b"], dtype="S1"), "close": np.asarray([1.0, 2.0])}
    )
    decoded = _panel_to_frame(fake_panel, ["bytes", "close"])
    assert decoded["bytes"].tolist() == ["a", "b"]
    with pytest.raises(DataValidationError, match="missing requested"):
        _panel_to_frame(fake_panel, ["missing"])
