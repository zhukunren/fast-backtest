from __future__ import annotations

from pathlib import Path

import pytest

from engine_v3.benchmarks import build_local_benchmark_gate, export_promotion_candidates

from .test_benchmark_gate import _build_leaderboard, _write_baseline_report


def _build_gate_report(tmp_path: Path):
    leaderboard = _build_leaderboard(tmp_path)
    baseline_report = _write_baseline_report(
        tmp_path,
        [
            {
                'workload_id': 'fixture_workload_a',
                'status': 'completed',
                'result': {'final_net_value': 0.5},
            },
            {
                'workload_id': 'fixture_workload_c',
                'status': 'completed',
                'result': {'final_net_value': 0.5},
            },
        ],
    )
    return build_local_benchmark_gate(
        leaderboard.artifact_paths.benchmark_leaderboard_json,
        tmp_path / 'gate_output_for_candidates',
        baseline_report=baseline_report,
        min_final_net_value=0.5,
        max_warning_count=0,
        max_failed_template_count=0,
        min_delta_vs_baseline=0.0,
    )


def _build_promotion_report(tmp_path: Path, *, top_n: int | None = None):
    gate_report = _build_gate_report(tmp_path)
    return export_promotion_candidates(
        gate_report.artifact_paths.benchmark_gate_json,
        tmp_path / 'promotion_output_for_candidates',
        top_n=top_n,
    )


def test_export_promotion_candidates_writes_artifacts_and_applies_top_n(tmp_path: Path) -> None:
    report = _build_promotion_report(tmp_path, top_n=1)

    assert report.total_passed_in_gate == 2
    assert report.candidate_count == 1
    assert report.applied_top_n == 1
    assert report.items[0].workload_id == 'fixture_workload_a'
    assert Path(report.artifact_paths.promotion_candidates_json).exists()
    assert Path(report.artifact_paths.summary_md).exists()


def test_export_promotion_candidates_rejects_gate_without_passed_items(tmp_path: Path) -> None:
    leaderboard = _build_leaderboard(tmp_path)
    baseline_report = _write_baseline_report(
        tmp_path,
        [
            {
                'workload_id': 'fixture_workload_a',
                'status': 'completed',
                'result': {'final_net_value': 100.0},
            }
        ],
    )
    gate_report = build_local_benchmark_gate(
        leaderboard.artifact_paths.benchmark_leaderboard_json,
        tmp_path / 'gate_output_none_passed',
        baseline_report=baseline_report,
        min_final_net_value=100.0,
        min_delta_vs_baseline=0.0,
    )

    with pytest.raises(ValueError, match='gate payload has no passed items'):
        export_promotion_candidates(
            gate_report.artifact_paths.benchmark_gate_json,
            tmp_path / 'promotion_output_empty',
        )
