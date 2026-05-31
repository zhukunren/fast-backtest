"""Rule profile compiler for Engine V2."""
from __future__ import annotations

from typing import Any, Mapping

from engine_v2.accounting import LongOnlyAccountingPolicy, LongShortAccountingPolicy
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy, LongShortNextOpenExecutionPolicy, TradabilityGuard
from engine_v2.portfolio import (
    GridRebalancePortfolioPolicy,
    ManagedExitPortfolioPolicy,
    MaxPositionsPortfolioPolicy,
    PyramidAddPortfolioPolicy,
    RebalanceToTargetPortfolioPolicy,
    RiskOverlayReducePortfolioPolicy,
    ScoreWeightedTopNPortfolioPolicy,
    SequentialEntryPortfolioPolicy,
    TopNEqualWeightPortfolioPolicy,
)
from engine_v2.rules.models import (
    BrokerRuleProfile,
    CompiledRuleRuntimeBundle,
    RuleProfileSpec,
)
from engine_v2.rules.schema import (
    RULE_PROFILE_IMPLEMENTED_ADD_POSITION_MODES,
    RULE_PROFILE_IMPLEMENTED_ADD_SIZING_MODES,
    RULE_PROFILE_IMPLEMENTED_ENTRY_MODES,
    RULE_PROFILE_IMPLEMENTED_MANAGED_EXIT_MODES,
    RULE_PROFILE_IMPLEMENTED_PORTFOLIO_POLICIES,
    RULE_PROFILE_IMPLEMENTED_REBALANCE_MODES,
    RULE_PROFILE_IMPLEMENTED_REDUCE_MODES,
    RULE_PROFILE_PORTFOLIO_FIELD_DEFAULTS,
)
from engine_v2.rules.validators import (
    validate_rule_profile_compatibility,
    validate_rule_profile_schema,
    validate_rule_profile_semantics,
)


def compile_rule_profile(
    spec: RuleProfileSpec,
    *,
    runtime_mode: str,
    template_catalog: Mapping[str, RuleProfileSpec] | None = None,
) -> CompiledRuleRuntimeBundle:
    del template_catalog

    schema_validation = validate_rule_profile_schema(spec)
    semantic_validation = validate_rule_profile_semantics(spec, runtime_mode=runtime_mode)
    compatibility_validation = validate_rule_profile_compatibility(spec, runtime_mode=runtime_mode)
    broker_rule_profile = _compile_broker_rule_profile(spec)
    tradability_guard = _compile_tradability_guard(spec)
    portfolio_policy = _compile_portfolio_policy(spec)
    execution_policy = _compile_execution_policy(
        spec,
        runtime_mode=runtime_mode,
        tradability_guard=tradability_guard,
    )
    accounting_policy = _compile_accounting_policy(spec, runtime_mode=runtime_mode)
    run_spec_overrides = {
        "sell_cash_settlement_lag": int(spec.settlement.get("sell_cash_settlement_lag", 1)),
        "max_margin_loan": float(spec.margin.get("max_margin_loan", 0.0)),
        "margin_interest_daily_rate": float(spec.margin.get("margin_interest_daily_rate", 0.0)),
        "intraday_credit_limit": float(spec.margin.get("intraday_credit_limit", 0.0)),
        "margin_buffer_ratio": float(spec.margin.get("margin_buffer_ratio", 0.0)),
        "long_maintenance_margin_ratio": float(spec.margin.get("long_maintenance_margin_ratio", 0.0)),
        "short_maintenance_margin_ratio": float(spec.margin.get("short_maintenance_margin_ratio", 0.0)),
        "house_maintenance_margin_buffer_ratio": float(
            spec.margin.get("house_maintenance_margin_buffer_ratio", 0.0)
        ),
        "short_borrow_daily_rate": float(spec.short_borrow.get("short_borrow_daily_rate", 0.0)),
    }
    observability_config = dict(spec.observability)
    validation_summary = {
        "runtime_mode": runtime_mode,
        "template_id": spec.metadata.template_id,
        "template_version": spec.metadata.template_version,
        "schema": schema_validation,
        "semantics": semantic_validation,
        "compatibility": compatibility_validation,
        "compiled_sections": [
            "broker_rule_profile",
            "portfolio_policy",
            "tradability_guard",
            "execution_policy",
            "accounting_policy",
            "run_spec_overrides",
            "observability_config",
        ],
    }
    audit_manifest = {
        "template_id": spec.metadata.template_id,
        "template_version": spec.metadata.template_version,
        "market_scope": spec.metadata.market_scope,
        "asset_scope": spec.metadata.asset_scope,
        "runtime_scope": spec.metadata.runtime_scope,
        "runtime_mode": runtime_mode,
        "validation_summary": validation_summary,
        "broker_rule_profile": broker_rule_profile.to_manifest(),
        "portfolio_policy": _portfolio_policy_manifest(spec),
        "observability_keys": sorted((str(key) for key in observability_config), key=str.casefold),
    }
    return CompiledRuleRuntimeBundle(
        portfolio_policy=portfolio_policy,
        broker_rule_profile=broker_rule_profile,
        execution_policy=execution_policy,
        accounting_policy=accounting_policy,
        tradability_guard=tradability_guard,
        run_spec_overrides=run_spec_overrides,
        observability_config=observability_config,
        template_metadata=spec.metadata,
        validation_summary=validation_summary,
        audit_manifest=audit_manifest,
    )


