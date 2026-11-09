"""Mutually exclusive market-regime switch between gap continuation and slow trend bases."""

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
    "name": "goal_2024_3x3_seed74",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "Switch exclusively by causal same-day market breadth, median five-day return, and median realized volatility: select gap continuation leaders in strong, active regimes and low-volatility slow-trend bases in stable regimes.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A mutually exclusive market-state switch chooses a gap/liquidity continuation sleeve only in strong active breadth states, and a low-volatility slow-trend first-break sleeve in stable breadth states. `amount` is in CNY thousands.",
        "buy_logic": "The active state requires strong breadth plus positive market median return and sufficient market volatility, then a liquid gap-up trend candidate. Otherwise, only a stable low-volatility broad state can select an efficient 20/60/120-session slow trend on a first 40-session high break.",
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
    amount_thousand = pd.to_numeric(df["amount"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma30 = by["close"].transform(lambda s: s.rolling(30, min_periods=24).mean())
    ma40 = by["close"].transform(lambda s: s.rolling(40, min_periods=32).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(20).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(40).rolling(120, min_periods=90).mean())
    high20 = by["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    prior_high20 = by["high"].transform(lambda s: s.shift(2).rolling(20, min_periods=16).max())
    high40 = by["high"].transform(lambda s: s.shift(1).rolling(40, min_periods=32).max())
    prior_high40 = by["high"].transform(lambda s: s.shift(2).rolling(40, min_periods=32).max())
    peak60_prior = by["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    ret1 = by["close"].pct_change()
    ret5 = by["close"].pct_change(5)
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    ret120 = by["close"].pct_change(120)
    path60 = (
        close.groupby(df["stock_code"], sort=False)
        .diff()
        .abs()
        .groupby(df["stock_code"], sort=False)
        .transform(lambda s: s.rolling(60, min_periods=45).sum())
    )
    efficiency60 = abs(close - by["close"].shift(60)) / path60.replace(0, np.nan)
    vol20 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).std())
    vol40 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(40, min_periods=32).std())
    tr = pd.concat([(high - low), (high - prior_close).abs(), (low - prior_close).abs()], axis=1).max(axis=1)
    atr20 = tr.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).mean())
    volume_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    volume_std20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).std())
    volume_cv20 = volume_std20 / volume_mean20.replace(0, np.nan)
    amount_mean20 = by["amount"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    above20 = (close > ma20).where(ma20.notna())
    breadth20 = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    market_source = pd.DataFrame({"trade_date": df["trade_date"], "ret5": ret5, "vol20": vol20})
    market_state = market_source.groupby("trade_date", sort=False).median().sort_index()
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    out["prior_close"] = prior_close
    out["ma20"] = ma20
    out["ma30"] = ma30
    out["ma40"] = ma40
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["high20"] = high20
    out["prior_high20"] = prior_high20
    out["high40"] = high40
    out["prior_high40"] = prior_high40
    out["peak60_prior"] = peak60_prior
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret120"] = ret120
    out["efficiency60"] = efficiency60
    out["vol20"] = vol20
    out["vol40"] = vol40
    out["atr20_pct"] = atr20 / close.replace(0, np.nan)
    out["volume_ratio"] = volume / volume_mean20.replace(0, np.nan)
    out["volume_cv20"] = volume_cv20
    out["amount_cny_thousand"] = amount_thousand
    out["amount_ratio"] = amount_thousand / amount_mean20.replace(0, np.nan)
    out["gap_return"] = open_ / prior_close.replace(0, np.nan) - 1
    out["breadth20"] = df["trade_date"].map(breadth20)
    out["market_median_ret5"] = df["trade_date"].map(market_state["ret5"])
    out["market_median_vol20"] = df["trade_date"].map(market_state["vol20"])
    out["ret60_rank"] = ret60_rank
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["ma20_gap"] = close / ma20.replace(0, np.nan) - 1
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    # Exclusive market regimes: strong active trend for B; stable broad market for A.
    gap_regime = (out["breadth20"] > 0.62) & (out["market_median_ret5"] > 0.015) & (out["market_median_vol20"] > 0.022)
    stable_regime = ~gap_regime & (out["breadth20"] > 0.56) & (out["market_median_vol20"] < 0.030)
    trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.01)
        & (out["ret60"] > 0.08)
    )

    # B: gap and liquidity continuation only in the strong, active regime.
    b_raw = (
        gap_regime
        & trend
        & out["gap_return"].between(0.025, 0.06)
        & (out["close"] > out["high20"])
        & (out["prior_close"] <= out["prior_high20"])
        & (out["close"] > out["open"])
        & (out["close"] > out["prior_close"] * 1.05)
        & (out["close_location"] > 0.85)
        & out["volume_ratio"].between(1.8, 4.2)
        & (out["amount_cny_thousand"] > 150_000)
        & (out["amount_ratio"] > 1.4)
        & (out["ret60_rank"] > 0.90)
    )
    # A: slow low-volatility first breakout only in the stable regime.
    a_raw = (
        stable_regime
        & trend
        & (out["ma120"] > out["ma120_lag"] * 1.005)
        & (out["ret120"] > 0.25)
        & (out["efficiency60"] > 0.36)
        & (out["vol40"] < 0.038)
        & (out["atr20_pct"] < 0.048)
        & (out["volume_cv20"] < 1.5)
        & (out["close"] > out["high40"] * 1.002)
        & (out["prior_close"] <= out["prior_high40"])
        & out["gap_return"].between(-0.022, 0.028)
        & out["volume_ratio"].between(0.8, 1.52)
        & (out["ma20_gap"] < 0.14)
    )
    buy = a_raw | b_raw

    # Shared price-only risk exits preserve causal framework-owned position state.
    sell = (out["close"] < out["ma30"]) | (out["close"] < out["peak60_prior"] * 0.84)
    a_priority = (
        2.10
        + out["efficiency60"].clip(0, 1).fillna(0) * 0.25
        + out["ret120"].clip(-0.2, 0.8).fillna(-1) * 0.18
        + out["breadth20"].fillna(0) * 0.12
        - out["vol40"].clip(upper=0.1).fillna(0.1) * 0.45
        - out["volume_cv20"].clip(0, 5).fillna(5) * 0.015
    )
    b_priority = (
        3.05
        + out["ret60_rank"].fillna(0) * 0.35
        + out["ret60"].clip(-0.2, 0.8).fillna(-1) * 0.22
        + out["gap_return"].clip(0, 0.1).fillna(0) * 0.9
        + out["amount_ratio"].clip(0, 4).fillna(0) * 0.025
    )
    out["candidate_priority"] = np.where(b_raw, b_priority, a_priority)
    out["market_regime"] = np.where(gap_regime, 1.0, np.where(stable_regime, 2.0, 0.0))
    out["signal_family"] = np.where(b_raw, 2.0, np.where(a_raw, 1.0, 0.0))
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
