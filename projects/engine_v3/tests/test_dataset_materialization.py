from __future__ import annotations

import json
from pathlib import Path

from engine_v3.data import DatasetCatalog, build_materialization_plan, inspect_dataset_entry

from .test_research_fixture_engine import _write_dataset_manifest


def _write_logical_snapshot_manifest(tmp_path: Path) -> Path:
    manifest = {
        "version": "2026-04-12.logical",
        "status": "logical_snapshot_pending_export",
        "datasets": [
            {
                "id": "logical_panel",
                "name": "Logical panel snapshot",
                "status": "logical_snapshot_pending_export",
                "source_type": "mysql_logical_snapshot",
                "logical_source": {
                    "stock_db": "stock_data",
                    "index_db": "index_data",
                    "universe_prefixes": ["300", "688"],
                },
                "window": {"start_time": "20240101", "end_time": "20251231", "offset_days": 250},
                "columnar_export": {
                    "status": "pending",
                    "target_format": ["parquet", "arrow"],
                    "target_location": "benchmarks/data",
                },
                "notes": ["logical boundary frozen only"],
            }
        ],
    }
    path = tmp_path / "datasets.json"
    path.write_text(json.dumps(manifest, ensure_ascii=True), encoding="utf-8")
    return path


def _write_materialized_snapshot_manifest(target_manifest_path: Path, *, dataset_id: str = "logical_panel") -> None:
    target_manifest_path.parent.mkdir(parents=True, exist_ok=True)
    target_manifest_path.write_text(
        json.dumps(
            {
                "dataset_id": dataset_id,
                "status": "ready",
                "snapshot_version": "2026-04-13.snapshot.v1",
                "target_format": ["parquet", "arrow"],
                "partition_fields": ["trade_date"],
                "fields": [
                    {"name": "trade_date", "dtype": "string"},
                    {"name": "stock_code", "dtype": "string"},
                    {"name": "close", "dtype": "float64"},
                ],
                "row_count": 1234,
                "file_count": 7,
                "window": {"start_time": "20240101", "end_time": "20251231"},
            },
            ensure_ascii=True,
            indent=2,
        ),
        encoding="utf-8",
    )


def test_inspect_fixture_dataset_reports_existing_path(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)

    inspection = inspect_dataset_entry(catalog.require("fixture_panel"))

    assert inspection.ready is True
    assert inspection.source_exists is True
    assert inspection.materialization_plan is None
    assert inspection.resolved_path == str(fixture_path.resolve())


def test_logical_snapshot_materialization_plan_tracks_target_manifest(tmp_path: Path) -> None:
    manifest_path = _write_logical_snapshot_manifest(tmp_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    entry = catalog.require("logical_panel")

    inspection_before = inspect_dataset_entry(entry, project_root=tmp_path)

    assert inspection_before.ready is False
    assert inspection_before.materialization_plan is not None
    assert inspection_before.materialization_plan.target_formats == ("parquet", "arrow")
    assert inspection_before.notes[-1].startswith("Logical snapshot boundary is frozen")

    plan = build_materialization_plan(entry, project_root=tmp_path)
    assert plan is not None

    _write_materialized_snapshot_manifest(Path(plan.target_manifest_path))

    inspection_after = inspect_dataset_entry(entry, project_root=tmp_path)

    assert inspection_after.ready is True
    assert inspection_after.source_exists is True
    assert inspection_after.materialization_plan is not None
    assert inspection_after.materialization_plan.ready is True
    assert inspection_after.materialized_snapshot_summary is not None
    assert inspection_after.materialized_snapshot_summary.snapshot_version == "2026-04-13.snapshot.v1"
    assert inspection_after.materialized_snapshot_summary.partition_fields == ("trade_date",)
    assert inspection_after.materialized_snapshot_summary.field_names == ("trade_date", "stock_code", "close")
    assert inspection_after.materialized_snapshot_summary.row_count == 1234


def test_logical_snapshot_ready_manifest_requires_key_fields(tmp_path: Path) -> None:
    manifest_path = _write_logical_snapshot_manifest(tmp_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    entry = catalog.require("logical_panel")
    plan = build_materialization_plan(entry, project_root=tmp_path)
    assert plan is not None

    target_manifest_path = Path(plan.target_manifest_path)
    target_manifest_path.parent.mkdir(parents=True, exist_ok=True)
    target_manifest_path.write_text(
        json.dumps(
            {
                "dataset_id": "logical_panel",
                "status": "ready",
            },
            ensure_ascii=True,
            indent=2,
        ),
        encoding="utf-8",
    )

    try:
        inspect_dataset_entry(entry, project_root=tmp_path)
    except ValueError as exc:
        assert "snapshot_version" in str(exc)
    else:
        raise AssertionError("inspect_dataset_entry should reject incomplete materialized snapshot manifests")
