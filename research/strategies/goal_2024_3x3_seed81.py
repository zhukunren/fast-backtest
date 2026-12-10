"""Next-session continuation entry after a strong growth-board expansion day."""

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
    "name": "goal_2024_3x3_seed81_next_session_expansion_confirm",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share_growth_board", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "A close-confirmed 15-percent expansion on a growth-board stock may continue when the next session opens moderately, avoids a deep event-price retracement, and closes strongly with renewed volume.",
    "alternative": "A two-to-five-session contraction and reclaim could admit more second-leg setups but allow more event failures.",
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
    day_range = (high - low).where((high - low) > 0.0)
    close_location = (close - low) / day_range
    expansion_event = (daily_return >= 0.15) & (close_location >= 0.80)
    event_number = expansion_event.astype("int64").groupby(df["stock_code"], sort=False).cumsum()
    bar_number = df.groupby("stock_code", sort=False).cumcount().astype(float)
    last_event_bar = bar_number.where(expansion_event).groupby(df["stock_code"], sort=False).ffill()
    event_age = bar_number - last_event_bar
    event_close = close.where(expansion_event).groupby(df["stock_code"], sort=False).ffill()
    event_high = high.where(expansion_event).groupby(df["stock_code"], sort=False).ffill()
    event_low = low.where(expansion_event).groupby(df["stock_code"], sort=False).ffill()
    event_volume = volume.where(expansion_event).groupby(df["stock_code"], sort=False).ffill()
    volume_mean20_prior = by_stock["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=18).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    r2 = by_stock["close"].pct_change(2)
    r20 = by_stock["close"].pct_change(20)
    prior_peak15 = by_stock["close"].transform(lambda s: s.shift(1).rolling(15, min_periods=12).max())
    breadth_input = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "r1": daily_return}
    )
    breadth = breadth_input.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    r20_rank = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["open_price"] = open_price.to_numpy()
    out["high_price"] = high.to_numpy()
    out["low_price"] = low.to_numpy()
    out["close_price"] = close.to_numpy()
    out["prev_close"] = prev_close.to_numpy()
    out["daily_return"] = daily_return.to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["expansion_event"] = expansion_event.to_numpy()
    out["event_age"] = event_age.to_numpy()
    out["event_close"] = event_close.to_numpy()
    out["event_high"] = event_high.to_numpy()
    out["event_low"] = event_low.to_numpy()
    out["event_volume"] = event_volume.to_numpy()
    out["open_vs_event_close"] = (open_price / event_close - 1.0).to_numpy()
    out["low_vs_event_close"] = (low / event_close - 1.0).to_numpy()
    out["volume_ratio"] = (volume / volume_mean20_prior.replace(0.0, np.nan)).to_numpy()
    out["volume_vs_event"] = (volume / event_volume.replace(0.0, np.nan)).to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["r2"] = r2.to_numpy()
    out["r20"] = r20.to_numpy()
    out["drawdown15"] = (close / prior_peak15 - 1.0).to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close_price"], errors="coerce")
    market_ok = (out["breadth20"] > 0.55) & (out["breadth_delta5"] >= -0.01)
    trend = (out["ma20"] > out["ma60"]) & (close >= out["ma20"] * 0.97)
    next_session = out["event_age"] == 1
    gentle_open = out["open_vs_event_close"].between(-0.02, 0.04)
    event_structure_holds = out["low_vs_event_close"] >= -0.015
    renewed_strength = (
        (close > out["open_price"])
        & (close >= out["event_high"] * 0.99)
        & (out["close_location"] > 0.78)
        & (out["volume_ratio"] >= 1.05)
        & (out["volume_vs_event"] >= 0.65)
    )
    buy = (
        (market_ok & trend & next_session & gentle_open & event_structure_holds & renewed_strength)
        .fillna(False)
        .astype(bool)
    )
    event_low_break = close < out["event_low"]
    short_trend_failure = (close < out["ma20"]) & (out["r2"] < 0)
    peak_failure = out["drawdown15"] <= -0.14
    sell = (event_low_break | short_trend_failure | peak_failure).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.34 * out["r20_rank"].fillna(0.0)
        + 0.24 * out["breadth20"].fillna(0.0)
        + 0.22 * out["close_location"].fillna(0.0)
        + 0.12 * out["volume_ratio"].clip(0.0, 3.0).fillna(0.0)
        + 0.08 * out["daily_return"].clip(-0.1, 0.2).fillna(0.0)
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
