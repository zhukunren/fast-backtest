"""Low-volatility slow trend continuation with stable volume and wide exits."""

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
    "name": "goal_2024_3x3_seed65",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "Slow, low-volatility trends with aligned 20/60/120-session averages, efficient directional movement, and stable trading activity can sustain winners with lower turnover than short-horizon reversal approaches.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A low-volatility slow trend approach ranks directional efficiency and trend persistence, avoids gap chasing and volume spikes, and uses wide trend/drawdown exits; a faster alternative is a 20/60-session moving-average cross.",
        "buy_logic": "Buy a first 40-session closing-high cross only when the 20/60/120-session trend stack, long trend slopes, directional efficiency and stable volume all confirm.",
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
    ma28 = by["close"].transform(lambda s: s.rolling(28, min_periods=22).mean())
    ma25 = by["close"].transform(lambda s: s.rolling(25, min_periods=20).mean())
    ma30 = by["close"].transform(lambda s: s.rolling(30, min_periods=24).mean())
    ma35 = by["close"].transform(lambda s: s.rolling(35, min_periods=28).mean())
    ma40 = by["close"].transform(lambda s: s.rolling(40, min_periods=32).mean())
    ma50 = by["close"].transform(lambda s: s.rolling(50, min_periods=40).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(20).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(40).rolling(120, min_periods=90).mean())
    high40 = by["high"].transform(lambda s: s.shift(1).rolling(40, min_periods=32).max())
    prior_high40 = by["high"].transform(lambda s: s.shift(2).rolling(40, min_periods=32).max())
    peak60_prior = by["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    ret1 = by["close"].pct_change()
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    ret120 = by["close"].pct_change(120)
    abs_move60 = (close - by["close"].shift(60)).abs()
    path60 = (
        close.groupby(df["stock_code"], sort=False)
        .diff()
        .abs()
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.rolling(60, min_periods=45).sum())
    )
    efficiency60 = abs_move60 / path60.replace(0, np.nan)
    vol40 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(40, min_periods=32).std())
    tr = pd.concat([(high - low), (high - prior_close).abs(), (low - prior_close).abs()], axis=1).max(axis=1)
    atr20 = tr.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).mean())
    volume_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    volume_std = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).std())
    volume_cv20 = volume_std / volume_mean.replace(0, np.nan)
    above20 = (close > ma20).where(ma20.notna())
    breadth_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth_by_date)
    out["prior_close"] = prior_close
    out["ma20"] = ma20
    out["ma28"] = ma28
    out["ma25"] = ma25
    out["ma30"] = ma30
    out["ma35"] = ma35
    out["ma40"] = ma40
    out["ma50"] = ma50
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["high40"] = high40
    out["prior_high40"] = prior_high40
    out["peak60_prior"] = peak60_prior
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret120"] = ret120
    out["efficiency60"] = efficiency60
    out["vol40"] = vol40
    out["atr20_pct"] = atr20 / close.replace(0, np.nan)
    out["volume_ratio"] = volume / volume_mean.replace(0, np.nan)
    out["volume_cv20"] = volume_cv20
    out["gap_return"] = open_ / prior_close.replace(0, np.nan) - 1
    out["breadth20"] = breadth20
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["ma20_gap"] = close / ma20.replace(0, np.nan) - 1
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.015)
        & (out["ma120"] > out["ma120_lag"] * 1.005)
        & (out["ret60"] > 0.15)
        & (out["ret120"] > 0.25)
    )
    broad = out["breadth20"] > 0.58
    efficient_low_risk = (
        (out["efficiency60"] > 0.36) & (out["vol40"] < 0.038) & (out["atr20_pct"] < 0.048) & (out["volume_cv20"] < 1.5)
    )
    first_midtrend_break = (out["close"] > out["high40"] * 1.002) & (out["prior_close"] <= out["prior_high40"])
    orderly_entry = (
        out["gap_return"].between(-0.022, 0.028)
        & out["volume_ratio"].between(0.8, 1.52)
        & (out["close_location"] > 0.70)
        & (out["ma20_gap"] < 0.14)
    )
    buy = trend & broad & efficient_low_risk & first_midtrend_break & orderly_entry
    trend_failure = out["close"] < out["ma30"]
    wide_peak_stop = out["close"] < out["peak60_prior"] * 0.84
    sell = trend_failure | wide_peak_stop
    out["candidate_priority"] = (
        out["ret120"].clip(-0.2, 0.8).fillna(-1) * 0.25
        + out["ret60"].clip(-0.2, 0.6).fillna(-1) * 0.22
        + out["efficiency60"].clip(0, 1).fillna(0) * 0.25
        + out["breadth20"].fillna(0) * 0.12
        - out["vol40"].clip(upper=0.1).fillna(0.1) * 0.5
        - (out["volume_cv20"].clip(0, 5).fillna(5) * 0.02)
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