def _compile_portfolio_policy(spec: RuleProfileSpec) -> Any:
    if spec.metadata.runtime_scope == "long_short":
        return None

    _require_compiler_supported_portfolio_rules(spec)
    inner = _build_inner_portfolio_policy(spec)
    inner = _wrap_managed_exit_policy(spec, inner)
    return MaxPositionsPortfolioPolicy(
        inner=inner,
        max_positions=int(spec.portfolio.get("max_positions", spec.portfolio.get("top_n", 1))),
        allow_position_expansion=_optional_bool(spec.portfolio.get("allow_position_expansion", False)),
        entry_capacity_mode=str(spec.portfolio.get("entry_capacity_mode", "fixed_slots")),
        replacement_policy=str(spec.portfolio.get("replacement_policy", "exit_releases_slot")),
    )


def _portfolio_policy_manifest(spec: RuleProfileSpec) -> dict[str, Any]:
    if spec.metadata.runtime_scope == "long_short":
        return {
            "policy": "external",
            "compiled": False,
            "reason": "long_short_portfolio_policy_not_productized_yet",
        }
    return {
        "policy": str(spec.portfolio.get("policy", "")),
        "compiled": True,
        "entry_mode": str(_portfolio_field(spec, "entry_mode")),
        "top_n": int(spec.portfolio.get("top_n", 0)),
        "max_positions": int(spec.portfolio.get("max_positions", 0)),
        "sizing_method": str(spec.portfolio.get("sizing_method", "")),
        "cash_allocation": str(spec.portfolio.get("cash_allocation", "")),
        "allow_position_expansion": _optional_bool(spec.portfolio.get("allow_position_expansion", False)),
        "entry_capacity_mode": str(spec.portfolio.get("entry_capacity_mode", "")),
        "replacement_policy": str(spec.portfolio.get("replacement_policy", "")),
        "add_position_mode": str(_portfolio_field(spec, "add_position_mode")),
        "max_add_count": int(_portfolio_field(spec, "max_add_count")),
        "add_sizing_mode": str(_portfolio_field(spec, "add_sizing_mode")),
        "reduce_mode": str(_portfolio_field(spec, "reduce_mode")),
        "rebalance_mode": str(_portfolio_field(spec, "rebalance_mode")),
        "managed_exit_mode": str(_portfolio_field(spec, "managed_exit_mode")),
        "hold_n_days": int(_portfolio_field(spec, "hold_n_days")),
        "take_profit_pct": float(_portfolio_field(spec, "take_profit_pct")),
        "stop_loss_pct": float(_portfolio_field(spec, "stop_loss_pct")),
        "trailing_stop_pct": float(_portfolio_field(spec, "trailing_stop_pct")),
        "cooldown_after_exit_days": int(_portfolio_field(spec, "cooldown_after_exit_days")),
        "grid_step_pct": float(_portfolio_field(spec, "grid_step_pct")),
        "grid_add_pct": float(_portfolio_field(spec, "grid_add_pct")),
        "grid_reduce_pct": float(_portfolio_field(spec, "grid_reduce_pct")),
        "pyramid_step_pct": float(_portfolio_field(spec, "pyramid_step_pct")),
        "pyramid_add_pct": float(_portfolio_field(spec, "pyramid_add_pct")),
        "rebalance_tolerance_pct": float(_portfolio_field(spec, "rebalance_tolerance_pct")),
        "risk_drawdown_pct": float(_portfolio_field(spec, "risk_drawdown_pct")),
        "risk_reduce_pct": float(_portfolio_field(spec, "risk_reduce_pct")),
        "buy_timing": _execution_buy_timing(spec),
        "sell_timing": _execution_sell_timing(spec),
    }


