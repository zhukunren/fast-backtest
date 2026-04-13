from __future__ import annotations

from pathlib import Path

from engine_v3.benchmarks import BenchmarkRunnerSkeleton, compare_local_benchmark_batches, execute_local_benchmark_batch
from engine_v3.data import DatasetCatalog
from engine_v3.research import BatchTemplateInput

from .test_benchmark_batch import _build_workload, _write_multi_workload_manifest
from .test_benchmark_execution import _write_dataset_manifest


def _alpha_template() -> list[BatchTemplateInput]:
    return [
        BatchTemplateInput(
            template_ref='alpha_top1.json',
            payload={
                'template_id': 'top1_fixture',
                'template_version': '2026-04-13.v1',
                'strategy_id': 'alpha_top1',
                'universe_id': 'fixture_universe',
                'feature_fields': ['ret_5', 'next_ret_1'],
                'filter_expressions': ['ret_5 > 0'],
                'score_expression': 'ret_5',
                'top_k': 1,
            },
        ),
    ]


def _beta_template() -> list[BatchTemplateInput]:
    return [
        BatchTemplateInput(
            template_ref='beta_top2.json',
            payload={
                'template_id': 'top2_fixture',
                'template_version': '2026-04-13.v1',
                'strategy_id': 'beta_top2',
                'universe_id': 'fixture_universe',
                'feature_fields': ['ret_5', 'volume_ratio', 'next_ret_1'],
                'filter_expressions': ['ret_5 > 0', 'volume_ratio >= 1.0'],
                'score_expression': '0.7 * ret_5 + 0.3 * volume_ratio',
                'top_k': 2,
            },
        ),
    ]


def _build_runner(tmp_path: Path, workloads: list[dict]) -> BenchmarkRunnerSkeleton:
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
    workload_manifest = _write_multi_workload_manifest(tmp_path, workloads)
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    return BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)


def test_compare_local_benchmark_batches_marks_changed_workload(tmp_path: Path) -> None:
    runner = _build_runner(tmp_path, [_build_workload('fixture_workload_a', ['fixture_panel'])])
    output_root = tmp_path / 'local_batches'

    base_report = execute_local_benchmark_batch(
        runner,
        ['fixture_workload_a'],
        _alpha_template(),
        output_root,
        batch_id='benchmark_batch_base',
        top_n=1,
    )
    target_report = execute_local_benchmark_batch(
        runner,
        ['fixture_workload_a'],
        _beta_template(),
        output_root,
        batch_id='benchmark_batch_target',
        top_n=1,
    )

    compare_report = compare_local_benchmark_batches(
        base_report.batch_dir,
        target_report.batch_dir,
        tmp_path / 'compare_output',
    )

    assert compare_report.base_batch_id == 'benchmark_batch_base'
    assert compare_report.target_batch_id == 'benchmark_batch_target'
    assert compare_report.compared_count == 1
    assert compare_report.changed_count == 1
    assert compare_report.items[0].workload_id == 'fixture_workload_a'
    assert compare_report.items[0].result == 'changed'
    assert Path(compare_report.artifact_paths.benchmark_compare_json).exists()
    assert Path(compare_report.artifact_paths.summary_md).exists()


def test_compare_local_benchmark_batches_tracks_added_workload(tmp_path: Path) -> None:
    runner = _build_runner(
        tmp_path,
        [
            _build_workload('fixture_workload_a', ['fixture_panel']),
            _build_workload('fixture_workload_b', ['fixture_panel']),
        ],
    )
    output_root = tmp_path / 'local_batches'

    base_report = execute_local_benchmark_batch(
        runner,
        ['fixture_workload_a'],
        _alpha_template(),
        output_root,
        batch_id='benchmark_batch_base_added',
        top_n=1,
    )
    target_report = execute_local_benchmark_batch(
        runner,
        ['fixture_workload_a', 'fixture_workload_b'],
        _alpha_template(),
        output_root,
        batch_id='benchmark_batch_target_added',
        top_n=1,
    )

    compare_report = compare_local_benchmark_batches(
        base_report.batch_dir,
        target_report.batch_dir,
        tmp_path / 'compare_output_added',
    )

    assert compare_report.compared_count == 1
    assert compare_report.unchanged_count == 1
    assert compare_report.added_workloads == ('fixture_workload_b',)
    assert compare_report.removed_workloads == ()
