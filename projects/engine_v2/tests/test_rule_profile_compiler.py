from __future__ import annotations

from dataclasses import replace

import pytest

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
from engine_v2.rules import (
    build_cn_a_share_cash_v1_template,
    build_cn_a_share_grid_v1_template,
    build_cn_a_share_margin_short_v1_template,
    build_cn_a_share_margin_v1_template,
    compile_rule_profile,
)


pytestmark = pytest.mark.unit


def test_compiler_returns_runtime_bundle_with_expected_sections() -> None:
    bundle = compile_rule_profile(
        build_cn_a_share_cash_v1_template(),
        runtime_mode="long_only",
    )

    assert isinstance(bundle.broker_rule_profile.metadata, dict)
    assert isinstance(bundle.portfolio_policy, MaxPositionsPortfolioPolicy)
    assert isinstance(bundle.portfolio_policy.inner, TopNEqualWeightPortfolioPolicy)
    assert bundle.portfolio_policy.inner.sizing_denominator == 4
    assert isinstance(bundle.tradability_guard, TradabilityGuard)
    assert isinstance(bundle.execution_policy, LongOnlyNextOpenExecutionPolicy)
    assert bundle.execution_policy.buy_timing == "next_open"
    assert bundle.execution_policy.sell_timing == "signal_close"
    assert isinstance(bundle.accounting_policy, LongOnlyAccountingPolicy)
    assert bundle.template_metadata.template_id == "cn_a_share_cash_v1"
    assert bundle.validation_summary["runtime_mode"] == "long_only"
    assert bundle.execution_policy.volume_limit_enabled is True
    assert bundle.audit_manifest["broker_rule_profile"]["volume_limit_enabled"] is True
    assert bundle.audit_manifest["portfolio_policy"]["max_positions"] == 4
    assert bundle.audit_manifest["portfolio_policy"]["entry_mode"] == "batch_topn"
    assert bundle.audit_manifest["portfolio_policy"]["entry_capacity_mode"] == "fixed_slots"
    assert bundle.audit_manifest["portfolio_policy"]["replacement_policy"] == "exit_releases_slot"
    assert bundle.audit_manifest["portfolio_policy"]["buy_timing"] == "next_open"
    assert bundle.audit_manifest["portfolio_policy"]["sell_timing"] == "signal_close"
    assert bundle.audit_manifest["portfolio_policy"]["add_position_mode"] == "disabled"
    assert bundle.audit_manifest["portfolio_policy"]["rebalance_mode"] == "disabled"
    assert bundle.audit_manifest["portfolio_policy"]["managed_exit_mode"] == "disabled"
    assert bundle.validation_summary["schema"]["status"] == "ok"
    assert bundle.validation_summary["semantics"]["status"] == "ok"
    assert bundle.validation_summary["compatibility"]["status"] == "ok"
    assert bundle.audit_manifest["template_id"] == "cn_a_share_cash_v1"
    assert bundle.audit_manifest["runtime_mode"] == "long_only"


def test_compiler_maps_margin_template_to_run_spec_overrides() -> None:
    bundle = compile_rule_profile(
        build_cn_a_share_margin_v1_template(),
        runtime_mode="long_only",
    )

    assert bundle.run_spec_overrides["max_margin_loan"] == pytest.approx(1000000.0)
    assert bundle.run_spec_overrides["margin_interest_daily_rate"] == pytest.approx(0.0001)
    assert bundle.run_spec_overrides["intraday_credit_limit"] == pytest.approx(500000.0)
    assert bundle.run_spec_overrides["margin_buffer_ratio"] == pytest.approx(0.1)
    assert bundle.run_spec_overrides["long_maintenance_margin_ratio"] == pytest.approx(0.25)
    assert bundle.run_spec_overrides["house_maintenance_margin_buffer_ratio"] == pytest.approx(0.05)
    assert bundle.audit_manifest["broker_rule_profile"]["lot_size"] == 100


def test_compiler_maps_margin_short_template_to_long_short_runtime_objects() -> None:
    bundle = compile_rule_profile(
        build_cn_a_share_margin_short_v1_template(),
        runtime_mode="long_short",
    )

    assert bundle.portfolio_policy is None
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == "external"
    assert isinstance(bundle.execution_policy, LongShortNextOpenExecutionPolicy)
    assert isinstance(bundle.accounting_policy, LongShortAccountingPolicy)
    assert bundle.run_spec_overrides["short_borrow_daily_rate"] == pytest.approx(0.0005)
    assert bundle.broker_rule_profile.short_maintenance_margin_ratio == pytest.approx(0.3)
    assert bundle.validation_summary["runtime_mode"] == "long_short"


def test_compiler_audit_manifest_includes_validation_summary_and_observability_keys() -> None:
    bundle = compile_rule_profile(
        build_cn_a_share_cash_v1_template(),
        runtime_mode="long_only",
    )

    assert bundle.audit_manifest["validation_summary"]["template_id"] == "cn_a_share_cash_v1"
    assert "emit_broker_report" in bundle.audit_manifest["observability_keys"]
    assert "record_rollback_evidence" in bundle.audit_manifest["observability_keys"]


