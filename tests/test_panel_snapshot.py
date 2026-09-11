from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.panel_snapshot import (
    PanelSnapshotError,
    activate_panel_snapshot,
    current_pointer_path,
    publish_panel_snapshot,
    resolve_panel_snapshot,
    version_path,
)
from core.panel_identity import (
    canonical_manifest_hash,
    dataset_id_for_manifest,
    semantic_fingerprint,
    source_config_hash,
)
from data.market_panel import _resolve_panel_path


pytestmark = pytest.mark.unit


def _source(root: Path, content: bytes) -> tuple[Path, Path]:
    root.mkdir(parents=True)
    panel = root / "stock_daily.parquet"
    panel.write_bytes(content)
    sidecars = {
        "stock_basic": root / "stock_basic.csv",
        "trade_calendar": root / "trade_calendar.csv",
    }
    sidecars["stock_basic"].write_text("stock_code,stock_name\nAAA.SZ,AAA\n", encoding="utf-8")
    sidecars["trade_calendar"].write_text("cal_date,is_open\n20240102,1\n", encoding="utf-8")
    manifest = panel.with_suffix(".manifest.json")
    payload = {
        "format": "parquet",
        "schema_version": 3,
        "created_at_utc": "2026-08-19T00:00:00+00:00",
        "dataset_type": "daily_a_share_price_panel",
        "source": "mysql_tables",
        "source_table": "mysql_stock_tables",
        "source_db": "stock_data",
        "source_config": {
            "source": "mysql_tables",
            "source_table": "mysql_stock_tables",
            "source_db": "stock_data",
            "columns": [
                "trade_date",
                "stock_code",
                "open",
                "high",
                "low",
                "close",
                "volume",
            ],
        },
        "output": str(panel),
        "file_sha256": hashlib.sha256(content).hexdigest(),
        "rows": 1,
        "stocks": 1,
        "min_trade_date": "2024-01-02",
        "max_trade_date": "2024-01-02",
        "duplicate_keys": 0,
        "columns": [
            "trade_date",
            "stock_code",
            "open",
            "high",
            "low",
            "close",
            "volume",
        ],
        "sidecars": {
            name: {
                "file": path.name,
                "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "rows": 1,
            }
            for name, path in sidecars.items()
        },
    }
    payload["source_config_hash"] = source_config_hash(payload)
    payload["semantic_fingerprint"] = semantic_fingerprint(payload)
    payload["dataset_id"] = dataset_id_for_manifest(payload)
    payload["canonical_manifest_sha256"] = canonical_manifest_hash(payload)
    manifest.write_text(json.dumps(payload, ensure_ascii=True), encoding="utf-8")
    return panel, manifest


def test_freeze_publishes_ready_version_before_current(tmp_path: Path) -> None:
    panel, manifest = _source(tmp_path / "source", b"panel-a")
    root = tmp_path / "snapshots"

    snapshot = publish_panel_snapshot(panel, manifest, root)

    assert snapshot.content_verified is True
    assert version_path(root, snapshot.dataset_id).is_dir()
    assert (snapshot.version_dir / "READY.json").is_file()
    assert (snapshot.version_dir / "stock_basic.csv").is_file()
    assert (snapshot.version_dir / "trade_calendar.csv").is_file()
    assert current_pointer_path(root).is_file()
    strict = resolve_panel_snapshot(root, verify_content=True)
    assert strict.dataset_id == snapshot.dataset_id
    assert strict.content_verified is True


def test_corrupt_sidecar_cannot_be_resolved_as_current(tmp_path: Path) -> None:
    panel, manifest = _source(tmp_path / "source", b"panel-a")
    root = tmp_path / "snapshots"
    snapshot = publish_panel_snapshot(panel, manifest, root)
    sidecar = snapshot.version_dir / "trade_calendar.csv"
    sidecar.write_text("cal_date,is_open\n20240103,1\n", encoding="utf-8")

    with pytest.raises(PanelSnapshotError, match="sidecar content hash mismatch"):
        resolve_panel_snapshot(root, verify_content=True)


def test_freeze_rejects_legacy_flat_manifest(tmp_path: Path) -> None:
    panel, manifest = _source(tmp_path / "source", b"panel-a")
    source_payload = json.loads(manifest.read_text(encoding="utf-8"))
    source_payload.pop("source_config")
    source_payload.pop("source_config_hash", None)
    source_payload.pop("semantic_fingerprint", None)
    source_payload.pop("dataset_id", None)
    source_payload.pop("canonical_manifest_sha256", None)
    manifest.write_text(json.dumps(source_payload, ensure_ascii=True), encoding="utf-8")

    with pytest.raises(PanelSnapshotError, match="source_config is required"):
        publish_panel_snapshot(panel, manifest, tmp_path / "snapshots")

    assert not current_pointer_path(tmp_path / "snapshots").exists()


def test_invalid_version_cannot_replace_current(tmp_path: Path) -> None:
    first_panel, first_manifest = _source(tmp_path / "first", b"panel-a")
    second_panel, second_manifest = _source(tmp_path / "second", b"panel-b")
    root = tmp_path / "snapshots"
    first = publish_panel_snapshot(first_panel, first_manifest, root)
    second = publish_panel_snapshot(second_panel, second_manifest, root, activate=False)
    second.panel_path.write_bytes(b"corrupt")

    with pytest.raises(PanelSnapshotError, match="content hash mismatch|size mismatch"):
        activate_panel_snapshot(root, second.dataset_id)

    assert resolve_panel_snapshot(root).dataset_id == first.dataset_id


def test_invalid_manifest_cannot_replace_current(tmp_path: Path) -> None:
    first_panel, first_manifest = _source(tmp_path / "first", b"panel-a")
    root = tmp_path / "snapshots"
    first = publish_panel_snapshot(first_panel, first_manifest, root)

    invalid_panel, invalid_manifest = _source(tmp_path / "invalid", b"panel-b")
    invalid_manifest.write_text("{}", encoding="utf-8")
    with pytest.raises(PanelSnapshotError, match="manifest"):
        publish_panel_snapshot(invalid_panel, invalid_manifest, root)

    assert resolve_panel_snapshot(root).dataset_id == first.dataset_id


def test_staging_directory_is_never_resolved_as_current(tmp_path: Path) -> None:
    panel, manifest = _source(tmp_path / "source", b"panel-a")
    root = tmp_path / "snapshots"
    current = publish_panel_snapshot(panel, manifest, root)
    partial = root / ".staging" / "partial"
    partial.mkdir(parents=True)
    (partial / "stock_daily.parquet").write_bytes(b"partial")

    assert resolve_panel_snapshot(root).dataset_id == current.dataset_id


def test_market_panel_path_resolves_snapshot_current(tmp_path: Path) -> None:
    panel, manifest = _source(tmp_path / "source", b"panel-a")
    root = tmp_path / "snapshots"
    snapshot = publish_panel_snapshot(panel, manifest, root)
    cfg = SimpleNamespace(paths=SimpleNamespace(repo_root=tmp_path))

    assert _resolve_panel_path(root, cfg=cfg) == snapshot.panel_path
