from __future__ import annotations

import pytest

from engine_v2.accounting import LongOnlyAccountingPolicy, LongShortAccountingPolicy
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy, LongShortNextOpenExecutionPolicy, TradabilityGuard
from engine_v2.rules import (
    build_cn_a_share_cash_v1_template,
    build_cn_a_share_grid_v1_template,
    compile_rule_profile,
)
from engine_v2.rules.validators import validate_rule_profile_semantics


pytestmark = pytest.mark.unit


def test_cn_a_share_cash_v1_template_exposes_expected_metadata() -> None:
    spec = build_cn_a_share_cash_v1_template()

    assert spec.metadata.template_id == "cn_a_share_cash_v1"
    assert spec.metadata.template_version == 1
    assert spec.metadata.market_scope == "cn_a_share"
    assert spec.portfolio["policy"] == "topn_equal_weight"
    assert spec.portfolio["entry_mode"] == "batch_topn"
    assert spec.portfolio["top_n"] == 4
    assert spec.portfolio["max_positions"] == 4
    assert spec.portfolio["sizing_method"] == "equal_weight"
    assert spec.portfolio["cash_allocation"] == "buying_power_equal_weight"
    assert spec.portfolio["allow_position_expansion"] is False
    assert spec.portfolio["entry_capacity_mode"] == "fixed_slots"
    assert spec.portfolio["replacement_policy"] == "exit_releases_slot"
    assert spec.portfolio["add_position_mode"] == "disabled"
    assert spec.portfolio["max_add_count"] == 0
    assert spec.portfolio["add_sizing_mode"] == "same_as_entry"
    assert spec.portfolio["reduce_mode"] == "signal_exit"
    assert spec.portfolio["rebalance_mode"] == "disabled"
    assert spec.execution["timing"] == "next_open"
    assert spec.execution["buy_timing"] == "next_open"
    assert spec.execution["sell_timing"] == "signal_close"
    assert spec.execution["volume_limit_enabled"] is True
    assert spec.tradability["volume_col"] == "volume"
    assert spec.fees_taxes["commission_rate"] == 0.0003
    assert spec.fees_taxes["min_commission"] == 0.0
    assert spec.margin["enabled"] is False


def test_compile_rule_profile_builds_long_only_runtime_components() -> None:
    spec = build_cn_a_share_cash_v1_template()

    bundle = compile_rule_profile(spec, runtime_mode="long_only")

    assert isinstance(bundle.tradability_guard, TradabilityGuard)
    assert isinstance(bundle.execution_policy, LongOnlyNextOpenExecutionPolicy)
    assert isinstance(bundle.accounting_policy, LongOnlyAccountingPolicy)
    assert bundle.broker_rule_profile.commission_rate == pytest.approx(0.0003)
    assert bundle.broker_rule_profile.min_commission == pytest.approx(0.0)
    assert bundle.broker_rule_profile.stamp_duty_rate == pytest.approx(0.001)
    assert bundle.broker_rule_profile.lot_size == 100
    assert bundle.broker_rule_profile.volume_limit_enabled is True
    assert bundle.execution_policy.buy_timing == "next_open"
    assert bundle.execution_policy.sell_timing == "signal_close"
    assert bundle.run_spec_overrides["sell_cash_settlement_lag"] == 1
    assert bundle.observability_config["emit_broker_report"] is True
    assert bundle.audit_manifest["template_id"] == "cn_a_share_cash_v1"
    assert bundle.template_metadata.template_id == "cn_a_share_cash_v1"
    assert bundle.audit_manifest["portfolio_policy"]["entry_mode"] == "batch_topn"
    assert bundle.audit_manifest["portfolio_policy"]["add_position_mode"] == "disabled"
    assert bundle.audit_manifest["portfolio_policy"]["max_add_count"] == 0


def test_cn_a_share_grid_v1_template_exposes_grid_fields() -> None:
    spec = build_cn_a_share_grid_v1_template()

    assert spec.metadata.template_id == "cn_a_share_grid_v1"
    assert spec.metadata.base_template == "cn_a_share_cash_v1"
    assert spec.portfolio["policy"] == "grid_rebalance"
    assert spec.portfolio["entry_mode"] == "grid_rebalance"
    assert spec.portfolio["add_position_mode"] == "grid"
    assert spec.portfolio["add_sizing_mode"] == "fixed_pct"
    assert spec.portfolio["reduce_mode"] == "grid"
    assert spec.portfolio["rebalance_mode"] == "grid"
    assert spec.portfolio["grid_step_pct"] == pytest.approx(0.05)
    assert spec.portfolio["grid_add_pct"] == pytest.approx(0.25)
    assert spec.portfolio["grid_reduce_pct"] == pytest.approx(0.25)


def test_compile_rule_profile_can_target_long_short_mode() -> None:
    spec = build_cn_a_share_cash_v1_template()
    short_enabled = type(spec)(
        metadata=spec.metadata,
        market=spec.market,
        portfolio=spec.portfolio,
        execution=spec.execution,
        tradability=spec.tradability,
        fees_taxes=spec.fees_taxes,
        settlement=spec.settlement,
        margin={
            **dict(spec.margin),
            "enabled": True,
            "max_margin_loan": 1000000.0,
            "short_maintenance_margin_ratio": 0.3,
        },
        short_borrow={
            **dict(spec.short_borrow),
            "enabled": True,
            "short_borrow_daily_rate": 0.0005,
            "short_borrow_available_col": "short_borrow_available",
            "short_locate_available_col": "short_locate_available",
        },
        order_controls=spec.order_controls,
        liquidity=spec.liquidity,
        observability=spec.observability,
        compatibility={
            **dict(spec.compatibility),
            "required_borrow_fields": ("short_borrow_available", "short_locate_available"),
        },
    )

    bundle = compile_rule_profile(short_enabled, runtime_mode="long_short")

    assert isinstance(bundle.execution_policy, LongShortNextOpenExecutionPolicy)
    assert isinstance(bundle.accounting_policy, LongShortAccountingPolicy)
    assert bundle.run_spec_overrides["short_borrow_daily_rate"] == pytest.approx(0.0005)


def test_rule_profile_semantics_rejects_max_positions_below_topn_without_expansion() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = type(spec)(
        metadata=spec.metadata,
        market=spec.market,
        portfolio={**dict(spec.portfolio), "top_n": 4, "max_positions": 3},
        execution=spec.execution,
        tradability=spec.tradability,
        fees_taxes=spec.fees_taxes,
        settlement=spec.settlement,
        margin=spec.margin,
        short_borrow=spec.short_borrow,
        order_controls=spec.order_controls,
        liquidity=spec.liquidity,
        observability=spec.observability,
        compatibility=spec.compatibility,
    )

    with pytest.raises(Exception, match="portfolio.max_positions"):
        validate_rule_profile_semantics(invalid, runtime_mode="long_only")


def test_rule_profile_semantics_rejects_fixed_slots_without_exit_replacement() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = type(spec)(
        metadata=spec.metadata,
        market=spec.market,
        portfolio={**dict(spec.portfolio), "replacement_policy": "none"},
        execution=spec.execution,
        tradability=spec.tradability,
        fees_taxes=spec.fees_taxes,
        settlement=spec.settlement,
        margin=spec.margin,
        short_borrow=spec.short_borrow,
        order_controls=spec.order_controls,
        liquidity=spec.liquidity,
        observability=spec.observability,
        compatibility=spec.compatibility,
    )

    with pytest.raises(Exception, match="replacement_policy"):
        validate_rule_profile_semantics(invalid, runtime_mode="long_only")
