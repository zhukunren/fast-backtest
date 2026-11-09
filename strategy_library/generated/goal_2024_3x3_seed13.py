"""Flow acceleration and trend continuation hypothesis."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "goal_2024_3x3_seed13_flow_acceleration",
    "hypothesis": "Persistent positive net active money flow relative to traded value may confirm continuation in an established uptrend.",
    "universe_assumption": {"source": "runtime"},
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
        "summary": "Trend continuation confirmed by persistent net active flow scaled to traded amount; a price-only momentum rule is an alternative.",
        "buy_logic": "Require positive multi-day flow, improving flow participation, a medium-term uptrend, and a close near the recent high.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    # net_mf_amount is CNY ten-thousands; amount is CNY thousands.
    amount_cny_10k = df["amount"].astype(float) / 10.0
    flow = df["net_mf_amount"].astype(float)
    flow_ratio = flow / amount_cny_10k.replace(0.0, np.nan)
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma5 = grouped["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)
    flow_ratio_3 = flow_ratio.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(3, min_periods=3).mean()
    )
    flow_ratio_5 = flow_ratio.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(5, min_periods=4).mean()
    )
    flow_ratio_10 = flow_ratio.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(10, min_periods=8).mean()
    )
    flow_positive_count = flow.groupby(df["stock_code"], sort=False).transform(
        lambda s: (s > 0).rolling(5, min_periods=4).sum()
    )
    flow_positive_count_10 = flow.groupby(df["stock_code"], sort=False).transform(
        lambda s: (s > 0).rolling(10, min_periods=8).sum()
    )
    high20 = grouped["high"].transform(lambda s: s.rolling(20, min_periods=15).max())
    high10_prev = grouped["high"].transform(lambda s: s.shift(1).rolling(10, min_periods=8).max())
    location = (close - low) / (high - low).replace(0.0, np.nan)
    out["ma10"] = ma10
    out["ma5"] = ma5
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["flow_ratio_3"] = flow_ratio_3
    out["flow_ratio_5"] = flow_ratio_5
    out["flow_ratio_10"] = flow_ratio_10
    out["flow_positive_count"] = flow_positive_count
    out["flow_positive_count_10"] = flow_positive_count_10
    out["high20"] = high20
    out["high10_prev"] = high10_prev
    out["close_location"] = location
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (out["close"] > out["ma20"]) & (out["ma20"] > out["ma60"])
    flow_confirm = (out["flow_ratio_5"] > 0.005) & (out["flow_ratio_10"] > 0.0) & (out["flow_positive_count_10"] >= 6)
    pullback_reclaim = (out["close"] > out["ma5"]) & (out["close"] > out["high10_prev"] * 0.96)
    buy = (
        trend
        & flow_confirm
        & pullback_reclaim
        & (out["ret20"] > 0.08)
        & (out["ret60"] > 0.15)
        & (out["close_location"] > 0.5)
    )
    sell = (out["close"] < out["ma20"] * 0.98) | ((out["flow_ratio_10"] < -0.015) & (out["close"] < out["ma10"]))
    out["candidate_priority"] = (
        out["ret20"].fillna(-1.0) * 0.45
        + out["ret60"].fillna(-1.0) * 0.25
        + out["flow_ratio_5"].clip(-0.2, 0.2).fillna(-0.2) * 1.5
        + out["close_location"].fillna(0.0) * 0.1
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
