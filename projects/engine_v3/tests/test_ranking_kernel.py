from __future__ import annotations

from pathlib import Path

from engine_v3.compiler import TemplateCompilerPlaceholder
from engine_v3.data import DatasetCatalog, build_tabular_panel, load_tabular_dataset
from engine_v3.research import run_fixture_ranking

from .test_research_fixture_engine import _write_dataset_manifest


def test_run_fixture_ranking_returns_daily_trace(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    dataset = load_tabular_dataset(catalog.require("fixture_panel"))
    panel = build_tabular_panel(dataset)
    strategy_ir = TemplateCompilerPlaceholder().compile_mapping(
        {
            "template_id": "topn_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "fixture_demo",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "volume_ratio", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0", "volume_ratio >= 1.0"],
            "score_expression": "0.7 * ret_5 + 0.3 * volume_ratio",
            "top_k": 2,
        }
    )

    trace = run_fixture_ranking(
        panel,
        strategy_ir,
        start_date="20260102",
        end_date="20260106",
        forward_return_field="next_ret_1",
    )

    assert trace.trade_dates == ("2026-01-02", "2026-01-03", "2026-01-06")
    assert trace.total_candidate_count == 9
    assert trace.total_passed_count == 6
    assert trace.total_selected_count == 6
    assert trace.days[0].candidate_count == 3
    assert trace.days[0].passed_count == 2
    assert trace.days[0].top_stock_codes == ("AAA", "BBB")
    assert round(trace.days[0].day_return, 6) == round(0.03, 6)


def test_run_fixture_ranking_applies_request_window(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    dataset = load_tabular_dataset(catalog.require("fixture_panel"))
    panel = build_tabular_panel(dataset)
    strategy_ir = TemplateCompilerPlaceholder().compile_mapping(
        {
            "template_id": "topn_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "fixture_demo",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "volume_ratio", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0", "volume_ratio >= 1.0"],
            "score_expression": "0.7 * ret_5 + 0.3 * volume_ratio",
            "top_k": 2,
        }
    )

    trace = run_fixture_ranking(
        panel,
        strategy_ir,
        start_date="20260103",
        end_date="20260103",
        forward_return_field="next_ret_1",
    )

    assert trace.trade_dates == ("2026-01-03",)
    assert trace.total_candidate_count == 3
    assert trace.total_passed_count == 2
    assert trace.total_selected_count == 2
    assert trace.days[0].top_stock_codes == ("AAA", "CCC")
