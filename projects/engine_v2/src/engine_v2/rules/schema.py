"""Schema definitions for Engine V2 rule productization."""
from __future__ import annotations


RULE_PROFILE_SECTION_KEYS: dict[str, tuple[str, ...]] = {
    "market": (
        "region",
        "exchange",
        "asset_type",
        "currency",
        "timezone",
        "calendar_source_kind",
        "corporate_action_mode",
    ),
    "portfolio": (
        "policy",
        "entry_mode",
        "top_n",
        "max_positions",
        "sizing_method",
        "cash_allocation",
        "allow_position_expansion",
        "entry_capacity_mode",
        "replacement_policy",
        "add_position_mode",
        "max_add_count",
        "add_sizing_mode",
        "reduce_mode",
        "rebalance_mode",
        "managed_exit_mode",
        "hold_n_days",
        "take_profit_pct",
        "stop_loss_pct",
        "trailing_stop_pct",
        "cooldown_after_exit_days",
        "grid_step_pct",
        "grid_add_pct",
        "grid_reduce_pct",
        "pyramid_step_pct",
        "pyramid_add_pct",
        "rebalance_tolerance_pct",
        "risk_drawdown_pct",
        "risk_reduce_pct",
    ),
    "execution": (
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
    "tradability": (
        "volume_required",
        "volume_col",
        "halted_col",
        "buy_limit_col",
        "sell_limit_col",
        "missing_tradability_policy",
    ),
    "fees_taxes": (
        "commission_rate",
        "min_commission",
        "stamp_duty_rate",
        "fee_rounding_policy",
        "tax_rounding_policy",
    ),
    "settlement": (
        "sell_cash_settlement_lag",
        "cash_release_policy",
    ),
    "margin": (
        "enabled",
        "max_margin_loan",
        "margin_interest_daily_rate",
        "intraday_credit_limit",
        "margin_buffer_ratio",
        "long_maintenance_margin_ratio",
        "short_maintenance_margin_ratio",
        "house_maintenance_margin_buffer_ratio",
    ),
    "short_borrow": (
        "enabled",
        "short_borrow_daily_rate",
        "short_borrow_available_col",
        "short_locate_available_col",
        "borrow_rate_tiers",
        "missing_borrow_policy",
    ),
    "order_controls": (
        "gtc_enabled",
        "replace_enabled",
        "cancel_enabled",
        "modify_enabled",
        "priority_preservation_policy",
    ),
    "liquidity": (
        "depth_mode",
        "depth_levels",
        "liquidity_pool_policy",
        "partial_fill_policy",
        "zero_fill_policy",
    ),
    "observability": (
        "emit_broker_report",
        "emit_trade_log",
        "emit_execution_replay",
        "alert_on_cash_gap",
        "alert_on_rejection",
        "alert_on_parity_drift",
        "record_rollback_evidence",
    ),
    "compatibility": (
        "required_price_columns",
        "required_calendar_fields",
        "required_corporate_action_fields",
        "required_borrow_fields",
    ),
}

RULE_PROFILE_REQUIRED_METADATA_FIELDS = (
    "template_id",
    "template_version",
    "name",
    "description",
    "market_scope",
    "asset_scope",
    "runtime_scope",
    "risk_level",
    "owner",
    "approval_status",
)

RULE_PROFILE_ALLOWED_ORDER_TYPES = ("market", "limit")
RULE_PROFILE_ALLOWED_TIF = ("day", "ioc", "fok", "gtc")
RULE_PROFILE_ALLOWED_TIMING = ("next_open", "close", "signal_close", "custom")
RULE_PROFILE_ALLOWED_BUY_TIMING = ("next_open",)
RULE_PROFILE_ALLOWED_SELL_TIMING = ("next_open", "signal_close", "close")
RULE_PROFILE_ALLOWED_RUNTIME_SCOPE = ("long_only", "long_short")
RULE_PROFILE_ALLOWED_RUNTIME_MODE = ("long_only", "long_short")
RULE_PROFILE_ALLOWED_APPROVAL_STATUS = ("draft", "approved", "deprecated")
RULE_PROFILE_ALLOWED_MISSING_POLICY = ("reject", "allow", "ignore")
RULE_PROFILE_ALLOWED_DEPTH_MODE = ("single_level", "multi_level")
RULE_PROFILE_IMPLEMENTED_PORTFOLIO_POLICIES = (
    "topn_equal_weight",
    "score_weighted_topn",
    "sequential_entry",
    "grid_rebalance",
    "pyramid_add",
    "rebalance_to_target",
    "risk_overlay_reduce",
)
RULE_PROFILE_PLANNED_PORTFOLIO_POLICIES = (
    "signal_passthrough",
)
RULE_PROFILE_ALLOWED_PORTFOLIO_POLICIES = (
    *RULE_PROFILE_IMPLEMENTED_PORTFOLIO_POLICIES,
    *RULE_PROFILE_PLANNED_PORTFOLIO_POLICIES,
)
RULE_PROFILE_IMPLEMENTED_ENTRY_MODES = (
    "batch_topn",
    "sequential_entry",
    "grid_rebalance",
    "pyramid_add",
    "rebalance_to_target",
)
RULE_PROFILE_PLANNED_ENTRY_MODES = ("signal_passthrough",)
RULE_PROFILE_ALLOWED_ENTRY_MODES = (
    *RULE_PROFILE_IMPLEMENTED_ENTRY_MODES,
    *RULE_PROFILE_PLANNED_ENTRY_MODES,
)
RULE_PROFILE_IMPLEMENTED_ADD_POSITION_MODES = ("disabled", "grid", "pyramid")
RULE_PROFILE_PLANNED_ADD_POSITION_MODES = ("allow_same_symbol",)
RULE_PROFILE_ALLOWED_ADD_POSITION_MODES = (
    *RULE_PROFILE_IMPLEMENTED_ADD_POSITION_MODES,
    *RULE_PROFILE_PLANNED_ADD_POSITION_MODES,
)
RULE_PROFILE_IMPLEMENTED_ADD_SIZING_MODES = ("same_as_entry", "fixed_pct")
RULE_PROFILE_PLANNED_ADD_SIZING_MODES = ("fixed_cash", "decay")
RULE_PROFILE_ALLOWED_ADD_SIZING_MODES = (
    *RULE_PROFILE_IMPLEMENTED_ADD_SIZING_MODES,
    *RULE_PROFILE_PLANNED_ADD_SIZING_MODES,
)
RULE_PROFILE_IMPLEMENTED_REDUCE_MODES = ("signal_exit", "grid", "partial_reduce", "risk_overlay")
RULE_PROFILE_PLANNED_REDUCE_MODES: tuple[str, ...] = ()
RULE_PROFILE_ALLOWED_REDUCE_MODES = (
    *RULE_PROFILE_IMPLEMENTED_REDUCE_MODES,
    *RULE_PROFILE_PLANNED_REDUCE_MODES,
)
RULE_PROFILE_IMPLEMENTED_REBALANCE_MODES = ("disabled", "grid", "signal_triggered")
RULE_PROFILE_PLANNED_REBALANCE_MODES = ("periodic",)
RULE_PROFILE_ALLOWED_REBALANCE_MODES = (
    *RULE_PROFILE_IMPLEMENTED_REBALANCE_MODES,
    *RULE_PROFILE_PLANNED_REBALANCE_MODES,
)
RULE_PROFILE_IMPLEMENTED_MANAGED_EXIT_MODES = (
    "disabled",
    "hold_n_days",
    "take_profit_stop_loss",
    "hold_n_days_or_take_profit_stop_loss",
)
RULE_PROFILE_PLANNED_MANAGED_EXIT_MODES: tuple[str, ...] = ()
RULE_PROFILE_ALLOWED_MANAGED_EXIT_MODES = (
    *RULE_PROFILE_IMPLEMENTED_MANAGED_EXIT_MODES,
    *RULE_PROFILE_PLANNED_MANAGED_EXIT_MODES,
)
RULE_PROFILE_PORTFOLIO_FIELD_DEFAULTS = {
    "entry_mode": "batch_topn",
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
    "grid_step_pct": 0.05,
    "grid_add_pct": 0.25,
    "grid_reduce_pct": 0.25,
    "pyramid_step_pct": 0.05,
    "pyramid_add_pct": 0.25,
    "rebalance_tolerance_pct": 0.02,
    "risk_drawdown_pct": 0.10,
    "risk_reduce_pct": 0.50,
}

RULE_PROFILE_ALLOWED_RUNTIME_ENTRY_SURFACES = (
    "production_runtime_surface",
    "default_entrypoint_surface",
    "web_surface",
    "ai_surface",
)


__all__ = [
    "RULE_PROFILE_ALLOWED_APPROVAL_STATUS",
    "RULE_PROFILE_ALLOWED_BUY_TIMING",
    "RULE_PROFILE_ALLOWED_DEPTH_MODE",
    "RULE_PROFILE_ALLOWED_ADD_POSITION_MODES",
    "RULE_PROFILE_ALLOWED_ADD_SIZING_MODES",
    "RULE_PROFILE_ALLOWED_ENTRY_MODES",
    "RULE_PROFILE_ALLOWED_MISSING_POLICY",
    "RULE_PROFILE_ALLOWED_MANAGED_EXIT_MODES",
    "RULE_PROFILE_ALLOWED_ORDER_TYPES",
    "RULE_PROFILE_ALLOWED_PORTFOLIO_POLICIES",
    "RULE_PROFILE_ALLOWED_REBALANCE_MODES",
    "RULE_PROFILE_ALLOWED_REDUCE_MODES",
    "RULE_PROFILE_ALLOWED_RUNTIME_ENTRY_SURFACES",
    "RULE_PROFILE_ALLOWED_RUNTIME_MODE",
    "RULE_PROFILE_ALLOWED_RUNTIME_SCOPE",
    "RULE_PROFILE_ALLOWED_TIF",
    "RULE_PROFILE_ALLOWED_SELL_TIMING",
    "RULE_PROFILE_ALLOWED_TIMING",
    "RULE_PROFILE_IMPLEMENTED_ADD_POSITION_MODES",
    "RULE_PROFILE_IMPLEMENTED_ADD_SIZING_MODES",
    "RULE_PROFILE_IMPLEMENTED_ENTRY_MODES",
    "RULE_PROFILE_IMPLEMENTED_MANAGED_EXIT_MODES",
    "RULE_PROFILE_IMPLEMENTED_PORTFOLIO_POLICIES",
    "RULE_PROFILE_IMPLEMENTED_REBALANCE_MODES",
    "RULE_PROFILE_IMPLEMENTED_REDUCE_MODES",
    "RULE_PROFILE_PORTFOLIO_FIELD_DEFAULTS",
    "RULE_PROFILE_PLANNED_ADD_POSITION_MODES",
    "RULE_PROFILE_PLANNED_ADD_SIZING_MODES",
    "RULE_PROFILE_PLANNED_ENTRY_MODES",
    "RULE_PROFILE_PLANNED_MANAGED_EXIT_MODES",
    "RULE_PROFILE_PLANNED_PORTFOLIO_POLICIES",
    "RULE_PROFILE_PLANNED_REBALANCE_MODES",
    "RULE_PROFILE_PLANNED_REDUCE_MODES",
    "RULE_PROFILE_REQUIRED_METADATA_FIELDS",
    "RULE_PROFILE_SECTION_KEYS",
]
