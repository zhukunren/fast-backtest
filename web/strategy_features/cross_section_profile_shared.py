"""Shared contracts and configuration for cross-sectional profiles."""

from __future__ import annotations

_STANDARD_FEATURE_BUILDER = None


def configure_standard_feature_builder(builder) -> None:
    global _STANDARD_FEATURE_BUILDER
    _STANDARD_FEATURE_BUILDER = builder


BREADTH_ROTATION_STOCK_OUTPUTS = (
    "ret_1",
    "ret_5",
    "ret_20",
    "gap_pct",
    "close_pos",
    "volume_ratio",
    "amount_base20",
    "path20",
    "efficiency20",
)
BREADTH_ROTATION_DATE_OUTPUTS = (
    "ret_20_rank",
    "ret_5_rank",
    "efficiency_rank",
    "close_pos_rank",
    "volume_ratio_rank",
    "market_volume",
    "market_limit5",
    "market_deep_down20",
    "market_gap20",
    "market_deep_down5",
    "market_breadth_delta",
    "market_limit20",
    "market_close",
    "market_volume20",
    "market_breadth",
)
ACCELERATION_STOCK_OUTPUTS = (
    "acc_ret_1",
    "acc_ret_3",
    "acc_ret_10",
    "acc_ret_20",
    "acc_gap",
    "acc_volume_ratio",
    "acc_amount_base",
    "acc_close_pos",
    "acc_upper_rejection",
)
ACCELERATION_DATE_OUTPUTS = (
    "acc_market_volume",
    "acc_market_volume20",
    "acc_market_volume_delta",
    "acc_market_dispersion",
    "acc_market_dispersion20",
    "acc_market_breadth20",
    "acc_market_limit20",
    "acc_market_gap20",
    "acc_market_gap_delta",
    "acc_market_deep_down20",
)
INTRADAY_STOCK_OUTPUTS = (
    "ret_1",
    "ret_20",
    "gap_pct",
    "close_pos",
    "intraday_recovery",
    "close_position",
    "lower_tail",
    "volume_ratio",
    "amount_base20",
)
INTRADAY_DATE_OUTPUTS = (
    "market_return",
    "market_breadth",
    "market_close",
    "market_volume",
    "market_dispersion",
    "market_limit",
    "market_return5",
    "market_return20",
    "market_breadth5",
    "market_breadth20",
    "market_close5",
    "market_close20",
    "market_volume5",
    "market_volume20",
    "market_dispersion5",
    "market_dispersion20",
    "market_limit5",
    "market_limit20",
    "market_volume_delta",
    "market_gap20",
)
TREND_REPAIR_STOCK_OUTPUTS = (
    "one_day_return",
    "return_20",
    "return_60",
    "opening_gap",
    "intraday_change",
    "average_5",
    "average_20",
    "average_60",
    "close_location",
    "volume_multiple",
    "amount_floor",
)
TREND_REPAIR_DATE_OUTPUTS = (
    "market_return",
    "market_breadth",
    "market_gap",
    "market_close",
    "market_volume",
    "market_dispersion",
    "market_limit",
    "market_deep_down",
    "market_return5",
    "market_return20",
    "market_breadth5",
    "market_breadth20",
    "market_gap5",
    "market_gap20",
    "market_close5",
    "market_close20",
    "market_volume5",
    "market_volume20",
    "market_dispersion5",
    "market_dispersion20",
    "market_limit5",
    "market_limit20",
    "market_deep_down5",
    "market_deep_down20",
    "market_breadth_delta",
)
COMPRESSION_OUTPUTS = (
    "market_breadth_delta",
    "market_volume",
    "market_breadth10",
    "market_gap5",
    "market_return10",
    "market_close",
    "market_gap20",
    "market_breadth3",
    "market_deep_down",
)
COMPRESSION_STOCK_OUTPUTS = (
    "amount_floor",
    "participation",
    "daily_move",
    "gap_move",
    "session_location",
    "envelope",
    "quietness",
    "prior_top",
)
