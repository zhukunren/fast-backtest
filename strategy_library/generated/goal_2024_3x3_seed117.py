"""Lower-band reversion within a bounded medium-term range."""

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
    "name": "bounded_range_lower_band_reversion_3x3",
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
    "hypothesis": "For stocks without a strong medium-term trend, a close back above the lower edge of a recent price range after touching it may capture a short mean-reversion move toward the center.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["range-bound or slowly trending prices with short-lived overshoots"],
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    by = df.groupby("stock_code", sort=False, observed=True)
    open_ = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    close = pd.to_numeric(df["close"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    std20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).std())
    lower_band = ma20 - 2.0 * std20
    upper_band = ma20 + 2.0 * std20
    profit_band = ma20 + 0.25 * std20
    prior_close = by["close"].shift(1).astype(float)
    lower_band_prior = lower_band.groupby(df["stock_code"], sort=False).shift(1)
    ret1 = by["close"].pct_change(1)
    ret3 = by["close"].pct_change(3)
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    vol20 = by["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    volume_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    day_range = (high - low).replace(0.0, np.nan)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["ma20"] = ma20
    out["lower_band"] = lower_band
    out["upper_band"] = upper_band
    out["profit_band"] = profit_band
    out["lower_band_prior"] = lower_band_prior
    out["prior_close"] = prior_close
    out["ret1"] = ret1
    out["ret3"] = ret3
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["vol20"] = vol20
    out["volume_ratio"] = volume / volume_mean20.replace(0.0, np.nan)
    out["close_location"] = (close - low) / day_range
    out["intraday_return"] = close / open_.replace(0.0, np.nan) - 1.0
    out["band_width"] = 2.0 * std20 / ma20.replace(0.0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    reentry = (out["prior_close"] <= out["lower_band_prior"]) & (out["close"] > out["lower_band"])
    buy = (
        reentry
        & out["ret60"].between(-0.06, 0.06)
        & out["ret20"].between(-0.05, 0.05)
        & (out["ret1"] > 0.005)
        & (out["close_location"] > 0.65)
        & (out["intraday_return"] > 0.0)
        & (out["band_width"] < 0.30)
        & out["volume_ratio"].between(0.8, 2.0)
        & (out["vol20"] < 0.06)
    )
    sell = (
        ((out["close"] >= out["profit_band"]) & (out["ret3"] < 0.0045))
        | (out["close"] < out["lower_band"] * 0.82)
        | (out["ret5"] < -0.20)
    )
    out["candidate_priority"] = (
        (-out["ret5"].fillna(0.0)).clip(-1.0, 1.0)
        + out["close_location"].fillna(0.0) * 0.5
        - out["band_width"].fillna(1.0) * 0.25
        - out["vol20"].fillna(0.1) * 0.2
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
