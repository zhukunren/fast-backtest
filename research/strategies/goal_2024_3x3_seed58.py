"""Capitulation-volume absorption and first MA5 reclaim in strong trends."""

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
    "name": "goal_2024_3x3_seed58",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "After a high-volume weak-close selloff in a strong broad market and medium-term trend, contracting volume, a higher low, and first MA5 reclaim can signal that supply has been absorbed.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Strong-trend capitulation absorption using a prior extreme-volume weak-close event, subsequent volume contraction, and first MA5 reclaim; exits use MA20 failure or a trailing 15-session peak drawdown.",
        "buy_logic": "Require broad market strength and a rising 60/120-session trend, a weak-close volume shock in the prior five sessions, then lower selling pressure, a higher low, and a bullish close crossing back over MA5.",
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
    prior_high = by["high"].shift(1).astype(float)
    prior_low = by["low"].shift(1).astype(float)
    ma5 = by["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    prior_ma5 = ma5.groupby(df["stock_code"], sort=False).shift(1)
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(20).rolling(120, min_periods=90).mean())
    prior_peak15 = by["close"].transform(lambda s: s.shift(1).rolling(15, min_periods=10).max())
    ret1 = by["close"].pct_change()
    ret2 = by["close"].pct_change(2)
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    volume_base = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    volume_ratio = volume / volume_base.replace(0, np.nan)
    prior_max_volume5 = by["volume"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    candle_range = (high - low).replace(0, np.nan)
    close_location = (close - low) / candle_range
    selloff_event = (volume_ratio >= 2.0) & (close < open_) & (ret1 <= -0.02) & (close_location < 0.38)
    recent_selloff = (
        selloff_event.groupby(df["stock_code"], sort=False).transform(
            lambda s: s.shift(1).rolling(5, min_periods=1).max()
        )
        > 0
    )
    above20 = (close > ma20).where(ma20.notna())
    breadth_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth_by_date)
    out["prior_close"] = prior_close
    out["prior_high"] = prior_high
    out["prior_low"] = prior_low
    out["ma5"] = ma5
    out["prior_ma5"] = prior_ma5
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["prior_peak15"] = prior_peak15
    out["ret1"] = ret1
    out["ret2"] = ret2
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["volume_ratio"] = volume_ratio
    out["prior_max_volume5"] = prior_max_volume5
    out["selloff_event"] = selloff_event.astype(float)
    out["recent_selloff"] = recent_selloff.astype(float)
    out["breadth20"] = breadth20
    out["close_location"] = close_location
    out["volume_contraction"] = volume / prior_max_volume5.replace(0, np.nan)
    out["ma20_gap"] = close / ma20.replace(0, np.nan) - 1
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    broad = out["breadth20"] > 0.56
    trend = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.015)
        & (out["ma120"] > out["ma120_lag"])
        & (out["ret60"] > 0.08)
    )
    volume_absorbed = (out["recent_selloff"] > 0) & (out["volume_contraction"] < 0.72) & (out["volume_ratio"] < 1.4)
    stopped_falling = (out["low"] > out["prior_low"]) & (out["close"] > out["prior_close"])
    first_reclaim = (
        (out["close"] > out["ma5"])
        & (out["prior_close"] <= out["prior_ma5"])
        & (out["close"] > out["open"])
        & (out["close_location"] > 0.62)
    )
    pullback_area = out["ma20_gap"].between(-0.07, 0.06)
    buy = broad & trend & volume_absorbed & stopped_falling & first_reclaim & pullback_area
    ma20_failure = out["close"] < out["ma20"] * 0.97
    peak_drawdown = out["close"] < out["prior_peak15"] * 0.90
    sell = ma20_failure | peak_drawdown
    out["candidate_priority"] = (
        out["ret60"].clip(-0.2, 0.6).fillna(-1) * 0.28
        + out["ret20"].clip(-0.2, 0.3).fillna(-1) * 0.20
        + out["breadth20"].fillna(0) * 0.18
        + out["close_location"].fillna(0) * 0.14
        + (1.0 - out["volume_contraction"].clip(0, 1)).fillna(0) * 0.10
        + out["volume_ratio"].clip(0, 3).fillna(0) * 0.03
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
