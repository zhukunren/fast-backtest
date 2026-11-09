"""Breadth-confirmed relative strength with controlled pullback entries."""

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
    "name": "goal_2024_3x3_seed03_breadth_relative_strength",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Select stocks with persistent relative strength and improving participation breadth, entering on orderly pullbacks.",
    "alternative": "A pure breakout rule could replace the pullback condition but may increase false breakouts.",
}


def _make_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    r5 = grouped["close"].pct_change(5)
    r20 = grouped["close"].pct_change(20)
    r60 = grouped["close"].pct_change(60)
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma50 = grouped["close"].transform(lambda s: s.rolling(50, min_periods=50).mean())
    rolling_high20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=10).max())
    vol20 = grouped["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    breadth = pd.DataFrame({"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "ret5": r5})
    market = breadth.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), market_ret5=("ret5", "median")
    )
    market["breadth_change"] = market["breadth20"] - market["breadth20"].shift(5)
    out["r5"] = r5.to_numpy()
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["ma10"] = ma10.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma50"] = ma50.to_numpy()
    out["stretch20"] = (close / ma20 - 1.0).to_numpy()
    out["drawdown20"] = (close / rolling_high20 - 1.0).to_numpy()
    out["vol20"] = vol20.to_numpy()
    out["breadth20"] = df["trade_date"].map(market["breadth20"]).to_numpy()
    out["breadth_change"] = df["trade_date"].map(market["breadth_change"]).to_numpy()
    out["market_ret5"] = df["trade_date"].map(market["market_ret5"]).to_numpy()
    out["rs20"] = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True).to_numpy()
    out["rs60"] = pd.Series(r60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True).to_numpy()
    return out


def _make_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    # Rising participation helps avoid initiating positions during broad market contraction.
    breadth_ok = (out["breadth20"] >= 0.58) & (out["breadth_change"] >= 0.015)
    trend = (close > out["ma50"]) & (out["ma20"] > out["ma50"])
    strength = (out["r20"] > 0.08) & (out["r60"] > 0.18) & (out["rs20"] >= 0.88) & (out["rs60"] >= 0.82)
    # Wait until a shallow retracement has turned back upward before entry.
    rebound = (close >= out["ma10"]) & (close <= out["ma10"] * 1.055) & (out["r5"] > 0.015)
    buy = (breadth_ok & trend & strength & rebound).fillna(False).astype(bool)
    # Take a high-level reversal after an extended run, and exit promptly on MA20 failure.
    overheated_reversal = (out["stretch20"] >= 0.15) & (out["drawdown20"] <= -0.06) & (out["r5"] < 0)
    trend_break = (close < out["ma20"]) | (out["r20"] < -0.03)
    sell = (overheated_reversal | trend_break).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.40 * out["rs20"].fillna(0.0)
        + 0.30 * out["rs60"].fillna(0.0)
        + 0.20 * out["breadth20"].fillna(0.0)
        + 0.10 * out["market_ret5"].clip(-0.1, 0.1).fillna(0.0)
        - 0.05 * out["vol20"].fillna(0.0)
    )
    return buy, sell, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _make_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _make_signals)
