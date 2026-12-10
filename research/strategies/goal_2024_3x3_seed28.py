"""Market breadth and pullback continuation confirmed by five-day net fund flow."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "goal_2024_3x3_seed28",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
    ],
    "price_columns": ["amount", "net_mf_amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A broad-market breadth and trend-pullback continuation rule with five-day normalized net-main-fund-flow confirmation; price-volume-only confirmation is an alternative.",
        "buy_logic": "Require broad breadth, a rising medium-term price trend, a recent pullback and five-day breakout, plus positive trailing five-day net_mf_amount/amount flow. net_mf_amount is in ten-thousand CNY and amount in thousand CNY, so the ratio converts net_mf_amount by multiplying by 10.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    amount_thousand = df["amount"].astype(float)
    net_mf_ten_thousand = df["net_mf_amount"].astype(float)

    ma5 = grouped["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    prior_high5 = grouped["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_peak15 = grouped["close"].transform(lambda s: s.shift(1).rolling(15, min_periods=10).max())
    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)

    above20 = (close > ma20).where(ma20.notna())
    breadth = above20.groupby(df["trade_date"], sort=False).transform("mean")
    pullback = (
        ((close / ma20 - 1).between(-0.06, 0.035))
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.shift(1).rolling(8, min_periods=3).max())
    )

    # Unit conversion: 10k CNY / k CNY = multiply the numerator by 10.
    # The normalized ratio is dimensionless; its trailing five-day sum is a relative net-flow measure.
    net_flow_ratio = (net_mf_ten_thousand * 10.0) / amount_thousand.replace(0, np.nan)
    net_flow_ratio_5 = net_flow_ratio.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(5, min_periods=5).sum()
    )
    net_flow_positive_days5 = (
        (net_flow_ratio > 0)
        .astype(float)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.rolling(5, min_periods=5).sum())
    )
    volume_ma20 = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    volume_ratio = df["volume"].astype(float) / volume_ma20.replace(0, np.nan)

    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["prior_high5"] = prior_high5
    out["prior_peak15"] = prior_peak15
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["breadth"] = breadth
    out["had_pullback"] = pullback
    out["net_flow_ratio"] = net_flow_ratio
    out["net_flow_ratio_5"] = net_flow_ratio_5
    out["net_flow_positive_days5"] = net_flow_positive_days5
    out["volume_ratio"] = volume_ratio
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    market_ok = out["breadth"] > 0.58
    trend = (out["close"] > out["ma20"]) & (out["ma20"] > out["ma60"]) & (out["close"] > out["ma5"])
    rebound = (out["close"] > out["prior_high5"]) & (out["ret20"] > 0.04)
    price_quality = (out["close_location"] > 0.75) & out["volume_ratio"].between(1.0, 3.5)
    net_flow_confirm = (out["net_flow_ratio_5"] > 0.0) & (out["net_flow_positive_days5"] >= 3.0)
    buy = market_ok & trend & out["had_pullback"].fillna(False) & rebound & price_quality & net_flow_confirm
    peak_drawdown_exit = out["close"] < out["prior_peak15"] * 0.90
    sell = peak_drawdown_exit | (out["close"] < out["ma20"] * 0.97)
    out["candidate_priority"] = (
        out["ret60"].fillna(-1) * 0.50
        + out["ret20"].fillna(-1) * 0.35
        + out["close_location"].fillna(0) * 0.10
        + out["net_flow_ratio_5"].clip(lower=-1, upper=1).fillna(0) * 0.03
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
