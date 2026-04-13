from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v3.benchmarks import (
    BenchmarkRunnerSkeleton,
    build_local_benchmark_gate,
    build_local_benchmark_leaderboard,
    execute_local_benchmark_batch,
)
from engine_v3.data import DatasetCatalog

from .test_benchmark_batch import _build_workload, _write_multi_workload_manifest
from .test_benchmark_compare import _alpha_template, _beta_template
from .test_benchmark_execution import _write_dataset_manifest


def _build_runner(tmp_path: Path) -> BenchmarkRunnerSkeleton:
    fixture_path = Path(__file__).resolve().parent / 'fixtures' / 'research_fixture.csv'
    dataset_manifest = _write_dataset_manifest(
        tmp_path,
        [
            {
                'id': 'fixture_panel',
                'name': 'Research fixture panel',
                'status': 'available_fixture',
                'source_type': 'csv_fixture',
                'path': str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            _build_workload('fixture_workload_a', ['fixture_panel']),
            _build_workload('fixture_workload_b', ['fixture_panel']),
        ],
    )
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    return BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)


def _write_baseline_report(tmp_path: Path, workloads: list[dict]) -> Path:
    path = tmp_path / 'baseline_report.json'
    path.write_text(
        json.dumps(
            {
                'report_kind': 'v1_baseline',
                'generated_at': '2026-04-13T00:00:00+08:00',
                'workloads': workloads,
            },
            ensure_ascii=True,
            indent=2,
        ),
        encoding='utf-8',
    )
    return path


def test_build_local_benchmark_gate_generates_pass_and_no_baseline_match(tmp_path: Path) -> None:
    runner = _build_runner(tmp_path)
    output_root = tmp_path / 'local_batches'

    execute_local_benchmark_batch(
        runner,
        ['fixture_workload_a'],
        _alpha_template(),
        output_root,
        batch_id='benchmark_batch_alpha',
        top_n=1,
    )
    execute_local_benchmark_batch(
        runner,
        ['fixture_workload_b'],
        _beta_template(),
        output_root,
        batch_id='benchmark_batch_beta',
        top_n=1,
    )
    leaderboard = build_local_benchmark_leaderboard(
        output_root,
        tmp_path / 'leaderboard_output',
        top_n=5,
    )
    baseline_report = _write_baseline_report(
        tmp_path,
        [
            {
                'workload_id': 'fixture_workload_a',
                'status': 'completed',
                'result': {'final_net_value': 0.5},
            }
        ],
    )

    report = build_local_benchmark_gate(
        leaderboard.artifact_paths.benchmark_leaderboard_json,
        tmp_path / 'gate_output',
        baseline_report=baseline_report,
        min_final_net_value=0.5,
        max_warning_count=0,
        max_failed_template_count=0,
        min_delta_vs_baseline=0.0,
    )

    assert report.total_count == 2
    assert report.passed_count == 1
    assert report.failed_count == 0
    assert report.no_baseline_match_count == 1
    assert report.baseline_matched_count == 1
    assert report.items[0].verdict in {'passed', 'no_baseline_match'}
    verdicts = {item.workload_id: item.verdict for item in report.items}
    assert verdicts['fixture_workload_a'] == 'passed'
    assert verdicts['fixture_workload_b'] == 'no_baseline_match'
    assert Path(report.artifact_paths.benchmark_gate_json).exists()
    assert Path(report.artifact_paths.summary_md).exists()


def test_build_local_benchmark_gate_requires_baseline_for_delta_rule(tmp_path: Path) -> None:
    runner = _build_runner(tmp_path)
    output_root = tmp_path / 'local_batches'
    execute_local_benchmark_batch(
        runner,
        ['fixture_workload_a'],
        _alpha_template(),
        output_root,
        batch_id='benchmark_batch_alpha_only',
        top_n=1,
    )
    leaderboard = build_local_benchmark_leaderboard(
        output_root,
        tmp_path / 'leaderboard_output',
        top_n=3,
    )

    with pytest.raises(ValueError, match='min_delta_vs_baseline requires baseline_report'):
        build_local_benchmark_gate(
            leaderboard.artifact_paths.benchmark_leaderboard_json,
            tmp_path / 'gate_output_no_baseline',
            min_delta_vs_baseline=0.0,
        )
