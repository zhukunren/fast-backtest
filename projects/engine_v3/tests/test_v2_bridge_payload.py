from __future__ import annotations

from pathlib import Path

from engine_v3.api import ResearchRequest
from engine_v3.bridges import V2BridgePayloadBuilder
from engine_v3.compiler import TemplateCompilerPlaceholder
from engine_v3.data import DatasetCatalog
from engine_v3.research import FixtureResearchEngine

from .test_research_fixture_engine import _write_dataset_manifest


def test_build_validation_payload_includes_research_summary(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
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
    request = ResearchRequest(
        request_id="fixture_req_bridge",
        strategy_ir=strategy_ir,
        dataset_id="fixture_panel",
        start_date="20260102",
        end_date="20260106",
        benchmark_id="fixture_benchmark",
        metadata={"forward_return_field": "next_ret_1"},
    )
    result = FixtureResearchEngine().run(request, dataset_catalog=catalog)

    payload = V2BridgePayloadBuilder().build_validation_payload(request, research_result=result)

    assert payload["bridge"] == "engine_v3_to_v2_placeholder"
    assert payload["status"] == "not_executed"
    assert payload["research_result_summary"]["run_id"] == result.run_id
    assert payload["research_result_summary"]["metrics"]["final_net_value"] == result.metrics["final_net_value"]
