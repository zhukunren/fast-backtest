"""Two-session gap-up follow-through within a liquid medium-term trend."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "goal_2024_3x3_seed52_gapfollow",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Requires a prior-session moderate gap-up with a strong close, followed by a higher confirmation close while a liquid stock remains in a rising medium-term trend.",
        "buy_logic": "The prior session's gap and OHLCV are shifted within stock before use. Confirmation occurs at today's close and is executed by the framework on the next available open.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    open_price = df["open"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)
    volume = df["volume"].astype(float)

    prior_close = grouped["close"].shift(1).astype(float)
    ma5 = grouped["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma20_lag5 = grouped["close"].transform(lambda s: s.shift(5).rolling(20, min_periods=15).mean())
    ma60_lag10 = grouped["close"].transform(lambda s: s.shift(10).rolling(60, min_periods=45).mean())
    prior_high5 = grouped["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_peak15 = grouped["close"].transform(lambda s: s.shift(1).rolling(15, min_periods=10).max())
    ret3 = grouped["close"].pct_change(3)
    ret5 = grouped["close"].pct_change(5)
    prior_ret5 = grouped["close"].transform(lambda s: s.pct_change(5).shift(1))
    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)

    above20 = (close > ma20).where(ma20.notna())
    breadth = above20.groupby(df["trade_date"], sort=False).transform("mean")
    pullback_zone = (
        ((close / ma20 - 1).between(-0.07, 0.025))
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.shift(1).rolling(10, min_periods=5).max())
    )

    gap_return = open_price / prior_close.replace(0, np.nan) - 1.0
    intraday_return = close / open_price.replace(0, np.nan) - 1.0
    close_location = (close - low) / (high - low).replace(0, np.nan)
    prior_gap_return = gap_return.groupby(df["stock_code"], sort=False).shift(1)
    prior_close_above_open = (close > open_price).groupby(df["stock_code"], sort=False).shift(1)
    prior_close_location = close_location.groupby(df["stock_code"], sort=False).shift(1)
    prior_gap_setup = (
        prior_gap_return.between(0.005, 0.045) & prior_close_above_open.fillna(False) & (prior_close_location > 0.75)
    )

    volume_ma20_prior = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    volume_ratio = volume / volume_ma20_prior.replace(0, np.nan)
    amount_ma20_prior = grouped["amount"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())

    out["prior_close"] = prior_close
    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma20_lag5"] = ma20_lag5
    out["ma60_lag10"] = ma60_lag10
    out["prior_high5"] = prior_high5
    out["prior_peak15"] = prior_peak15
    out["gap_return"] = gap_return
    out["prior_gap_return"] = prior_gap_return
    out["prior_gap_setup"] = prior_gap_setup
    out["intraday_return"] = intraday_return
    out["close_location"] = close_location
    out["ret3"] = ret3
    out["ret5"] = ret5
    out["prior_ret5"] = prior_ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["breadth"] = breadth
    out["had_pullback"] = pullback_zone
    out["volume_ratio"] = volume_ratio
    out["amount_ma20_prior"] = amount_ma20_prior
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    market_ok = out["breadth"] > 0.57
    liquidity_ok = out["amount_ma20_prior"] >= 30000.0  # CNY thousand = 30 million CNY per day.
    trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma20"] > out["ma20_lag5"])
        & (out["ma60"] > out["ma60_lag10"])
    )
    moderate_gap = out["gap_return"].between(0.005, 0.045)
    strong_intraday = (out["close"] > out["open"]) & (out["intraday_return"] > 0.005) & (out["close_location"] > 0.75)
    resumed = (
        (out["close"] > out["ma5"])
        & (out["close"] > out["prior_high5"])
        & (out["close"] > out["prior_close"])
        & out["prior_gap_setup"].fillna(False)
    )
    buy = (
        market_ok
        & liquidity_ok
        & trend
        & out["had_pullback"].fillna(False)
        & (out["prior_ret5"] < 0.0)
        & moderate_gap
        & strong_intraday
        & (out["volume_ratio"] > 0.8)
        & resumed
    )
    peak_exit = out["close"] < out["prior_peak15"] * 0.90
    trend_failure_exit = out["close"] < out["ma20"] * 0.95
    sell = peak_exit | trend_failure_exit
    out["candidate_priority"] = (
        out["ret60"].fillna(-1) * 0.40
        + out["ret20"].fillna(-1) * 0.30
        + out["intraday_return"].clip(lower=-0.1, upper=0.1).fillna(0) * 0.15
        + out["close_location"].fillna(0) * 0.10
        + out["gap_return"].clip(lower=-0.1, upper=0.1).fillna(0) * 0.05
    )
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        from strategies.api import compute_feature_batch

        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        from strategies.api import compute_signal_batch

        return compute_signal_batch(panel, _signals)
