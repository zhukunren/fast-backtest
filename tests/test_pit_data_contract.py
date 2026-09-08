from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from core.panel_identity import panel_data_identity
from core.pit_identity import (
    PitIdentityError,
    pit_snapshot_from_root,
    pit_snapshot_identity,
)
from data.pit_contract import (
    CorporateActionProvider,
    IndustryProvider,
    PITContractError,
    PITDataProvider,
    PITDatasetSpec,
    PitSnapshot,
    UniverseProvider,
    validate_pit_frame,
)


pytestmark = pytest.mark.unit


def _spec(name: str = "universe", *, fields: tuple[str, ...] = ("active",)) -> PITDatasetSpec:
    return PITDatasetSpec(
        name=name,
        key_columns=("stock_code",),
        value_columns=fields,
        required=True,
    )


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "effective_from": ["2024-01-02", "2024-01-05", "2024-01-02"],
            "effective_to": ["2024-01-04", None, None],
            "available_at": ["2024-01-02", "2024-01-05", "2024-01-02"],
            "active": [True, False, True],
        }
    )


def test_validate_pit_frame_normalizes_and_sorts_without_future_records() -> None:
    frame = _frame().iloc[[2, 0, 1]].copy()

    normalized = validate_pit_frame(frame, _spec(), source="universe")

    assert normalized["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ", "BBB.SZ"]
    assert normalized["effective_from"].tolist() == list(
        pd.to_datetime(["2024-01-02", "2024-01-05", "2024-01-02"])
    )
    assert normalized["effective_to"].isna().tolist() == [False, True, True]


def test_pit_provider_uses_bitemporal_boundary_and_effective_interval() -> None:
    provider = PITDataProvider(_frame(), spec=_spec(), source="universe")

    assert provider.record_as_of("2024-01-02", key="AAA.SZ")["active"] is True
    assert provider.record_as_of("2024-01-04", key="AAA.SZ")["active"] is True
    assert provider.record_as_of("2024-01-05", key="AAA.SZ")["active"] is False
    assert provider.record_as_of("2024-01-01", key="AAA.SZ") is None


def test_universe_provider_filters_membership_at_each_trade_date() -> None:
    provider = UniverseProvider(_frame(), spec=_spec(), source="universe")

    first = provider.resolve("2024-01-04")
    second = provider.resolve("2024-01-05")

    assert first.stock_code_list == ("AAA.SZ", "BBB.SZ")
    assert second.stock_code_list == ("BBB.SZ",)


def test_industry_provider_resolves_historical_mapping() -> None:
    frame = _frame().drop(columns="active").assign(industry=["tech", "bank", "finance"])
    provider = IndustryProvider(
        frame,
        spec=_spec("industry", fields=("industry",)),
        source="industry",
    )

    assert provider.resolve("2024-01-04") == {"AAA.SZ": "tech", "BBB.SZ": "finance"}
    assert provider.resolve("2024-01-05") == {"AAA.SZ": "bank", "BBB.SZ": "finance"}


def test_corporate_action_provider_never_exposes_future_event() -> None:
    frame = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "effective_from": ["2024-01-03", "2024-01-04"],
            "effective_to": ["2024-01-03", None],
            "available_at": ["2024-01-03", "2024-01-05"],
            "split_factor": [2.0, 3.0],
        }
    )
    provider = CorporateActionProvider(
        frame,
        spec=_spec("corporate_actions", fields=("split_factor",)),
        source="corporate_actions",
    )

    assert provider.events_as_of("2024-01-04")["split_factor"].tolist() == [2.0]
    assert provider.events_as_of("2024-01-05")["split_factor"].tolist() == [2.0, 3.0]