def _build_inner_portfolio_policy(spec: RuleProfileSpec) -> Any:
    top_n = int(spec.portfolio.get("top_n", 1))
    max_positions = int(spec.portfolio.get("max_positions", top_n))
    common = {
        "top_n": top_n,
        "lot_size": int(spec.execution.get("lot_size", 1)),
        "commission_rate": float(spec.fees_taxes.get("commission_rate", 0.0)),
        "min_commission": float(spec.fees_taxes.get("min_commission", 0.0)),
        "stamp_duty_rate": float(spec.fees_taxes.get("stamp_duty_rate", 0.0)),
        "slippage_bps": float(spec.execution.get("slippage_bps", 0.0)),
        "buy_timing": _execution_buy_timing(spec),
        "sell_timing": _execution_sell_timing(spec),
    }
    policy_name = str(spec.portfolio.get("policy", "topn_equal_weight"))
    if policy_name == "sequential_entry":
        return SequentialEntryPortfolioPolicy(**common)
    if policy_name == "grid_rebalance":
        return GridRebalancePortfolioPolicy(
            **common,
            sizing_denominator=max_positions,
            grid_step_pct=float(_portfolio_field(spec, "grid_step_pct")),
            grid_add_pct=float(_portfolio_field(spec, "grid_add_pct")),
            grid_reduce_pct=float(_portfolio_field(spec, "grid_reduce_pct")),
            max_add_count=int(_portfolio_field(spec, "max_add_count")),
        )
    if policy_name == "pyramid_add":
        return PyramidAddPortfolioPolicy(
            **common,
            sizing_denominator=max_positions,
            pyramid_step_pct=float(_portfolio_field(spec, "pyramid_step_pct")),
            pyramid_add_pct=float(_portfolio_field(spec, "pyramid_add_pct")),
            max_add_count=int(_portfolio_field(spec, "max_add_count")),
        )
    if policy_name == "rebalance_to_target":
        return RebalanceToTargetPortfolioPolicy(
            **common,
            sizing_denominator=max_positions,
            rebalance_tolerance_pct=float(_portfolio_field(spec, "rebalance_tolerance_pct")),
        )
    if policy_name == "risk_overlay_reduce":
        inner = TopNEqualWeightPortfolioPolicy(**common, sizing_denominator=max_positions)
        return RiskOverlayReducePortfolioPolicy(
            inner=inner,
            risk_drawdown_pct=float(_portfolio_field(spec, "risk_drawdown_pct")),
            risk_reduce_pct=float(_portfolio_field(spec, "risk_reduce_pct")),
            lot_size=int(spec.execution.get("lot_size", 1)),
            commission_rate=float(spec.fees_taxes.get("commission_rate", 0.0)),
            min_commission=float(spec.fees_taxes.get("min_commission", 0.0)),
            stamp_duty_rate=float(spec.fees_taxes.get("stamp_duty_rate", 0.0)),
            slippage_bps=float(spec.execution.get("slippage_bps", 0.0)),
            sell_timing=_execution_sell_timing(spec),
        )
    if policy_name == "score_weighted_topn":
        return ScoreWeightedTopNPortfolioPolicy(**common, sizing_denominator=max_positions)
    return TopNEqualWeightPortfolioPolicy(**common, sizing_denominator=max_positions)


