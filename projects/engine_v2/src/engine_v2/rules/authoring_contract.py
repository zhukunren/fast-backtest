"""Machine-readable AI rule authoring contract for Engine V2."""
from __future__ import annotations

from typing import Any


def build_ai_rule_authoring_contract() -> dict[str, Any]:
    """Return the rule DSL contract AI authors should follow.

    Status meanings:
    - implemented: accepted by schema and compiled into runtime behavior.
    - partial: available on a narrower runtime surface, not the default productized path.
    - planned: documented for authoring direction, rejected or ignored by current compiler.
    """

    return {
        "artifact_type": "engine_v2_ai_rule_authoring_contract",
        "schema_version": 1,
        "authoring_model": "ai_generates_rule_profile_dsl_not_python_engine_code",
        "production_compiler": "engine_v2.rules.compile_rule_profile",
        "current_default_template_id": "cn_a_share_cash_v1",
        "current_default_portfolio_family": "topn_equal_weight",
        "output_contract": {
            "root_type": "json_object",
            "allowed_top_level_sections": (
                "portfolio",
                "execution",
                "tradability",
                "fees_taxes",
                "settlement",
                "margin",
                "short_borrow",
                "order_controls",
                "liquidity",
                "observability",
                "compatibility",
            ),
            "forbidden_top_level_sections": ("metadata",),
            "production_rule": "Use only fields and values whose status is implemented.",
        },
        "field_status_values": ("implemented", "partial", "planned"),
        "rule_family_status_values": ("implemented", "partial", "planned"),
        "global_constraints": (
            "Unknown RuleProfileSpec section fields are rejected by validate_rule_profile_schema().",
            "Production compilation accepts only implemented rule families.",
            "planned rule families may be used for draft authoring but must not be routed to production runtime.",
            "AI should output rule profile data, not arbitrary Python portfolio policy code.",
        ),
        "portfolio_rule_families": {
            "topn_equal_weight": {
                "status": "implemented",
                "description": "Select TopN entry intents and allocate target budget from portfolio equity by fixed max_positions slots.",
                "compiled_policy": "MaxPositionsPortfolioPolicy(TopNEqualWeightPortfolioPolicy)",
            },
            "score_weighted_topn": {
                "status": "implemented",
                "description": "Select TopN entry intents and allocate the active slot budget proportionally to positive signal scores.",
                "compiled_policy": "MaxPositionsPortfolioPolicy(ScoreWeightedTopNPortfolioPolicy)",
            },
            "signal_passthrough": {
                "status": "partial",
                "description": "Materialize explicit quantities from signal metadata; mainly used for tests and advanced adapters.",
                "compiled_policy": "SignalPassthroughPortfolioPolicy",
            },
            "sequential_entry": {
                "status": "implemented",
                "description": "Build entries one by one in signal rank order while consuming live buying power.",
                "compiled_policy": "MaxPositionsPortfolioPolicy(SequentialEntryPortfolioPolicy)",
            },
            "grid_rebalance": {
                "status": "implemented",
                "description": "Long-only signal-driven grid: base entry, threshold add below cost basis, threshold reduce above cost basis.",
                "compiled_policy": "MaxPositionsPortfolioPolicy(GridRebalancePortfolioPolicy)",
            },
            "pyramid_add": {
                "status": "planned",
                "description": "Add to existing winners or strengthening signals under max add count and size constraints.",
            },
            "rebalance_to_target": {
                "status": "planned",
                "description": "Rebalance existing holdings toward target weights on a schedule or signal trigger.",
            },
            "risk_overlay_reduce": {
                "status": "planned",
                "description": "Reduce or clear positions when a risk overlay fires.",
            },
        },
        "sections": {
            "portfolio": {
                "purpose": "Portfolio construction, sizing, add/reduce, and capacity rules.",
                "fields": {
                    "policy": {
                        "status": "implemented",
                        "allowed_values": (
                            "topn_equal_weight",
                            "score_weighted_topn",
                            "sequential_entry",
                            "grid_rebalance",
                        ),
                        "description": "Portfolio policy family compiled by the current production runtime.",
                    },
                    "top_n": {
                        "status": "implemented",
                        "type": "positive_int",
                        "description": "Maximum number of ranked entry intents selected per decision date.",
                    },
                    "max_positions": {
                        "status": "implemented",
                        "type": "positive_int",
                        "description": "Maximum simultaneously active long symbols.",
                    },
                    "sizing_method": {
                        "status": "implemented",
                        "allowed_values": ("equal_weight",),
                        "description": "Entry sizing method for selected intents.",
                    },
                    "cash_allocation": {
                        "status": "implemented",
                        "allowed_values": ("buying_power_equal_weight",),
                        "description": "Cash allocation basis; topn_equal_weight targets portfolio_equity/max_positions per entry, capped by live buying power.",
                    },
                    "allow_position_expansion": {
                        "status": "implemented",
                        "type": "bool",
                        "description": "When false, max_positions constrains new long entries.",
                    },
                    "entry_capacity_mode": {
                        "status": "implemented",
                        "allowed_values": ("fixed_slots", "unbounded"),
                        "description": "Whether entry capacity is constrained by fixed position slots.",
                    },
                    "replacement_policy": {
                        "status": "implemented",
                        "allowed_values": ("exit_releases_slot", "none"),
                        "description": "How closed positions release capacity for new entries.",
                    },
                    "entry_mode": {
                        "status": "implemented",
                        "allowed_values": ("batch_topn", "sequential_entry", "grid_rebalance", "signal_passthrough"),
                        "description": "High-level entry construction mode; signal_passthrough remains draft-only.",
                    },
                    "add_position_mode": {
                        "status": "implemented",
                        "allowed_values": ("disabled", "grid", "allow_same_symbol", "pyramid"),
                        "description": "Same-symbol add-position mode; grid is production-ready, other add modes are draft-only.",
                    },
                    "max_add_count": {
                        "status": "implemented",
                        "type": "non_negative_int",
                        "description": "Maximum add-position count per symbol.",
                    },
                    "add_sizing_mode": {
                        "status": "implemented",
                        "allowed_values": ("same_as_entry", "fixed_cash", "fixed_pct", "decay"),
                        "description": "Sizing rule for add-position orders; fixed_pct is used by grid_rebalance.",
                    },
                    "reduce_mode": {
                        "status": "implemented",
                        "allowed_values": ("signal_exit", "grid", "partial_reduce", "risk_overlay"),
                        "description": "How positions are reduced before full exit; grid is production-ready, other reduce modes are draft-only.",
                    },
                    "rebalance_mode": {
                        "status": "implemented",
                        "allowed_values": ("disabled", "grid", "periodic", "signal_triggered"),
                        "description": "Portfolio rebalance trigger mode; grid is production-ready, schedule-based modes are draft-only.",
                    },
                    "managed_exit_mode": {
                        "status": "implemented",
                        "allowed_values": (
                            "disabled",
                            "hold_n_days",
                            "take_profit_stop_loss",
                            "hold_n_days_or_take_profit_stop_loss",
                        ),
                        "description": "Rule-managed exit overlay appended before portfolio construction.",
                    },
                    "hold_n_days": {
                        "status": "implemented",
                        "type": "non_negative_int",
                        "description": "Exit an existing long position after this many trading days when managed_exit_mode uses hold-day exits.",
                    },
                    "take_profit_pct": {
                        "status": "implemented",
                        "type": "non_negative_number",
                        "description": "Exit when same-day close is at least cost_basis * (1 + take_profit_pct).",
                    },
                    "stop_loss_pct": {
                        "status": "implemented",
                        "type": "non_negative_number",
                        "description": "Exit when same-day close is at most cost_basis * (1 - stop_loss_pct).",
                    },
                    "trailing_stop_pct": {
                        "status": "implemented",
                        "type": "non_negative_number",
                        "description": "Exit when same-day close falls below the highest close since entry by this percentage.",
                    },
                    "cooldown_after_exit_days": {
                        "status": "implemented",
                        "type": "non_negative_int",
                        "description": "Reject new long entry intents for the same symbol for this many trading days after an exit fill.",
                    },
                    "grid_step_pct": {
                        "status": "implemented",
                        "type": "positive_number",
                        "description": "Grid trigger distance from cost basis; 0.05 means +/-5%.",
                    },
                    "grid_add_pct": {
                        "status": "implemented",
                        "type": "positive_number",
                        "description": "Fraction of one base slot budget used when grid add triggers.",
                    },
                    "grid_reduce_pct": {
                        "status": "implemented",
                        "type": "positive_number_lte_1",
                        "description": "Fraction of current position quantity sold when grid reduce triggers.",
                    },
                },
                "implemented_constraints": (
                    "policy must be topn_equal_weight, score_weighted_topn, sequential_entry, or grid_rebalance.",
                    "policy=topn_equal_weight requires entry_mode=batch_topn.",
                    "policy=score_weighted_topn requires entry_mode=batch_topn.",
                    "policy=sequential_entry requires entry_mode=sequential_entry.",
                    "policy=grid_rebalance requires entry_mode=grid_rebalance, add_position_mode=grid, add_sizing_mode=fixed_pct, reduce_mode=grid, rebalance_mode=grid.",
                    "sizing_method must be equal_weight.",
                    "cash_allocation must be buying_power_equal_weight.",
                    "topn_equal_weight entry sizing uses portfolio_equity/max_positions as the target budget, not same-day selected_count.",
                    "allow_position_expansion=false requires max_positions >= top_n.",
                    "entry_capacity_mode=fixed_slots requires replacement_policy=exit_releases_slot.",
                    "add_position_mode=disabled requires max_add_count=0 and add_sizing_mode=same_as_entry.",
                    "rebalance_mode=disabled or grid is production-compilable.",
                    "managed_exit_mode=disabled requires hold_n_days=0, take_profit_pct=0, and stop_loss_pct=0; trailing_stop_pct and cooldown_after_exit_days can still be used as independent overlays.",
                    "managed_exit_mode=hold_n_days requires hold_n_days > 0.",
                    "managed_exit_mode=take_profit_stop_loss requires take_profit_pct > 0 or stop_loss_pct > 0.",
                    "managed_exit_mode=hold_n_days_or_take_profit_stop_loss requires hold_n_days > 0 and take_profit_pct > 0 or stop_loss_pct > 0.",
                    "trailing_stop_pct=0 disables trailing stop; positive values use close history from PositionLot.open_date through context_trade_date.",
                    "cooldown_after_exit_days=0 disables same-symbol re-entry cooldown.",
                ),
            },
            "execution": {
                "purpose": "Order timing, order type, slippage, volume, and price-column rules.",
                "implemented_fields": (
                    "timing",
                    "buy_timing",
                    "sell_timing",
                    "supported_order_types",
                    "supported_tif",
                    "lot_size",
                    "slippage_bps",
                    "volume_limit_enabled",
                    "max_volume_fraction",
                    "open_col",
                    "buy_price_col",
                    "sell_price_col",
                    "buy_volume_col",
                    "sell_volume_col",
                ),
                "implemented_constraints": (
                    "timing is retained as a global compatibility field and should normally stay next_open.",
                    "buy_timing currently supports next_open.",
                    "sell_timing currently supports next_open and signal_close.",
                    "lot_size must be positive.",
                    "slippage_bps must be non-negative.",
                    "max_volume_fraction must be positive.",
                ),
            },
            "fees_taxes": {
                "purpose": "Commission, stamp duty, and rounding rules.",
                "implemented_fields": ("commission_rate", "min_commission", "stamp_duty_rate"),
            },
            "settlement": {
                "purpose": "Cash release rules.",
                "implemented_fields": ("sell_cash_settlement_lag",),
            },
            "margin": {
                "purpose": "Margin loan, intraday credit, interest, and maintenance constraints.",
                "implemented_fields": (
                    "enabled",
                    "max_margin_loan",
                    "margin_interest_daily_rate",
                    "intraday_credit_limit",
                    "margin_buffer_ratio",
                    "long_maintenance_margin_ratio",
                    "short_maintenance_margin_ratio",
                    "house_maintenance_margin_buffer_ratio",
                ),
            },
            "short_borrow": {
                "purpose": "Short borrow and locate constraints for long-short runtime.",
                "implemented_fields": (
                    "enabled",
                    "short_borrow_daily_rate",
                    "short_borrow_available_col",
                    "short_locate_available_col",
                    "borrow_rate_tiers",
                    "missing_borrow_policy",
                ),
            },
        },
        "implemented_profile_example": _topn_equal_weight_profile_example(),
        "score_weighted_topn_profile_example": _score_weighted_topn_profile_example(),
        "managed_exit_profile_example": _managed_exit_profile_example(),
        "trailing_stop_cooldown_profile_example": _trailing_stop_cooldown_profile_example(),
        "sequential_entry_profile_example": _sequential_entry_profile_example(),
        "grid_rebalance_profile_example": _grid_rebalance_profile_example(),
        "planned_profile_example": _planned_pyramid_add_profile_example(),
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


def _planned_pyramid_add_profile_example() -> dict[str, Any]:
    return {
        "execution": {
            "timing": "next_open",
            "buy_timing": "next_open",
            "sell_timing": "signal_close",
        },
        "portfolio": {
            "policy": "pyramid_add",
            "entry_mode": "sequential_entry",
            "top_n": 4,
            "max_positions": 4,
            "sizing_method": "equal_weight",
            "cash_allocation": "buying_power_equal_weight",
            "allow_position_expansion": True,
            "entry_capacity_mode": "unbounded",
            "replacement_policy": "none",
            "add_position_mode": "pyramid",
            "max_add_count": 2,
            "add_sizing_mode": "decay",
            "reduce_mode": "partial_reduce",
            "rebalance_mode": "signal_triggered",
            "managed_exit_mode": "disabled",
            "hold_n_days": 0,
            "take_profit_pct": 0.0,
            "stop_loss_pct": 0.0,
            "trailing_stop_pct": 0.0,
            "cooldown_after_exit_days": 0,
        },
    }


__all__ = ["build_ai_rule_authoring_contract"]
