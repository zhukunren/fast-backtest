"""Three causal event sequences for a small real-market Strategy Lab pilot."""

from __future__ import annotations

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

MODULE_SPEC = {
    "kind": "native_composition",
    "schema_version": 1,
    "authoring_status": "ready",
    "name": "complex_event_sequences",
    "description": "Three stock-local event sequences using a shared OHLCV graph and same-date context.",
    "choices": {"setup": ["breakout_retest", "trend_reacceleration", "shock_repair"]},
    "parameter_grid": {},
    "capabilities": ["panel_features", "panel_signals", "time_series_rules", "cross_section"],
}
DEFAULT_SELECTION = {"setup": "breakout_retest"}

FEATURE_INPUTS = ("high", "low", "close", "volume")
FEATURE_COLUMNS = (
    "return_1",
    "return_5",
    "return_20",
    "mean_20",
    "relative_volume",
    "prior_high_20",
    "prior_low_20",
    "contraction",
    "up_day",
)
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "complex_event_sequences",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-score"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "strategy_parameter_specs": {},
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [
        {
            "method": "rank",
            "source_col": "return_20",
            "pct_col": "momentum_pct",
            "ascending": True,
            "rank_method": "average",
            "denominator": "valid",
            "sample": {"population": "eligible", "missing": "drop", "finite_only": True},
        },
        {
            "method": "mean",
            "source_col": "up_day",
            "output_col": "breadth",
            "sample": {"population": "eligible", "missing": "drop", "finite_only": True},
        },
    ],
}


def market_features(values, stock_ids):
    """Stock-local history available at the close of the row's trade date."""
    high, low, close, volume = (values[name] for name in FEATURE_INPUTS)
    return_1 = safe_divide(close, stock_shift(close, stock_ids, 1)) - 1.0
    prior_high_20 = stock_shift(stock_rolling(high, stock_ids, 20, mode="max"), stock_ids, 1)
    prior_low_20 = stock_shift(stock_rolling(low, stock_ids, 20, mode="min"), stock_ids, 1)
    range_5 = stock_rolling(high, stock_ids, 5, mode="max") - stock_rolling(low, stock_ids, 5, mode="min")
    volume_baseline = stock_shift(stock_rolling(volume, stock_ids, 20), stock_ids, 1)
    return {
        "return_1": return_1,
        "return_5": safe_divide(close, stock_shift(close, stock_ids, 5)) - 1.0,
        "return_20": safe_divide(close, stock_shift(close, stock_ids, 20)) - 1.0,
        "mean_20": stock_rolling(close, stock_ids, 20),
        "relative_volume": safe_divide(volume, volume_baseline),
        "prior_high_20": prior_high_20,
        "prior_low_20": prior_low_20,
        "contraction": safe_divide(stock_shift(range_5, stock_ids, 1), prior_high_20 - prior_low_20),
        "up_day": np.where(np.isfinite(return_1), (return_1 > 0.0).astype(float), np.nan),
    }


FEATURE_GRAPH = make_native_stock_feature_graph(
    kernel_id="complex_event_market_history",
    input_names=FEATURE_INPUTS,
    output_names=FEATURE_COLUMNS,
    builder=market_features,
    lookback=20,
    warmup=20,
).freeze()


def previous_event_rows(mask, stock_ids):
    """Most recent strictly earlier row with the event in the same stock."""
    rows = np.arange(len(mask), dtype=np.int64)
    previous = np.full(len(rows), -1, dtype=np.int64)
    previous[1:] = np.maximum.accumulate(np.where(mask[:-1], rows[:-1], -1))
    same_stock = stock_ids[np.maximum(previous, 0)] == stock_ids
    previous[~same_stock] = -1
    return previous


def event_values(values, event_rows):
    return np.where(event_rows >= 0, values[np.maximum(event_rows, 0)], np.nan)


def event_age(event_rows):
    return np.where(event_rows >= 0, np.arange(len(event_rows)) - event_rows, -1)


def first_confirmation(mask, anchor, stock_ids):
    prior_confirmation = previous_event_rows(mask, stock_ids)
    same_anchor = (prior_confirmation >= 0) & (anchor[np.maximum(prior_confirmation, 0)] == anchor)
    return mask & ~same_anchor


def signal_batch(buy, sell, score, first_age, prerequisite_age):
    return SignalBatch(
        buy_raw=buy,
        sell_raw=sell,
        columns={
            "score": np.where(np.isfinite(score), score, -1.0),
            "first_event_age": np.where(buy, first_age, -1).astype(np.int32),
            "prerequisite_age": np.where(buy, prerequisite_age, -1).astype(np.int32),
        },
    )


def breakout_retest(panel):
    """Wait for the first retest of a breakout following a narrow range."""
    high, low, close, open_ = (panel.column(name) for name in ("high", "low", "close", "open"))
    high_20, contraction, volume = (panel.column(name) for name in ("prior_high_20", "contraction", "relative_volume"))
    rank, breadth, mean = (panel.column(name) for name in ("momentum_pct", "breadth", "mean_20"))
    close_location = safe_divide(close - low, high - low)
    breakout = (contraction <= 0.60) & (volume >= 1.35) & (close > high_20 * 1.002) & (close_location >= 0.60)
    anchor = previous_event_rows(breakout, panel.stock_id_by_row)
    age = event_age(anchor)
    level = event_values(high_20, anchor)
    confirmation = (
        (age >= 2)
        & (age <= 6)
        & (low >= level * 0.965)
        & (low <= level * 1.015)
        & (close >= level * 1.005)
        & (close > open_)
        & (rank >= 0.55)
        & (breadth >= 0.45)
    )
    sell = ((age >= 0) & (age <= 12) & (close < level * 0.975)) | (close < mean * 0.985)
    score = 0.65 * rank + 0.35 * close_location
    buy = first_confirmation(confirmation & np.isfinite(score), anchor, panel.stock_id_by_row)
    return signal_batch(buy, sell, score, age, 0)


