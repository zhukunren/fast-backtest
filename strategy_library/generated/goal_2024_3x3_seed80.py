"""15-percent expansion, contracted-volume pause, and confirmed secondary launch."""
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
    "name": "goal_2024_3x3_seed80_expansion_pause_rebreak",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share_growth_board", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "After a daily return of at least fifteen percent, a one-to-five-session contraction that protects the event close and then breaks the preceding three-day high with a strong close may restart the move when the MA20/MA60 trend and market breadth remain constructive.",
    "alternative": "Allowing a seven-session pause could capture slower second legs but increases the chance of a failed event base.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    open_price = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    close = pd.to_numeric(df["close"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    prev_close = by_stock["close"].shift(1)
    daily_return = close / prev_close.replace(0.0, np.nan) - 1.0
    event = daily_return >= 0.15
    event_id = event.astype("int64").groupby(df["stock_code"], sort=False).cumsum()
    bar_no = df.groupby("stock_code", sort=False).cumcount().astype(float)
    last_event_bar = bar_no.where(event).groupby(df["stock_code"], sort=False).ffill()
    event_age = bar_no - last_event_bar
    event_close = close.where(event).groupby(df["stock_code"], sort=False).ffill()
    event_low = low.where(event).groupby(df["stock_code"], sort=False).ffill()
    event_low_by_segment = low.where(~event).groupby([df["stock_code"], event_id], sort=False).cummin()

    volume_mean20_prior = by_stock["volume"].transform(
        lambda s: s.shift(1).rolling(20, min_periods=15).mean()
    )
    volume_ratio = volume / volume_mean20_prior.replace(0.0, np.nan)
    previous_volume_ratio = volume_ratio.groupby(df["stock_code"], sort=False).shift(1)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=18).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    prior_high3 = by_stock["high"].transform(lambda s: s.shift(1).rolling(3, min_periods=3).max())
    prior_close = by_stock["close"].shift(1)
    prior_peak20 = by_stock["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())
    day_range = (high - low).where((high - low) > 0.0)
    close_location = (close - low) / day_range
    r20 = by_stock["close"].pct_change(20)
    breadth_input = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "r1": daily_return}
    )
    breadth = breadth_input.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    r20_rank = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["open_price"] = open_price.to_numpy()
    out["close_price"] = close.to_numpy()
    out["low_price"] = low.to_numpy()
    out["prev_close"] = prev_close.to_numpy()
    out["daily_return"] = daily_return.to_numpy()
    out["event"] = event.to_numpy()
    out["event_age"] = event_age.to_numpy()
    out["event_close"] = event_close.to_numpy()
    out["event_low"] = event_low.to_numpy()
    out["lowest_since_event"] = event_low_by_segment.to_numpy()
    out["event_close_return"] = (close / event_close - 1.0).to_numpy()
    out["volume_ratio"] = volume_ratio.to_numpy()
    out["previous_volume_ratio"] = previous_volume_ratio.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["prior_high3"] = prior_high3.to_numpy()
    out["prior_close"] = prior_close.to_numpy()
    out["drawdown20"] = (close / prior_peak20 - 1.0).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["r20"] = r20.to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = out["close_price"]
    market_ok = (out["breadth20"] > 0.55) & (out["breadth_delta5"] >= -0.01)
    trend = (out["ma20"] > out["ma60"]) & (close >= out["ma20"] * 0.97)
    consolidation = (
        out["event_age"].between(2, 6)
        & (out["previous_volume_ratio"] < 1.075)
        & (out["lowest_since_event"] >= out["event_close"] * 0.97)
        & (close >= out["event_close"] * 0.97)
    )
    second_launch = (
        (close > out["prior_high3"])
        & (out["prior_close"] <= out["prior_high3"])
        & (out["close_location"] > 0.75)
    )
    buy = (market_ok & trend & consolidation & second_launch).fillna(False).astype(bool)
    event_low_break = close < out["event_low"]
    trend_break = (close < out["ma20"]) & (out["r20"] < 0)
    peak_reversal = out["drawdown20"] <= -0.20
    sell = (event_low_break | trend_break | peak_reversal).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.38 * out["r20_rank"].fillna(0.0)
        + 0.24 * out["breadth20"].fillna(0.0)
        + 0.20 * out["close_location"].fillna(0.0)
        + 0.12 * out["event_close_return"].clip(-0.1, 0.2).fillna(0.0)
        + 0.06 * out["volume_ratio"].clip(0.0, 2.0).fillna(0.0)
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