def _wrap_managed_exit_policy(spec: RuleProfileSpec, inner: Any) -> Any:
    managed_exit_mode = str(_portfolio_field(spec, "managed_exit_mode"))
    trailing_stop_pct = float(_portfolio_field(spec, "trailing_stop_pct"))
    cooldown_after_exit_days = int(_portfolio_field(spec, "cooldown_after_exit_days"))
    if managed_exit_mode == "disabled" and trailing_stop_pct <= 0 and cooldown_after_exit_days <= 0:
        return inner
    return ManagedExitPortfolioPolicy(
        inner=inner,
        managed_exit_mode=managed_exit_mode,
        hold_n_days=int(_portfolio_field(spec, "hold_n_days")),
        take_profit_pct=float(_portfolio_field(spec, "take_profit_pct")),
        stop_loss_pct=float(_portfolio_field(spec, "stop_loss_pct")),
        trailing_stop_pct=trailing_stop_pct,
        cooldown_after_exit_days=cooldown_after_exit_days,
    )


def _require_compiler_supported_portfolio_rules(spec: RuleProfileSpec) -> None:
    checks = (
        ("policy", spec.portfolio.get("policy"), RULE_PROFILE_IMPLEMENTED_PORTFOLIO_POLICIES),
        ("entry_mode", _portfolio_field(spec, "entry_mode"), RULE_PROFILE_IMPLEMENTED_ENTRY_MODES),
        (
            "add_position_mode",
            _portfolio_field(spec, "add_position_mode"),
            RULE_PROFILE_IMPLEMENTED_ADD_POSITION_MODES,
        ),
        (
            "add_sizing_mode",
            _portfolio_field(spec, "add_sizing_mode"),
            RULE_PROFILE_IMPLEMENTED_ADD_SIZING_MODES,
        ),
        ("reduce_mode", _portfolio_field(spec, "reduce_mode"), RULE_PROFILE_IMPLEMENTED_REDUCE_MODES),
        (
            "rebalance_mode",
            _portfolio_field(spec, "rebalance_mode"),
            RULE_PROFILE_IMPLEMENTED_REBALANCE_MODES,
        ),
        (
            "managed_exit_mode",
            _portfolio_field(spec, "managed_exit_mode"),
            RULE_PROFILE_IMPLEMENTED_MANAGED_EXIT_MODES,
        ),
    )
    for field_name, value, allowed in checks:
        if str(value) not in allowed:
            allowed_text = ", ".join(allowed)
            raise ValueError(
                f"Unsupported production portfolio rule portfolio.{field_name}={value!r}; "
                f"implemented values: {allowed_text}."
            )


def _portfolio_field(spec: RuleProfileSpec, field_name: str) -> Any:
    return spec.portfolio.get(field_name, RULE_PROFILE_PORTFOLIO_FIELD_DEFAULTS.get(field_name))


