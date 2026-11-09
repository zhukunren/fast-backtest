"""Low-bandwidth trend squeeze release with volume-confirmed breakout."""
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
    "name": "goal_2024_3x3_seed82_volatility_squeeze_release",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "A sustained 20/60/120-session uptrend that compresses into a narrow volatility band may produce a higher-quality continuation when price closes above its prior 20-session high on expanding volume.",
    "alternative": "A shorter compression baseline with a lower volume trigger could enter earlier but may admit more false releases.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    r1 = by_stock["close"].pct_change(1)
    r20 = by_stock["close"].pct_change(20)
    r60 = by_stock["close"].pct_change(60)
    r120 = by_stock["close"].pct_change(120)
    daily_vol = r1.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=15).std()
    )
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    ma120 = by_stock["close"].transform(lambda s: s.rolling(120, min_periods=100).mean())
    ma60_lag20 = ma60.groupby(df["stock_code"], sort=False).shift(20)
    prior_high20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).max().shift(1))
    prior_peak60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=45).max().shift(1))
    prior_close = by_stock["close"].shift(1)
    bb_width20 = 4.0 * daily_vol
    width_baseline60 = bb_width20.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(60, min_periods=45).mean()
    )
    prior_squeeze_ratio = (bb_width20 / width_baseline60.replace(0.0, np.nan)).groupby(
        df["stock_code"], sort=False
    ).shift(1)
    volume_mean20 = by_stock["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    volume_ratio = volume / volume_mean20.replace(0.0, np.nan)
    prev_close_series = by_stock["close"].shift(1)
    true_range = pd.concat(
        [(high - low), (high - prev_close_series).abs(), (low - prev_close_series).abs()], axis=1
    ).max(axis=1)
    atr20 = true_range.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=15).mean()
    )
    day_range = (high - low).where((high - low) > 0.0)
    close_location = (close - low) / day_range
    r60_rank = pd.Series(r60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    breadth_data = pd.DataFrame(
        {"trade_date": df["trade_date"], "above60": (close > ma60).astype(float), "r1": r1}
    )
    breadth = breadth_data.groupby("trade_date", sort=False).agg(
        breadth60=("above60", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth60"] - breadth["breadth60"].shift(5)
    out["r1"] = r1.to_numpy()
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["r120"] = r120.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma120"] = ma120.to_numpy()
    out["ma60_slope20"] = (ma60 / ma60_lag20 - 1.0).to_numpy()
    out["prior_high20"] = prior_high20.to_numpy()
    out["prior_peak60"] = prior_peak60.to_numpy()
    out["prior_close"] = prior_close.to_numpy()
    out["squeeze_ratio"] = prior_squeeze_ratio.to_numpy()
    out["volume_ratio"] = volume_ratio.to_numpy()
    out["atr20"] = atr20.to_numpy()
    out["drawdown60"] = (close / prior_peak60 - 1.0).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["r60_rank"] = r60_rank.to_numpy()
    out["breadth60"] = df["trade_date"].map(breadth["breadth60"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    market_ok = (out["breadth60"] >= 0.50) & (out["breadth_delta5"] > -0.02)
    trend = (
        (close > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60_slope20"] > 0)
        & (out["r60"] > 0.08)
        & (out["r120"] > 0.12)
    )
    leader = (out["r60_rank"] >= 0.90) & (out["r20"] > 0.02)
    squeeze_release = (
        (out["squeeze_ratio"] <= 0.60)
        & (close > out["prior_high20"] * 1.015)
        & (out["volume_ratio"] >= 1.50)
        & (out["close_location"] > 0.75)
        & (close / out["prior_high20"] <= 1.12)
    )
    buy = (market_ok & trend & leader & squeeze_release).fillna(False).astype(bool)
    trend_failure = (close < out["ma20"]) & (out["r20"] < 0)
    structural_failure = (close < out["ma60"]) | (out["ma60_slope20"] < 0)
    atr_peak_trail = close < (out["prior_peak60"] - 3.0 * out["atr20"])
    deep_drawdown = out["drawdown60"] <= -0.20
    sell = (trend_failure | structural_failure | atr_peak_trail | deep_drawdown).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.44 * out["r60_rank"].fillna(0.0)
        + 0.22 * out["squeeze_ratio"].rsub(1.0).clip(-1.0, 1.0).fillna(0.0)
        + 0.18 * out["volume_ratio"].clip(0.0, 3.0).fillna(0.0)
        + 0.10 * out["close_location"].fillna(0.0)
        + 0.06 * out["ma60_slope20"].clip(-0.2, 0.2).fillna(0.0)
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
