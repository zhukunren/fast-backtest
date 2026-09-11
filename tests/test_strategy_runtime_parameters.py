from __future__ import annotations

import os

import pytest

from core.exceptions import StrategyError
from strategies.spec import get_strategy_spec
from strategies.api import load_strategy, load_strategy_descriptor
from strategies.plan_lowering import lower_strategy_plan
from strategies.protocol import PlanOutputBoundaries


pytestmark = pytest.mark.unit

MODULE = "strategy_library.validated.codex_volatility_squeeze_reversal_2x2"
PARAM_ENV = "CVSR_SQUEEZE_QUANTILE"


def test_strategy_reload_refreshes_and_records_runtime_parameters() -> None:
    original = os.environ.get(PARAM_ENV)
    try:
        os.environ[PARAM_ENV] = "0.11"
        first = load_strategy(MODULE, reload_module=True)
        first_spec = get_strategy_spec(module=first)

        os.environ[PARAM_ENV] = "0.77"
        second = load_strategy(MODULE, reload_module=True)
        second_spec = get_strategy_spec(module=second)

        assert first_spec.runtime_parameters["squeeze_quantile"] == pytest.approx(0.11)
        assert second_spec.runtime_parameters["squeeze_quantile"] == pytest.approx(0.77)
        assert second_spec.to_dict()["runtime_parameters"]["squeeze_quantile"] == pytest.approx(0.77)
    finally:
        if original is None:
            os.environ.pop(PARAM_ENV, None)
        else:
            os.environ[PARAM_ENV] = original
        load_strategy(MODULE, reload_module=True)


def test_descriptor_builds_shared_plan_and_records_loading_boundary() -> None:
    descriptor = load_strategy_descriptor(
        "strategies.templates.native_feature_graph_template",
        reload_module=True,
    )
    shared = descriptor.plan.shared_plan
    assert shared is not None
    assert shared.schema_version == "shared-strategy-plan-v1"
    assert shared.nodes
    assert shared.transition["boundary"] == "descriptor_loading"
    assert shared.transition["fallback_allowed"] is False
    assert shared.output_boundaries["feature"]
    assert shared.explain()["feature_plan"]["nodes"]


def test_output_boundaries_reject_mixed_stage_ownership_and_keep_named_modes() -> None:
    with pytest.raises(StrategyError, match="mixed stage ownership"):
        PlanOutputBoundaries(feature=("score",), raw_signal=("score",))

    class _Strategy:
        STRATEGY_META = {}

    single = lower_strategy_plan(
        module_path="tests.single",
        strategy=_Strategy(),
        execution_mode="single",
    )
    fixed = lower_strategy_plan(
        module_path="tests.fixed",
        strategy=_Strategy(),
        execution_mode="fixed_rebalance",
    )
    assert single.execution_mode == "single"
    assert single.output_boundaries["raw_signal"] == ("single_signal",)
    assert fixed.execution_mode == "fixed_rebalance"
    assert fixed.output_boundaries["selection"] == ("target_weights",)


def test_single_and_fixed_owners_expose_mode_contracts_in_shared_plan() -> None:
    single = load_strategy_descriptor(
        "strategy_library.custom.hs300_rsi_index_single",
        reload_module=True,
    )
    single_shared = single.plan.shared_plan
    assert single_shared is not None
    assert single_shared.mode_contract["kind"] == "single_signal"
    assert single_shared.mode_contract["input_fields"][:2] == [
        "trade_date",
        "stock_code",
    ]
    assert single_shared.output_boundaries["raw_signal"] == (
        "buy_signal_raw",
        "sell_signal_raw",
    )
    assert len(single_shared.mode_contract["source_hash"]) == 64

    fixed = load_strategy_descriptor(
        "strategy_library.custom.global_etf_monthly_rebalance",
        reload_module=True,
    )
    fixed_shared = fixed.plan.shared_plan
    assert fixed_shared is not None
    assert fixed_shared.mode_contract["kind"] == "fixed_rebalance"
    assert fixed_shared.mode_contract["target_weight_plan"]["weights"] == {
        "510170.SH": 0.075,
        "510300.SH": 0.075,
        "510500.SH": 0.075,
        "511010.SH": 0.15,
        "511260.SH": 0.4,
        "513100.SH": 0.075,
        "513500.SH": 0.075,
        "518880.SH": 0.075,
    }
