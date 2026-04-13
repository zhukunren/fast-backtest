from __future__ import annotations

import json
from pathlib import Path

from engine_v3.data import (
    DatasetCatalog,
    build_materialized_slice_plan,
    build_materialization_plan,
    inspect_dataset_entry,
    resolve_materialized_columnar_loader_target,
)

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
    data_dir = target_manifest_path.parent / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = data_dir / "panel_snapshot.parquet"
    arrow_path = data_dir / "panel_snapshot.arrow"
    parquet_path.write_text("", encoding="utf-8")
    arrow_path.write_text("", encoding="utf-8")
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
                "artifacts": [
                    {"format": "parquet", "path": "data/panel_snapshot.parquet"},
                    {"format": "arrow", "path": "data/panel_snapshot.arrow"},
                ],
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


def test_build_materialized_slice_plan_projects_requested_fields_and_partition_key(tmp_path: Path) -> None:
    manifest_path = _write_logical_snapshot_manifest(tmp_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    entry = catalog.require("logical_panel")
    plan = build_materialization_plan(entry, project_root=tmp_path)
    assert plan is not None
    _write_materialized_snapshot_manifest(Path(plan.target_manifest_path))

    slice_plan = build_materialized_slice_plan(
        entry,
        project_root=tmp_path,
        requested_fields=["close"],
        start_date="20240115",
        end_date="20241231",
        preferred_formats=["arrow", "parquet"],
    )

    assert slice_plan.chosen_format == "arrow"
    assert slice_plan.requested_fields == ("close",)
    assert slice_plan.projected_fields == ("close", "trade_date")
    assert slice_plan.missing_fields == ()
    assert slice_plan.window_requested == {"start_date": "20240115", "end_date": "20241231"}
    assert slice_plan.window_within_snapshot is True


def test_build_materialized_slice_plan_tracks_missing_fields_without_silence(tmp_path: Path) -> None:
    manifest_path = _write_logical_snapshot_manifest(tmp_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    entry = catalog.require("logical_panel")
    plan = build_materialization_plan(entry, project_root=tmp_path)
    assert plan is not None
    _write_materialized_snapshot_manifest(Path(plan.target_manifest_path))

    slice_plan = build_materialized_slice_plan(
        entry,
        project_root=tmp_path,
        requested_fields=["missing_factor", "close"],
    )

    assert slice_plan.requested_fields == ("missing_factor", "close")
    assert slice_plan.missing_fields == ("missing_factor",)
    assert slice_plan.projected_fields == ("close", "trade_date")
    assert any("missing" in note.casefold() for note in slice_plan.notes)


def test_resolve_materialized_columnar_loader_target_returns_existing_artifact(tmp_path: Path) -> None:
    manifest_path = _write_logical_snapshot_manifest(tmp_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    entry = catalog.require("logical_panel")
    plan = build_materialization_plan(entry, project_root=tmp_path)
    assert plan is not None
    _write_materialized_snapshot_manifest(Path(plan.target_manifest_path))

    target = resolve_materialized_columnar_loader_target(
        entry,
        project_root=tmp_path,
        requested_fields=["close"],
        preferred_formats=["arrow", "parquet"],
    )

    assert target.chosen_format == "arrow"
    assert target.artifact_relative_path == "data/panel_snapshot.arrow"
    assert Path(target.artifact_resolved_path).exists()
    assert target.projected_fields == ("close", "trade_date")
    assert target.missing_fields == ()


def test_resolve_materialized_columnar_loader_target_rejects_missing_artifact_file(tmp_path: Path) -> None:
    manifest_path = _write_logical_snapshot_manifest(tmp_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    entry = catalog.require("logical_panel")
    plan = build_materialization_plan(entry, project_root=tmp_path)
    assert plan is not None
    _write_materialized_snapshot_manifest(Path(plan.target_manifest_path))
    artifact_path = Path(plan.target_manifest_path).parent / "data" / "panel_snapshot.arrow"
    artifact_path.unlink()

    try:
        resolve_materialized_columnar_loader_target(
            entry,
            project_root=tmp_path,
            preferred_formats=["arrow"],
        )
    except FileNotFoundError as exc:
        assert "panel_snapshot.arrow" in str(exc)
    else:
        raise AssertionError("resolve_materialized_columnar_loader_target should fail when artifact file is missing")
