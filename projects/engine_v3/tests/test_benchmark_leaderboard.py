from __future__ import annotations

from pathlib import Path

import pytest

from engine_v3.benchmarks import BenchmarkRunnerSkeleton, build_local_benchmark_leaderboard, execute_local_benchmark_batch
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


def test_build_local_benchmark_leaderboard_writes_artifacts_and_ranks_workloads(tmp_path: Path) -> None:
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

    report = build_local_benchmark_leaderboard(
        output_root,
        tmp_path / 'leaderboard_output',
        top_n=5,
    )

    assert report.batch_count == 2
    assert report.leaderboard_count == 2
    assert report.total_completed_workloads == 2
    assert report.total_failed_workloads == 0
    assert report.batch_summaries[0].batch_id == 'benchmark_batch_alpha'
    assert report.leaderboard[0].rank == 1
    assert report.leaderboard[0].top_final_net_value >= report.leaderboard[1].top_final_net_value
    assert Path(report.artifact_paths.benchmark_leaderboard_json).exists()
    assert Path(report.artifact_paths.leaderboard_json).exists()
    assert Path(report.artifact_paths.summary_md).exists()


def test_build_local_benchmark_leaderboard_rejects_empty_root(tmp_path: Path) -> None:
    empty_root = tmp_path / 'empty_batches'
    empty_root.mkdir(parents=True, exist_ok=True)

    with pytest.raises(ValueError, match='no batch_index.json files found under batch root'):
        build_local_benchmark_leaderboard(
            empty_root,
            tmp_path / 'leaderboard_output_empty',
            top_n=3,
        )
