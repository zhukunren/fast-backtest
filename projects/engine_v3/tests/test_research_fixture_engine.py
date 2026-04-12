from __future__ import annotations

import json
from pathlib import Path

from engine_v3.api import ResearchRequest
from engine_v3.compiler import TemplateCompilerPlaceholder
from engine_v3.data import DatasetCatalog, load_tabular_dataset
from engine_v3.research import FixtureResearchEngine, evaluate_expression


def _write_dataset_manifest(tmp_path: Path, fixture_path: Path) -> Path:
    manifest = {
        "version": "2026-04-12.fixture",
        "status": "fixture_test",
        "datasets": [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    }
    path = tmp_path / "datasets.json"
    path.write_text(json.dumps(manifest, ensure_ascii=True), encoding="utf-8")
    return path


def test_evaluate_expression_supports_arithmetic_and_boolean() -> None:
    row = {"ret_5": 0.1, "volume_ratio": 1.2}

    assert evaluate_expression("ret_5 > 0 and volume_ratio >= 1.0", row) is True
    assert evaluate_expression("0.7 * ret_5 + 0.3 * volume_ratio", row) == 0.43


def test_load_tabular_dataset_reads_fixture_rows(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)

    dataset = load_tabular_dataset(catalog.require("fixture_panel"))

    assert dataset.dataset_id == "fixture_panel"
    assert len(dataset.rows) == 9
    assert "trade_date" in dataset.fields


def test_fixture_research_engine_runs_end_to_end(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    compiler = TemplateCompilerPlaceholder()
    strategy_ir = compiler.compile_mapping(
        {
            "template_id": "topn_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "fixture_demo",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "volume_ratio", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0", "volume_ratio >= 1.0"],
            "score_expression": "0.7 * ret_5 + 0.3 * volume_ratio",
            "top_k": 2,
            "metadata": {"source": "fixture_test"},
        }
    )
    request = ResearchRequest(
        request_id="fixture_req_001",
        strategy_ir=strategy_ir,
        dataset_id="fixture_panel",
        start_date="20260102",
        end_date="20260106",
        benchmark_id="fixture_benchmark",
        metadata={"forward_return_field": "next_ret_1"},
    )

    result = FixtureResearchEngine().run(request, dataset_catalog=catalog)

    assert result.status == "completed"
    assert result.metrics["num_days"] == 3
    assert result.metrics["candidate_row_count"] == 9
    assert result.metrics["passed_row_count"] == 6
    assert result.metrics["selected_row_count"] == 6
    assert round(result.metrics["final_net_value"], 6) == round(1.082118, 6)
    assert result.diagnostics["trade_dates"] == ["2026-01-02", "2026-01-03", "2026-01-06"]
    assert result.diagnostics["days"][0]["top_stock_codes"] == ["AAA", "BBB"]


def test_fixture_research_engine_applies_request_window(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    compiler = TemplateCompilerPlaceholder()
    strategy_ir = compiler.compile_mapping(
        {
            "template_id": "topn_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "fixture_demo_windowed",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "volume_ratio", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0", "volume_ratio >= 1.0"],
            "score_expression": "0.7 * ret_5 + 0.3 * volume_ratio",
            "top_k": 2,
        }
    )
    request = ResearchRequest(
        request_id="fixture_req_windowed",
        strategy_ir=strategy_ir,
        dataset_id="fixture_panel",
        start_date="20260103",
        end_date="20260103",
        benchmark_id="fixture_benchmark",
        metadata={"forward_return_field": "next_ret_1"},
    )

    result = FixtureResearchEngine().run(request, dataset_catalog=catalog)

    assert result.metrics["num_days"] == 1
    assert result.metrics["candidate_row_count"] == 3
    assert result.metrics["passed_row_count"] == 2
    assert result.metrics["selected_row_count"] == 2
    assert round(result.metrics["final_net_value"], 6) == round(1.03, 6)
    assert result.diagnostics["trade_dates"] == ["2026-01-03"]
    assert result.diagnostics["days"][0]["top_stock_codes"] == ["AAA", "CCC"]
