"""Compose causal A-share daily strategies with a setup, pause and confirmation.

A setup occurs three to eight stock sessions before the signal. A pullback or
consolidation occurs one or two stock sessions before the signal. The current
confirmation, same-date context, priority and exit each have their own rules.
All signal inputs are available by the signal day's close.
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
    "name": "complex_event_sequences_100k",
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
        np.bitwise_or(
            combined[lag:],
            flags[:-lag],
            out=combined[lag:],
            where=stock_ids[lag:] == stock_ids[:-lag],
        )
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


def close_break(panel):
    previous_high = stock_shift(panel.column("high"), panel.stock_id_by_row, 1)
    return (panel.column("close") > previous_high) & (panel.column("daily_return") >= 0.004)


def intraday_reversal(panel):
    previous_low = stock_shift(panel.column("low"), panel.stock_id_by_row, 1)
    return (
        (panel.column("low") < previous_low)
        & (panel.column("close") > panel.column("open"))
        & (panel.column("close_location") >= 0.65)
        & (panel.column("daily_return") > 0.0)
    )


def volume_return(panel):
    return (panel.column("relative_volume") >= 1.20) & (panel.column("daily_return") >= 0.012)


def reclaim_trend(panel):
    trend = panel.column("trend_distance")
    prior_trend = stock_shift(trend, panel.stock_id_by_row, 1)
    return (trend >= 0.0) & (prior_trend < 0.0) & (panel.column("daily_return") > 0.0)


def consecutive_advances(panel):
    change = panel.column("daily_return")
    previous_change = stock_shift(change, panel.stock_id_by_row, 1)
    return (change >= 0.006) & (previous_change >= 0.006) & (panel.column("close") > panel.column("open"))


def firm_close(panel):
    return (panel.column("close_location") >= 0.82) & (panel.column("daily_return") >= 0.007)


def gap_follow_through(panel):
    return (panel.column("gap_return") >= 0.004) & (panel.column("close") > panel.column("open"))


def support_reclaim(panel):
    support = panel.column("prior_low_10")
    return (
        (panel.column("low") <= support * 1.025)
        & (panel.column("close") >= support * 1.025)
        & (panel.column("daily_return") >= 0.01)
    )


def relative_strength(panel):
    return panel.column("momentum_rank") >= 0.58


def middle_rank_repair(panel):
    rank = panel.column("momentum_rank")
    return (rank >= 0.26) & (rank <= 0.56)


def broad_advance(panel):
    return panel.column("market_breadth") >= 0.55


def mixed_market(panel):
    breadth = panel.column("market_breadth")
    return (breadth >= 0.38) & (breadth <= 0.58)


def market_and_strength(panel):
    return (panel.column("market_breadth") + panel.column("momentum_rank")) >= 1.10


def weak_market_leaders(panel):
    return (panel.column("market_breadth") < 0.50) & (panel.column("momentum_rank") >= 0.60)


def orderly_tape(panel):
    return (panel.column("market_breadth") >= 0.42) & (panel.column("relative_volume") <= 2.40)


def balanced_activity(panel):
    rank = panel.column("momentum_rank")
    volume = panel.column("relative_volume")
    return (rank >= 0.25) & (rank <= 0.85) & (volume >= 0.65) & (volume <= 2.80)


def support_break(panel):
    return panel.column("close") < panel.column("prior_low_10")


def trend_loss(panel):
    return panel.column("trend_distance") < -0.018


def bearish_range_break(panel):
    prior_low = stock_shift(panel.column("low"), panel.stock_id_by_row, 1)
    return (panel.column("close") < prior_low) & (panel.column("daily_return") < -0.025)


def momentum_loss(panel):
    return panel.column("momentum_5") < -0.055


def weak_market_trend_loss(panel):
    return (panel.column("market_breadth") < 0.36) & (panel.column("trend_distance") < 0.0)


def distribution_loss(panel):
    return (
        (panel.column("relative_volume") >= 1.35)
        & (panel.column("daily_return") < -0.014)
        & (panel.column("close_location") < 0.32)
    )


def relative_strength_loss(panel):
    return (panel.column("momentum_rank") < 0.28) & (panel.column("momentum_5") < 0.0)


def close_drawdown(panel):
    return panel.column("close") < panel.column("prior_high_20") * 0.86


def rank_and_close(panel, rows):
    return 0.65 * panel.column("momentum_rank")[rows] + 0.35 * panel.column("close_location")[rows]


def impulse_priority(panel, rows):
    return panel.column("daily_return")[rows] + 0.30 * panel.column("momentum_5")[rows]


def accumulation_priority(panel, rows):
    volume = panel.column("relative_volume")[rows]
    location = panel.column("close_location")[rows]
    return np.log1p(volume) * location


def trend_quality(panel, rows):
    rank = panel.column("momentum_rank")[rows]
    distance = panel.column("trend_distance")[rows]
    return rank - 2.0 * np.abs(distance - 0.035)


def support_repair_priority(panel, rows):
    close = panel.column("close")[rows]
    support = panel.column("prior_low_10")[rows]
    return panel.column("daily_return")[rows] - 0.40 * (safe_divide(close, support) - 1.0)


def intraday_follow_through(panel, rows):
    return panel.column("daily_return")[rows] - panel.column("gap_return")[rows]


def continuation_priority(panel, rows):
    return panel.column("momentum_5")[rows] + 0.50 * panel.column("momentum_20")[rows]


def breadth_adjusted_strength(panel, rows):
    rank = panel.column("momentum_rank")[rows]
    breadth = panel.column("market_breadth")[rows]
    return rank * (1.0 - breadth) + 0.25 * panel.column("close_location")[rows]


CONFIRMATIONS = MappingProxyType(
    {
        "close_break": close_break,
        "intraday_reversal": intraday_reversal,
        "volume_return": volume_return,
        "reclaim_trend": reclaim_trend,
        "consecutive_advances": consecutive_advances,
        "firm_close": firm_close,
        "gap_follow_through": gap_follow_through,
        "support_reclaim": support_reclaim,
    }
)
CONTEXTS = MappingProxyType(
    {
        "relative_strength": relative_strength,
        "middle_rank_repair": middle_rank_repair,
        "broad_advance": broad_advance,
        "mixed_market": mixed_market,
        "market_and_strength": market_and_strength,
        "weak_market_leaders": weak_market_leaders,
        "orderly_tape": orderly_tape,
        "balanced_activity": balanced_activity,
    }
)
EXITS = MappingProxyType(
    {
        "support_break": support_break,
        "trend_loss": trend_loss,
        "bearish_range_break": bearish_range_break,
        "momentum_loss": momentum_loss,
        "weak_market_trend_loss": weak_market_trend_loss,
        "distribution_loss": distribution_loss,
        "relative_strength_loss": relative_strength_loss,
        "close_drawdown": close_drawdown,
    }
)
PRIORITIES = MappingProxyType(
    {
        "rank_and_close": rank_and_close,
        "impulse_priority": impulse_priority,
        "accumulation_priority": accumulation_priority,
        "trend_quality": trend_quality,
        "support_repair_priority": support_repair_priority,
        "intraday_follow_through": intraday_follow_through,
        "continuation_priority": continuation_priority,
        "breadth_adjusted_strength": breadth_adjusted_strength,
    }
)

CHOICES = MappingProxyType(
    {
        "setup": SETUP_BITS,
        "pause": PAUSE_BITS,
        "confirmation": CONFIRMATIONS,
        "context": CONTEXTS,
        "exit": EXITS,
        "priority": PRIORITIES,
    }
)
MODULE_SPEC = {
    "kind": "native_composition",
    "schema_version": 1,
    "authoring_status": "ready",
    "name": "complex_event_sequences_100k",
    "description": "Ordered OHLCV events, same-date rank and breadth, independent exit and priority wiring.",
    "choices": {role: list(rules) for role, rules in CHOICES.items()},
    "parameter_grid": {},
    "capabilities": ["panel_features", "panel_signals", "time_series_rules", "cross_section"],
}
DEFAULT_SELECTION = MappingProxyType(
    {
        "setup": "volume_breakout",
        "pause": "low_volume_dip",
        "confirmation": "close_break",
        "context": "relative_strength",
        "exit": "support_break",
        "priority": "rank_and_close",
    }
)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH

    def __init__(self, selection=DEFAULT_SELECTION):
        self.entry_bits = SETUP_BITS[selection["setup"]] | PAUSE_BITS[selection["pause"]]
        self.confirm = CONFIRMATIONS[selection["confirmation"]]
        self.context = CONTEXTS[selection["context"]]
        self.exit = EXITS[selection["exit"]]
        self.priority = PRIORITIES[selection["priority"]]

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        values = {name: panel.column(name) for name in FEATURE_INPUTS}
        return FeatureBatch(columns=market_features(values, panel.stock_id_by_row))

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        history = panel.column("event_history").astype(np.uint16)
        has_sequence = (history & self.entry_bits) == self.entry_bits
        buy = has_sequence & self.confirm(panel) & self.context(panel)
        rows = np.flatnonzero(buy)
        priority = self.priority(panel, rows)
        finite = np.isfinite(priority)
        buy[rows[~finite]] = False
        score = np.zeros(panel.row_count, dtype=np.float64)
        score[rows[finite]] = priority[finite]
        return SignalBatch(buy_raw=buy, sell_raw=self.exit(panel), columns={"score": score})


def accept_selection(selection, parameters):
    return (
        not parameters
        and set(selection) == set(CHOICES)
        and all(selection[role] in choices for role, choices in CHOICES.items())
    )


def describe_selection(selection, parameters):
    return {
        "assembly": {
            "features": {"function": "market_features"},
            **{role: {"function": selection[role]} for role in CHOICES},
        },
        "input_fields": STRATEGY_META["required_fields"],
        "native_declarations": ["cross_section_specs"],
        "capabilities": MODULE_SPEC["capabilities"],
        "active_parameters": [],
    }


def build_strategy(selection, parameters):
    if not accept_selection(selection, parameters):
        raise ValueError("Invalid ordered event sequence assembly")
    return Strategy(selection)
