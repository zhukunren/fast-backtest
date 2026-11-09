"""Limit-up continuation after a short, orderly consolidation."""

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
    "feature_scope": "stock",
    "name": "goal_2024_3x3_seed12",
    "hypothesis": "Stocks that hit their board-specific daily price limit and then consolidate briefly may continue when they reclaim short-term resistance with strong closes.",
    "universe_assumption": {
        "source": "runtime",
        "filters": {"description": "Main, ChiNext, STAR and Beijing A-share listings as provided by runtime."},
    },
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A board-aware limit-up impulse followed by a short consolidation and resistance reclaim; an alternative is a continuous trend-strength rank without event detection.",
        "buy_logic": "Detect prior board-limit sessions using causal close returns, require an orderly 1–4 session pause, then buy a fresh strong close through prior short-term highs.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    prev_close = grouped["close"].shift(1).astype(float)
    ret1 = close / prev_close.replace(0, np.nan) - 1.0

    code = df["stock_code"].astype(str)
    limit_rate = pd.Series(0.097, index=df.index, dtype=float)
    limit_rate.loc[code.str.startswith(("300", "301", "688", "689"))] = 0.193
    limit_rate.loc[code.str.startswith(("4", "8"))] = 0.293
    limit_up = ret1 >= limit_rate

    recent_limit = limit_up.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(6, min_periods=1).max()
    )
    recent_age = limit_up.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1)
        .rolling(6, min_periods=1)
        .apply(lambda x: (len(x) - 1 - np.where(x.astype(bool))[0][-1]) if np.any(x) else 99, raw=True)
    )
    prior_limit_close = (
        close.where(limit_up).groupby(df["stock_code"], sort=False).transform(lambda s: s.ffill().shift(1))
    )
    prior_high5 = grouped["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_high3 = grouped["high"].transform(lambda s: s.shift(1).rolling(3, min_periods=3).max())
    ma5 = grouped["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    prior_high20 = grouped["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    vol5 = grouped["volume"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    vol20 = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    close_loc = (close - low) / (high - low).replace(0, np.nan)
    ret5 = grouped["close"].pct_change(5)
    ret20 = grouped["close"].pct_change(20)

    out["limit_up"] = limit_up.astype(float)
    out["recent_limit"] = recent_limit.astype(float)
    out["recent_age"] = recent_age
    out["prior_limit_close"] = prior_limit_close
    out["prior_high5"] = prior_high5
    out["prior_high3"] = prior_high3
    out["ma5"] = ma5
    out["prior_high20"] = prior_high20
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["volume_ratio"] = vol5 / vol20.replace(0, np.nan)
    out["close_loc"] = close_loc
    out["ret1"] = ret1
    out["ret5"] = ret5
    out["ret20"] = ret20
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    event = out["recent_limit"].fillna(0).gt(0.5)
    orderly_pause = out["recent_age"].between(1, 3)
    holds_event_gain = out["close"] >= out["prior_limit_close"] * 0.97
    continuation = (out["close"] > out["prior_high3"]) & (out["close"] > out["open"])
    structure = (out["close"] > out["ma10"]) & (out["ma10"] > out["ma20"] * 0.98)
    momentum = out["ret1"].between(0.02, 0.09) & out["ret5"].between(-0.01, 0.20)
    buy = (
        event
        & orderly_pause
        & holds_event_gain
        & continuation
        & structure
        & momentum
        & (out["close_loc"] > 0.82)
        & out["volume_ratio"].between(1.0, 3.5)
    )
    sell = (out["close"] < out["ma5"] * 0.985) | (out["close"] < out["ma10"] * 0.94) | (out["ret5"] > 0.08)
    out["candidate_priority"] = (
        out["ret20"].fillna(-1) * 0.55
        + out["ret5"].fillna(-1) * 0.25
        + out["close_loc"].fillna(0) * 0.15
        + out["volume_ratio"].clip(upper=3).fillna(0) * 0.05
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
