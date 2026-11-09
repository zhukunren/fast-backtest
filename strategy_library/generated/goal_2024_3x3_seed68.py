"""Gap/pullback continuation ranked with lightweight volatility-risk adjustment."""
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
    "name": "goal_2024_3x3_seed68_gap_pullback_risk_adjusted_rank",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "Moderate upward gaps after a pullback, in a rising and liquid market, can preserve large continuation moves; modest efficiency/volatility adjustments in ranking may improve candidate reliability without rejecting high-volatility candidates outright.",
    "alternative": "A hard volatility ceiling could raise average hit rate but may exclude growth leaders that produce right-tail returns.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    open_price = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    close = pd.to_numeric(df["close"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    amount = pd.to_numeric(df["amount"], errors="coerce")
    prev_close = by_stock["close"].shift(1)
    daily_return = by_stock["close"].pct_change(1)
    ret3 = by_stock["close"].pct_change(3)
    ret5 = by_stock["close"].pct_change(5)
    prior_ret5 = ret5.groupby(df["stock_code"], sort=False).shift(1)
    ret20 = by_stock["close"].pct_change(20)
    ret60 = by_stock["close"].pct_change(60)
    ma5 = by_stock["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    ma10 = by_stock["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma20_lag5 = by_stock["close"].transform(lambda s: s.shift(5).rolling(20, min_periods=15).mean())
    ma60_lag10 = by_stock["close"].transform(lambda s: s.shift(10).rolling(60, min_periods=45).mean())
    prior_high5 = by_stock["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_peak15 = by_stock["close"].transform(lambda s: s.shift(1).rolling(15, min_periods=10).max())
    pullback_zone = ((close / ma20 - 1.0).between(-0.07, 0.025)).where(ma20.notna())
    had_pullback = pullback_zone.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(10, min_periods=5).max()
    )
    breadth = ((close > ma20).where(ma20.notna())).groupby(df["trade_date"], sort=False).transform("mean")
    volume_ma20 = by_stock["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    amount_ma20_prior = by_stock["amount"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    range_size = (high - low).where((high - low) > 0)
    close_location = (close - low) / range_size

    vol40 = daily_return.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(40, min_periods=30).std()
    )
    abs_path60 = daily_return.abs().groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(60, min_periods=50).sum()
    )
    efficiency60 = ret60 / abs_path60

    out["close_price"] = close.to_numpy()
    out["open_price"] = open_price.to_numpy()
    out["prior_close"] = prev_close.to_numpy()
    out["ma5"] = ma5.to_numpy()
    out["ma10"] = ma10.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma20_lag5"] = ma20_lag5.to_numpy()
    out["ma60_lag10"] = ma60_lag10.to_numpy()
    out["prior_high5"] = prior_high5.to_numpy()
    out["prior_peak15"] = prior_peak15.to_numpy()
    out["gap_return"] = (open_price / prev_close.replace(0, np.nan) - 1.0).to_numpy()
    out["intraday_return"] = (close / open_price.replace(0, np.nan) - 1.0).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["ret3"] = ret3.to_numpy()
    out["ret5"] = ret5.to_numpy()
    out["prior_ret5"] = prior_ret5.to_numpy()
    out["ret20"] = ret20.to_numpy()
    out["ret60"] = ret60.to_numpy()
    out["breadth"] = breadth.to_numpy()
    out["had_pullback"] = had_pullback.to_numpy()
    out["volume_ratio"] = (volume / volume_ma20.replace(0, np.nan)).to_numpy()
    out["amount_ma20_prior"] = amount_ma20_prior.to_numpy()
    out["vol40"] = vol40.to_numpy()
    out["efficiency60"] = efficiency60.to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    market_ok = out["breadth"] > 0.57
    liquidity_ok = out["amount_ma20_prior"] >= 10000.0
    trend = (
        (out["close_price"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma20"] > out["ma20_lag5"])
        & (out["ma60"] > out["ma60_lag10"])
    )
    moderate_gap = out["gap_return"].between(0.005, 0.045)
    strong_intraday = (
        (out["close_price"] > out["open_price"])
        & (out["intraday_return"] > 0.005)
        & (out["close_location"] > 0.75)
    )
    resumed = (out["close_price"] > out["ma5"]) & (out["close_price"] > out["prior_high5"])
    buy = (
        market_ok
        & liquidity_ok
        & trend
        & out["had_pullback"].fillna(False)
        & (out["prior_ret5"] < 0.0)
        & moderate_gap
        & strong_intraday
        & (out["volume_ratio"] > 0.8)
        & resumed
    )
    peak_exit = out["close_price"] < out["prior_peak15"] * 0.90
    trend_failure_exit = out["close_price"] < out["ma20"] * 0.95
    sell = peak_exit | trend_failure_exit
    out["candidate_priority"] = (
        out["ret60"].fillna(-1.0) * 0.40
        + out["ret20"].fillna(-1.0) * 0.30
        + out["intraday_return"].clip(lower=-0.1, upper=0.1).fillna(0.0) * 0.15
        + out["close_location"].fillna(0.0) * 0.10
        + out["gap_return"].clip(lower=-0.1, upper=0.1).fillna(0.0) * 0.05
        + out["efficiency60"].fillna(0.0) * 0.05
        - out["vol40"].fillna(0.0) * 0.05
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
