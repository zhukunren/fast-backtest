from __future__ import annotations

from dataclasses import replace

import pytest

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.rules import build_cn_a_share_cash_v1_template
from engine_v2.rules.validators import (
    validate_rule_profile_compatibility,
    validate_rule_profile_semantics,
)


pytestmark = pytest.mark.unit


def test_rule_profile_semantics_accepts_builtin_cash_template() -> None:
    spec = build_cn_a_share_cash_v1_template()

    result = validate_rule_profile_semantics(spec, runtime_mode="long_only")

    assert result["status"] == "ok"
    assert result["margin_enabled"] is False
    assert result["short_borrow_enabled"] is False


def test_rule_profile_semantics_rejects_gtc_without_limit() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        execution={
            **dict(spec.execution),
            "supported_order_types": ("market",),
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="GTC-enabled"):
        validate_rule_profile_semantics(invalid, runtime_mode="long_only")


def test_rule_profile_semantics_rejects_non_zero_margin_when_disabled() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        margin={
            **dict(spec.margin),
            "enabled": False,
            "max_margin_loan": 1000.0,
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="margin.enabled=false"):
        validate_rule_profile_semantics(invalid, runtime_mode="long_only")


def test_rule_profile_semantics_rejects_policy_entry_mode_mismatch() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "topn_equal_weight",
            "entry_mode": "sequential_entry",
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="entry_mode"):
        validate_rule_profile_semantics(invalid, runtime_mode="long_only")


def test_rule_profile_semantics_rejects_grid_mode_mismatch() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "grid_rebalance",
            "entry_mode": "grid_rebalance",
            "add_position_mode": "disabled",
            "add_sizing_mode": "fixed_pct",
            "reduce_mode": "grid",
            "rebalance_mode": "grid",
            "grid_step_pct": 0.05,
            "grid_add_pct": 0.25,
            "grid_reduce_pct": 0.25,
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="add_position_mode"):
        validate_rule_profile_semantics(invalid, runtime_mode="long_only")


def test_rule_profile_compatibility_requires_borrow_fields_when_short_enabled() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        short_borrow={
            **dict(spec.short_borrow),
            "enabled": True,
            "short_borrow_daily_rate": 0.0005,
            "short_borrow_available_col": "short_borrow_available",
            "short_locate_available_col": "short_locate_available",
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="required_borrow_fields"):
        validate_rule_profile_compatibility(invalid, runtime_mode="long_short")
