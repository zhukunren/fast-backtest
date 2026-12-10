from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.decisions import DecisionIdentity, TargetWeightProgramDecision
from backtest.engines.target_weight import TargetWeightPreset
from backtest.target_weight.decision import validate_target_weight_context
from config import apply_config_overrides, get_config
from core.contracts.execution import get_execution_policy
from core.exceptions import DataValidationError
from strategies.descriptor import LoadedStrategyDescriptor
from strategy_library.builtin.target_weight_smoke import Strategy as ReferenceStrategy
from tests_support.backtest_execution import build_test_context

pytestmark = pytest.mark.unit


_DYNAMIC_OVERRIDES = {
    "portfolio.engine": "target_weight",
    "portfolio.enable_group_diversify": False,
    "portfolio.force_close_mode": "mark_to_market",
    "portfolio.position_size_method": "equal",
    "run.run_mode": "curve",
    "run.signal_available_at": "after_close",
    "run.exec_buy_timing": "next_open",
    "run.exec_sell_timing": "next_open",
    "run.exec_shift_t1": True,
    "run.exec_allow_intraday": False,
    "run.exec_allow_after_hours_fixed_price_sell": False,
}


def _strategy(*, meta_updates: dict | None = None, hooks: dict | None = None):
    class DynamicVariant(ReferenceStrategy):
        STRATEGY_META = deepcopy(ReferenceStrategy.STRATEGY_META)

    DynamicVariant.STRATEGY_META.update(meta_updates or {})
    for name, value in (hooks or {}).items():
        setattr(DynamicVariant, name, value)
    return DynamicVariant()


def _context(*, config_updates: dict | None = None, strategy=None):
    cfg = apply_config_overrides(get_config(reload=True), {**_DYNAMIC_OVERRIDES, **(config_updates or {})})
    strategy = strategy or _strategy()
    descriptor = LoadedStrategyDescriptor.build(module_path="tests.dynamic_target_preflight", strategy=strategy)
    return build_test_context(
        cfg=cfg,
        spec=descriptor.spec,
        execution_policy=get_execution_policy(cfg),
        risk_cfg=descriptor.risk_control,
        strategy=strategy,
        strategy_descriptor=descriptor,
        stock_code_list=("300001.SZ",),
    )


@pytest.mark.parametrize("run_mode", ["curve", "assess"])
def test_dynamic_target_preflight_accepts_the_supported_execution_contract(run_mode: str) -> None:
    context = _context(config_updates={"run.run_mode": run_mode})

    assert validate_target_weight_context(context) is context.strategy_descriptor


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        ({"run.exec_shift_t1": False}, "after_close decisions"),
        ({"run.exec_allow_after_hours_fixed_price_sell": True}, "after_close decisions"),
        ({"run.run_mode": "single"}, "target_weight strategy does not support single mode"),
        ({"portfolio.force_close_mode": "unsupported"}, "force_close_mode=mark_to_market"),
        ({"portfolio.enable_group_diversify": True}, "signal grouping"),
        ({"portfolio.position_size_method": "volatility"}, "position_size_method overrides"),
    ],
)
def test_dynamic_target_preflight_rejects_unsupported_runtime_configuration(updates: dict, message: str) -> None:
    with pytest.raises(DataValidationError, match=message):
        validate_target_weight_context(_context(config_updates=updates))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("buy_timing", "signal_close"),
        ("sell_timing", "signal_close"),
        ("allow_intraday", True),
        ("shift_t1_sell", False),
    ],
)
def test_dynamic_target_preflight_rechecks_prepared_execution_policy(field: str, value: str | bool) -> None:
    context = _context()
    execution_policy = replace(context.execution_policy, **{field: value})
    prepared = replace(context.prepared, execution_policy=execution_policy)

    with pytest.raises(DataValidationError, match="after_close decisions"):
        validate_target_weight_context(replace(context, prepared=prepared))


def test_dynamic_target_preflight_rejects_daily_volume_participation_limit() -> None:
    with pytest.raises(DataValidationError, match="daily-volume participation"):
        validate_target_weight_context(_context(config_updates={"trade_constraints.enable_volume_limit": True}))


def test_target_weight_preset_rejects_daily_volume_participation_limit() -> None:
    context = _context(config_updates={"trade_constraints.enable_volume_limit": True})
    request = SimpleNamespace(
        run_spec=SimpleNamespace(start_time="20250102", end_time="20250103"),
        engine_spec=SimpleNamespace(
            engine_id="target_weight",
            calculation=context.execution.calculation,
            runtime_config=context.cfg,
            strategy_spec=object(),
        ),
        decision=TargetWeightProgramDecision(
            identity=DecisionIdentity(source="tests.dynamic_target_preflight"),
            plan=object(),
            price_panel=None,
            column_store=None,
            quote_store=None,
            trade_days=pd.DatetimeIndex(()),
            policy=None,
            parameters={},
        ),
        execution_policy=context.execution_policy,
        risk_policy=SimpleNamespace(enabled=False),
    )

    with pytest.raises(DataValidationError, match="daily-volume participation"):
        TargetWeightPreset().run(request)


@pytest.mark.parametrize(
    ("meta_updates", "hooks", "message"),
    [
        ({"use_index_timing": True}, {"build_time_ok": staticmethod(lambda stock_code: None)}, "index/board timing"),
        (
            {"use_board_timing": True, "board_index_codes": ["TEST"]},
            {"build_board_time_ok": staticmethod(lambda board_code: None)},
            "index/board timing",
        ),
        ({"position_policy": {"min_hold_days": 1}}, None, "position_policy"),
    ],
)
def test_dynamic_target_preflight_rejects_unadapted_strategy_capabilities(
    meta_updates: dict, hooks: dict | None, message: str
) -> None:
    with pytest.raises(DataValidationError, match=message):
        validate_target_weight_context(_context(strategy=_strategy(meta_updates=meta_updates, hooks=hooks)))


@pytest.mark.parametrize("risk", [{"enable_nv": True}, {"enable_dd": True}, {"enable_nv": True, "enable_dd": True}])
def test_dynamic_target_preflight_accepts_descriptor_owned_nav_and_drawdown_risk(risk):
    context = _context(strategy=_strategy(meta_updates={"risk_control": risk}))
    assert validate_target_weight_context(context) is context.strategy_descriptor


def test_dynamic_target_preflight_rejects_descriptor_plan_construction_mismatch() -> None:
    context = _context()
    descriptor = context.strategy_descriptor
    assert descriptor is not None
    altered_construction = replace(descriptor.advanced.portfolio_construction, target_exposure=0.1)
    altered_contract = replace(
        descriptor.contract, advanced=replace(descriptor.contract.advanced, portfolio_construction=altered_construction)
    )
    altered_plan = replace(descriptor.plan, contract_hash=altered_contract.contract_hash)
    altered_descriptor = replace(descriptor, contract=altered_contract, plan=altered_plan)
    mismatched_context = replace(
        context, prepared=replace(context.prepared, strategy_descriptor=altered_descriptor, strategy_plan=altered_plan)
    )

    with pytest.raises(DataValidationError, match="does not match its compiled plan"):
        validate_target_weight_context(mismatched_context)
