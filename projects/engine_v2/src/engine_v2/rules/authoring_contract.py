"""Machine-readable rule authoring contract for Engine V2."""
from __future__ import annotations

from typing import Any

from engine_v2.rules.capabilities import build_rule_capability_registry


def build_rule_authoring_contract() -> dict[str, Any]:
    """Return the rule DSL contract Codex/template authors should follow.

    Status meanings:
    - implemented: accepted by schema and compiled into runtime behavior.
    - partial: available on a narrower runtime surface, not the default productized path.
    - planned: documented for authoring direction, rejected or ignored by current compiler.
    """

    registry = build_rule_capability_registry()
    return {
        "artifact_type": "engine_v2_rule_authoring_contract",
        "schema_version": 1,
        "authoring_model": "authors_write_rule_profile_dsl_not_python_engine_code",
        "production_compiler": "engine_v2.rules.compile_rule_profile",
        "capability_registry": registry,
        "current_default_template_id": registry["current_default_template_id"],
        "current_default_portfolio_family": registry["current_default_portfolio_family"],
        "output_contract": registry["output_contract"],
        "field_status_values": registry["field_status_values"],
        "rule_family_status_values": registry["rule_family_status_values"],
        "global_constraints": (
            "Unknown RuleProfileSpec section fields are rejected by validate_rule_profile_schema().",
            "Production compilation accepts only implemented rule families.",
            "planned rule families may be used for draft authoring but must not be routed to production runtime.",
            "Authors should output rule profile data, not arbitrary Python portfolio policy code.",
        ),
        "portfolio_rule_families": registry["portfolio_rule_families"],
        "sections": registry["sections"],
        "implemented_profile_example": _topn_equal_weight_profile_example(),
        "score_weighted_topn_profile_example": _score_weighted_topn_profile_example(),
        "managed_exit_profile_example": _managed_exit_profile_example(),
        "trailing_stop_cooldown_profile_example": _trailing_stop_cooldown_profile_example(),
        "sequential_entry_profile_example": _sequential_entry_profile_example(),
        "grid_rebalance_profile_example": _grid_rebalance_profile_example(),
        "pyramid_add_profile_example": _pyramid_add_profile_example(),
        "rebalance_to_target_profile_example": _rebalance_to_target_profile_example(),
        "risk_overlay_reduce_profile_example": _risk_overlay_reduce_profile_example(),
    }


def _topn_equal_weight_profile_example() -> dict[str, Any]:
    return {
        "execution": {
            "timing": "next_open",
            "buy_timing": "next_open",
            "sell_timing": "signal_close",
        },
        "portfolio": {
            "policy": "topn_equal_weight",
            "entry_mode": "batch_topn",
            "top_n": 4,
            "max_positions": 4,
            "sizing_method": "equal_weight",
            "cash_allocation": "buying_power_equal_weight",
            "allow_position_expansion": False,
            "entry_capacity_mode": "fixed_slots",
            "replacement_policy": "exit_releases_slot",
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "signal_exit",
            "rebalance_mode": "disabled",
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
        }
    }


def _score_weighted_topn_profile_example() -> dict[str, Any]:
    return {
        "execution": {
            "timing": "next_open",
            "buy_timing": "next_open",
            "sell_timing": "signal_close",
        },
        "portfolio": {
            "policy": "score_weighted_topn",
            "entry_mode": "batch_topn",
            "top_n": 4,
            "max_positions": 4,
            "sizing_method": "equal_weight",
            "cash_allocation": "buying_power_equal_weight",
            "allow_position_expansion": False,
            "entry_capacity_mode": "fixed_slots",
            "replacement_policy": "exit_releases_slot",
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "signal_exit",
            "rebalance_mode": "disabled",
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
        },
    }


def _managed_exit_profile_example() -> dict[str, Any]:
    return {
        "execution": {
            "timing": "next_open",
            "buy_timing": "next_open",
            "sell_timing": "signal_close",
        },
        "portfolio": {
            "policy": "topn_equal_weight",
            "entry_mode": "batch_topn",
            "top_n": 4,
            "max_positions": 4,
            "sizing_method": "equal_weight",
            "cash_allocation": "buying_power_equal_weight",
            "allow_position_expansion": False,
            "entry_capacity_mode": "fixed_slots",
            "replacement_policy": "exit_releases_slot",
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "signal_exit",
            "rebalance_mode": "disabled",
            "managed_exit_mode": "hold_n_days_or_take_profit_stop_loss",
            "hold_n_days": 10,
            "take_profit_pct": 0.15,
            "stop_loss_pct": 0.08,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
        },
    }


