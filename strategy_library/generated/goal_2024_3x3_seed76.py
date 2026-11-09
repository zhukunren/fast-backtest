"""Expansion-day supply absorption followed by a first high reclaim in growth-board trends."""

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
    "name": "goal_2024_3x3_seed76",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "A large but unsealed expansion day in a growth-board uptrend can create supply for absorption; after one to five sessions of narrow, lower-volume pullback that holds above the expansion candle's body midpoint, the first close above its high can resume the trend.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "An event-sequence setup for 20%-limit growth-board shares combines an unsealed expansion day, a subsequent narrow contracting-volume pullback above the candle midpoint, and a first closing reclaim of the expansion high; exits combine early MA20 failure and medium-trend protection.",
        "buy_logic": "Use only prior growth-board expansion events from the previous one-to-five sessions, require a confirmed contraction day and a higher trend context, then buy the first strong close above the event high.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    open_ = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    peak60_prior = by["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    ret1 = by["close"].pct_change()
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    volume_base = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    day_range = high - low
    close_location = (close - low) / day_range.replace(0, np.nan)
    growth_board = df["stock_code"].astype(str).str.startswith(("300", "301", "688"))
    # Large positive return without a locked close at the intraday high.
    expansion_day = (
        growth_board
        & ret1.between(0.08, 0.18)
        & (close > open_)
        & (close < high)
        & (close_location > 0.68)
        & (volume / volume_base.replace(0, np.nan) > 1.6)
    ).fillna(False)
    # Track each event's observable candle values forward within its stock history.
    event_number = expansion_day.groupby(df["stock_code"], sort=False).cumsum()
    bar_number = by["close"].transform("cumcount")
    last_event_bar = bar_number.where(expansion_day).groupby(df["stock_code"], sort=False).ffill()
    days_since_event = bar_number - last_event_bar
    event_high = high.where(expansion_day).groupby(df["stock_code"], sort=False).ffill()
    event_close = close.where(expansion_day).groupby(df["stock_code"], sort=False).ffill()
    event_open = open_.where(expansion_day).groupby(df["stock_code"], sort=False).ffill()
    event_volume = volume.where(expansion_day).groupby(df["stock_code"], sort=False).ffill()
    event_range = day_range.where(expansion_day).groupby(df["stock_code"], sort=False).ffill()
    event_mid_body = (event_close + event_open) / 2.0
    contraction_day = (
        days_since_event.between(1, 5)
        & (close < event_close)
        & (close > event_mid_body)
        & (low > event_mid_body)
        & (day_range < event_range * 0.72)
        & (volume < event_volume * 0.70)
        & (volume / volume_base.replace(0, np.nan) < 1.2)
    ).fillna(False)
    # Pullback confirmation is restricted to the same expansion event id.
    prior_contraction = contraction_day.groupby([df["stock_code"], event_number], sort=False).transform(
        lambda s: s.shift(1).rolling(5, min_periods=1).max()
    )
    above20 = (close > ma20).where(ma20.notna())
    breadth20_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth20_by_date)
    out["prior_close"] = prior_close
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["peak60_prior"] = peak60_prior
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["close_location"] = close_location
    out["growth_board"] = growth_board.astype(float)
    out["expansion_day"] = expansion_day.astype(float)
    out["days_since_event"] = days_since_event
    out["event_high"] = event_high
    out["event_mid_body"] = event_mid_body
    out["prior_contraction"] = prior_contraction.astype(float)
    out["breadth20"] = breadth20
    out["volume_ratio"] = volume / volume_base.replace(0, np.nan)
    out["volume_contraction_vs_event"] = volume / event_volume.replace(0, np.nan)
    out["event_range_pct"] = event_range / event_close.replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.01)
        & (out["ret60"] > 0.08)
        & (out["ret20"] > 0)
    )
    breadth_ok = out["breadth20"] > 0.52
    valid_sequence = (
        out["growth_board"].astype(bool)
        & out["days_since_event"].between(2, 6)
        & (out["prior_contraction"] > 0)
        & (out["low"] > out["event_mid_body"])
        & (out["close"] > out["event_high"])
        & (out["prior_close"] <= out["event_high"])
        & (out["close"] > out["open"])
        & (out["close_location"] > 0.74)
    )
    buy = breadth_ok & trend & valid_sequence
    early_failure = (out["close"] < out["ma20"] * 0.98) & (out["ret20"] < 0)
    medium_trend_failure = (out["close"] < out["ma60"]) | (out["close"] < out["peak60_prior"] * 0.85)
    sell = early_failure | medium_trend_failure
    out["candidate_priority"] = (
        out["ret60"].clip(-0.2, 0.6).fillna(-1) * 0.30
        + out["ret20"].clip(-0.2, 0.3).fillna(-1) * 0.18
        + out["breadth20"].fillna(0) * 0.14
        + out["close_location"].fillna(0) * 0.18
        + out["event_range_pct"].clip(0, 0.3).fillna(0) * 0.08
        + (1 - out["volume_contraction_vs_event"].clip(0, 1)).fillna(0) * 0.12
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
