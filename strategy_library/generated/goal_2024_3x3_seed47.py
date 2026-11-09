"""Low-volatility liquid trend continuation after a quiet MA20 consolidation."""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "goal_2024_3x3_seed47",
    "required_fields": [
        "trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount",
    ],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Selects liquid medium-term uptrends after a quiet consolidation close to a rising 20-day average; a broader-range breakout with volume confirmation is an alternative.",
        "buy_logic": "Require sufficient 20-day traded value, low realized volatility, long trend alignment, recent proximity to a rising MA20, contracting daily range, and a close above prior short-term resistance.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    amount = df["amount"].astype(float)

    ma5 = grouped["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = grouped["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma20_lag5 = grouped["close"].transform(lambda s: s.shift(5).rolling(20, min_periods=15).mean())
    ma60_lag10 = grouped["close"].transform(lambda s: s.shift(10).rolling(60, min_periods=45).mean())
    prior_high5 = grouped["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_peak20 = grouped["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())

    daily_ret = grouped["close"].pct_change()
    vol20 = daily_ret.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=15).std()
    )
    vol60 = daily_ret.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(60, min_periods=45).std()
    )
    range_fraction = (high - low) / close.replace(0, np.nan)
    range10 = range_fraction.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(10, min_periods=8).mean()
    )
    range30 = range_fraction.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(30, min_periods=24).mean()
    )
    amount_ma20 = grouped["amount"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    near_ma20 = ((close / ma20 - 1).abs() <= 0.035).groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(10, min_periods=6).max()
    )
    ret60 = grouped["close"].pct_change(60)
    ret120 = grouped["close"].pct_change(120)

    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma20_lag5"] = ma20_lag5
    out["ma60_lag10"] = ma60_lag10
    out["prior_high5"] = prior_high5
    out["prior_peak20"] = prior_peak20
    out["vol20"] = vol20
    out["vol60"] = vol60
    out["range10"] = range10
    out["range30"] = range30
    out["amount_ma20"] = amount_ma20
    out["near_ma20_recently"] = near_ma20
    out["ret60"] = ret60
    out["ret120"] = ret120
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    liquidity = out["amount_ma20"] >= 30000.0  # CNY thousand = 30 million CNY per day.
    trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma20"] > out["ma20_lag5"])
        & (out["ma60"] > out["ma60_lag10"])
    )
    quiet = (out["vol20"] < out["vol60"] * 0.85) & (out["range10"] < out["range30"] * 0.80)
    resumed = (out["close"] > out["prior_high5"]) & (out["close"] > out["ma5"])
    buy = liquidity & trend & quiet & out["near_ma20_recently"].fillna(False) & resumed
    sell = (out["close"] < out["prior_peak20"] * 0.90) | (out["close"] < out["ma20"] * 0.96)
    out["candidate_priority"] = (
        out["ret120"].fillna(-1) * 0.45
        + out["ret60"].fillna(-1) * 0.40
        + out["close_location"].fillna(0) * 0.10
        - out["vol20"].fillna(0.1) * 1.5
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