def trend_reacceleration(panel):
    """Find an impulse, a later low-volume pullback, and a fresh upside break."""
    stock_ids = panel.stock_id_by_row
    high, low, close = (panel.column(name) for name in ("high", "low", "close"))
    return_1, return_5, mean, volume = (
        panel.column(name) for name in ("return_1", "return_5", "mean_20", "relative_volume")
    )
    rank, breadth = (panel.column(name) for name in ("momentum_pct", "breadth"))
    impulse = (return_5 >= 0.065) & (return_1 >= 0.025) & (close > mean * 1.02) & (volume >= 1.10)
    anchor = previous_event_rows(impulse, stock_ids)
    age = event_age(anchor)
    pullback = (
        (age >= 1) & (age <= 6) & (return_1 < 0.0) & (low >= mean * 0.975) & (close <= mean * 1.10) & (volume <= 0.85)
    )
    pullback_row = previous_event_rows(pullback, stock_ids)
    pullback_age = event_age(pullback_row)
    confirmation = (
        (age >= 2)
        & (age <= 9)
        & (pullback_row > anchor)
        & (pullback_age >= 1)
        & (pullback_age <= 3)
        & (close > stock_shift(high, stock_ids, 1))
        & (close >= mean)
        & (return_1 >= 0.01)
        & (return_5 >= -0.045)
        & (volume >= 0.90)
        & (rank >= 0.55)
        & (breadth >= 0.44)
    )
    sell = (close < mean) | (return_5 < -0.045)
    score = 0.65 * rank + 0.25 * np.clip(return_1 / 0.08, 0.0, 1.0) + 0.10 * breadth
    buy = first_confirmation(confirmation & np.isfinite(score), anchor, stock_ids)
    return signal_batch(buy, sell, score, age, pullback_age)


def shock_repair(panel):
    """Confirm a downside shock was absorbed before buying a later recovery."""
    stock_ids = panel.stock_id_by_row
    high, low, close, open_ = (panel.column(name) for name in ("high", "low", "close", "open"))
    return_1, return_5, mean, volume = (
        panel.column(name) for name in ("return_1", "return_5", "mean_20", "relative_volume")
    )
    rank, breadth = (panel.column(name) for name in ("momentum_pct", "breadth"))
    support = panel.column("prior_low_20")
    close_location = safe_divide(close - low, high - low)
    shock = (
        (return_1 <= -0.05)
        & (close < mean * 0.98)
        & (close <= support * 1.03)
        & (close_location <= 0.45)
        & (volume >= 1.05)
    )
    anchor = previous_event_rows(shock, stock_ids)
    age = event_age(anchor)
    shock_low = event_values(low, anchor)
    midpoint = event_values((open_ + close) * 0.5, anchor)
    absorption = (
        (age >= 1)
        & (age <= 4)
        & (close >= midpoint)
        & (low >= shock_low * 0.985)
        & (return_1 >= 0.015)
        & (close_location >= 0.65)
    )
    absorption_row = previous_event_rows(absorption, stock_ids)
    absorption_age = event_age(absorption_row)
    confirmation = (
        (age >= 2)
        & (age <= 7)
        & (absorption_row > anchor)
        & (absorption_age >= 1)
        & (absorption_age <= 3)
        & (close > event_values(high, absorption_row))
        & (close < mean * 0.995)
        & (rank <= 0.65)
        & (breadth >= 0.45)
    )
    sell = (
        (close >= mean * 1.02) | ((age <= 10) & (close < shock_low * 0.995)) | ((return_5 < -0.08) & (breadth < 0.41))
    )
    recovery = np.clip(safe_divide(close - midpoint, midpoint - shock_low), 0.0, 1.0)
    score = 0.60 * recovery + 0.40 * close_location
    buy = first_confirmation(confirmation & np.isfinite(score), anchor, stock_ids)
    return signal_batch(buy, sell, score, age, absorption_age)


SETUPS = {
    "breakout_retest": breakout_retest,
    "trend_reacceleration": trend_reacceleration,
    "shock_repair": shock_repair,
}


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH

    def __init__(self, setup: str = DEFAULT_SELECTION["setup"]):
        self.decision = SETUPS[setup]
        self.STRATEGY_META = {
            **STRATEGY_META,
            "strategy_parameter_specs": {"module_selection_identity": {"type": "str", "default": setup}},
        }

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        values = {name: panel.column(name) for name in FEATURE_INPUTS}
        return FeatureBatch(columns=market_features(values, panel.stock_id_by_row))

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return self.decision(panel)


def accept_selection(selection, parameters):
    return set(selection) == {"setup"} and selection["setup"] in SETUPS and not parameters


def describe_selection(selection, parameters):
    return {
        "assembly": {
            "features": {"function": "market_features"},
            "decision": {"function": selection["setup"]},
        },
        "input_fields": STRATEGY_META["required_fields"],
        "native_declarations": ["cross_section_specs"],
        "capabilities": MODULE_SPEC["capabilities"],
        "active_parameters": [],
    }


def build_strategy(selection, parameters):
    if not accept_selection(selection, parameters):
        raise ValueError("Invalid event sequence selection")
    return Strategy(selection["setup"])
