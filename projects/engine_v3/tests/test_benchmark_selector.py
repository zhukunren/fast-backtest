from __future__ import annotations

from pathlib import Path

from engine_v3.benchmarks import BenchmarkRunnerSkeleton, select_benchmark_workloads
from engine_v3.data import DatasetCatalog

from .test_benchmark_batch import _build_workload, _write_multi_workload_manifest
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
            },
            {
                'id': 'aux_panel',
                'name': 'Aux fixture panel',
                'status': 'available_fixture',
                'source_type': 'csv_fixture',
                'path': str(fixture_path),
            },
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            _build_workload('w1', ['fixture_panel']),
            _build_workload('w2', ['fixture_panel', 'aux_panel']),
            _build_workload('w3', ['aux_panel'], runner_status='manual_loop_only'),
            {
                **_build_workload('w4', ['fixture_panel']),
                'priority': 4,
                'status': 'seeded_pending',
            },
        ],
    )
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    return BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)


def test_select_benchmark_workloads_filters_by_runner_status_and_priority(tmp_path: Path) -> None:
    runner = _build_runner(tmp_path)

    selection = select_benchmark_workloads(
        runner,
        runner_status='available_now',
        max_priority=2,
    )

    assert selection.selected_workload_ids == ('w1', 'w2')
    assert selection.selected_count == 2
    assert selection.criteria.runner_status == 'available_now'
    assert selection.criteria.max_priority == 2


def test_select_benchmark_workloads_filters_by_dataset_ref_and_limit(tmp_path: Path) -> None:
    runner = _build_runner(tmp_path)

    selection = select_benchmark_workloads(
        runner,
        dataset_ref='aux_panel',
        limit=1,
    )

    assert selection.selected_workload_ids == ('w2',)
    assert selection.selected_count == 1
    assert selection.items[0].dataset_refs == ('fixture_panel', 'aux_panel')


def test_select_benchmark_workloads_filters_by_workload_status(tmp_path: Path) -> None:
    runner = _build_runner(tmp_path)

    selection = select_benchmark_workloads(
        runner,
        workload_status='seeded_pending',
    )

    assert selection.selected_workload_ids == ('w4',)
    assert selection.selected_count == 1
    assert selection.criteria.workload_status == 'seeded_pending'
