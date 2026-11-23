"""Frozen Strategy Lab assembly from candidate 87c02941225c.

脉冲回踩支撑收复。完整候选身份见 Web 条目的 provenance.json。
"""

from __future__ import annotations

from types import MappingProxyType

import numpy as np

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    make_native_stock_feature_graph,
    safe_divide,
    stock_rolling,
    stock_shift,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "lab_impulse_support_reclaim_20261121",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-score"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "strategy_parameter_specs": {},
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [
        {
            "method": "rank",
            "source_col": "momentum_20",
            "pct_col": "momentum_rank",
            "ascending": True,
            "rank_method": "average",
            "denominator": "valid",
            "sample": {"population": "eligible", "missing": "drop", "finite_only": True},
        },
        {
            "method": "mean",
            "source_col": "up_day",
            "output_col": "market_breadth",
            "sample": {"population": "eligible", "missing": "drop", "finite_only": True},
        },
    ],
}

STRATEGY_DESCRIPTION = {
    "hypothesis": "A past impulse followed by a pause can make a fresh confirmation more informative.",
    "universe_assumption": {"source": "runtime"},
    "data_timing": "Stock facts use daily OHLCV. Cross-sectional rank and breadth use the eligible same-date sample.",
}

FEATURE_INPUTS = ("open", "high", "low", "close", "volume")
FEATURE_COLUMNS = (
    "event_history",
    "daily_return",
    "momentum_5",
    "momentum_20",
    "trend_distance",
    "relative_volume",
    "close_location",
    "gap_return",
    "up_day",
    "prior_low_10",
    "prior_high_20",
)


def volume_breakout(facts):
    return (facts["close"] > facts["prior_high_20"] * 1.001) & (facts["relative_volume"] >= 1.10)


def upside_impulse(facts):
    return (facts["daily_return"] >= 0.035) & (facts["momentum_5"] >= 0.035) & (facts["relative_volume"] >= 0.95)


def support_bounce(facts):
    return (
        (facts["low"] <= facts["prior_low_10"] * 1.035)
        & (facts["daily_return"] >= 0.018)
        & (facts["momentum_5"] < 0.015)
        & (facts["close_location"] >= 0.70)
    )


def volume_accumulation(facts):
    return (
        (facts["relative_volume"] >= 1.55)
        & (facts["daily_return"] >= 0.008)
        & (facts["close_location"] >= 0.70)
        & (facts["trend_distance"] >= -0.02)
    )


def compression_release(facts):
    return (
        (facts["range_baseline"] <= 0.045)
        & (facts["relative_range"] >= 1.35)
        & (facts["daily_return"] >= 0.02)
        & (facts["close_location"] >= 0.68)
    )


def bullish_opening_gap(facts):
    return (facts["gap_return"] >= 0.012) & (facts["close"] > facts["open"]) & (facts["trend_distance"] >= -0.03)


def low_volume_dip(facts):
    return (facts["daily_return"] >= -0.045) & (facts["daily_return"] <= -0.002) & (facts["relative_volume"] <= 1.05)


def moving_average_retest(facts):
    mean_close = facts["mean_close"]
    return (
        (facts["low"] <= mean_close * 1.012)
        & (facts["close"] >= mean_close * 0.985)
        & (facts["close"] <= mean_close * 1.04)
    )


def lower_wick_absorption(facts):
    wick = np.minimum(facts["open"], facts["close"]) - facts["low"]
    day_range = facts["high"] - facts["low"]
    return (
        (day_range > 0.0)
        & (wick >= day_range * 0.45)
        & (facts["daily_return"] >= -0.03)
        & (facts["daily_return"] <= 0.012)
    )


def narrow_range_pause(facts):
    return (facts["relative_range"] <= 0.72) & (np.abs(facts["daily_return"]) <= 0.018)


def momentum_deceleration(facts):
    return (
        (facts["daily_return"] <= 0.012)
        & (facts["momentum_5"] >= 0.015)
        & (facts["relative_volume"] <= 1.35)
        & (facts["trend_distance"] >= -0.01)
    )


SETUPS = MappingProxyType(
    {
        "volume_breakout": volume_breakout,
        "upside_impulse": upside_impulse,
        "support_bounce": support_bounce,
        "volume_accumulation": volume_accumulation,
        "compression_release": compression_release,
        "bullish_opening_gap": bullish_opening_gap,
    }
)
PAUSES = MappingProxyType(
    {
        "low_volume_dip": low_volume_dip,
        "moving_average_retest": moving_average_retest,
        "lower_wick_absorption": lower_wick_absorption,
        "narrow_range_pause": narrow_range_pause,
        "momentum_deceleration": momentum_deceleration,
    }
)
SETUP_BITS = MappingProxyType({name: 1 << index for index, name in enumerate(SETUPS)})
PAUSE_BITS = MappingProxyType({name: 1 << index for index, name in enumerate(PAUSES, start=len(SETUPS))})


