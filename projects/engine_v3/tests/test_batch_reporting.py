from __future__ import annotations

import json
from pathlib import Path

from engine_v3.data import DatasetCatalog
from engine_v3.research import BatchTemplateInput, run_fixture_batch, write_batch_report_artifacts

from .test_research_fixture_engine import _write_dataset_manifest


def _build_report(tmp_path: Path):
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    template_inputs = [
        BatchTemplateInput(
            template_ref="alpha_top1.json",
            payload={
                "template_id": "top1_fixture",
                "template_version": "2026-04-12.v1",
                "strategy_id": "alpha_top1",
                "universe_id": "fixture_universe",
                "feature_fields": ["ret_5", "next_ret_1"],
                "filter_expressions": ["ret_5 > 0"],
                "score_expression": "ret_5",
                "top_k": 1,
            },
        ),
        BatchTemplateInput(
            template_ref="broken.json",
            payload={
                "template_id": "broken_fixture",
                "template_version": "2026-04-12.v1",
                "universe_id": "fixture_universe",
                "feature_fields": ["ret_5"],
                "score_expression": "ret_5",
                "top_k": 1,
            },
        ),
    ]
    report = run_fixture_batch(
        template_inputs,
        dataset_catalog=catalog,
        dataset_id="fixture_panel",
        start_date="20260102",
        end_date="20260106",
        benchmark_id="fixture_batch_benchmark",
        request_id_prefix="fixture_batch",
    )
    return report


def test_write_batch_report_artifacts_creates_json_and_markdown(tmp_path: Path) -> None:
    report = _build_report(tmp_path)
    output_dir = tmp_path / "batch_artifacts"

    artifacts = write_batch_report_artifacts(report, output_dir, top_n=1)

    batch_report_path = Path(artifacts.batch_report_json)
    top_results_path = Path(artifacts.top_results_json)
    summary_path = Path(artifacts.summary_md)

    assert batch_report_path.exists()
    assert top_results_path.exists()
    assert summary_path.exists()

    batch_payload = json.loads(batch_report_path.read_text(encoding="utf-8"))
    top_payload = json.loads(top_results_path.read_text(encoding="utf-8"))
    summary_text = summary_path.read_text(encoding="utf-8")

    assert batch_payload["completed_count"] == 1
    assert batch_payload["failed_count"] == 1
    assert top_payload[0]["rank"] == 1
    assert "# Engine V3 Fixture Batch Summary" in summary_text
    assert "## Failures" in summary_text
