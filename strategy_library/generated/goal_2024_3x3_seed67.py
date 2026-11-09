"""Gap-reclaim pullbacks filtered by trend efficiency and realized volatility."""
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
    "name": "goal_2024_3x3_seed67_gap_pullback_efficiency",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "A moderate upward gap that survives an intraday pullback in an efficient, lower-volatility rising trend may combine reliable entries with occasional large continuations.",
    "alternative": "A close-confirmed gap-day breakout without an intraday pullback could retain stronger momentum but enter at a more extended price.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    open_price = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    close = pd.to_numeric(df["close"], errors="coerce")
    daily_return = by_stock["close"].pct_change(1)
    prev_close = by_stock["close"].shift(1)
    gap_return = open_price / prev_close - 1.0
    r5 = by_stock["close"].pct_change(5)
    r20 = by_stock["close"].pct_change(20)
    r60 = by_stock["close"].pct_change(60)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    vol40 = daily_return.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(40, min_periods=30).std()
    )
    abs_path60 = daily_return.abs().groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(60, min_periods=50).sum()
    )
    efficiency60 = r60 / abs_path60
    prev_close_series = by_stock["close"].shift(1)
    true_range = pd.concat(
        [(high - low), (high - prev_close_series).abs(), (low - prev_close_series).abs()], axis=1
    ).max(axis=1)
    atr20_pct = (
        true_range.groupby(df["stock_code"], sort=False).transform(
            lambda s: s.rolling(20, min_periods=15).mean()
        )
        / close
    )
    prior_peak20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=15).max().shift(1))
    prior_high = by_stock["high"].shift(1)
    day_range = (high - low).where((high - low) > 0)
    close_location = (close - low) / day_range
    r20_rank = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    breadth_frame = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "r1": daily_return}
    )
    breadth = breadth_frame.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    out["close_price"] = close.to_numpy()
    out["open_price"] = open_price.to_numpy()
    out["low_price"] = low.to_numpy()
    out["prev_close"] = prev_close.to_numpy()
    out["prior_high"] = prior_high.to_numpy()
    out["gap_return"] = gap_return.to_numpy()
    out["r1"] = daily_return.to_numpy()
    out["r5"] = r5.to_numpy()
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["efficiency60"] = efficiency60.to_numpy()
    out["vol40"] = vol40.to_numpy()
    out["atr20_pct"] = atr20_pct.to_numpy()
    out["drawdown20"] = (close / prior_peak20 - 1.0).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = out["close_price"]
    trend = (close > out["ma20"]) & (out["ma20"] > out["ma60"]) & (out["r60"] > 0.10)
    efficiency_filter = (out["efficiency60"] > 0.25) & (out["vol40"] < 0.05) & (out["atr20_pct"] < 0.06)
    breadth_ok = (out["breadth20"] >= 0.50) & (out["breadth_delta5"] > -0.02)
    gap_pullback = (
        out["gap_return"].between(0.01, 0.07)
        & (out["low_price"] <= out["open_price"] * 1.015)
        & (close > out["prev_close"] * 1.02)
        & (close > out["prior_high"])
        & (close <= out["open_price"] * 1.08)
        & (close >= out["ma20"] * 0.98)
        & (out["close_location"] > 0.70)
    )
    buy = (trend & efficiency_filter & breadth_ok & gap_pullback).fillna(False).astype(bool)
    trend_failure = (close < out["ma20"]) & (out["r5"] < 0)
    long_trend_failure = close < out["ma60"]
    high_drawdown = out["drawdown20"] <= -0.14
    sell = (trend_failure | long_trend_failure | high_drawdown).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.38 * out["r20_rank"].fillna(0.0)
        + 0.22 * out["efficiency60"].clip(0.0, 1.0).fillna(0.0)
        + 0.18 * out["breadth20"].fillna(0.0)
        + 0.12 * out["gap_return"].clip(0.0, 0.08).fillna(0.0)
        + 0.10 * out["close_location"].fillna(0.0)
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