def test_compiler_normalizes_volume_limit_enabled_string_values() -> None:
    spec = build_cn_a_share_cash_v1_template()
    spec = type(spec)(
        metadata=spec.metadata,
        market=spec.market,
        portfolio=spec.portfolio,
        execution={**dict(spec.execution), "volume_limit_enabled": "0"},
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

    bundle = compile_rule_profile(spec, runtime_mode="long_only")

    assert bundle.broker_rule_profile.volume_limit_enabled is False
    assert bundle.execution_policy.volume_limit_enabled is False
    assert bundle.audit_manifest["broker_rule_profile"]["volume_limit_enabled"] is False


def test_compiler_maps_min_commission_to_runtime_components() -> None:
    spec = build_cn_a_share_cash_v1_template()
    with_min_fee = replace(
        spec,
        fees_taxes={
            **dict(spec.fees_taxes),
            "min_commission": 5.0,
        },
    )

    bundle = compile_rule_profile(with_min_fee, runtime_mode="long_only")

    assert bundle.broker_rule_profile.min_commission == pytest.approx(5.0)
    assert bundle.execution_policy.min_commission == pytest.approx(5.0)
    assert bundle.execution_policy.fee_model.min_fee == pytest.approx(5.0)
    assert bundle.portfolio_policy.inner.min_commission == pytest.approx(5.0)
    assert bundle.audit_manifest["broker_rule_profile"]["min_commission"] == pytest.approx(5.0)


def test_compiler_rejects_unsupported_signal_passthrough_family() -> None:
    spec = build_cn_a_share_cash_v1_template()
    planned = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "signal_passthrough",
            "entry_mode": "signal_passthrough",
        },
    )

    with pytest.raises(ValueError, match="Unsupported production portfolio rule"):
        compile_rule_profile(planned, runtime_mode="long_only")


def test_compiler_builds_sequential_entry_portfolio_policy() -> None:
    spec = build_cn_a_share_cash_v1_template()
    sequential = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "sequential_entry",
            "entry_mode": "sequential_entry",
        },
    )

    bundle = compile_rule_profile(sequential, runtime_mode="long_only")

    assert isinstance(bundle.portfolio_policy, MaxPositionsPortfolioPolicy)
    assert isinstance(bundle.portfolio_policy.inner, SequentialEntryPortfolioPolicy)
    assert bundle.portfolio_policy.inner.sizing_denominator is None
    assert bundle.portfolio_policy.inner.sell_timing == "signal_close"
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == "sequential_entry"
    assert bundle.audit_manifest["portfolio_policy"]["entry_mode"] == "sequential_entry"


def test_compiler_builds_grid_rebalance_portfolio_policy() -> None:
    bundle = compile_rule_profile(
        build_cn_a_share_grid_v1_template(),
        runtime_mode="long_only",
    )

    assert isinstance(bundle.portfolio_policy, MaxPositionsPortfolioPolicy)
    assert isinstance(bundle.portfolio_policy.inner, GridRebalancePortfolioPolicy)
    assert bundle.portfolio_policy.inner.grid_step_pct == pytest.approx(0.05)
    assert bundle.portfolio_policy.inner.grid_add_pct == pytest.approx(0.25)
    assert bundle.portfolio_policy.inner.grid_reduce_pct == pytest.approx(0.25)
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == "grid_rebalance"
    assert bundle.audit_manifest["portfolio_policy"]["entry_mode"] == "grid_rebalance"
    assert bundle.audit_manifest["portfolio_policy"]["add_position_mode"] == "grid"
    assert bundle.audit_manifest["portfolio_policy"]["rebalance_mode"] == "grid"


def test_compiler_builds_score_weighted_topn_portfolio_policy() -> None:
    spec = build_cn_a_share_cash_v1_template()
    weighted = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "score_weighted_topn",
            "entry_mode": "batch_topn",
        },
    )

    bundle = compile_rule_profile(weighted, runtime_mode="long_only")

    assert isinstance(bundle.portfolio_policy, MaxPositionsPortfolioPolicy)
    assert isinstance(bundle.portfolio_policy.inner, ScoreWeightedTopNPortfolioPolicy)
    assert bundle.portfolio_policy.inner.sizing_denominator == 4
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == "score_weighted_topn"


def test_compiler_builds_pyramid_add_portfolio_policy() -> None:
    spec = build_cn_a_share_cash_v1_template()
    pyramid = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "pyramid_add",
            "entry_mode": "pyramid_add",
            "add_position_mode": "pyramid",
            "max_add_count": 2,
            "add_sizing_mode": "fixed_pct",
            "pyramid_step_pct": 0.05,
            "pyramid_add_pct": 0.25,
        },
    )

    bundle = compile_rule_profile(pyramid, runtime_mode="long_only")

    assert isinstance(bundle.portfolio_policy, MaxPositionsPortfolioPolicy)
    assert isinstance(bundle.portfolio_policy.inner, PyramidAddPortfolioPolicy)
    assert bundle.portfolio_policy.inner.max_add_count == 2
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == "pyramid_add"
    assert bundle.audit_manifest["portfolio_policy"]["pyramid_add_pct"] == pytest.approx(0.25)


