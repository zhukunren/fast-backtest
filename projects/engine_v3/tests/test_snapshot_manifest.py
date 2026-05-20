from __future__ import annotations

import hashlib
import json
from pathlib import Path

from engine_v3.data import (
    DatasetCatalog,
    MaterializedSnapshotManifest,
    build_materialization_plan,
    preflight_snapshot_manifest,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_snapshot_csv(path: Path, *, include_score: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = "trade_date,stock_code,close"
    rows = [
        "2024-01-02,300001.SZ,10.5",
        "2024-01-03,300002.SZ,11.5",
    ]
    if include_score:
        header += ",score"
        rows = [row + f",{idx / 10:.1f}" for idx, row in enumerate(rows, start=1)]
    path.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")


def _snapshot_manifest(csv_path: Path, *, row_count: int = 2, sha256: str | None = None) -> dict:
    return {
        "version": "2026-05-20.v1",
        "dataset_id": "d2_ashare_growth_pool_mysql_logical_20240101_20251231",
        "status": "ready",
        "source_dataset_id": "d2_ashare_growth_pool_mysql_logical_20240101_20251231",
        "snapshot_format": "csv",
        "window": {"start_time": "20240101", "end_time": "20240131"},
        "primary_keys": ["trade_date", "stock_code"],
        "columns": [
            {"name": "trade_date", "dtype": "date"},
            {"name": "stock_code", "dtype": "string"},
            {"name": "close", "dtype": "float64"},
            {"name": "score", "dtype": "float64"},
        ],
        "row_count": row_count,
        "symbol_count": 2,
        "partitions": [
            {
                "path": csv_path.name,
                "format": "csv",
                "row_count": row_count,
                "sha256": sha256 or _sha256(csv_path),
            }
        ],
        "created_at": "2026-05-20T00:00:00Z",
        "notes": ["test snapshot contract only"],
    }


def test_materialized_snapshot_manifest_loads_contract(tmp_path: Path) -> None:
    csv_path = tmp_path / "part-000.csv"
    manifest_path = tmp_path / "manifest.json"
    _write_snapshot_csv(csv_path)
    manifest_path.write_text(json.dumps(_snapshot_manifest(csv_path), ensure_ascii=True), encoding="utf-8")

    manifest = MaterializedSnapshotManifest.from_path(manifest_path)

    assert manifest.dataset_id == "d2_ashare_growth_pool_mysql_logical_20240101_20251231"
    assert manifest.snapshot_format == "csv"
    assert manifest.primary_keys == ("trade_date", "stock_code")
    assert manifest.columns[-1].name == "score"
    assert manifest.partitions[0].row_count == 2


def test_preflight_snapshot_manifest_reports_ready_for_valid_csv_snapshot(tmp_path: Path) -> None:
    csv_path = tmp_path / "part-000.csv"
    manifest_path = tmp_path / "manifest.json"
    _write_snapshot_csv(csv_path)
    manifest_path.write_text(json.dumps(_snapshot_manifest(csv_path), ensure_ascii=True), encoding="utf-8")

    preflight = preflight_snapshot_manifest(
        manifest_path,
        expected_dataset_id="d2_ashare_growth_pool_mysql_logical_20240101_20251231",
    )

    assert preflight.ready is True
    assert preflight.blockers == ()
    assert preflight.manifest is not None
    assert preflight.partition_checks[0].actual_row_count == 2
    assert preflight.partition_checks[0].actual_sha256 == _sha256(csv_path)
    assert any("trade_date range" in warning for warning in preflight.warnings)


def test_preflight_snapshot_manifest_blocks_missing_columns_and_bad_row_count(tmp_path: Path) -> None:
    csv_path = tmp_path / "part-000.csv"
    manifest_path = tmp_path / "manifest.json"
    _write_snapshot_csv(csv_path, include_score=False)
    manifest_path.write_text(
        json.dumps(_snapshot_manifest(csv_path, row_count=3, sha256=_sha256(csv_path)), ensure_ascii=True),
        encoding="utf-8",
    )

    preflight = preflight_snapshot_manifest(manifest_path)

    assert preflight.ready is False
    assert any("row_count mismatch" in blocker for blocker in preflight.blockers)
    assert any("missing/out-of-window columns" in blocker for blocker in preflight.blockers)


def test_preflight_snapshot_manifest_blocks_missing_partition(tmp_path: Path) -> None:
    csv_path = tmp_path / "missing.csv"
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(_snapshot_manifest(csv_path, sha256="0" * 64), ensure_ascii=True),
        encoding="utf-8",
    )

    preflight = preflight_snapshot_manifest(manifest_path)

    assert preflight.ready is False
    assert any("partition file does not exist" in blocker for blocker in preflight.blockers)


def test_default_d2_materialization_plan_points_to_snapshot_manifest_path() -> None:
    project_root = Path(__file__).resolve().parents[1]
    catalog = DatasetCatalog.load_default(project_root=project_root)
    plan = build_materialization_plan(
        catalog.require("d2_ashare_growth_pool_mysql_logical_20240101_20251231"),
        project_root=project_root,
    )

    assert plan is not None
    assert plan.target_manifest_path.endswith(
        "benchmarks\\data\\d2_ashare_growth_pool_mysql_logical_20240101_20251231\\manifest.json"
    ) or plan.target_manifest_path.endswith(
        "benchmarks/data/d2_ashare_growth_pool_mysql_logical_20240101_20251231/manifest.json"
    )


def test_repo_d2_sample_snapshot_manifest_passes_preflight() -> None:
    project_root = Path(__file__).resolve().parents[1]
    manifest_path = (
        project_root
        / "benchmarks"
        / "data"
        / "d2_ashare_growth_pool_mysql_logical_20240101_20251231"
        / "manifest.json"
    )

    preflight = preflight_snapshot_manifest(
        manifest_path,
        expected_dataset_id="d2_ashare_growth_pool_mysql_logical_20240101_20251231",
    )

    assert preflight.ready is True
    assert preflight.manifest is not None
    assert preflight.manifest.row_count == 440
    assert preflight.manifest.symbol_count == 20
    assert preflight.partition_checks[0].actual_row_count == 440
