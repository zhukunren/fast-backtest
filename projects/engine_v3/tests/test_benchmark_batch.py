from __future__ import annotations

import json
from pathlib import Path

from engine_v3.benchmarks import BenchmarkRunnerSkeleton, execute_local_benchmark_batch
from engine_v3.data import DatasetCatalog
from engine_v3.research import BatchTemplateInput

from .test_benchmark_execution import _write_dataset_manifest


def _write_multi_workload_manifest(tmp_path: Path, workloads: list[dict]) -> Path:
    spec_dir = tmp_path / 'benchmarks' / 'specs'
    spec_dir.mkdir(parents=True, exist_ok=True)
    path = spec_dir / 'workloads.json'
    path.write_text(
        json.dumps(
            {
                'version': '2026-04-13.fixture',
                'status': 'fixture_test',
                'workloads': workloads,
            },
            ensure_ascii=True,
            indent=2,
        ),
        encoding='utf-8',
    )
    return path


def _build_workload(workload_id: str, dataset_refs: list[str], *, runner_status: str = 'available_now') -> dict:
    return {
        'id': workload_id,
        'name': f'Workload {workload_id}',
        'priority': 1,
        'status': 'fixture_ready',
        'runner_status': runner_status,
        'dataset_refs': dataset_refs,
        'repro_commands': [f'python -m engine_v3.cli run-benchmark-workload --workload-id {workload_id}'],
        'window': {
            'start_time': '20260102',
            'end_time': '20260106',
        },
    }


def _template_inputs() -> list[BatchTemplateInput]:
    return [
        BatchTemplateInput(
            template_ref='alpha_top1.json',
            payload={
                'template_id': 'top1_fixture',
                'template_version': '2026-04-12.v1',
                'strategy_id': 'alpha_top1',
                'universe_id': 'fixture_universe',
                'feature_fields': ['ret_5', 'next_ret_1'],
                'filter_expressions': ['ret_5 > 0'],
                'score_expression': 'ret_5',
                'top_k': 1,
            },
        ),
    ]


def test_execute_local_benchmark_batch_writes_batch_index_and_run_dirs(tmp_path: Path) -> None:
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
    runner = BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)

    report = execute_local_benchmark_batch(
        runner,
        ['fixture_workload_a', 'fixture_workload_b'],
        _template_inputs(),
        tmp_path / 'local_batches',
        batch_id='benchmark_batch_001',
        top_n=1,
    )

    assert report.batch_id == 'benchmark_batch_001'
    assert report.completed_count == 2
    assert report.failed_count == 0
    assert Path(report.artifact_paths.batch_index_json).exists()
    assert Path(report.artifact_paths.summary_md).exists()
    assert Path(report.artifact_paths.runs_root).joinpath('fixture_workload_a', 'run_record.json').exists()
    assert Path(report.artifact_paths.runs_root).joinpath('fixture_workload_b', 'run_record.json').exists()


def test_execute_local_benchmark_batch_continues_after_workload_failure(tmp_path: Path) -> None:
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
            _build_workload('fixture_workload_ok', ['fixture_panel']),
            _build_workload('fixture_workload_blocked', ['fixture_panel'], runner_status='manual_loop_only'),
        ],
    )
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    runner = BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)

    report = execute_local_benchmark_batch(
        runner,
        ['fixture_workload_ok', 'fixture_workload_blocked'],
        _template_inputs(),
        tmp_path / 'local_batches',
        batch_id='benchmark_batch_002',
        top_n=1,
    )

    assert report.completed_count == 1
    assert report.failed_count == 1
    assert report.items[0].workload_id == 'fixture_workload_ok'
    assert report.failures[0].workload_id == 'fixture_workload_blocked'
    assert report.failures[0].error_type == 'ValueError'
    assert Path(report.artifact_paths.runs_root).joinpath('fixture_workload_ok', 'run_record.json').exists()
