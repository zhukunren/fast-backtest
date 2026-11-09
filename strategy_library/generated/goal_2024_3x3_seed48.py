"""Two-family 3x3 strategy: trend-group first five-day breakout and short-term MA5 reclaim."""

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
    "name": "goal_2024_3x3_seed48",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "Combine frequent short-term oversold recoveries in intermediate uptrends with sparse high-strength five-day breakouts during broad risk-on regimes; ordered TopN priorities favor the recovery family while retaining a few breakout tail opportunities.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A priority-ordered blend of MA5 reclaim rebounds and strong-breadth five-day breakout continuation; an alternative is either family alone.",
        "buy_logic": "Reclaim group requires a two-to-five-session oversold pullback in a rising 60/120-session trend and the first close back above MA5. Breakout group requires strong breadth and the first close above the prior five-session high.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    open_ = df["open"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    prior_close = by["close"].shift(1).astype(float)
    prior_high = by["high"].shift(1).astype(float)
    ma5 = by["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    prior_ma5 = ma5.groupby(df["stock_code"], sort=False).shift(1)
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(20).rolling(120, min_periods=90).mean())
    high5 = by["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_high5 = by["high"].transform(lambda s: s.shift(2).rolling(5, min_periods=4).max())
    low5 = by["low"].transform(lambda s: s.rolling(5, min_periods=4).min())
    ret2 = by["close"].pct_change(2)
    ret3 = by["close"].pct_change(3)
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    vol20 = ret2.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).std())
    volume_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    above20 = (close > ma20).where(ma20.notna())
    above60 = (close > ma60).where(ma60.notna())
    breadth20 = above20.groupby(df["trade_date"], sort=False).transform("mean")
    breadth60 = above60.groupby(df["trade_date"], sort=False).transform("mean")
    rs_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    out["prior_close"] = prior_close
    out["prior_high"] = prior_high
    out["ma5"] = ma5
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["prior_ma5"] = prior_ma5
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["high5"] = high5
    out["prior_high5"] = prior_high5
    out["low5"] = low5
    out["ret2"] = ret2
    out["ret3"] = ret3
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["vol20"] = vol20
    out["volume_ratio"] = volume / volume_mean.replace(0, np.nan)
    out["breadth20"] = breadth20
    out["breadth60"] = breadth60
    out["rs_rank"] = rs_rank
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["ma5_gap"] = close / ma5.replace(0, np.nan) - 1
    out["ma20_gap"] = close / ma20.replace(0, np.nan) - 1
    out["close_vs_ma20"] = close / ma20.replace(0, np.nan) - 1
    out["open_return"] = close / open_.replace(0, np.nan) - 1
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    intermediate_trend = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.01)
        & (out["ma120"] > out["ma120_lag"] * 0.995)
    )
    broad_strength = (out["breadth20"] > 0.52) & (out["breadth60"] > 0.44)

    reclaim_family = (
        intermediate_trend
        & (out["ret2"] < -0.012)
        & (out["ret5"] < -0.02)
        & (out["low5"] < out["ma20"] * 1.02)
        & (out["close"] > out["ma5"])
        & (out["prior_close"] <= out["prior_ma5"])
        & (out["close"] > out["prior_high"])
        & (out["close_location"] > 0.68)
        & out["volume_ratio"].between(0.55, 2.8)
    )
    breakout_family = (
        broad_strength
        & intermediate_trend
        & (out["close"] > out["high5"])
        & (out["prior_close"] <= out["prior_high5"])
        & (out["ret60"] > 0.18)
        & (out["rs_rank"] > 0.80)
        & (out["close_location"] > 0.76)
        & out["volume_ratio"].between(1.1, 3.6)
    )
    buy = reclaim_family | breakout_family
    # Price-only stop and intermediate trend break preserve causality and avoid hidden account state.
    sell = (out["close"] < out["ma20"] * 0.95) | ((out["close"] < out["ma60"]) & (out["ret20"] < -0.035))

    reclaim_priority = (
        2.35
        + out["close_location"].fillna(0) * 0.22
        + out["ret20"].clip(-0.2, 0.3).fillna(-1) * 0.18
        + out["breadth20"].fillna(0) * 0.12
        - out["vol20"].clip(upper=0.15).fillna(0.15) * 0.3
    )
    breakout_priority = (
        2.05
        + out["rs_rank"].fillna(0) * 0.40
        + out["ret60"].clip(-0.2, 0.8).fillna(-1) * 0.20
        + out["close_location"].fillna(0) * 0.12
        + out["volume_ratio"].clip(upper=3.6).fillna(0) * 0.025
    )
    out["candidate_priority"] = np.where(reclaim_family, reclaim_priority, breakout_priority)
    out["signal_family"] = np.where(reclaim_family, 1.0, np.where(breakout_family, 2.0, 0.0))
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
