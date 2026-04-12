from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from engine_v3.data import DatasetCatalog
from engine_v3.research import BatchTemplateInput, run_fixture_batch, write_batch_run_record

from .test_research_fixture_engine import _write_dataset_manifest


def _build_report(tmp_path: Path):
    fixture_path = Path(__file__).resolve().parent / 'fixtures' / 'research_fixture.csv'
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    template_inputs = [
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
    return run_fixture_batch(
        template_inputs,
        dataset_catalog=catalog,
        dataset_id='fixture_panel',
        start_date='20260102',
        end_date='20260106',
        benchmark_id='fixture_batch_benchmark',
        request_id_prefix='fixture_batch',
    )


def test_write_batch_run_record_creates_stable_run_dir_layout(tmp_path: Path) -> None:
    report = _build_report(tmp_path)
    output_root = tmp_path / 'local_runs'

    record = write_batch_run_record(
        report,
        output_root,
        top_n=1,
        run_id='fixture_run_001',
        now=datetime(2026, 4, 12, 12, 0, 0, tzinfo=timezone.utc),
    )

    run_dir = Path(record.run_dir)
    run_record_path = run_dir / 'run_record.json'

    assert run_dir.exists()
    assert run_record_path.exists()
    assert Path(record.artifact_paths['batch_report_json']).exists()
    assert Path(record.artifact_paths['top_results_json']).exists()
    assert Path(record.artifact_paths['summary_md']).exists()

    payload = json.loads(run_record_path.read_text(encoding='utf-8'))
    assert payload['run_id'] == 'fixture_run_001'
    assert payload['benchmark_id'] == 'fixture_batch_benchmark'
    assert payload['top_n'] == 1
    assert payload['artifact_paths']['batch_report_json'].endswith('batch_report.json')


def test_write_batch_run_record_generates_default_run_id(tmp_path: Path) -> None:
    report = _build_report(tmp_path)
    record = write_batch_run_record(
        report,
        tmp_path / 'local_runs',
        top_n=1,
        now=datetime(2026, 4, 12, 15, 30, 0, tzinfo=timezone.utc),
    )

    assert record.run_id == 'fixture_batch_benchmark_20260412T153000Z'
