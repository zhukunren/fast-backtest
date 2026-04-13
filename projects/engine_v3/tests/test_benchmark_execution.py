from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v3.benchmarks import BenchmarkRunnerSkeleton, execute_local_benchmark_workload
from engine_v3.data import DatasetCatalog, UnsupportedDatasetSourceError
from engine_v3.research import BatchTemplateInput


def _write_dataset_manifest(tmp_path: Path, datasets: list[dict]) -> Path:
    spec_dir = tmp_path / 'benchmarks' / 'specs'
    spec_dir.mkdir(parents=True, exist_ok=True)
    path = spec_dir / 'datasets.json'
    path.write_text(
        json.dumps(
            {
                'version': '2026-04-12.fixture',
                'status': 'fixture_test',
                'datasets': datasets,
            },
            ensure_ascii=True,
            indent=2,
        ),
        encoding='utf-8',
    )
    return path


def _write_workload_manifest(tmp_path: Path, dataset_refs: list[str], *, runner_status: str = 'available_now') -> Path:
    spec_dir = tmp_path / 'benchmarks' / 'specs'
    spec_dir.mkdir(parents=True, exist_ok=True)
    path = spec_dir / 'workloads.json'
    path.write_text(
        json.dumps(
            {
                'version': '2026-04-12.fixture',
                'status': 'fixture_test',
                'workloads': [
                    {
                        'id': 'fixture_local_benchmark',
                        'name': 'Fixture local benchmark',
                        'priority': 1,
                        'status': 'fixture_ready',
                        'runner_status': runner_status,
                        'dataset_refs': dataset_refs,
                        'repro_commands': ['python -m engine_v3.cli run-benchmark-workload --workload-id fixture_local_benchmark'],
                        'window': {
                            'start_time': '20260102',
                            'end_time': '20260106',
                        },
                    }
                ],
            },
            ensure_ascii=True,
            indent=2,
        ),
        encoding='utf-8',
    )
    return path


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


def test_execute_local_benchmark_workload_writes_run_record(tmp_path: Path) -> None:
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
    workload_manifest = _write_workload_manifest(tmp_path, ['fixture_panel'])
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    runner = BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)

    execution = execute_local_benchmark_workload(
        runner,
        'fixture_local_benchmark',
        _template_inputs(),
        tmp_path / 'local_runs',
        top_n=1,
        run_id='benchmark_run_001',
    )

    payload = execution.as_dict(top_n=1)
    assert execution.workload_id == 'fixture_local_benchmark'
    assert execution.dataset_id == 'fixture_panel'
    assert execution.start_date == '20260102'
    assert execution.end_date == '20260106'
    assert execution.report.completed_count == 1
    assert payload['top_results'][0]['strategy_id'] == 'alpha_top1'
    assert Path(execution.run_record.run_dir).joinpath('run_record.json').exists()


def test_execute_local_benchmark_workload_requires_explicit_dataset_id_for_multi_dataset_workload(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / 'fixtures' / 'research_fixture.csv'
    dataset_manifest = _write_dataset_manifest(
        tmp_path,
        [
            {
                'id': 'fixture_panel_a',
                'name': 'Research fixture panel A',
                'status': 'available_fixture',
                'source_type': 'csv_fixture',
                'path': str(fixture_path),
            },
            {
                'id': 'fixture_panel_b',
                'name': 'Research fixture panel B',
                'status': 'available_fixture',
                'source_type': 'csv_fixture',
                'path': str(fixture_path),
            },
        ],
    )
    workload_manifest = _write_workload_manifest(tmp_path, ['fixture_panel_a', 'fixture_panel_b'])
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    runner = BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)

    with pytest.raises(ValueError, match='dataset_id is required'):
        execute_local_benchmark_workload(
            runner,
            'fixture_local_benchmark',
            _template_inputs(),
            tmp_path / 'local_runs',
        )


def test_execute_local_benchmark_workload_rejects_unsupported_dataset_source(tmp_path: Path) -> None:
    dataset_manifest = _write_dataset_manifest(
        tmp_path,
        [
            {
                'id': 'logical_panel',
                'name': 'Logical panel',
                'status': 'logical_snapshot_pending_export',
                'source_type': 'mysql_logical_snapshot',
                'columnar_export': {
                    'target_location': 'projects/engine_v3/benchmarks/data',
                    'target_format': ['parquet'],
                },
                'logical_source': {'db': 'stock_data'},
                'window': {
                    'start_time': '20260102',
                    'end_time': '20260106',
                },
            }
        ],
    )
    workload_manifest = _write_workload_manifest(tmp_path, ['logical_panel'])
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    runner = BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)

    with pytest.raises(UnsupportedDatasetSourceError, match='supports only csv_fixture/csv datasets'):
        execute_local_benchmark_workload(
            runner,
            'fixture_local_benchmark',
            _template_inputs(),
            tmp_path / 'local_runs',
            dataset_id='logical_panel',
        )