def _trailing_stop_cooldown_profile_example() -> dict[str, Any]:
    return {
        "execution": {
            "timing": "next_open",
            "buy_timing": "next_open",
            "sell_timing": "signal_close",
        },
        "portfolio": {
            "policy": "score_weighted_topn",
            "entry_mode": "batch_topn",
            "top_n": 4,
            "max_positions": 4,
            "sizing_method": "equal_weight",
            "cash_allocation": "buying_power_equal_weight",
            "allow_position_expansion": False,
            "entry_capacity_mode": "fixed_slots",
            "replacement_policy": "exit_releases_slot",
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "signal_exit",
            "rebalance_mode": "disabled",
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.10,
            "cooldown_after_exit_days": 3,
        },
    }


def _sequential_entry_profile_example() -> dict[str, Any]:
    return {
        "execution": {
            "timing": "next_open",
            "buy_timing": "next_open",
            "sell_timing": "signal_close",
        },
        "portfolio": {
            "policy": "sequential_entry",
            "entry_mode": "sequential_entry",
            "top_n": 4,
            "max_positions": 4,
            "sizing_method": "equal_weight",
            "cash_allocation": "buying_power_equal_weight",
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "signal_exit",
            "rebalance_mode": "disabled",
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
        }
    }


def _grid_rebalance_profile_example() -> dict[str, Any]:
    return {
        "execution": {
            "timing": "next_open",
            "buy_timing": "next_open",
            "sell_timing": "signal_close",
        },
        "portfolio": {
            "policy": "grid_rebalance",
            "entry_mode": "grid_rebalance",
            "top_n": 4,
            "max_positions": 4,
            "sizing_method": "equal_weight",
            "cash_allocation": "buying_power_equal_weight",
            "allow_position_expansion": False,
            "entry_capacity_mode": "fixed_slots",
            "replacement_policy": "exit_releases_slot",
            "add_position_mode": "grid",
            "max_add_count": 1,
            "add_sizing_mode": "fixed_pct",
            "reduce_mode": "grid",
            "rebalance_mode": "grid",
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
            "grid_step_pct": 0.05,
            "grid_add_pct": 0.25,
            "grid_reduce_pct": 0.25,
        },
    }


def _pyramid_add_profile_example() -> dict[str, Any]:
    return {
        "execution": {
            "timing": "next_open",
            "buy_timing": "next_open",
            "sell_timing": "signal_close",
        },
        "portfolio": {
            "policy": "pyramid_add",
            "entry_mode": "pyramid_add",
            "top_n": 4,
            "max_positions": 4,
            "sizing_method": "equal_weight",
            "cash_allocation": "buying_power_equal_weight",
            "allow_position_expansion": False,
            "entry_capacity_mode": "fixed_slots",
            "replacement_policy": "exit_releases_slot",
            "add_position_mode": "pyramid",
            "max_add_count": 2,
            "add_sizing_mode": "fixed_pct",
            "reduce_mode": "signal_exit",
            "rebalance_mode": "disabled",
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
            "pyramid_step_pct": 0.05,
            "pyramid_add_pct": 0.25,
        },
    }


def _rebalance_to_target_profile_example() -> dict[str, Any]:
    return {
        "execution": {
            "timing": "next_open",
            "buy_timing": "next_open",
            "sell_timing": "signal_close",
        },
        "portfolio": {
            "policy": "rebalance_to_target",
            "entry_mode": "rebalance_to_target",
            "top_n": 4,
            "max_positions": 4,
            "sizing_method": "equal_weight",
            "cash_allocation": "buying_power_equal_weight",
            "allow_position_expansion": False,
            "entry_capacity_mode": "fixed_slots",
            "replacement_policy": "exit_releases_slot",
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "partial_reduce",
            "rebalance_mode": "signal_triggered",
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
            "rebalance_tolerance_pct": 0.02,
        },
    }


def _risk_overlay_reduce_profile_example() -> dict[str, Any]:
    return {
        "execution": {
            "timing": "next_open",
            "buy_timing": "next_open",
            "sell_timing": "signal_close",
        },
        "portfolio": {
            "policy": "risk_overlay_reduce",
            "entry_mode": "batch_topn",
            "top_n": 4,
            "max_positions": 4,
            "sizing_method": "equal_weight",
            "cash_allocation": "buying_power_equal_weight",
            "allow_position_expansion": False,
            "entry_capacity_mode": "fixed_slots",
            "replacement_policy": "exit_releases_slot",
            "add_position_mode": "disabled",
            "max_add_count": 0,
            "add_sizing_mode": "same_as_entry",
            "reduce_mode": "risk_overlay",
            "rebalance_mode": "disabled",
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
            "risk_drawdown_pct": 0.10,
            "risk_reduce_pct": 0.50,
        },
    }


__all__ = ["build_rule_authoring_contract"]
