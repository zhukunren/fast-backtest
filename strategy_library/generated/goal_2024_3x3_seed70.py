"""Slow trend persistence and volatility-adjusted cross-sectional leadership."""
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
    "name": "goal_2024_3x3_seed70_slow_trend_risk_adjusted_momentum",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Persistent 20/60/120-session uptrends with high volatility-adjusted momentum and stable liquidity may identify durable leaders; exits respond to staged trend failure and peak drawdown.",
    "alternative": "A faster 20/60-session trend structure could improve responsiveness but reduce persistence and increase turnover.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    amount = pd.to_numeric(df["amount"], errors="coerce")
    daily_return = by_stock["close"].pct_change(1)
    r20 = by_stock["close"].pct_change(20)
    r60 = by_stock["close"].pct_change(60)
    r120 = by_stock["close"].pct_change(120)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    ma120 = by_stock["close"].transform(lambda s: s.rolling(120, min_periods=100).mean())
    ma20_lag10 = ma20.groupby(df["stock_code"], sort=False).shift(10)
    ma60_lag20 = ma60.groupby(df["stock_code"], sort=False).shift(20)
    ma120_lag20 = ma120.groupby(df["stock_code"], sort=False).shift(20)
    vol20 = daily_return.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=15).std()
    )
    vol60 = daily_return.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(60, min_periods=45).std()
    )
    risk_momentum20 = r20 / (vol20 * np.sqrt(20)).replace(0.0, np.nan)
    risk_momentum60 = r60 / (vol60 * np.sqrt(60)).replace(0.0, np.nan)
    amount_mean60 = by_stock["amount"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).mean())
    amount_mean20 = by_stock["amount"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    amount_std20 = by_stock["amount"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).std())
    amount_cv20 = amount_std20 / amount_mean20.replace(0.0, np.nan)
    prior_peak60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=45).max().shift(1))
    breadth_data = pd.DataFrame(
        {"trade_date": df["trade_date"], "above60": (close > ma60).astype(float), "r1": daily_return}
    )
    breadth = breadth_data.groupby("trade_date", sort=False).agg(
        breadth60=("above60", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta10"] = breadth["breadth60"] - breadth["breadth60"].shift(10)
    risk20_rank = pd.Series(risk_momentum20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    risk60_rank = pd.Series(risk_momentum60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    r120_rank = pd.Series(r120, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["r120"] = r120.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma120"] = ma120.to_numpy()
    out["ma20_slope10"] = (ma20 / ma20_lag10 - 1.0).to_numpy()
    out["ma60_slope20"] = (ma60 / ma60_lag20 - 1.0).to_numpy()
    out["ma120_slope20"] = (ma120 / ma120_lag20 - 1.0).to_numpy()
    out["risk_momentum20"] = risk_momentum20.to_numpy()
    out["risk_momentum60"] = risk_momentum60.to_numpy()
    out["risk20_rank"] = risk20_rank.to_numpy()
    out["risk60_rank"] = risk60_rank.to_numpy()
    out["r120_rank"] = r120_rank.to_numpy()
    out["amount_mean60"] = amount_mean60.to_numpy()
    out["amount_cv20"] = amount_cv20.to_numpy()
    out["drawdown60"] = (close / prior_peak60 - 1.0).to_numpy()
    out["breadth60"] = df["trade_date"].map(breadth["breadth60"]).to_numpy()
    out["breadth_delta10"] = df["trade_date"].map(breadth["breadth_delta10"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    market_regime = (out["breadth60"] >= 0.48) & (out["breadth_delta10"] > -0.03)
    slow_trend = (
        (close > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma20_slope10"] > 0)
        & (out["ma60_slope20"] > 0)
        & (out["ma120_slope20"] > -0.005)
    )
    momentum = (
        (out["r20"] > 0.02)
        & (out["r60"] > 0.08)
        & (out["r120"] > 0.15)
        & (out["risk20_rank"] >= 0.72)
        & (out["risk60_rank"] >= 0.72)
        & (out["r120_rank"] >= 0.70)
    )
    liquidity = (out["amount_mean60"] >= 20000.0) & (out["amount_cv20"] < 1.8)
    buy = (market_regime & slow_trend & momentum & liquidity).fillna(False).astype(bool)
    early_trend_failure = (close < out["ma20"]) & (out["r20"] < 0)
    structural_failure = (close < out["ma60"]) | (out["ma60_slope20"] < 0)
    long_trend_failure = (close < out["ma120"]) & (out["r120"] < 0)
    drawdown_exit = out["drawdown60"] <= -0.20
    sell = (early_trend_failure | structural_failure | long_trend_failure | drawdown_exit).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.36 * out["risk60_rank"].fillna(0.0)
        + 0.28 * out["risk20_rank"].fillna(0.0)
        + 0.22 * out["r120_rank"].fillna(0.0)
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