def _compile_broker_rule_profile(spec: RuleProfileSpec) -> BrokerRuleProfile:
    payload = {
        **dict(spec.fees_taxes),
        **{
            "lot_size": spec.execution.get("lot_size", 1),
            "slippage_bps": spec.execution.get("slippage_bps", 0.0),
            "volume_limit_enabled": _optional_bool(spec.execution.get("volume_limit_enabled", True)),
            "max_volume_fraction": spec.execution.get("max_volume_fraction", 1.0),
        },
        **{
            "max_margin_loan": spec.margin.get("max_margin_loan", 0.0),
            "margin_interest_daily_rate": spec.margin.get("margin_interest_daily_rate", 0.0),
            "intraday_credit_limit": spec.margin.get("intraday_credit_limit", 0.0),
            "margin_buffer_ratio": spec.margin.get("margin_buffer_ratio", 0.0),
            "long_maintenance_margin_ratio": spec.margin.get("long_maintenance_margin_ratio", 0.0),
            "short_maintenance_margin_ratio": spec.margin.get("short_maintenance_margin_ratio", 0.0),
            "house_maintenance_margin_buffer_ratio": spec.margin.get(
                "house_maintenance_margin_buffer_ratio", 0.0
            ),
        },
        **{
            "template_id": spec.metadata.template_id,
            "template_version": spec.metadata.template_version,
        },
    }
    return build_broker_rule_profile(payload)


def _compile_tradability_guard(spec: RuleProfileSpec) -> TradabilityGuard:
    return TradabilityGuard(
        volume_col=str(spec.tradability.get("volume_col", "volume")),
        halted_col=_optional_text(spec.tradability.get("halted_col")),
        buy_limit_col=_optional_text(spec.tradability.get("buy_limit_col")),
        sell_limit_col=_optional_text(spec.tradability.get("sell_limit_col")),
    )


def _compile_execution_policy(
    spec: RuleProfileSpec,
    *,
    runtime_mode: str,
    tradability_guard: TradabilityGuard,
) -> Any:
    common = {
        "commission_rate": float(spec.fees_taxes.get("commission_rate", 0.0)),
        "min_commission": float(spec.fees_taxes.get("min_commission", 0.0)),
        "stamp_duty_rate": float(spec.fees_taxes.get("stamp_duty_rate", 0.0)),
        "slippage_bps": float(spec.execution.get("slippage_bps", 0.0)),
        "lot_size": int(spec.execution.get("lot_size", 1)),
        "buy_timing": _execution_buy_timing(spec),
        "sell_timing": _execution_sell_timing(spec),
        "volume_limit_enabled": _optional_bool(spec.execution.get("volume_limit_enabled", True)),
        "max_volume_fraction": float(spec.execution.get("max_volume_fraction", 1.0)),
        "open_col": str(spec.execution.get("open_col", "open")),
        "buy_price_col": _optional_text(spec.execution.get("buy_price_col", "ask_price")),
        "sell_price_col": _optional_text(spec.execution.get("sell_price_col", "bid_price")),
        "buy_volume_col": _optional_text(spec.execution.get("buy_volume_col", "ask_volume")),
        "sell_volume_col": _optional_text(spec.execution.get("sell_volume_col", "bid_volume")),
        "sell_settlement_lag": int(spec.settlement.get("sell_cash_settlement_lag", 1)),
        "max_margin_loan": float(spec.margin.get("max_margin_loan", 0.0)),
        "margin_interest_daily_rate": float(spec.margin.get("margin_interest_daily_rate", 0.0)),
        "intraday_credit_limit": float(spec.margin.get("intraday_credit_limit", 0.0)),
        "margin_buffer_ratio": float(spec.margin.get("margin_buffer_ratio", 0.0)),
        "long_maintenance_margin_ratio": float(spec.margin.get("long_maintenance_margin_ratio", 0.0)),
        "short_maintenance_margin_ratio": float(spec.margin.get("short_maintenance_margin_ratio", 0.0)),
        "house_maintenance_margin_buffer_ratio": float(
            spec.margin.get("house_maintenance_margin_buffer_ratio", 0.0)
        ),
        "tradability_guard": tradability_guard,
    }
    if runtime_mode == "long_short":
        return LongShortNextOpenExecutionPolicy(
            **common,
            short_borrow_daily_rate=float(spec.short_borrow.get("short_borrow_daily_rate", 0.0)),
            short_borrow_available_col=_optional_text(
                spec.short_borrow.get("short_borrow_available_col")
            ),
            short_locate_available_col=_optional_text(spec.short_borrow.get("short_locate_available_col")),
        )
    return LongOnlyNextOpenExecutionPolicy(**common)


