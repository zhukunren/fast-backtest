from __future__ import annotations

import json
from pathlib import Path

from engine_v3.research import (
    FixtureBatchRunManifest,
    execute_fixture_batch_run_manifest,
    preflight_fixture_batch_run_manifest,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")


def _write_valid_template(path: Path) -> None:
    _write_json(
        path,
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-26.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )


def _build_manifest_fixture(tmp_path: Path) -> Path:
    source_fixture = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    fixture_copy = data_dir / "research_fixture.csv"
    fixture_copy.write_text(source_fixture.read_text(encoding="utf-8"), encoding="utf-8")

    manifests_dir = tmp_path / "manifests"
    templates_dir = tmp_path / "run_spec" / "templates"
    _write_json(
        manifests_dir / "datasets.json",
        {
            "version": "2026-04-26.test",
            "status": "fixture_test",
            "datasets": [
                {
                    "id": "fixture_panel",
                    "name": "Research fixture panel",
                    "status": "available_fixture",
                    "source_type": "csv_fixture",
                    "path": "../data/research_fixture.csv",
                }
            ],
        },
    )
    _write_valid_template(templates_dir / "alpha_top1.json")
    _write_json(
        tmp_path / "run_spec" / "run_manifest.json",
        {
            "version": "2026-04-26.v1",
            "run_kind": "fixture_batch",
            "workload_id": "w1_ashare_daily_topn_medium_research",
            "benchmark_id": "fixture_batch_benchmark",
            "dataset_manifest": "../manifests/datasets.json",
            "dataset_id": "fixture_panel",
            "template_dir": "templates",
            "request_id_prefix": "fixture_batch_manifest",
            "start_date": "20260102",
            "end_date": "20260106",
            "forward_return_field": "next_ret_1",
            "top_n": 1,
            "output_root": "runs",
            "run_id": "manifest_run_001",
        },
    )
    return tmp_path / "run_spec" / "run_manifest.json"


def test_preflight_fixture_batch_run_manifest_reports_ready(tmp_path: Path) -> None:
    manifest_path = _build_manifest_fixture(tmp_path)

    manifest = FixtureBatchRunManifest.from_path(manifest_path)
    preflight = preflight_fixture_batch_run_manifest(manifest)

    assert preflight.ready is True
    assert preflight.blockers == ()
    assert preflight.template_count == 1
    assert preflight.template_refs == ("alpha_top1.json",)
    assert preflight.dataset_inspection is not None
    assert preflight.dataset_inspection["ready"] is True


def test_execute_fixture_batch_run_manifest_writes_run_record(tmp_path: Path) -> None:
    manifest_path = _build_manifest_fixture(tmp_path)
    manifest = FixtureBatchRunManifest.from_path(manifest_path)

    result = execute_fixture_batch_run_manifest(manifest)

    run_dir = manifest_path.parent / "runs" / "manifest_run_001"
    run_record_path = run_dir / "run_record.json"
    assert result.report.completed_count == 1
    assert result.run_record.run_id == "manifest_run_001"
    assert run_record_path.exists()
    assert (run_dir / "batch_report.json").exists()
    assert result.run_record.metadata["workload_id"] == "w1_ashare_daily_topn_medium_research"
    assert result.run_record.metadata["run_manifest_path"] == str(manifest_path.resolve())


def test_preflight_blocks_pending_logical_snapshot(tmp_path: Path) -> None:
    manifests_dir = tmp_path / "manifests"
    templates_dir = tmp_path / "run_spec" / "templates"
    _write_json(
        manifests_dir / "datasets.json",
        {
            "version": "2026-04-26.test",
            "status": "fixture_test",
            "datasets": [
                {
                    "id": "d2_pending",
                    "name": "Pending logical snapshot",
                    "status": "logical_snapshot_pending_export",
                    "source_type": "mysql_logical_snapshot",
                    "columnar_export": {
                        "target_format": ["parquet"],
                        "target_location": "../data",
                    },
                }
            ],
        },
    )
    _write_valid_template(templates_dir / "alpha_top1.json")
    _write_json(
        tmp_path / "run_spec" / "run_manifest.json",
        {
            "version": "2026-04-26.v1",
            "run_kind": "fixture_batch",
            "workload_id": "w1_ashare_daily_topn_medium_research",
            "benchmark_id": "pending_benchmark",
            "dataset_manifest": "../manifests/datasets.json",
            "dataset_id": "d2_pending",
            "template_dir": "templates",
            "request_id_prefix": "pending_batch",
            "start_date": "20260102",
            "end_date": "20260106",
            "forward_return_field": "next_ret_1",
            "top_n": 1,
            "output_root": "runs",
        },
    )

    manifest = FixtureBatchRunManifest.from_path(tmp_path / "run_spec" / "run_manifest.json")
    preflight = preflight_fixture_batch_run_manifest(manifest)

    assert preflight.ready is False
    assert any("not ready" in blocker for blocker in preflight.blockers)
    assert any("source_type=mysql_logical_snapshot" in blocker for blocker in preflight.blockers)


def test_repo_ashare_csv_sample_manifest_runs_with_output_override(tmp_path: Path) -> None:
    manifest_path = (
        Path(__file__).resolve().parents[1]
        / "benchmarks"
        / "specs"
        / "run_manifests"
        / "ashare_signal_panel_sample_run.json"
    )
    manifest = FixtureBatchRunManifest.from_path(manifest_path)

    preflight = preflight_fixture_batch_run_manifest(manifest)
    result = execute_fixture_batch_run_manifest(
        manifest,
        output_root=tmp_path / "runs",
        run_id="ashare_sample_test_run",
    )

    assert preflight.ready is True
    assert preflight.dataset_inspection is not None
    assert preflight.dataset_inspection["source_type"] == "csv_panel_snapshot"
    assert result.report.completed_count == 1
    assert result.report.dataset_id == "d8_ashare_signal_panel_sample_20240219_20240221"
    assert result.report.ranked_results[0].selected_row_count == 9
    assert result.run_record.run_id == "ashare_sample_test_run"
    assert result.run_record.metadata["workload_id"] == "w1_ashare_daily_topn_medium_research"
    assert (tmp_path / "runs" / "ashare_sample_test_run" / "run_record.json").exists()
