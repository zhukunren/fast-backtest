"""
Trading and portfolio config section loaders.
"""

from __future__ import annotations

import configparser
from collections.abc import Mapping
from typing import Any

from .loader_utils import pick_bool, pick_float, pick_int, pick_text
from .models import FixedRebalanceConfig, PortfolioConfig, TradeConstraintConfig, TransactionCostConfig

_ALLOCATION_SECTION = "portfolio_signal_allocation"
_ALLOCATION_KEYS = (
    "slot_assignment_mode",
    "enable_group_diversify",
    "diversify_group_by",
    "max_per_group_per_day",
    "group_cap_fallback",
)


def normalize_portfolio_allocation_overrides(overrides: Mapping[str, Any]) -> dict[str, Any]:
    """Resolve allocation aliases to fields on the PortfolioConfig model."""
    result = dict(overrides)
    for key in _ALLOCATION_KEYS:
        alias = f"{_ALLOCATION_SECTION}.{key}"
        if alias in result:
            result[f"portfolio.{key}"] = result.pop(alias)
    return result


def build_transaction_cost(parser: configparser.ConfigParser) -> TransactionCostConfig:
    return TransactionCostConfig(
        enable=pick_bool(parser, "transaction_cost", "enable", env="TC_ENABLE", default=False),
        commission_rate=pick_float(
            parser, "transaction_cost", "commission_rate", env="TC_COMMISSION_RATE", default=0.0003
        ),
        min_commission=pick_float(parser, "transaction_cost", "min_commission", env="TC_MIN_COMMISSION", default=5.0),
        stamp_duty_rate=pick_float(
            parser, "transaction_cost", "stamp_duty_rate", env="TC_STAMP_DUTY_RATE", default=0.001
        ),
        slippage_bps=pick_float(parser, "transaction_cost", "slippage_bps", env="TC_SLIPPAGE_BPS", default=5.0),
        include_buy_commission=pick_bool(
            parser, "transaction_cost", "include_buy_commission", env="TC_INCLUDE_BUY_COMMISSION", default=True
        ),
        include_sell_commission=pick_bool(
            parser, "transaction_cost", "include_sell_commission", env="TC_INCLUDE_SELL_COMMISSION", default=True
        ),
    )


def build_portfolio(parser: configparser.ConfigParser) -> PortfolioConfig:
    section = "portfolio"
    allocation = {
        key: _ALLOCATION_SECTION if parser.has_option(_ALLOCATION_SECTION, key) else section for key in _ALLOCATION_KEYS
    }
    return PortfolioConfig(
        engine=pick_text(parser, section, "engine", env="PORTFOLIO_ENGINE", lower=True, default="slot_broker"),
        empty_reentry_mode=pick_text(
            parser, section, "empty_reentry_mode", env="PORTFOLIO_EMPTY_REENTRY_MODE", lower=True, default="fill_all"
        ),
        rebalance_on_reentry=pick_bool(
            parser, section, "rebalance_on_reentry", env="PORTFOLIO_REBALANCE_ON_REENTRY", default=False
        ),
        account_corporate_actions=pick_bool(
            parser, section, "account_corporate_actions", env="PORTFOLIO_ACCOUNT_CORPORATE_ACTIONS", default=False
        ),
        slot_assignment_mode=pick_text(
            parser,
            allocation["slot_assignment_mode"],
            "slot_assignment_mode",
            env="PORTFOLIO_SLOT_ASSIGNMENT_MODE",
            lower=True,
            default="fixed",
        ),
        enable_group_diversify=pick_bool(
            parser,
            allocation["enable_group_diversify"],
            "enable_group_diversify",
            env="PORTFOLIO_ENABLE_GROUP_DIVERSIFY",
            default=False,
        ),
        diversify_group_by=pick_text(
            parser,
            allocation["diversify_group_by"],
            "diversify_group_by",
            env="PORTFOLIO_DIVERSIFY_GROUP_BY",
            default="none",
        ),
        max_per_group_per_day=pick_int(
            parser,
            allocation["max_per_group_per_day"],
            "max_per_group_per_day",
            env="PORTFOLIO_MAX_PER_GROUP_PER_DAY",
            default=0,
        ),
        group_cap_fallback=pick_text(
            parser,
            allocation["group_cap_fallback"],
            "group_cap_fallback",
            env="PORTFOLIO_GROUP_CAP_FALLBACK",
            lower=True,
            default="relax",
        ),
        initial_capital=pick_float(
            parser, section, "initial_capital", env="PORTFOLIO_INITIAL_CAPITAL", default=1000000.0
        ),
        position_size_method=pick_text(
            parser, section, "position_size_method", env="PORTFOLIO_POSITION_SIZE_METHOD", lower=True, default="equal"
        ),
        max_positions=pick_int(parser, section, "max_positions", env="PORTFOLIO_MAX_POSITIONS", default=0),
        max_single_position_pct=pick_float(
            parser, section, "max_single_position_pct", env="PORTFOLIO_MAX_SINGLE_POSITION_PCT", default=0.25
        ),
        max_gross_exposure=pick_float(
            parser, section, "max_gross_exposure", env="PORTFOLIO_MAX_GROSS_EXPOSURE", default=1.0
        ),
        cash_buffer_pct=pick_float(parser, section, "cash_buffer_pct", env="PORTFOLIO_CASH_BUFFER_PCT", default=0.05),
        allow_partial_fill=pick_bool(
            parser, section, "allow_partial_fill", env="PORTFOLIO_ALLOW_PARTIAL_FILL", default=True
        ),
        lot_size=pick_int(parser, section, "lot_size", env="PORTFOLIO_LOT_SIZE", default=100),
        force_close_mode=pick_text(
            parser, section, "force_close_mode", env="PORTFOLIO_FORCE_CLOSE_MODE", lower=True, default="mark_to_market"
        ),
    )


