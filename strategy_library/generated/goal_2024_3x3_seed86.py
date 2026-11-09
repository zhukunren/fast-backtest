"""Cross-sectional trend acceleration and risk-adjusted momentum persistence."""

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
    "name": "goal_2024_3x3_seed86",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "Stocks with persistent positive 20/60/120-session trends and a fresh acceleration in 20-session momentum, ranked by volatility-adjusted relative strength, can continue without relying on breakout or gap events.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A single-family cross-sectional momentum-persistence strategy buys fresh trend acceleration among positive multi-horizon leaders; a slower alternative is raw 120-session return ranking.",
        "buy_logic": "Require a rising 20/60/120-session trend, positive and accelerating 5/20/60-session returns, strong 60-session return per unit of realized volatility, and adequate but not extreme volume.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma30 = by["close"].transform(lambda s: s.rolling(30, min_periods=24).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma20_lag = by["close"].transform(lambda s: s.shift(5).rolling(20, min_periods=16).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(30).rolling(120, min_periods=90).mean())
    ret1 = by["close"].pct_change()
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    ret120 = by["close"].pct_change(120)
    ret20_lag5 = ret20.groupby(df["stock_code"], sort=False).shift(5)
    vol20 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).std())
    vol40 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(40, min_periods=32).std())
    abs_path60 = (
        close.groupby(df["stock_code"], sort=False)
        .diff()
        .abs()
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.rolling(60, min_periods=45).sum())
    )
    eff60 = abs(close - by["close"].shift(60)) / abs_path60.replace(0, np.nan)
    risk_adjusted_momentum = ret60 / (vol40 * np.sqrt(40)).replace(0, np.nan)
    volume_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    above20 = (close > ma20).where(ma20.notna())
    breadth_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth_by_date)
    rs_rank = risk_adjusted_momentum.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    acceleration_rank = (ret20 - ret20_lag5).groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    peak60_prior = by["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    out["prior_close"] = prior_close
    out["ma20"] = ma20
    out["ma30"] = ma30
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma20_lag"] = ma20_lag
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret120"] = ret120
    out["ret20_lag5"] = ret20_lag5
    out["vol20"] = vol20
    out["vol40"] = vol40
    out["eff60"] = eff60
    out["risk_adjusted_momentum"] = risk_adjusted_momentum
    out["rs_rank"] = rs_rank
    out["acceleration_rank"] = acceleration_rank
    out["breadth20"] = breadth20
    out["volume_ratio"] = volume / volume_mean20.replace(0, np.nan)
    out["peak60_prior"] = peak60_prior
    out["close_location"] = (close - low) / (pd.to_numeric(df["high"], errors="coerce") - low).replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend_stack = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma20"] > out["ma20_lag"] * 1.005)
        & (out["ma60"] > out["ma60_lag"] * 1.015)
        & (out["ma120"] > out["ma120_lag"])
    )
    positive_persistence = (
        (out["ret5"] > 0.015) & (out["ret20"] > 0.06) & (out["ret60"] > 0.15) & (out["ret120"] > 0.20)
    )
    acceleration = ((out["ret20"] - out["ret20_lag5"]) > 0.025) & (out["acceleration_rank"] > 0.75)
    relative_leadership = (out["rs_rank"] > 0.80) & (out["risk_adjusted_momentum"] > 0.45) & (out["eff60"] > 0.25)
    market_support = out["breadth20"] > 0.53
    participation = out["volume_ratio"].between(0.7, 2.8) & (out["vol20"] < 0.06)
    buy = trend_stack & positive_persistence & acceleration & relative_leadership & market_support & participation
    sell = (
        (out["close"] < out["ma30"])
        | ((out["close"] < out["ma60"]) & (out["ret20"] < 0))
        | (out["close"] < out["peak60_prior"] * 0.85)
    )
    out["candidate_priority"] = (
        out["rs_rank"].fillna(0) * 0.34
        + out["acceleration_rank"].fillna(0) * 0.26
        + out["risk_adjusted_momentum"].clip(-1, 2).fillna(-1) * 0.18
        + out["eff60"].clip(0, 1).fillna(0) * 0.12
        + out["breadth20"].fillna(0) * 0.10
        - out["vol20"].clip(upper=0.1).fillna(0.1) * 0.25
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
