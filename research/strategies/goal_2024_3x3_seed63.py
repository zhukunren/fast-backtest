"""Volume and range contraction before a moderate-gap trend continuation."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "goal_2024_3x3_seed63",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Looks for a medium-term uptrend that pauses with contracting turnover and daily range, then resumes through a mild positive gap and strong close; a close-only consolidation breakout is an alternative.",
        "buy_logic": "Use shifted stock-local volume and range compression, a recent MA20-area pullback, a moderate gap, current volume expansion, and full-panel breadth confirmation.",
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

    daily_ret = grouped["close"].pct_change()
    vol5_prior = daily_ret.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(5, min_periods=4).std()
    )
    vol20_prior = daily_ret.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(20, min_periods=15).std()
    )
    range_fraction = (high - low) / prior_close.replace(0, np.nan)
    range5_prior = range_fraction.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(5, min_periods=4).mean()
    )
    range20_prior = range_fraction.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(20, min_periods=15).mean()
    )

    volume_ma20_prior = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    current_volume_ratio = volume / volume_ma20_prior.replace(0, np.nan)
    historical_volume_ratio = volume / volume_ma20_prior.replace(0, np.nan)
    volume_compression5_prior = historical_volume_ratio.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(5, min_periods=4).mean()
    )

    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)
    prior_ret5 = grouped["close"].transform(lambda s: s.pct_change(5).shift(1))
    above20 = (close > ma20).where(ma20.notna())
    breadth = above20.groupby(df["trade_date"], sort=False).transform("mean")
    near_ma20_prior = (
        ((close / ma20 - 1.0).between(-0.04, 0.04))
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.shift(1).rolling(10, min_periods=5).max())
    )

    out["prior_close"] = prior_close
    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma20_lag5"] = ma20_lag5
    out["ma60_lag10"] = ma60_lag10
    out["prior_high5"] = prior_high5
    out["prior_peak15"] = prior_peak15
    out["gap_return"] = open_price / prior_close.replace(0, np.nan) - 1.0
    out["intraday_return"] = close / open_price.replace(0, np.nan) - 1.0
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["vol5_prior"] = vol5_prior
    out["vol20_prior"] = vol20_prior
    out["volatility_compression"] = vol5_prior / vol20_prior.replace(0, np.nan)
    out["range_compression"] = range5_prior / range20_prior.replace(0, np.nan)
    out["volume_ratio"] = current_volume_ratio
    out["volume_compression5_prior"] = volume_compression5_prior
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["prior_ret5"] = prior_ret5
    out["breadth"] = breadth
    out["near_ma20_prior"] = near_ma20_prior
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    market_ok = out["breadth"] > 0.55
    trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma20"] > out["ma20_lag5"])
        & (out["ma60"] > out["ma60_lag10"])
    )
    contraction = (
        (out["volume_compression5_prior"] < 0.90)
        & (out["volatility_compression"] < 0.90)
        & (out["range_compression"] < 0.90)
    )
    moderate_gap = out["gap_return"].between(0.003, 0.04)
    strong_close = (out["close"] > out["open"]) & (out["intraday_return"] > 0.005) & (out["close_location"] > 0.75)
    resumed = (out["close"] > out["ma5"]) & (out["close"] > out["prior_high5"])
    buy = (
        market_ok
        & trend
        & contraction
        & (out["near_ma20_prior"].fillna(False))
        & (out["prior_ret5"] < 0.01)
        & moderate_gap
        & strong_close
        & (out["volume_ratio"] > 1.05)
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
        - out["volatility_compression"].clip(lower=0, upper=2).fillna(1) * 0.02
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
