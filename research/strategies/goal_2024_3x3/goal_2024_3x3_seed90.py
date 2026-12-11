"""Gap-down exhaustion reversal inside established leaders during soft breadth."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "goal_2024_3x3_seed90",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A short-horizon overreaction rebound setup for established medium-term leaders, using a negative opening gap and strong intraday recovery instead of positive-gap continuation.",
        "buy_logic": "During soft but non-collapsed breadth, buy a leader after prior selling pressure when a moderate gap-down is strongly rejected intraday and the close returns above its short moving average.",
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
    prior_close = grouped["close"].shift(1).astype(float)

    ma5 = grouped["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma60_lag10 = grouped["close"].transform(lambda s: s.shift(10).rolling(60, min_periods=45).mean())
    prior_low5 = grouped["low"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).min())
    prior_peak15 = grouped["close"].transform(lambda s: s.shift(1).rolling(15, min_periods=10).max())
    prior_trough15 = grouped["close"].transform(lambda s: s.shift(1).rolling(15, min_periods=10).min())
    ret1 = grouped["close"].pct_change()
    ret3 = grouped["close"].pct_change(3)
    prior_ret3 = grouped["close"].transform(lambda s: s.pct_change(3).shift(1))
    ret5 = grouped["close"].pct_change(5)
    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)
    prior_red_days3 = (
        (close < open_price)
        .astype(float)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.shift(1).rolling(3, min_periods=3).sum())
    )

    above20 = (close > ma20).where(ma20.notna())
    breadth = above20.groupby(df["trade_date"], sort=False).transform("mean")
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    volume_ma20_prior = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    volume_ratio = volume / volume_ma20_prior.replace(0, np.nan)

    out["prior_close"] = prior_close
    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma60_lag10"] = ma60_lag10
    out["prior_low5"] = prior_low5
    out["prior_peak15"] = prior_peak15
    out["prior_trough15"] = prior_trough15
    out["ret1"] = ret1
    out["ret3"] = ret3
    out["prior_ret3"] = prior_ret3
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["prior_red_days3"] = prior_red_days3
    out["breadth"] = breadth
    out["ret60_rank"] = ret60_rank
    out["gap_return"] = open_price / prior_close.replace(0, np.nan) - 1.0
    out["intraday_return"] = close / open_price.replace(0, np.nan) - 1.0
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["volume_ratio"] = volume_ratio
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    market_ok = (out["breadth"] > 0.35) & (out["breadth"] < 0.58)
    leader = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma60_lag10"])
        & (out["ma20"] > out["ma60"])
        & (out["ret60_rank"] > 0.85)
    )
    prior_pressure = (out["prior_ret3"] < -0.06) & (out["prior_red_days3"] >= 2.0)
    gap_rejection = out["gap_return"].between(-0.04, -0.015)
    intraday_reversal = (
        (out["close"] > out["open"])
        & (out["intraday_return"] > 0.025)
        & (out["close_location"] > 0.85)
        & (out["close"] > out["ma5"])
        & (out["volume_ratio"] > 1.2)
    )
    buy = market_ok & leader & prior_pressure & gap_rejection & intraday_reversal
    peak_exit = out["close"] < out["prior_peak15"] * 0.88
    trend_failure_exit = out["close"] < out["ma20"] * 0.95
    quick_rebound_take_profit = (out["ret5"] > 0.20) & (out["close_location"] < 0.45)
    sell = peak_exit | trend_failure_exit | quick_rebound_take_profit
    out["candidate_priority"] = (
        out["ret60"].fillna(-1) * 0.45
        + out["ret20"].fillna(-1) * 0.20
        + out["intraday_return"].clip(lower=-0.1, upper=0.1).fillna(0) * 0.25
        + out["close_location"].fillna(0) * 0.10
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
