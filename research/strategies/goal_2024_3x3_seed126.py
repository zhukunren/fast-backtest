"""Three-state breadth regime hybrid: accumulation leaders vs. range rebounds."""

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
    "name": "three_state_breadth_flow_and_range_hybrid_seed126",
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
    "hypothesis": "During an accelerating breadth expansion, sustained OHLCV accumulation and long-trend leadership may support continuation; during stable mid-range breadth, a lower-band reclaim can capture range recovery. Transitional and risk-off states do not open new positions.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["accelerating broad advances and stable mid-range breadth"],
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    open_px = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ret1 = close / prior_close - 1.0
    ret3 = close / by["close"].shift(3).astype(float) - 1.0
    ret5 = close / by["close"].shift(5).astype(float) - 1.0
    ret20 = close / by["close"].shift(20).astype(float) - 1.0
    ret60 = close / by["close"].shift(60).astype(float) - 1.0

    ma10 = by["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=18).mean())
    ma30 = by["close"].transform(lambda s: s.rolling(30, min_periods=24).mean())
    ma50 = by["close"].transform(lambda s: s.rolling(50, min_periods=45).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(30).rolling(120, min_periods=90).mean())
    prior_high55 = by["high"].transform(lambda s: s.shift(1).rolling(55, min_periods=50).max())
    peak60_prior = by["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    prior_peak20 = by["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=18).max())
    prior_drawdown20 = prior_close / prior_peak20 - 1.0

    day_range = (high - low).replace(0.0, np.nan)
    close_location = (close - low) / day_range
    intraday_return = close / open_px.replace(0.0, np.nan) - 1.0
    money_flow_multiplier = ((close - low) - (high - close)) / day_range
    money_flow_volume = money_flow_multiplier * volume
    mfv20 = money_flow_volume.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=16).sum()
    )
    volume20 = by["volume"].transform(lambda s: s.rolling(20, min_periods=16).sum())
    cmf20 = mfv20 / volume20.replace(0.0, np.nan)
    mfv60 = money_flow_volume.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(60, min_periods=45).sum()
    )
    volume60 = by["volume"].transform(lambda s: s.rolling(60, min_periods=45).sum())
    cmf60 = mfv60 / volume60.replace(0.0, np.nan)
    cmf20_lag5 = cmf20.groupby(df["stock_code"], sort=False).shift(5)
    volume_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    vol20 = by["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    std20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).std())
    lower_band = ma20 - 2.0 * std20
    profit_band = ma20 + 0.25 * std20
    lower_band_prior = lower_band.groupby(df["stock_code"], sort=False).shift(1)
    band_width = 2.0 * std20 / ma20.replace(0.0, np.nan)

    above20 = (close > ma20).where(ma20.notna())
    breadth_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth_by_date)
    breadth_change5 = df["trade_date"].map(breadth_by_date - breadth_by_date.shift(5))
    cmf_rank = cmf20.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    ret20_rank = ret20.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    breakout_distance = close / prior_high55 - 1.0
    rebound_distance = close / by["low"].transform(lambda s: s.shift(1).rolling(20, min_periods=18).min()) - 1.0
    rank_breakout = breakout_distance.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    rank_rebound = rebound_distance.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    rank_rebound_day = ret1.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")

    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    for name, values in {
        "prior_close": prior_close,
        "ret1": ret1,
        "ret3": ret3,
        "ret5": ret5,
        "ret20": ret20,
        "ret60": ret60,
        "ma10": ma10,
        "ma20": ma20,
        "ma30": ma30,
        "ma50": ma50,
        "ma60": ma60,
        "ma120": ma120,
        "ma60_lag": ma60_lag,
        "ma120_lag": ma120_lag,
        "prior_high55": prior_high55,
        "peak60_prior": peak60_prior,
        "prior_drawdown20": prior_drawdown20,
        "close_location": close_location,
        "intraday_return": intraday_return,
        "cmf20": cmf20,
        "cmf60": cmf60,
        "cmf20_lag5": cmf20_lag5,
        "cmf_rank": cmf_rank,
        "ret20_rank": ret20_rank,
        "ret60_rank": ret60_rank,
        "volume_ratio": volume / volume_mean20.replace(0.0, np.nan),
        "vol20": vol20,
        "breadth20": breadth20,
        "breadth_change5": breadth_change5,
        "lower_band": lower_band,
        "lower_band_prior": lower_band_prior,
        "profit_band": profit_band,
        "band_width": band_width,
        "rank_breakout": rank_breakout,
        "rank_rebound": rank_rebound,
        "rank_rebound_day": rank_rebound_day,
    }.items():
        out[name] = values
    out["trend_priority"] = (
        out["ret60_rank"].fillna(0.0) * 0.30
        + out["cmf_rank"].fillna(0.0) * 0.25
        + out["cmf20"].clip(-1.0, 1.0).fillna(-1.0) * 0.20
        + out["breadth20"].fillna(0.0) * 0.12
        + out["close_location"].fillna(0.0) * 0.13
    )
    out["reversion_priority"] = (
        (-out["ret5"].fillna(0.0)).clip(-1.0, 1.0)
        + out["close_location"].fillna(0.0) * 0.5
        - out["band_width"].fillna(1.0) * 0.25
        - out["vol20"].fillna(0.1) * 0.2
    )
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    # Three distinct states: expansion, stable range, and no-entry transition/risk states.
    expansion = (out["breadth20"] >= 0.60) & (out["breadth_change5"] > 0.02)
    stable_range = out["breadth20"].between(0.28, 0.52) & out["breadth_change5"].between(-0.02, 0.02)

    flow_trend = (
        (out["close"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.015)
        & (out["ma120"] > out["ma120_lag"])
        & (out["ret60"] > 0.08)
        & (out["cmf20"] > 0.06)
        & (out["cmf20"] > out["cmf60"])
        & ((out["cmf20"] - out["cmf20_lag5"]) > 0.04)
        & (out["cmf_rank"] > 0.68)
        & (out["cmf_rank"] >= out["ret20_rank"] - 0.08)
        & (out["close"] > out["ma20"])
        & (out["close"] > out["open"] * 1.006)
        & (out["close"] > out["prior_close"])
        & (out["ret5"] > 0.015)
        & (out["close_location"] > 0.62)
        & out["volume_ratio"].between(0.87, 2.8)
    )
    breakout_entry = expansion & flow_trend

    lower_reentry = (out["prior_close"] <= out["lower_band_prior"]) & (out["close"] > out["lower_band"])
    range_reversion_entry = (
        stable_range
        & lower_reentry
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

    hard_exit = (out["breadth20"] < 0.24) | (out["close"] < out["ma50"] * 0.94)
    trend_exit = (
        (out["close"] < out["ma30"])
        | ((out["close"] < out["ma60"]) & (out["ret20"] < -0.02))
        | (out["close"] < out["peak60_prior"] * 0.85)
    )
    range_exit = (
        ((out["close"] >= out["profit_band"]) & (out["ret3"] < 0.0045))
        | (out["close"] < out["lower_band"] * 0.82)
        | (out["ret5"] < -0.20)
    )
    sell = (hard_exit | (expansion & trend_exit) | ((~expansion) & range_exit)).fillna(False).astype(bool)

    out["priority"] = np.where(breakout_entry, out["trend_priority"], out["reversion_priority"])
    return buy, sell, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
