"""Machine-readable Engine V2 rule capability registry."""
from __future__ import annotations

from copy import deepcopy
from typing import Any


_OUTPUT_CONTRACT: dict[str, Any] = {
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
}


_PORTFOLIO_RULE_FAMILIES: dict[str, dict[str, Any]] = {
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
        "status": "implemented",
        "description": "Add to existing winners or strengthening signals under max add count and size constraints.",
        "compiled_policy": "MaxPositionsPortfolioPolicy(PyramidAddPortfolioPolicy)",
    },
    "rebalance_to_target": {
        "status": "implemented",
        "description": "Rebalance existing holdings toward target weights on a schedule or signal trigger.",
        "compiled_policy": "MaxPositionsPortfolioPolicy(RebalanceToTargetPortfolioPolicy)",
    },
    "risk_overlay_reduce": {
        "status": "implemented",
        "description": "Reduce or clear positions when a risk overlay fires.",
        "compiled_policy": "MaxPositionsPortfolioPolicy(RiskOverlayReducePortfolioPolicy(TopNEqualWeightPortfolioPolicy))",
    },
}


_PORTFOLIO_FIELDS: dict[str, dict[str, Any]] = {
    "policy": {
        "status": "implemented",
        "allowed_values": (
            "topn_equal_weight",
            "score_weighted_topn",
            "sequential_entry",
            "grid_rebalance",
            "pyramid_add",
            "rebalance_to_target",
            "risk_overlay_reduce",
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
        "allowed_values": (
            "batch_topn",
            "sequential_entry",
            "grid_rebalance",
            "pyramid_add",
            "rebalance_to_target",
            "signal_passthrough",
        ),
        "description": "High-level entry construction mode; signal_passthrough remains draft-only.",
    },
    "add_position_mode": {
        "status": "implemented",
        "allowed_values": ("disabled", "grid", "allow_same_symbol", "pyramid"),
        "description": "Same-symbol add-position mode; grid and pyramid are production-ready.",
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
        "description": "How positions are reduced before full exit; grid, partial_reduce, and risk_overlay are production-ready.",
    },
    "rebalance_mode": {
        "status": "implemented",
        "allowed_values": ("disabled", "grid", "periodic", "signal_triggered"),
        "description": "Portfolio rebalance trigger mode; grid and signal_triggered are production-ready, schedule-based mode is draft-only.",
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
    "pyramid_step_pct": {
        "status": "implemented",
        "type": "positive_number",
        "description": "Existing-position profit threshold above cost basis before pyramid add can fire.",
    },
    "pyramid_add_pct": {
        "status": "implemented",
        "type": "positive_number",
        "description": "Fraction of one base slot budget used when pyramid add triggers.",
    },
    "rebalance_tolerance_pct": {
        "status": "implemented",
        "type": "non_negative_number",
        "description": "Portfolio-equity tolerance band before rebalance_to_target emits increase/reduce orders.",
    },
    "risk_drawdown_pct": {
        "status": "implemented",
        "type": "positive_number",
        "description": "Portfolio drawdown threshold that triggers risk_overlay_reduce.",
    },
    "risk_reduce_pct": {
        "status": "implemented",
        "type": "positive_number_lte_1",
        "description": "Fraction of each existing long position reduced when risk overlay fires.",
    },
}


_PORTFOLIO_CONSTRAINTS = (
    "policy must be topn_equal_weight, score_weighted_topn, sequential_entry, grid_rebalance, pyramid_add, rebalance_to_target, or risk_overlay_reduce.",
    "policy=topn_equal_weight requires entry_mode=batch_topn.",
    "policy=score_weighted_topn requires entry_mode=batch_topn.",
    "policy=sequential_entry requires entry_mode=sequential_entry.",
    "policy=grid_rebalance requires entry_mode=grid_rebalance, add_position_mode=grid, add_sizing_mode=fixed_pct, reduce_mode=grid, rebalance_mode=grid.",
    "policy=pyramid_add requires entry_mode=pyramid_add, add_position_mode=pyramid, add_sizing_mode=fixed_pct, reduce_mode=signal_exit, rebalance_mode=disabled, and max_add_count > 0.",
    "policy=rebalance_to_target requires entry_mode=rebalance_to_target, add_position_mode=disabled, reduce_mode=partial_reduce, and rebalance_mode=signal_triggered.",
    "policy=risk_overlay_reduce requires entry_mode=batch_topn, add_position_mode=disabled, reduce_mode=risk_overlay, and rebalance_mode=disabled.",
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
    "pyramid_step_pct and pyramid_add_pct are used only by policy=pyramid_add.",
    "rebalance_tolerance_pct is used only by policy=rebalance_to_target.",
    "risk_drawdown_pct and risk_reduce_pct are used only by policy=risk_overlay_reduce.",
)


_SECTIONS: dict[str, dict[str, Any]] = {
    "portfolio": {
        "purpose": "Portfolio construction, sizing, add/reduce, and capacity rules.",
        "fields": _PORTFOLIO_FIELDS,
        "implemented_constraints": _PORTFOLIO_CONSTRAINTS,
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
}


def build_rule_capability_registry() -> dict[str, Any]:
    """Return the canonical machine-readable rule capability registry."""

    return deepcopy(
        {
            "artifact_type": "engine_v2_rule_capability_registry",
            "schema_version": 1,
            "current_default_template_id": "cn_a_share_cash_v1",
            "current_default_portfolio_family": "topn_equal_weight",
            "output_contract": _OUTPUT_CONTRACT,
            "field_status_values": ("implemented", "partial", "planned"),
            "rule_family_status_values": ("implemented", "partial", "planned"),
            "portfolio_rule_families": _PORTFOLIO_RULE_FAMILIES,
            "sections": _SECTIONS,
        }
    )


__all__ = ["build_rule_capability_registry"]
