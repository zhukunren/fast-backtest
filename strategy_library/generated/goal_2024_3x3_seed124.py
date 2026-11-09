"""Breadth-switched trend breakout and range-reversion hybrid."""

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
    "name": "breadth_switched_breakout_lower_band_reversion_seed124",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Use a causal equal-weight stock breadth regime switch: seek established trend expansion during rising broad participation, and use a low-band re-entry only during neutral breadth; keep a common severe-risk exit.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": [
        "breadth expansion for trend continuation and neutral breadth for short range reversion"
    ],
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    grouped = df.groupby("stock_code", sort=False, observed=True)
    open_px = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    close = pd.to_numeric(df["close"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")

    prior_close = grouped["close"].shift(1).astype(float)
    ret1 = close / prior_close - 1.0
    ret3 = close / grouped["close"].shift(3).astype(float) - 1.0
    ret5 = close / grouped["close"].shift(5).astype(float) - 1.0
    ret20 = close / grouped["close"].shift(20).astype(float) - 1.0
    ret60 = close / grouped["close"].shift(60).astype(float) - 1.0

    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=18).mean())
    ma50 = grouped["close"].transform(lambda s: s.rolling(50, min_periods=45).mean())
    prior_high55 = grouped["high"].transform(lambda s: s.shift(1).rolling(55, min_periods=50).max())
    prior_low20 = grouped["low"].transform(lambda s: s.shift(1).rolling(20, min_periods=18).min())
    prior_peak20 = grouped["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=18).max())
    prior_drawdown20 = prior_close / prior_peak20 - 1.0

    std20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=16).std())
    lower_band = ma20 - 2.0 * std20
    profit_band = ma20 + 0.25 * std20
    lower_band_prior = lower_band.groupby(df["stock_code"], sort=False).shift(1)
    vol20 = grouped["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    volume_mean20 = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())

    day_range = (high - low).replace(0.0, np.nan)
    close_location = (close - low) / day_range
    intraday_return = close / open_px.replace(0.0, np.nan) - 1.0
    band_width = 2.0 * std20 / ma20.replace(0.0, np.nan)
    breakout_distance = close / prior_high55 - 1.0
    rebound_distance = close / prior_low20 - 1.0

    # Daily breadth is computed over the full supplied eligible panel and mapped to each row.
    above20 = (close > ma20).where(ma20.notna())
    breadth_frame = pd.DataFrame({"trade_date": df["trade_date"], "above20": above20, "ret1": ret1})
    breadth = breadth_frame.groupby("trade_date", sort=True).agg(
        breadth20=("above20", "mean"), median_r1=("ret1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)

    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["prior_close"] = prior_close
    out["ret1"] = ret1
    out["ret3"] = ret3
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma50"] = ma50
    out["prior_high55"] = prior_high55
    out["prior_low20"] = prior_low20
    out["prior_drawdown20"] = prior_drawdown20
    out["lower_band"] = lower_band
    out["lower_band_prior"] = lower_band_prior
    out["profit_band"] = profit_band
    out["vol20"] = vol20
    out["volume_ratio"] = volume / volume_mean20.replace(0.0, np.nan)
    out["close_location"] = close_location
    out["intraday_return"] = intraday_return
    out["band_width"] = band_width
    out["breakout_distance"] = breakout_distance
    out["rebound_distance"] = rebound_distance
    out["market_breadth"] = df["trade_date"].map(breadth["breadth20"])
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"])
    out["market_median_r1"] = df["trade_date"].map(breadth["median_r1"])

    by_date = out.groupby("trade_date", sort=False)
    out["rank_r60"] = by_date["ret60"].rank(method="average", pct=True)
    out["rank_breakout"] = by_date["breakout_distance"].rank(method="average", pct=True)
    out["rank_rebound"] = by_date["rebound_distance"].rank(method="average", pct=True)
    out["rank_rebound_day"] = by_date["ret1"].rank(method="average", pct=True)
    out["breakout_priority"] = 0.55 * out["rank_r60"] + 0.45 * out["rank_breakout"]
    out["reversion_priority"] = 0.55 * out["rank_rebound"] + 0.45 * out["rank_rebound_day"]
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    risk_on = (out["market_breadth"] >= 0.55) & (out["breadth_delta5"] > 0.02)
    neutral = (~risk_on) & (out["market_breadth"] >= 0.24)

    breakout_entry = (
        risk_on
        & (out["close"] > out["prior_high55"])
        & (out["ret60"] > 0.15)
        & (out["ma20"] > out["ma50"])
        & (out["close_location"] > 0.65)
    )
    lower_band_reentry = (out["prior_close"] <= out["lower_band_prior"]) & (out["close"] > out["lower_band"])
    range_reversion_entry = (
        neutral
        & lower_band_reentry
        & out["ret60"].between(-0.06, 0.06)
        & out["ret20"].between(-0.05, 0.05)
        & (out["ret1"] > 0.005)
        & (out["close_location"] > 0.65)
        & (out["intraday_return"] > 0.0)
        & (out["band_width"] < 0.30)
        & out["volume_ratio"].between(0.8, 2.0)
        & (out["vol20"] < 0.06)
    )
    buy = (breakout_entry | range_reversion_entry).fillna(False).astype(bool)

    hard_exit = (out["market_breadth"] < 0.24) | (out["close"] < out["ma50"] * 0.94)
    breakout_exit = risk_on & (out["close"] < out["ma20"] * 0.97)
    range_reversion_exit = (
        ((out["close"] >= out["profit_band"]) & (out["ret3"] < 0.0045))
        | (out["close"] < out["lower_band"] * 0.82)
        | (out["ret5"] < -0.20)
    )
    sell = (hard_exit | breakout_exit | range_reversion_exit).fillna(False).astype(bool)

    out["priority"] = np.where(risk_on, out["breakout_priority"], out["reversion_priority"])
    return buy, sell, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
