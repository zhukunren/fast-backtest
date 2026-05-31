from __future__ import annotations

from dataclasses import replace

import pytest

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.rules import build_cn_a_share_cash_v1_template
from engine_v2.rules.validators import validate_rule_profile_schema


pytestmark = pytest.mark.unit


def test_rule_profile_schema_accepts_builtin_cash_template() -> None:
    spec = build_cn_a_share_cash_v1_template()

    result = validate_rule_profile_schema(spec)

    assert result["status"] == "ok"
    assert result["template_id"] == "cn_a_share_cash_v1"
    assert "execution" in result["checked_sections"]


def test_rule_profile_schema_rejects_unknown_execution_key() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        execution={
            **dict(spec.execution),
            "unknown_execution_field": True,
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="unsupported keys"):
        validate_rule_profile_schema(invalid)


def test_rule_profile_schema_rejects_unknown_portfolio_key() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "unknown_portfolio_field": True,
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="unsupported keys"):
        validate_rule_profile_schema(invalid)


def test_rule_profile_schema_rejects_invalid_max_positions() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "max_positions": 0,
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="portfolio.max_positions"):
        validate_rule_profile_schema(invalid)


def test_rule_profile_schema_accepts_min_commission() -> None:
    spec = build_cn_a_share_cash_v1_template()
    with_min_fee = replace(
        spec,
        fees_taxes={
            **dict(spec.fees_taxes),
            "min_commission": 5.0,
        },
    )

    result = validate_rule_profile_schema(with_min_fee)

    assert result["status"] == "ok"


def test_rule_profile_schema_rejects_negative_min_commission() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        fees_taxes={
            **dict(spec.fees_taxes),
            "min_commission": -1.0,
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="fees_taxes.min_commission"):
        validate_rule_profile_schema(invalid)


def test_rule_profile_schema_accepts_draft_only_portfolio_modes() -> None:
    spec = build_cn_a_share_cash_v1_template()
    draft = replace(spec, metadata=replace(spec.metadata, approval_status="draft", approved_by=None, approval_note=None))
    planned = replace(
        draft,
        portfolio={
            **dict(draft.portfolio),
            "policy": "signal_passthrough",
            "entry_mode": "signal_passthrough",
            "add_position_mode": "allow_same_symbol",
            "max_add_count": 2,
            "add_sizing_mode": "decay",
            "reduce_mode": "partial_reduce",
            "rebalance_mode": "periodic",
        },
    )

    result = validate_rule_profile_schema(planned)

    assert result["status"] == "ok"


def test_rule_profile_schema_accepts_legacy_portfolio_without_new_ai_fields() -> None:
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

    result = validate_rule_profile_schema(legacy)

    assert result["status"] == "ok"


def test_rule_profile_schema_accepts_grid_rebalance_fields() -> None:
    spec = build_cn_a_share_cash_v1_template()
    grid = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "grid_rebalance",
            "entry_mode": "grid_rebalance",
            "add_position_mode": "grid",
            "max_add_count": 1,
            "add_sizing_mode": "fixed_pct",
            "reduce_mode": "grid",
            "rebalance_mode": "grid",
            "grid_step_pct": 0.05,
            "grid_add_pct": 0.25,
            "grid_reduce_pct": 0.25,
        },
    )

    result = validate_rule_profile_schema(grid)

    assert result["status"] == "ok"


def test_rule_profile_schema_accepts_pyramid_add_fields() -> None:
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
            "reduce_mode": "signal_exit",
            "rebalance_mode": "disabled",
            "pyramid_step_pct": 0.05,
            "pyramid_add_pct": 0.25,
        },
    )

    result = validate_rule_profile_schema(pyramid)

    assert result["status"] == "ok"


