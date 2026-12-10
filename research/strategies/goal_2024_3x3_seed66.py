"""Medium-term leaders resume after a low-volume pullback with prior net-flow support."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "goal_2024_3x3_seed66",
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
        "summary": "Medium-term relative leaders are considered after a low-volume pullback near MA20, with positive prior 20-session net-main-fund-flow relative to turnover and a strong same-day MA5 reclaim.",
        "buy_logic": "Use only prior 20 complete sessions for normalized net flow. net_mf_amount is ten-thousand CNY, amount is thousand CNY, so daily ratio is net_mf_amount*10/amount.",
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
    amount_thousand = df["amount"].astype(float)
    net_mf_ten_thousand = df["net_mf_amount"].astype(float)

    prior_close = grouped["close"].shift(1).astype(float)
    ma5 = grouped["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma20_lag5 = grouped["close"].transform(lambda s: s.shift(5).rolling(20, min_periods=15).mean())
    ma60_lag10 = grouped["close"].transform(lambda s: s.shift(10).rolling(60, min_periods=45).mean())
    prior_peak15 = grouped["close"].transform(lambda s: s.shift(1).rolling(15, min_periods=10).max())
    ret5 = grouped["close"].pct_change(5)
    prior_ret5 = grouped["close"].transform(lambda s: s.pct_change(5).shift(1))
    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)

    # The ratio is dimensionless: (ten-thousand CNY * 10) / thousand CNY.
    # Shift before rolling so the decision only uses the preceding 20 complete sessions.
    daily_net_flow_ratio = (net_mf_ten_thousand * 10.0) / amount_thousand.replace(0, np.nan)
    prior_net_flow_ratio20 = daily_net_flow_ratio.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(20, min_periods=20).sum()
    )

    volume_ma20_prior = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    volume_ratio = volume / volume_ma20_prior.replace(0, np.nan)
    prior_volume_ratio5 = volume_ratio.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(5, min_periods=4).mean()
    )
    near_ma20_prior = (
        ((close / ma20 - 1.0).between(-0.07, 0.03))
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.shift(1).rolling(10, min_periods=5).max())
    )

    above20 = (close > ma20).where(ma20.notna())
    breadth = above20.groupby(df["trade_date"], sort=False).transform("mean")
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")

    out["prior_close"] = prior_close
    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma20_lag5"] = ma20_lag5
    out["ma60_lag10"] = ma60_lag10
    out["prior_peak15"] = prior_peak15
    out["ret5"] = ret5
    out["prior_ret5"] = prior_ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret60_rank"] = ret60_rank
    out["prior_net_flow_ratio20"] = prior_net_flow_ratio20
    out["volume_ratio"] = volume_ratio
    out["prior_volume_ratio5"] = prior_volume_ratio5
    out["near_ma20_prior"] = near_ma20_prior
    out["breadth"] = breadth
    out["intraday_return"] = close / open_price.replace(0, np.nan) - 1.0
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    market_ok = out["breadth"] > 0.55
    trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma20"] > out["ma20_lag5"])
        & (out["ma60"] > out["ma60_lag10"])
        & (out["ret60_rank"] > 0.70)
    )
    pullback = (out["near_ma20_prior"] > 0.0) & (out["prior_ret5"] < 0.0)
    contraction = out["prior_volume_ratio5"] < 0.85
    flow_support = out["prior_net_flow_ratio20"] > 0.0
    strong_reclaim = (
        (out["close"] > out["ma5"])
        & (out["close"] > out["open"])
        & (out["intraday_return"] > 0.005)
        & (out["close_location"] > 0.75)
    )
    buy = market_ok & trend & pullback & contraction & flow_support & strong_reclaim
    peak_exit = out["close"] < out["prior_peak15"] * 0.90
    trend_failure_exit = out["close"] < out["ma20"] * 0.95
    sell = peak_exit | trend_failure_exit
    out["candidate_priority"] = (
        out["ret60"].fillna(-1) * 0.45
        + out["ret20"].fillna(-1) * 0.25
        + out["prior_net_flow_ratio20"].clip(lower=-1, upper=1).fillna(0) * 0.15
        + out["close_location"].fillna(0) * 0.10
        + out["intraday_return"].clip(lower=-0.1, upper=0.1).fillna(0) * 0.05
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