@pytest.mark.parametrize(
    ("mutator", "message"),
    [
        (lambda frame: frame.drop(columns="available_at"), "missing PIT columns"),
        (lambda frame: frame.assign(available_at="2024-01-06"), "available_at must be <= trade_date"),
        (lambda frame: pd.concat([frame, frame.iloc[[0]]], ignore_index=True), "duplicate PIT keys"),
        (lambda frame: frame.assign(effective_to="2024-01-01"), "invalid effective interval"),
        (lambda frame: frame.assign(effective_from=None), "contains missing dates"),
    ],
)
def test_validate_pit_frame_fails_closed(mutator, message: str) -> None:
    frame = _frame()
    if "trade_date" in frame.columns:
        frame = frame.drop(columns="trade_date")
    if "available_at must" in message:
        frame = frame.assign(trade_date=["2024-01-02", "2024-01-02", "2024-01-02"])
    with pytest.raises(PITContractError, match=message):
        validate_pit_frame(mutator(frame), _spec(), source="universe")


def test_pit_join_preserves_price_rows_order_and_ohlcv() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-05", "2024-01-02"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "open": [10.0, 20.0],
            "high": [11.0, 21.0],
            "low": [9.0, 19.0],
            "close": [10.5, 20.5],
            "volume": [100.0, 200.0],
        },
        index=[9, 4],
    )
    provider = PITDataProvider(_frame(), spec=_spec(), source="universe")

    joined = provider.join_panel(panel, available_at_output_col="universe_available_at")

    assert joined.index.tolist() == [9, 4]
    assert joined["active"].tolist() == [False, True]
    assert joined["universe_available_at"].tolist() == list(
        pd.to_datetime(["2024-01-05", "2024-01-02"])
    )
    assert joined[["open", "high", "low", "close", "volume"]].equals(
        panel[["open", "high", "low", "close", "volume"]]
    )


def test_required_pit_join_rejects_missing_panel_record() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": ["2024-01-01"],
            "stock_code": ["AAA.SZ"],
            "open": [1.0],
            "high": [1.0],
            "low": [1.0],
            "close": [1.0],
            "volume": [1.0],
        }
    )
    provider = PITDataProvider(_frame(), spec=_spec(), source="universe")
    with pytest.raises(PITContractError, match="has no record"):
        provider.join_panel(panel)


def _write_snapshot(root: Path, *, version: str, value: str) -> tuple[Path, dict[str, object]]:
    root.mkdir(parents=True)
    dataset = root / "universe.csv"
    dataset.write_text(
        "stock_code,effective_from,effective_to,available_at,active\n"
        f"AAA.SZ,2024-01-01,,2024-01-01,{value}\n",
        encoding="utf-8",
    )
    file_hash = hashlib.sha256(dataset.read_bytes()).hexdigest()
    manifest = {
        "schema_version": 1,
        "snapshot_id": "snapshot-001",
        "version": version,
        "datasets": {
            "universe": {
                "format": "csv",
                "path": dataset.name,
                "sha256": file_hash,
                "rows": 1,
                "key_columns": ["stock_code"],
                "value_columns": ["active"],
            }
        },
    }
    identity = pit_snapshot_identity(manifest)
    manifest["manifest_sha256"] = identity["manifest_sha256"]
    manifest["identity_hash"] = identity["identity_hash"]
    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    return manifest_path, manifest


def test_pit_snapshot_identity_distinguishes_version_and_content(tmp_path: Path) -> None:
    first_path, first = _write_snapshot(tmp_path / "first", version="v1", value="1")
    second_path, second = _write_snapshot(tmp_path / "second", version="v2", value="0")

    first_identity = pit_snapshot_from_root(first_path, verify_content=True)
    second_identity = pit_snapshot_from_root(second_path, verify_content=True)

    assert first_identity["identity_hash"] != second_identity["identity_hash"]
    assert first_identity["version"] == "v1"
    assert second_identity["version"] == "v2"
    assert first["identity_hash"] != second["identity_hash"]


def test_pit_snapshot_loads_typed_dataset_provider(tmp_path: Path) -> None:
    manifest_path, _ = _write_snapshot(tmp_path / "snapshot", version="v1", value="1")

    snapshot = PitSnapshot.open(manifest_path, verify_content=True)
    provider = snapshot.universe_provider()

    assert provider.record_as_of("2024-01-01", key="aaa.sz")["active"] == 1
    assert provider.candidate_codes() == ("AAA.SZ",)
    assert snapshot.identity["datasets"]["universe"]["sha256"]


