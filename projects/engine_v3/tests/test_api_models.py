from __future__ import annotations

import json

import pytest

from engine_v3.api import (
    InvalidResearchContractError,
    ResearchRequest,
    ResearchResult,
    StrategyIR,
)


def _build_strategy_ir() -> StrategyIR:
    return StrategyIR(
        strategy_id="demo_topn_v1",
        template_id="topn_basic",
        template_version="2026-04-11.v1",
        universe_id="ashare_growth_pool",
        feature_fields=("ret_5", "volume_ratio"),
        filter_expressions=("ret_5 > 0", "volume_ratio > 1"),
        score_expression="0.7 * ret_5 + 0.3 * volume_ratio",
        top_k=10,
        rebalance_calendar="daily",
        metadata={"owner": "phase1"},
    )


def test_strategy_ir_requires_positive_top_k() -> None:
    with pytest.raises(InvalidResearchContractError):
        StrategyIR(
            strategy_id="demo_topn_v1",
            template_id="topn_basic",
            template_version="2026-04-11.v1",
            universe_id="ashare_growth_pool",
            feature_fields=("ret_5",),
            score_expression="ret_5",
            top_k=0,
        )


def test_strategy_ir_requires_non_empty_score_expression() -> None:
    with pytest.raises(InvalidResearchContractError):
        StrategyIR(
            strategy_id="demo_topn_v1",
            template_id="topn_basic",
            template_version="2026-04-11.v1",
            universe_id="ashare_growth_pool",
            feature_fields=("ret_5",),
            score_expression="",
            top_k=10,
        )


def test_research_request_and_result_are_json_friendly() -> None:
    strategy_ir = _build_strategy_ir()
    request = ResearchRequest(
        request_id="req_20260411_001",
        strategy_ir=strategy_ir,
        dataset_id="d2_ashare_growth_pool_mysql_logical_20240101_20251231",
        start_date="20240101",
        end_date="20251231",
        benchmark_id="w1_ashare_daily_topn_medium_research",
        cost_model={"commission_bps": 3.0},
        constraints=("long_only", "topn_fill_required"),
        metadata={"source": "unit_test"},
    )
    result = ResearchResult(
        run_id="run_20260411_001",
        request=request,
        status="completed",
        elapsed_sec=1.25,
        metrics={"final_net_value": 1.12, "max_drawdown": 0.08},
        diagnostics={"candidate_count": 1},
        artifact_paths={"report": "reports/run_001.json"},
    )

    payload = result.as_dict()

    assert payload["run_id"] == "run_20260411_001"
    assert payload["request"]["strategy_ir"]["top_k"] == 10
    assert payload["metrics"]["final_net_value"] == 1.12
    assert json.loads(json.dumps(payload, ensure_ascii=True))["status"] == "completed"


def test_research_result_rejects_negative_elapsed() -> None:
    request = ResearchRequest(
        request_id="req_20260411_002",
        strategy_ir=_build_strategy_ir(),
        dataset_id="d2_ashare_growth_pool_mysql_logical_20240101_20251231",
        start_date="20240101",
        end_date="20251231",
        benchmark_id="w3_timing_board_constrained_research",
    )

    with pytest.raises(InvalidResearchContractError):
        ResearchResult(
            run_id="run_20260411_002",
            request=request,
            status="completed",
            elapsed_sec=-0.1,
        )
