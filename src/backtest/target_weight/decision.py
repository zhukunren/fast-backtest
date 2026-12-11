"""Validate dynamic sessions and prepare their causal feature program."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

import pandas as pd

from backtest.decisions import DecisionIdentity, TargetWeightProgramDecision
from core.contracts.execution import TARGET_WEIGHT_REQUIREMENTS
from core.exceptions import DataValidationError
from strategies.advanced import PortfolioConstructionSpec
from strategies.target_weights import ResolvedPortfolioPolicy


def validate_target_weight_trade_constraints(trade_constraints: object) -> None:
    """Reject daily-volume constraints that are unavailable at the opening phase."""
    if bool(getattr(trade_constraints, "enable_volume_limit", False)) != TARGET_WEIGHT_REQUIREMENTS.enable_volume_limit:
        raise DataValidationError("target_weight next_open does not support daily-volume participation limits")


def validate_target_weight_context(ctx):
    descriptor = ctx.strategy_descriptor
    if descriptor is None or descriptor.strategy is not ctx.strategy:
        raise DataValidationError("target_weight requires the context's loaded strategy descriptor")
    plan = descriptor.plan
    if ctx.strategy_plan is not plan or ctx.spec is not descriptor.spec:
        raise DataValidationError("target_weight requires one descriptor-owned spec and plan")
    if not plan.uses_target_weights or plan.execution_mode != "panel" or plan.contract_hash != descriptor.contract_hash:
        raise DataValidationError("target_weight requires a compiled dynamic panel plan")
    if plan.feature_plan is None:
        raise DataValidationError("target_weight requires a compiled shared feature plan")
    cfg = ctx.cfg
    route = ctx.execution
    if (
        route.decision_kind != "target_weight"
        or route.decision_source != "strategy"
        or route.calculation.account_model != "shared_cash"
        or route.calculation.kind != "ledger"
        or route.report_kind not in {"curve", "ledger_assessment"}
    ):
        raise DataValidationError("target_weight requires a strategy-owned shared-cash account and curve/assess report")
    validate_target_weight_trade_constraints(cfg.trade_constraints)
    requirements = TARGET_WEIGHT_REQUIREMENTS
    execution = ctx.execution_policy
    expected = requirements.execution_policy
    if (
        execution.buy_timing != expected.buy_timing
        or execution.sell_timing != expected.sell_timing
        or bool(execution.allow_intraday) != expected.allow_intraday
        or bool(execution.shift_t1_sell) != expected.shift_t1_sell
        or cfg.run.signal_available_at != requirements.signal_available_at
        or bool(cfg.run.exec_allow_after_hours_fixed_price_sell) != requirements.allow_after_hours_fixed_price_sell
    ):
        raise DataValidationError(
            "target_weight requires after_close decisions, next_open execution and T+1 without intraday/after-hours execution"
        )
    if ctx.risk_cfg is None or ctx.risk_cfg != descriptor.risk_control:
        raise DataValidationError("target_weight requires the descriptor-owned risk policy")
    advanced = descriptor.advanced
    plan_construction = plan.mode_contract.get("portfolio_construction")
    if not isinstance(plan_construction, Mapping):
        raise DataValidationError("target_weight descriptor construction does not match its compiled plan")
    try:
        planned_construction = PortfolioConstructionSpec.from_value(plan_construction)
    except (TypeError, ValueError) as exc:
        raise DataValidationError("target_weight descriptor construction does not match its compiled plan") from exc
    if planned_construction != advanced.portfolio_construction:
        raise DataValidationError("target_weight descriptor construction does not match its compiled plan")
    if advanced.position_policy.enabled or advanced.auxiliary_data or advanced.reference_series:
        raise DataValidationError("target_weight does not yet support position_policy or auxiliary/reference providers")
    if ctx.spec.use_index_timing or ctx.spec.use_board_timing or ctx.spec.require_board_member:
        raise DataValidationError("target_weight does not yet support index/board timing or membership filters")
    if (
        bool(cfg.portfolio.enable_group_diversify) != requirements.enable_group_diversify
        or cfg.portfolio.position_size_method != requirements.position_size_method
    ):
        raise DataValidationError(
            "target_weight allocation cannot be combined with signal grouping or position_size_method overrides"
        )
    if cfg.portfolio.force_close_mode != requirements.force_close_mode:
        raise DataValidationError(f"target_weight requires portfolio.force_close_mode={requirements.force_close_mode}")
    ResolvedPortfolioPolicy.resolve(cfg.portfolio, advanced.portfolio_construction)
    return descriptor


def build_target_weight_program(ctx, *, start_time: str, end_time: str) -> TargetWeightProgramDecision:
    from backtest.runners.batch import run_target_weight_features
    from backtest.signal.inputs import get_trade_days

    descriptor = validate_target_weight_context(ctx)
    panel, store, _, _ = run_target_weight_features(start_time, end_time, ctx=ctx)
    if panel.row_count == 0:
        raise DataValidationError("target_weight requires a non-empty feature panel")
    calendar = pd.DatetimeIndex(
        get_trade_days(
            ctx.cfg.tushare.trade_cal_start,
            ctx.cfg.tushare.trade_cal_end,
            exchange=ctx.cfg.tushare.exchange,
            cfg=ctx.cfg,
            calendar_cache=ctx.trade_calendar_cache,
        )
    )
    return TargetWeightProgramDecision(
        identity=DecisionIdentity(source=descriptor.module_path, source_hash=descriptor.plan.plan_hash),
        plan=descriptor.plan,
        price_panel=panel,
        column_store=store,
        quote_store=panel.quote_store(store.columns),
        trade_days=calendar,
        policy=ResolvedPortfolioPolicy.resolve(ctx.cfg.portfolio, descriptor.advanced.portfolio_construction),
        parameters=MappingProxyType(dict(descriptor.parameters)),
    )
