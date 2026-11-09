"""Breakout retest with a causal, per-stock prior breakout reference."""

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
    "name": "goal_2024_3x3_seed57_breakout_retest",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "A 20- or 60-session closing-high breakout can establish a structural reference; a five-to-fifteen-session retest that holds the reference and MA20, then reclaims a short local high, may offer a lower-risk trend entry.",
    "alternative": "A shorter three-to-ten-session retest window may capture faster leaders but can mistake a brief pause for a durable base.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    r1 = by_stock["close"].pct_change(1)
    r2 = by_stock["close"].pct_change(2)
    r20 = by_stock["close"].pct_change(20)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma50 = by_stock["close"].transform(lambda s: s.rolling(50, min_periods=50).mean())
    prior_close_high20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).max().shift(1))
    prior_close_high60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).max().shift(1))
    prior_local_high2 = by_stock["high"].transform(lambda s: s.rolling(2, min_periods=2).max().shift(1))
    prior_close = by_stock["close"].shift(1)
    prior_peak20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=15).max().shift(1))

    broke20 = close > prior_close_high20
    broke60 = close > prior_close_high60
    breakout_event = (broke20 | broke60) & (r1 > 0)
    # A 60-day record takes precedence as the stronger structural level.
    event_level = prior_close_high20.where(~broke60, prior_close_high60).where(breakout_event)
    bar_no = df.groupby("stock_code", sort=False).cumcount().astype(float)
    event_bar = bar_no.where(breakout_event).groupby(df["stock_code"], sort=False).ffill()
    breakout_level = event_level.groupby(df["stock_code"], sort=False).ffill()
    breakout_age = bar_no - event_bar
    day_range = (high - low).where((high - low) > 0)
    close_location = (close - low) / day_range
    r20_rank = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)

    out["r1"] = r1.to_numpy()
    out["r2"] = r2.to_numpy()
    out["r20"] = r20.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma50"] = ma50.to_numpy()
    out["prior_close"] = prior_close.to_numpy()
    out["prior_local_high2"] = prior_local_high2.to_numpy()
    out["breakout_event"] = breakout_event.to_numpy()
    out["breakout_level"] = breakout_level.to_numpy()
    out["breakout_age"] = breakout_age.to_numpy()
    out["pullback_to_level"] = (close / breakout_level - 1.0).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["prior_peak20"] = prior_peak20.to_numpy()
    out["drawdown_from_peak20"] = (close / prior_peak20 - 1.0).to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    trend = (close > out["ma20"]) & (out["ma20"] > out["ma50"]) & (out["r20"] > 0.05)
    retest_window = out["breakout_age"].between(5, 15)
    structure_holds = (
        (out["pullback_to_level"] >= -0.035)
        & (out["pullback_to_level"] <= 0.025)
        & (out["low"] >= out["breakout_level"] * 0.965)
        & (out["low"] <= out["breakout_level"] * 1.04)
        & (close >= out["ma20"] * 0.975)
    )
    first_turn = (close > out["prior_local_high2"]) & (out["prior_close"] <= out["prior_local_high2"])
    buy = (
        (trend & retest_window & structure_holds & first_turn & (out["r1"] > 0) & (out["r2"] > 0))
        .fillna(False)
        .astype(bool)
    )
    structure_failure = close < out["breakout_level"] * 0.965
    moving_average_failure = (close < out["ma20"]) & (out["r2"] < 0)
    peak_failure = out["drawdown_from_peak20"] <= -0.14
    sell = (structure_failure | moving_average_failure | peak_failure).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.48 * out["r20_rank"].fillna(0.0)
        + 0.28 * out["close_location"].fillna(0.0)
        + 0.16 * out["r2"].clip(-0.08, 0.08).fillna(0.0)
        + 0.08 * out["pullback_to_level"].clip(-0.05, 0.05).fillna(0.0)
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