def build_fixed_rebalance(parser: configparser.ConfigParser) -> FixedRebalanceConfig:
    section = "fixed_rebalance"
    return FixedRebalanceConfig(
        target_weights=pick_text(parser, section, "target_weights", env="FIXED_REBALANCE_TARGET_WEIGHTS"),
        symbol_type=pick_text(
            parser, section, "symbol_type", env="FIXED_REBALANCE_SYMBOL_TYPE", lower=True, default="stock"
        ),
        rebalance_frequency=pick_text(
            parser, section, "rebalance_frequency", env="FIXED_REBALANCE_FREQUENCY", lower=True, default="month_start"
        ),
        rebalance_dates=pick_text(parser, section, "rebalance_dates", env="FIXED_REBALANCE_DATES"),
        buy_price_col=pick_text(
            parser, section, "buy_price_col", env="FIXED_REBALANCE_BUY_PRICE_COL", lower=True, default="open"
        ),
        sell_price_col=pick_text(
            parser, section, "sell_price_col", env="FIXED_REBALANCE_SELL_PRICE_COL", lower=True, default="open"
        ),
        mark_price_col=pick_text(
            parser, section, "mark_price_col", env="FIXED_REBALANCE_MARK_PRICE_COL", lower=True, default="close"
        ),
        normalize_weights=pick_bool(
            parser, section, "normalize_weights", env="FIXED_REBALANCE_NORMALIZE_WEIGHTS", default=False
        ),
    )


def build_trade_constraints(parser: configparser.ConfigParser) -> TradeConstraintConfig:
    return TradeConstraintConfig(
        enable_no_trade_day=pick_bool(
            parser, "trade_constraints", "enable_no_trade_day", env="TC_NO_TRADE_DAY", default=True
        ),
        enable_limit=pick_bool(parser, "trade_constraints", "enable_limit", env="TC_LIMIT_ENABLE", default=True),
        limit_up_pct=pick_float(parser, "trade_constraints", "limit_up_pct", env="TC_LIMIT_UP_PCT", default=0.1),
        limit_down_pct=pick_float(parser, "trade_constraints", "limit_down_pct", env="TC_LIMIT_DOWN_PCT", default=0.1),
        enable_volume_limit=pick_bool(
            parser, "trade_constraints", "enable_volume_limit", env="TC_VOLUME_LIMIT", default=False
        ),
        max_participation_rate=pick_float(
            parser, "trade_constraints", "max_participation_rate", env="TC_MAX_PARTICIPATION", default=0.05
        ),
        require_next_bar=pick_bool(
            parser, "trade_constraints", "require_next_bar", env="TC_REQUIRE_NEXT_BAR", default=True
        ),
        limit_buffer_pct=pick_float(
            parser, "trade_constraints", "limit_buffer_pct", env="TC_LIMIT_BUFFER_PCT", default=0.0
        ),
        require_pre_close=pick_bool(
            parser, "trade_constraints", "require_pre_close", env="TC_REQUIRE_PRE_CLOSE", default=True
        ),
    )


__all__ = ["build_fixed_rebalance", "build_portfolio", "build_trade_constraints", "build_transaction_cost"]