def fact_flags(facts, rules, bit_values):
    flags = np.zeros(len(facts["close"]), dtype=np.uint16)
    for name, rule in rules.items():
        flags |= rule(facts) * np.uint16(bit_values[name])
    return flags


def prior_flags(flags, stock_ids, first_lag, last_lag):
    """Combine flags from strictly earlier rows within the same stock."""
    combined = np.zeros_like(flags)
    for lag in range(first_lag, min(last_lag + 1, len(flags))):
        np.bitwise_or(combined[lag:], flags[:-lag], out=combined[lag:], where=stock_ids[lag:] == stock_ids[:-lag])
    return combined


def market_features(values, stock_ids):
    open_, high, low, close, volume = (values[name] for name in FEATURE_INPUTS)
    prior_close = stock_shift(close, stock_ids, 1)
    daily_return = safe_divide(close, prior_close) - 1.0
    momentum_5 = safe_divide(close, stock_shift(close, stock_ids, 5)) - 1.0
    momentum_20 = safe_divide(close, stock_shift(close, stock_ids, 20)) - 1.0
    mean_close = stock_rolling(close, stock_ids, 20)
    trend_distance = safe_divide(close, mean_close) - 1.0
    mean_volume = stock_shift(stock_rolling(volume, stock_ids, 20), stock_ids, 1)
    relative_volume = safe_divide(volume, mean_volume)
    close_location = safe_divide(close - low, high - low)
    gap_return = safe_divide(open_, prior_close) - 1.0
    prior_low_10 = stock_shift(stock_rolling(low, stock_ids, 10, mode="min"), stock_ids, 1)
    prior_high_20 = stock_shift(stock_rolling(high, stock_ids, 20, mode="max"), stock_ids, 1)
    range_pct = safe_divide(high - low, prior_close)
    range_baseline = stock_shift(stock_rolling(range_pct, stock_ids, 10), stock_ids, 1)
    facts = {
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "daily_return": daily_return,
        "momentum_5": momentum_5,
        "mean_close": mean_close,
        "trend_distance": trend_distance,
        "relative_volume": relative_volume,
        "close_location": close_location,
        "gap_return": gap_return,
        "prior_low_10": prior_low_10,
        "prior_high_20": prior_high_20,
        "range_baseline": range_baseline,
        "relative_range": safe_divide(range_pct, range_baseline),
    }
    setups = prior_flags(fact_flags(facts, SETUPS, SETUP_BITS), stock_ids, 3, 8)
    pauses = prior_flags(fact_flags(facts, PAUSES, PAUSE_BITS), stock_ids, 1, 2)
    return {
        "event_history": (setups | pauses).astype(np.float64),
        "daily_return": daily_return,
        "momentum_5": momentum_5,
        "momentum_20": momentum_20,
        "trend_distance": trend_distance,
        "relative_volume": relative_volume,
        "close_location": close_location,
        "gap_return": gap_return,
        "up_day": np.where(np.isfinite(daily_return), daily_return > 0.0, np.nan),
        "prior_low_10": prior_low_10,
        "prior_high_20": prior_high_20,
    }


FEATURE_GRAPH = make_native_stock_feature_graph(
    kernel_id="ordered_daily_event_features",
    input_names=FEATURE_INPUTS,
    output_names=FEATURE_COLUMNS,
    builder=market_features,
    lookback=28,
    warmup=28,
).freeze()


def support_reclaim(panel):
    support = panel.column("prior_low_10")
    return (
        (panel.column("low") <= support * 1.025)
        & (panel.column("close") >= support * 1.025)
        & (panel.column("daily_return") >= 0.01)
    )


def mixed_market(panel):
    breadth = panel.column("market_breadth")
    return (breadth >= 0.38) & (breadth <= 0.58)


def distribution_loss(panel):
    return (
        (panel.column("relative_volume") >= 1.35)
        & (panel.column("daily_return") < -0.014)
        & (panel.column("close_location") < 0.32)
    )


def support_repair_priority(panel, rows):
    close = panel.column("close")[rows]
    support = panel.column("prior_low_10")[rows]
    return panel.column("daily_return")[rows] - 0.40 * (safe_divide(close, support) - 1.0)


ENTRY_BITS = SETUP_BITS["upside_impulse"] | PAUSE_BITS["moving_average_retest"]


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        values = {name: panel.column(name) for name in FEATURE_INPUTS}
        return FeatureBatch(columns=market_features(values, panel.stock_id_by_row))

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        history = panel.column("event_history").astype(np.uint16)
        has_sequence = (history & ENTRY_BITS) == ENTRY_BITS
        buy = has_sequence & support_reclaim(panel) & mixed_market(panel)
        rows = np.flatnonzero(buy)
        priority = support_repair_priority(panel, rows)
        finite = np.isfinite(priority)
        buy[rows[~finite]] = False
        score = np.zeros(panel.row_count, dtype=np.float64)
        score[rows[finite]] = priority[finite]
        return SignalBatch(buy_raw=buy, sell_raw=distribution_loss(panel), columns={"score": score})
