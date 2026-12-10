"""Bullish engulfing recovery at the 20-session trend band."""

from __future__ import annotations

import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "goal_2024_3x3_seed50_breadth_ma20_engulfing",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "In a broad, rising market, a bullish engulfing recovery with strong close location at the MA20 band after a short pullback may restart the medium-term trend.",
    "alternative": "A close above the prior swing high could confirm the reversal more strongly but enter later.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    open_price = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    close = pd.to_numeric(df["close"], errors="coerce")
    prev_open = by_stock["open"].shift(1)
    prev_close = by_stock["close"].shift(1)
    prev_low = by_stock["low"].shift(1)
    r1 = by_stock["close"].pct_change(1)
    r4 = by_stock["close"].pct_change(4)
    r20 = by_stock["close"].pct_change(20)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma50 = by_stock["close"].transform(lambda s: s.rolling(50, min_periods=50).mean())
    pullback_days = (
        (r1 < 0)
        .astype(float)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.rolling(4, min_periods=4).sum())
    )
    candle_range = (high - low).where((high - low) > 0)
    close_location = (close - low) / candle_range
    breadth_data = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "return1": r1}
    )
    breadth = breadth_data.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_return1=("return1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    out["open_price"] = open_price.to_numpy()
    out["close_price"] = close.to_numpy()
    out["high_price"] = high.to_numpy()
    out["low_price"] = low.to_numpy()
    out["prev_open"] = prev_open.to_numpy()
    out["prev_close"] = prev_close.to_numpy()
    out["prev_low"] = prev_low.to_numpy()
    out["r1"] = r1.to_numpy()
    out["r4"] = r4.to_numpy()
    out["r20"] = r20.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma50"] = ma50.to_numpy()
    out["pullback_days4"] = pullback_days.to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_return1"] = df["trade_date"].map(breadth["median_return1"]).to_numpy()
    out["r20_rank"] = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = out["close_price"]
    open_price = out["open_price"]
    market_ok = (out["breadth20"] >= 0.60) & (out["breadth_delta5"] > 0.0)
    trend = (close > out["ma50"]) & (out["ma20"] > out["ma50"]) & (out["r20"] > 0.06)
    pullback = (
        out["pullback_days4"].between(2, 4)
        & (out["r4"] < -0.015)
        & (out["low_price"] <= out["ma20"] * 1.03)
        & (close >= out["ma20"] * 0.97)
        & (close <= out["ma20"] * 1.06)
    )
    bullish_engulfing = (
        (close > open_price)
        & (close > out["prev_open"])
        & (open_price < out["prev_close"])
        & (out["low_price"] < out["prev_low"])
    )
    buy = (market_ok & trend & pullback & bullish_engulfing & (out["close_location"] > 0.72)).fillna(False).astype(bool)
    sell = ((close < out["ma20"]) | (close < out["ma50"]) | (out["r20"] < -0.05)).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.50 * out["r20_rank"].fillna(0.0)
        + 0.30 * out["breadth20"].fillna(0.0)
        + 0.20 * out["close_location"].fillna(0.0)
    )
    return buy, sell, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
