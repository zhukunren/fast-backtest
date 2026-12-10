"""Lower-wick absorption reversal during broad, medium-term uptrends."""

from __future__ import annotations

import numpy as np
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
    "name": "goal_2024_3x3_seed51",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "A long lower shadow that closes above the open after a multi-session pullback may reflect absorption and recovery when both broad participation and the stock's medium-term trend remain strong.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Breadth and medium-trend gated lower-wick absorption after a short pullback, with ATR-band and trend-failure exits; a simpler alternative is a close-location-only reversal.",
        "buy_logic": "Require a rising 60/120-session trend, healthy cross-sectional breadth, a short prior pullback, and a bullish long-lower-wick day closing near its high.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    open_ = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(20).rolling(120, min_periods=90).mean())
    ret1 = by["close"].pct_change()
    ret3 = by["close"].pct_change(3)
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    prior_ret3 = ret3.groupby(df["stock_code"], sort=False).shift(1)
    prior_ret5 = ret5.groupby(df["stock_code"], sort=False).shift(1)
    prior_high10 = by["high"].transform(lambda s: s.shift(1).rolling(10, min_periods=8).max())
    prior_low10 = by["low"].transform(lambda s: s.shift(1).rolling(10, min_periods=8).min())
    true_range = pd.concat([(high - low), (high - prior_close).abs(), (low - prior_close).abs()], axis=1).max(axis=1)
    atr14 = true_range.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(14, min_periods=10).mean())
    vol_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    above20 = (close > ma20).where(ma20.notna())
    breadth20_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth20_by_date)
    candle_range = (high - low).replace(0, np.nan)
    lower_wick = (pd.concat([open_, close], axis=1).min(axis=1) - low) / candle_range
    upper_wick = (high - pd.concat([open_, close], axis=1).max(axis=1)) / candle_range
    out["prior_close"] = prior_close
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["ret3"] = ret3
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["prior_ret3"] = prior_ret3
    out["prior_ret5"] = prior_ret5
    out["prior_high10"] = prior_high10
    out["prior_low10"] = prior_low10
    out["atr14"] = atr14
    out["volume_ratio"] = volume / vol_mean.replace(0, np.nan)
    out["breadth20"] = breadth20
    out["lower_wick_ratio"] = lower_wick
    out["upper_wick_ratio"] = upper_wick
    out["close_location"] = (close - low) / candle_range
    out["body_return"] = close / open_.replace(0, np.nan) - 1
    out["ma20_gap"] = close / ma20.replace(0, np.nan) - 1
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    broad = out["breadth20"] > 0.54
    trend = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.015)
        & (out["ma120"] > out["ma120_lag"])
        & (out["ret60"] > 0.08)
    )
    prior_pullback = (out["prior_ret3"] < -0.015) | (
        (out["prior_ret5"] < -0.025) & (out["prior_low10"] < out["ma20"] * 1.025)
    )
    support_area = out["ma20_gap"].between(-0.065, 0.055) & (out["close"] > out["ma60"] * 0.97)
    absorption = (
        (out["close"] > out["open"])
        & (out["body_return"] > 0.003)
        & (out["lower_wick_ratio"] > 0.42)
        & (out["upper_wick_ratio"] < 0.24)
        & (out["close_location"] > 0.68)
    )
    volume_check = out["volume_ratio"].between(0.6, 3.2)
    buy = broad & trend & prior_pullback & support_area & absorption & volume_check
    # A causal ATR distance below the moving trend band acts as a price-based failure stop.
    atr_stop = out["close"] < out["ma20"] - 1.35 * out["atr14"]
    trend_stop = (out["close"] < out["ma60"]) & (out["ret20"] < -0.025)
    sell = atr_stop | trend_stop
    out["candidate_priority"] = (
        out["ret60"].clip(-0.2, 0.6).fillna(-1) * 0.30
        + out["ret20"].clip(-0.2, 0.3).fillna(-1) * 0.22
        + out["breadth20"].fillna(0) * 0.17
        + out["close_location"].fillna(0) * 0.16
        + out["lower_wick_ratio"].clip(0, 0.8).fillna(0) * 0.10
        - (out["volume_ratio"].clip(0, 5).fillna(1) - 1).abs() * 0.01
    )
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
