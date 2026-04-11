from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v3.benchmarks import BenchmarkRunnerSkeleton, InvalidBenchmarkManifestError


def test_load_default_runner_reads_seeded_workloads() -> None:
    runner = BenchmarkRunnerSkeleton.load_default()

    assert runner.version == "2026-04-11.phase0a"
    assert "w1_ashare_daily_topn_medium_research" in runner.ids()
    assert "w4_ai_candidate_batch_screening" in runner.ids()


def test_plan_w3_exposes_pending_export_warning() -> None:
    runner = BenchmarkRunnerSkeleton.load_default()

    plan = runner.plan_workload("w3_timing_board_constrained_research")

    assert plan.workload.workload_id == "w3_timing_board_constrained_research"
    assert any(
        dataset.dataset_id == "d2_ashare_growth_pool_mysql_logical_20240101_20251231"
        for dataset in plan.datasets
    )
    assert any("logical_snapshot_pending_export" in warning for warning in plan.warnings)


def test_dry_run_w4_exposes_non_available_runner_warning() -> None:
    runner = BenchmarkRunnerSkeleton.load_default()

    payload = runner.dry_run("w4_ai_candidate_batch_screening")

    assert payload["workload_id"] == "w4_ai_candidate_batch_screening"
    assert payload["repro_commands"]
    assert any("runner_status=manual_loop_only" in warning for warning in payload["warnings"])


def test_duplicate_workload_ids_are_rejected(tmp_path: Path) -> None:
    manifest = {
        "version": "2026-04-12.test",
        "status": "test",
        "workloads": [
            {
                "id": "dup",
                "name": "A",
                "priority": 1,
                "status": "seeded",
                "runner_status": "available_now",
                "dataset_refs": ["d1"],
                "repro_commands": ["python -m demo"],
            },
            {
                "id": "dup",
                "name": "B",
                "priority": 2,
                "status": "seeded",
                "runner_status": "available_now",
                "dataset_refs": ["d1"],
                "repro_commands": ["python -m demo2"],
            },
        ],
    }
    dataset_manifest = {
        "version": "2026-04-12.test",
        "status": "test",
        "datasets": [
            {"id": "d1", "name": "fixture", "status": "ok", "source_type": "fixture"},
        ],
    }
    spec_dir = tmp_path / "benchmarks" / "specs"
    spec_dir.mkdir(parents=True)
    (spec_dir / "workloads.json").write_text(json.dumps(manifest, ensure_ascii=True), encoding="utf-8")
    (spec_dir / "datasets.json").write_text(json.dumps(dataset_manifest, ensure_ascii=True), encoding="utf-8")

    with pytest.raises(InvalidBenchmarkManifestError):
        BenchmarkRunnerSkeleton.from_manifest_path(spec_dir / "workloads.json")