def test_rule_profile_schema_accepts_rebalance_to_target_fields() -> None:
    spec = build_cn_a_share_cash_v1_template()
    rebalance = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "rebalance_to_target",
            "entry_mode": "rebalance_to_target",
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "partial_reduce",
            "rebalance_mode": "signal_triggered",
            "rebalance_tolerance_pct": 0.02,
        },
    )

    result = validate_rule_profile_schema(rebalance)

    assert result["status"] == "ok"


def test_rule_profile_schema_accepts_risk_overlay_reduce_fields() -> None:
    spec = build_cn_a_share_cash_v1_template()
    risk_overlay = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "risk_overlay_reduce",
            "entry_mode": "batch_topn",
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "risk_overlay",
            "rebalance_mode": "disabled",
            "risk_drawdown_pct": 0.10,
            "risk_reduce_pct": 0.50,
        },
    )

    result = validate_rule_profile_schema(risk_overlay)

    assert result["status"] == "ok"


def test_rule_profile_schema_accepts_managed_exit_fields() -> None:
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

    result = validate_rule_profile_schema(managed)

    assert result["status"] == "ok"


def test_rule_profile_schema_accepts_trailing_stop_and_cooldown_fields() -> None:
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

    result = validate_rule_profile_schema(managed)

    assert result["status"] == "ok"


def test_rule_profile_schema_rejects_negative_trailing_stop_and_cooldown_fields() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid_trailing_stop = replace(
        spec,
        portfolio={**dict(spec.portfolio), "trailing_stop_pct": -0.01},
    )
    invalid_cooldown = replace(
        spec,
        portfolio={**dict(spec.portfolio), "cooldown_after_exit_days": -1},
    )

    with pytest.raises(InvalidEngineRequestError, match="trailing_stop_pct"):
        validate_rule_profile_schema(invalid_trailing_stop)
    with pytest.raises(InvalidEngineRequestError, match="cooldown_after_exit_days"):
        validate_rule_profile_schema(invalid_cooldown)


def test_rule_profile_schema_rejects_disabled_managed_exit_with_params() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "managed_exit_mode": "disabled",
            "hold_n_days": 10,
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="hold_n_days"):
        validate_rule_profile_schema(invalid)


def test_rule_profile_schema_rejects_take_profit_stop_loss_without_thresholds() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "managed_exit_mode": "take_profit_stop_loss",
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="take_profit_pct"):
        validate_rule_profile_schema(invalid)


def test_rule_profile_schema_rejects_disabled_add_with_nonzero_add_count() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "add_position_mode": "disabled",
            "max_add_count": 1,
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="max_add_count"):
        validate_rule_profile_schema(invalid)


def test_rule_profile_schema_rejects_invalid_grid_reduce_pct() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "grid_rebalance",
            "entry_mode": "grid_rebalance",
            "add_position_mode": "grid",
            "max_add_count": 1,
            "add_sizing_mode": "fixed_pct",
            "reduce_mode": "grid",
            "rebalance_mode": "grid",
            "grid_step_pct": 0.05,
            "grid_add_pct": 0.25,
            "grid_reduce_pct": 1.25,
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="grid_reduce_pct"):
        validate_rule_profile_schema(invalid)


def test_rule_profile_schema_rejects_invalid_risk_reduce_pct() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        portfolio={
            **dict(spec.portfolio),
            "policy": "risk_overlay_reduce",
            "entry_mode": "batch_topn",
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "risk_overlay",
            "rebalance_mode": "disabled",
            "risk_drawdown_pct": 0.10,
            "risk_reduce_pct": 1.25,
        },
    )

    with pytest.raises(InvalidEngineRequestError, match="risk_reduce_pct"):
        validate_rule_profile_schema(invalid)


def test_rule_profile_schema_rejects_invalid_runtime_scope() -> None:
    spec = build_cn_a_share_cash_v1_template()
    invalid = replace(
        spec,
        metadata=replace(spec.metadata, runtime_scope="intraday_magic"),
    )

    with pytest.raises(InvalidEngineRequestError, match="runtime_scope"):
        validate_rule_profile_schema(invalid)
