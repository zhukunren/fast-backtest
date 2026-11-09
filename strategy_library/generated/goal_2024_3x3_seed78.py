"""Mid-term relative-strength leaders re-entered after shallow trend pullbacks."""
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
    "name": "goal_2024_3x3_seed78_rs_pullback_atr_trail",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Mid-term cross-sectional leaders in a rising MA20/MA60 trend can resume after a shallow pullback when price regains short and medium averages; a wide ATR peak trail aims to keep trend winners.",
    "alternative": "A stricter reclaim of the prior five-day high could reduce false restarts but may lower entry frequency.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    r1 = by_stock["close"].pct_change(1)
    r3 = by_stock["close"].pct_change(3)
    r20 = by_stock["close"].pct_change(20)
    r60 = by_stock["close"].pct_change(60)
    ma10 = by_stock["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    prev_close = by_stock["close"].shift(1)
    prev_ma10 = ma10.groupby(df["stock_code"], sort=False).shift(1)
    ma20_lag10 = ma20.groupby(df["stock_code"], sort=False).shift(10)
    ma60_lag20 = ma60.groupby(df["stock_code"], sort=False).shift(20)
    prior_peak20 = by_stock["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())
    prior_peak40 = by_stock["close"].transform(lambda s: s.shift(1).rolling(40, min_periods=30).max())
    prior_trough8 = by_stock["low"].transform(lambda s: s.shift(1).rolling(8, min_periods=6).min())
    prior_high3 = by_stock["high"].transform(lambda s: s.shift(1).rolling(3, min_periods=3).max())
    prev_close_series = by_stock["close"].shift(1)
    true_range = pd.concat(
        [(high - low), (high - prev_close_series).abs(), (low - prev_close_series).abs()], axis=1
    ).max(axis=1)
    atr14 = true_range.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(14, min_periods=10).mean()
    )
    day_range = (high - low).where((high - low) > 0)
    close_location = (close - low) / day_range
    breadth_input = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "r1": r1}
    )
    breadth = breadth_input.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    r20_rank = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    r60_rank = pd.Series(r60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["r1"] = r1.to_numpy()
    out["r3"] = r3.to_numpy()
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["ma10"] = ma10.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["prev_close"] = prev_close.to_numpy()
    out["prev_ma10"] = prev_ma10.to_numpy()
    out["ma20_slope10"] = (ma20 / ma20_lag10 - 1.0).to_numpy()
    out["ma60_slope20"] = (ma60 / ma60_lag20 - 1.0).to_numpy()
    out["prior_peak20"] = prior_peak20.to_numpy()
    out["prior_peak40"] = prior_peak40.to_numpy()
    out["prior_trough8"] = prior_trough8.to_numpy()
    out["pullback_depth"] = (prior_trough8 / prior_peak20 - 1.0).to_numpy()
    out["prior_high3"] = prior_high3.to_numpy()
    out["atr14"] = atr14.to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    out["r60_rank"] = r60_rank.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    market_ok = (out["breadth20"] >= 0.52) & (out["breadth_delta5"] >= -0.02)
    trend = (
        (close > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma20_slope10"] > 0)
        & (out["ma60_slope20"] > 0)
    )
    leadership = (
        (out["r20"] > 0.04)
        & (out["r60"] > 0.10)
        & (out["r20_rank"] >= 0.75)
        & (out["r60_rank"] >= 0.75)
    )
    pullback = (
        out["pullback_depth"].between(-0.12, -0.025)
        & (out["prior_trough8"] >= out["ma20"] * 0.90)
        & (out["prior_trough8"] <= out["ma20"] * 1.06)
        & (close >= out["ma20"] * 0.98)
    )
    recovery = (
        (close > out["ma10"])
        & (out["prev_close"] <= out["prev_ma10"])
        & ((close > out["prior_high3"]) | (out["r3"] > 0))
        & (out["r1"] > 0)
    )
    buy = (market_ok & trend & leadership & pullback & recovery & (out["close_location"] > 0.72)).fillna(False).astype(bool)
    atr_trail = close < (out["prior_peak40"] - 3.0 * out["atr14"])
    structure_break = (close < out["ma20"]) & (out["r3"] < 0)
    long_trend_break = (close < out["ma60"]) | (out["ma60_slope20"] < 0)
    sell = (atr_trail | structure_break | long_trend_break).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.38 * out["r60_rank"].fillna(0.0)
        + 0.30 * out["r20_rank"].fillna(0.0)
        + 0.18 * out["close_location"].fillna(0.0)
        + 0.14 * out["ma60_slope20"].clip(-0.2, 0.2).fillna(0.0)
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