def test_compiler_builds_rebalance_to_target_portfolio_policy() -> None:
    spec = build_cn_a_share_cash_v1_template()
    rebalance = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "rebalance_to_target",
            "entry_mode": "rebalance_to_target",
            "reduce_mode": "partial_reduce",
            "rebalance_mode": "signal_triggered",
            "rebalance_tolerance_pct": 0.02,
        },
    )

    bundle = compile_rule_profile(rebalance, runtime_mode="long_only")

    assert isinstance(bundle.portfolio_policy, MaxPositionsPortfolioPolicy)
    assert isinstance(bundle.portfolio_policy.inner, RebalanceToTargetPortfolioPolicy)
    assert bundle.portfolio_policy.inner.rebalance_tolerance_pct == pytest.approx(0.02)
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == "rebalance_to_target"


def test_compiler_builds_risk_overlay_reduce_portfolio_policy() -> None:
    spec = build_cn_a_share_cash_v1_template()
    risk = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "risk_overlay_reduce",
            "entry_mode": "batch_topn",
            "reduce_mode": "risk_overlay",
            "risk_drawdown_pct": 0.10,
            "risk_reduce_pct": 0.50,
        },
    )

    bundle = compile_rule_profile(risk, runtime_mode="long_only")

    assert isinstance(bundle.portfolio_policy, MaxPositionsPortfolioPolicy)
    assert isinstance(bundle.portfolio_policy.inner, RiskOverlayReducePortfolioPolicy)
    assert bundle.portfolio_policy.inner.risk_drawdown_pct == pytest.approx(0.10)
    assert bundle.portfolio_policy.inner.risk_reduce_pct == pytest.approx(0.50)
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == "risk_overlay_reduce"


def test_compiler_wraps_managed_exit_policy() -> None:
    spec = build_cn_a_share_cash_v1_template()
    managed = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "managed_exit_mode": "hold_n_days_or_take_profit_stop_loss",
            "hold_n_days": 10,
            "take_profit_pct": 0.15,
            "stop_loss_pct": 0.08,
        },
    )

    bundle = compile_rule_profile(managed, runtime_mode="long_only")

    assert isinstance(bundle.portfolio_policy, MaxPositionsPortfolioPolicy)
    assert isinstance(bundle.portfolio_policy.inner, ManagedExitPortfolioPolicy)
    assert isinstance(bundle.portfolio_policy.inner.inner, TopNEqualWeightPortfolioPolicy)
    assert bundle.audit_manifest["portfolio_policy"]["managed_exit_mode"] == (
        "hold_n_days_or_take_profit_stop_loss"
    )
    assert bundle.audit_manifest["portfolio_policy"]["hold_n_days"] == 10
    assert bundle.audit_manifest["portfolio_policy"]["take_profit_pct"] == pytest.approx(0.15)
    assert bundle.audit_manifest["portfolio_policy"]["stop_loss_pct"] == pytest.approx(0.08)


def test_compiler_wraps_trailing_stop_and_cooldown_policy() -> None:
    spec = build_cn_a_share_cash_v1_template()
    managed = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "managed_exit_mode": "disabled",
            "trailing_stop_pct": 0.10,
            "cooldown_after_exit_days": 3,
        },
    )

    bundle = compile_rule_profile(managed, runtime_mode="long_only")

    assert isinstance(bundle.portfolio_policy, MaxPositionsPortfolioPolicy)
    assert isinstance(bundle.portfolio_policy.inner, ManagedExitPortfolioPolicy)
    assert isinstance(bundle.portfolio_policy.inner.inner, TopNEqualWeightPortfolioPolicy)
    assert bundle.portfolio_policy.inner.trailing_stop_pct == pytest.approx(0.10)
    assert bundle.portfolio_policy.inner.cooldown_after_exit_days == 3
    assert bundle.audit_manifest["portfolio_policy"]["trailing_stop_pct"] == pytest.approx(0.10)
    assert bundle.audit_manifest["portfolio_policy"]["cooldown_after_exit_days"] == 3


def test_compiler_applies_defaults_for_legacy_portfolio_fields() -> None:
    spec = build_cn_a_share_cash_v1_template()
    legacy = replace(
        spec,
        portfolio={
            key: value
            for key, value in dict(spec.portfolio).items()
            if key
            not in {
                "entry_mode",
                "add_position_mode",
                "max_add_count",
                "add_sizing_mode",
                "reduce_mode",
                "rebalance_mode",
            }
        },
    )

    bundle = compile_rule_profile(legacy, runtime_mode="long_only")

    assert bundle.audit_manifest["portfolio_policy"]["entry_mode"] == "batch_topn"
    assert bundle.audit_manifest["portfolio_policy"]["add_position_mode"] == "disabled"
    assert bundle.audit_manifest["portfolio_policy"]["max_add_count"] == 0
    assert bundle.audit_manifest["portfolio_policy"]["reduce_mode"] == "signal_exit"
