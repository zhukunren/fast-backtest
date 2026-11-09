"""Trend re-entry on a rolling volume-weighted price reference."""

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
    "name": "volume_weighted_price_trend_reentry_3x3",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "A stock that reclaims its recent volume-weighted price reference within a rising longer-term trend may resume accumulation-led progress.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["rising or recovering trends with sustained participation"],
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    by = df.groupby("stock_code", sort=False, observed=True)
    open_ = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    close = pd.to_numeric(df["close"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    weighted_close = close * volume
    volume20 = by["volume"].transform(lambda s: s.rolling(20, min_periods=16).sum())
    volume60 = by["volume"].transform(lambda s: s.rolling(60, min_periods=45).sum())
    weighted20 = weighted_close.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(20, min_periods=16).sum()
    )
    weighted60 = weighted_close.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(60, min_periods=45).sum()
    )
    vwma20 = weighted20 / volume20.replace(0.0, np.nan)
    vwma60 = weighted60 / volume60.replace(0.0, np.nan)
    vwma20_prior = vwma20.groupby(df["stock_code"], sort=False).shift(1)
    vwma60_prior = vwma60.groupby(df["stock_code"], sort=False).shift(1)
    prior_close = by["close"].shift(1).astype(float)
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    vol20 = by["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    volume_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    day_range = (high - low).replace(0.0, np.nan)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["vwma20"] = vwma20
    out["vwma60"] = vwma60
    out["vwma20_prior"] = vwma20_prior
    out["vwma60_prior"] = vwma60_prior
    out["prior_close"] = prior_close
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["vol20"] = vol20
    out["volume_ratio"] = volume / volume_mean20.replace(0.0, np.nan)
    out["close_location"] = (close - low) / day_range
    out["intraday_return"] = close / open_.replace(0.0, np.nan) - 1.0
    out["vwma20_slope"] = vwma20 / vwma20_prior - 1.0
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    cross_up = (out["vwma20_prior"] <= out["vwma60_prior"]) & (out["vwma20"] > out["vwma60"])
    buy = (
        cross_up
        & (out["close"] > out["vwma20"] * 1.005)
        & (out["vwma20"] > out["vwma60"] * 1.01)
        & (out["vwma20_slope"] > 0.001)
        & (out["ret60"] > 0.10)
        & (out["ret20"] > 0.05)
        & out["volume_ratio"].between(0.8, 2.5)
        & (out["vol20"] < 0.09)
        & (out["close_location"] > 0.75)
        & (out["intraday_return"] > 0.0)
    )
    sell = (out["close"] < out["vwma20"]) | (out["ret5"] < -0.12)
    out["candidate_priority"] = (
        out["ret60"].fillna(-1.0) / out["vol20"].clip(lower=0.01).fillna(0.10)
        + out["vwma20_slope"].fillna(-1.0) * 4.0
        + out["ret20"].fillna(-1.0) * 0.5
    )
    return buy.fillna(False).astype(bool), sell.fillna(False).astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
