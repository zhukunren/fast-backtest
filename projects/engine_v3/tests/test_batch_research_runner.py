from __future__ import annotations

from pathlib import Path

from engine_v3.data import DatasetCatalog
from engine_v3.research import BatchTemplateInput, run_fixture_batch

from .test_research_fixture_engine import _write_dataset_manifest


def test_run_fixture_batch_sorts_results_and_keeps_failures(tmp_path: Path) -> None:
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
            template_ref="beta_top2.json",
            payload={
                "template_id": "top2_fixture",
                "template_version": "2026-04-12.v1",
                "strategy_id": "beta_top2",
                "universe_id": "fixture_universe",
                "feature_fields": ["ret_5", "volume_ratio", "next_ret_1"],
                "filter_expressions": ["ret_5 > 0", "volume_ratio >= 1.0"],
                "score_expression": "0.7 * ret_5 + 0.3 * volume_ratio",
                "top_k": 2,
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

    assert report.total_templates == 3
    assert report.completed_count == 2
    assert report.failed_count == 1
    assert report.ranked_results[0].strategy_id == "alpha_top1"
    assert report.ranked_results[1].strategy_id == "beta_top2"
    assert report.ranked_results[0].final_net_value > report.ranked_results[1].final_net_value
    assert report.failures[0].template_ref == "broken.json"
    assert report.failures[0].error_type in {"InvalidResearchContractError", "InvalidTemplateSpecError", "ValueError"}


def test_batch_research_report_as_dict_supports_top_n(tmp_path: Path) -> None:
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
            template_ref="beta_top2.json",
            payload={
                "template_id": "top2_fixture",
                "template_version": "2026-04-12.v1",
                "strategy_id": "beta_top2",
                "universe_id": "fixture_universe",
                "feature_fields": ["ret_5", "volume_ratio", "next_ret_1"],
                "filter_expressions": ["ret_5 > 0", "volume_ratio >= 1.0"],
                "score_expression": "0.7 * ret_5 + 0.3 * volume_ratio",
                "top_k": 2,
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
    payload = report.as_dict(top_n=1)

    assert payload["completed_count"] == 2
    assert len(payload["ranked_results"]) == 2
    assert len(payload["top_results"]) == 1
    assert payload["top_results"][0]["rank"] == 1
    assert payload["top_results"][0]["strategy_id"] == "alpha_top1"
