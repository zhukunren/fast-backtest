"""Risk-adjusted smooth-drift selection with a controlled pullback profile."""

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
    "name": "goal_2024_3x3_seed119",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "A rising price path with high directional efficiency and limited recent drawdown may produce more persistent holdings than selecting by raw return alone.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["steady trending markets with rotating leaders"],
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Select smooth positive drift using 20/60 session trend, path efficiency, and drawdown control.",
        "buy_logic": "Buy stocks above rising 20 and 60 day averages with positive medium-term returns, efficient 20 day paths, and controlled recent peak drawdowns.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    ret1 = by["close"].pct_change()
    ret5 = by["close"].pct_change(5)
    ret3 = by["close"].pct_change(3)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma10 = by["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(10).rolling(60, min_periods=45).mean())
    abs_move20 = (
        ret1.abs().groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).sum())
    )
    efficiency20 = ret20.abs() / abs_move20.replace(0, np.nan)
    peak20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).max())
    prior_peak20 = by["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    prior_high10 = by["high"].transform(lambda s: s.shift(1).rolling(10, min_periods=8).max())
    prior_close = by["close"].shift(1).astype(float)
    drawdown20 = close / peak20 - 1.0
    vol20 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).std())
    vol60 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(60, min_periods=45).std())
    vol_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    volume_ratio = df["volume"].astype(float) / vol_mean20.replace(0, np.nan)
    open_gap = df["open"].astype(float) / prior_close - 1.0
    close_location = (close - low) / (high - low).replace(0, np.nan)
    ret20_rank = ret20.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    efficiency_rank = efficiency20.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    out["ret5"] = ret5
    out["ret1"] = ret1
    out["ret3"] = ret3
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ma20"] = ma20
    out["ma10"] = ma10
    out["ma60"] = ma60
    out["ma60_lag"] = ma60_lag
    out["efficiency20"] = efficiency20
    out["drawdown20"] = drawdown20
    out["prior_peak20"] = prior_peak20
    out["prior_high10"] = prior_high10
    out["volume_ratio"] = volume_ratio
    out["open_gap"] = open_gap
    out["vol20"] = vol20
    out["vol60"] = vol60
    out["close_location"] = close_location
    out["ret20_rank"] = ret20_rank
    out["ret60_rank"] = ret60_rank
    out["efficiency_rank"] = efficiency_rank
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (out["close"] > out["ma60"]) & (out["ret60"] > 0.12)
    pullback = (out["ret5"] < -0.035) & (out["ret5"] > -0.14) & (out["ret20"] > -0.10)
    reversal = (out["ret1"] > 0.015) & (out["close"] > out["open"]) & (out["close_location"] > 0.62)
    relative_quality = (out["ret60_rank"] > 0.90) & (out["ret20_rank"] > 0.70) & (out["ret20"] > 0.02)
    participation = out["volume_ratio"].between(0.90, 2.2)
    buy = trend & pullback & reversal & relative_quality & participation & (out["efficiency20"] > 0.20)
    sell = (out["close"] > out["ma10"] * 1.03) | (out["close"] < out["ma20"] * 0.94) | (out["ret3"] < -0.08)
    risk_adjusted_drift = out["ret20"] / (out["vol20"].replace(0, np.nan) * np.sqrt(20.0))
    out["candidate_priority"] = (
        risk_adjusted_drift.fillna(-1.0) * 0.55
        + out["ret60_rank"].fillna(0.0) * 0.25
        + out["efficiency_rank"].fillna(0.0) * 0.20
        + out["ret20_rank"].fillna(0.0) * 0.15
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