def test_universe_provider_filters_panel_rows_by_historical_membership() -> None:
    provider = UniverseProvider(_frame(), spec=_spec(), source="universe")
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-05", "2024-01-05"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "open": [1.0, 1.0, 2.0],
            "high": [1.0, 1.0, 2.0],
            "low": [1.0, 1.0, 2.0],
            "close": [1.0, 1.0, 2.0],
            "volume": [1.0, 1.0, 1.0],
        }
    )

    annotated = provider.annotate_panel(panel, stock_codes=("AAA.SZ", "BBB.SZ"))

    assert annotated["__universe_eligible"].tolist() == [True, False, True]
    pd.testing.assert_frame_equal(annotated[panel.columns], panel)


def test_pit_snapshot_rejects_hash_mismatch_and_unsafe_path(tmp_path: Path) -> None:
    manifest_path, manifest = _write_snapshot(tmp_path / "snapshot", version="v1", value="1")
    broken = dict(manifest)
    broken["datasets"] = {"universe": {**manifest["datasets"]["universe"], "sha256": "0" * 64}}
    broken.pop("manifest_sha256", None)
    broken.pop("identity_hash", None)
    manifest_path.write_text(json.dumps(broken), encoding="utf-8")

    with pytest.raises(PitIdentityError, match="hash mismatch"):
        PitSnapshot.open(manifest_path, verify_content=True)

    unsafe = dict(manifest)
    unsafe["datasets"] = {"universe": {**manifest["datasets"]["universe"], "path": "../outside.csv"}}
    unsafe.pop("manifest_sha256", None)
    unsafe.pop("identity_hash", None)
    unsafe_path = tmp_path / "unsafe.json"
    unsafe_path.write_text(json.dumps(unsafe), encoding="utf-8")
    with pytest.raises(PitIdentityError, match="path escapes"):
        pit_snapshot_from_root(unsafe_path, verify_content=False)


def test_panel_identity_includes_explicit_pit_snapshot(tmp_path: Path) -> None:
    panel_path = tmp_path / "stock_daily.parquet"
    panel_path.write_bytes(b"panel")
    content_hash = hashlib.sha256(panel_path.read_bytes()).hexdigest()
    panel_manifest = {
        "format": "parquet",
        "schema_version": 3,
        "created_at_utc": "2026-01-01T00:00:00+00:00",
        "source": "unit",
        "source_config": {"source": "unit"},
        "output": "stock_daily.parquet",
        "file_sha256": content_hash,
        "rows": 1,
        "stocks": 1,
        "min_trade_date": "2024-01-01",
        "max_trade_date": "2024-01-01",
        "duplicate_keys": 0,
        "columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    }
    from core.panel_identity import canonical_manifest_hash, dataset_id_for_manifest, semantic_fingerprint, source_config_hash

    panel_manifest["source_config_hash"] = source_config_hash(panel_manifest)
    panel_manifest["semantic_fingerprint"] = semantic_fingerprint(panel_manifest)
    panel_manifest["dataset_id"] = dataset_id_for_manifest(panel_manifest)
    panel_manifest["canonical_manifest_sha256"] = canonical_manifest_hash(panel_manifest)
    panel_path.with_suffix(".manifest.json").write_text(json.dumps(panel_manifest), encoding="utf-8")
    pit_root = tmp_path / "pit"
    _write_snapshot(pit_root, version="v1", value="1")
    cfg = SimpleNamespace(
        panel=SimpleNamespace(source="parquet", path=str(panel_path), pit_snapshot_root=str(pit_root)),
        paths=SimpleNamespace(repo_root=tmp_path),
    )

    identity = panel_data_identity(cfg, verify_content=False)

    assert identity["pit_snapshot"]["version"] == "v1"
    assert len(identity["identity_hash"]) == 64
