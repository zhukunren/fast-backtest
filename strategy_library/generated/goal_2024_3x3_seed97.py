"""Staircase-trend continuation ranked by return consistency and relative strength."""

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
    "name": "goal_2024_3x3_seed97_staircase_trend_consistency",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "A persistent staircase of higher closes, contained drawdowns, and strong 60-session relative performance may identify trends with fewer failed breakouts; exit when consistency or the medium trend breaks.",
    "alternative": "A looser positive-day ratio could admit earlier leaders but may reduce the smoothness of the trend path.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    daily_return = by_stock["close"].pct_change(1)
    r5 = by_stock["close"].pct_change(5)
    r20 = by_stock["close"].pct_change(20)
    r60 = by_stock["close"].pct_change(60)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=18).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    ma100 = by_stock["close"].transform(lambda s: s.rolling(100, min_periods=80).mean())
    ma20_lag5 = ma20.groupby(df["stock_code"], sort=False).shift(5)
    ma60_lag20 = ma60.groupby(df["stock_code"], sort=False).shift(20)
    up_ratio20 = (
        (daily_return > 0)
        .astype(float)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.rolling(20, min_periods=16).mean())
    )
    down_semivol20 = (
        daily_return.clip(upper=0.0)
        .pow(2)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: np.sqrt(s.rolling(20, min_periods=16).mean()))
    )
    prior_peak20 = by_stock["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())
    prior_peak60 = by_stock["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    r60_rank = pd.Series(r60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    breadth_src = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "r1": daily_return}
    )
    breadth = breadth_src.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    out["r5"] = r5.to_numpy()
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma100"] = ma100.to_numpy()
    out["ma20_slope5"] = (ma20 / ma20_lag5 - 1.0).to_numpy()
    out["ma60_slope20"] = (ma60 / ma60_lag20 - 1.0).to_numpy()
    out["up_ratio20"] = up_ratio20.to_numpy()
    out["down_semivol20"] = down_semivol20.to_numpy()
    out["drawdown20"] = (close / prior_peak20 - 1.0).to_numpy()
    out["drawdown60"] = (close / prior_peak60 - 1.0).to_numpy()
    out["r60_rank"] = r60_rank.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    market_ok = (out["breadth20"] >= 0.48) & (out["breadth_delta5"] > -0.02)
    trend = (
        (close > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma100"])
        & (out["ma20_slope5"] > 0)
        & (out["ma60_slope20"] > 0)
    )
    staircase = (out["up_ratio20"] >= 0.72) & (out["drawdown20"] >= -0.05) & (out["down_semivol20"] < 0.02)
    leadership = (out["r20"] > 0.04) & (out["r60"] > 0.10) & (out["r60_rank"] >= 0.90)
    buy = (market_ok & trend & staircase & leadership).fillna(False).astype(bool)
    consistency_failure = out["up_ratio20"] < 0.45
    medium_break = close < out["ma20"]
    long_break = close < out["ma60"]
    high_drawdown = out["drawdown60"] <= -0.18
    sell = (consistency_failure | medium_break | long_break | high_drawdown).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.42 * out["r60_rank"].fillna(0.0)
        + 0.24 * out["up_ratio20"].fillna(0.0)
        + 0.18 * out["ma60_slope20"].clip(-0.2, 0.2).fillna(0.0)
        + 0.10 * out["drawdown20"].clip(-0.2, 0.0).fillna(-0.2)
        - 0.06 * out["down_semivol20"].fillna(0.0)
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