def _compile_accounting_policy(spec: RuleProfileSpec, *, runtime_mode: str) -> Any:
    common = {
        "sell_settlement_lag": int(spec.settlement.get("sell_cash_settlement_lag", 1)),
        "max_margin_loan": float(spec.margin.get("max_margin_loan", 0.0)),
        "margin_interest_daily_rate": float(spec.margin.get("margin_interest_daily_rate", 0.0)),
        "intraday_credit_limit": float(spec.margin.get("intraday_credit_limit", 0.0)),
        "margin_buffer_ratio": float(spec.margin.get("margin_buffer_ratio", 0.0)),
        "long_maintenance_margin_ratio": float(spec.margin.get("long_maintenance_margin_ratio", 0.0)),
        "short_maintenance_margin_ratio": float(spec.margin.get("short_maintenance_margin_ratio", 0.0)),
    }
    if runtime_mode == "long_short":
        return LongShortAccountingPolicy(**common)
    return LongOnlyAccountingPolicy(**common)


def _execution_buy_timing(spec: RuleProfileSpec) -> str:
    return _normalize_execution_timing_alias(
        spec.execution.get("buy_timing", spec.execution.get("timing", "next_open")),
    )


def _execution_sell_timing(spec: RuleProfileSpec) -> str:
    return _normalize_execution_timing_alias(
        spec.execution.get("sell_timing", spec.execution.get("timing", "next_open")),
    )


def _normalize_execution_timing_alias(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if normalized == "close":
        return "signal_close"
    return normalized


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def build_broker_rule_profile(payload: Mapping[str, Any] | None = None) -> BrokerRuleProfile:
    payload = dict(payload or {})
    return BrokerRuleProfile(
        commission_rate=float(payload.get("commission_rate", 0.0)),
        min_commission=float(payload.get("min_commission", 0.0)),
        stamp_duty_rate=float(payload.get("stamp_duty_rate", 0.0)),
        slippage_bps=float(payload.get("slippage_bps", 0.0)),
        lot_size=int(payload.get("lot_size", 1)),
        volume_limit_enabled=_optional_bool(payload.get("volume_limit_enabled", True)),
        max_volume_fraction=float(payload.get("max_volume_fraction", 1.0)),
        max_margin_loan=_optional_float(payload.get("max_margin_loan")),
        margin_interest_daily_rate=_optional_float(payload.get("margin_interest_daily_rate")),
        intraday_credit_limit=_optional_float(payload.get("intraday_credit_limit")),
        margin_buffer_ratio=_optional_float(payload.get("margin_buffer_ratio")),
        long_maintenance_margin_ratio=_optional_float(payload.get("long_maintenance_margin_ratio")),
        short_maintenance_margin_ratio=_optional_float(payload.get("short_maintenance_margin_ratio")),
        house_maintenance_margin_buffer_ratio=_optional_float(
            payload.get("house_maintenance_margin_buffer_ratio")
        ),
        metadata={
            str(key): value
            for key, value in payload.items()
            if key
            not in {
                "commission_rate",
                "min_commission",
                "stamp_duty_rate",
                "slippage_bps",
                "lot_size",
                "volume_limit_enabled",
                "max_volume_fraction",
                "max_margin_loan",
                "margin_interest_daily_rate",
                "intraday_credit_limit",
                "margin_buffer_ratio",
                "long_maintenance_margin_ratio",
                "short_maintenance_margin_ratio",
                "house_maintenance_margin_buffer_ratio",
            }
        },
    )


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)


def _optional_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


__all__ = ["build_broker_rule_profile", "compile_rule_profile"]
