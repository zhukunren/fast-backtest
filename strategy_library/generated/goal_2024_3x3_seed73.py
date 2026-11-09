"""Two-sleeve priority-ranked strategy with capped gap leaders and slow low-vol breakouts."""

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
    "name": "goal_2024_3x3_seed73",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "Combine a high-win low-volatility slow-trend breakout sleeve with a capped set of high-strength gap/liquidity continuation candidates to add right-tail contribution without allowing the B sleeve to occupy more than three daily TopN slots.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A priority-layered blend caps daily gap continuation candidates at three and gives them the top three priority bands; low-volatility slow-trend first breaks rank into the remaining 3x3 slots. `amount` is CNY thousands.",
        "buy_logic": "A sleeve buys an efficient low-volatility 20/60/120-session trend on its first 40-session closing-high cross without gap chasing. B sleeve buys among the top three same-day ranked strong gap-up, liquid trend leaders.",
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
    vol40 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(40, min_periods=32).std())
    tr = pd.concat([(high - low), (high - prior_close).abs(), (low - prior_close).abs()], axis=1).max(axis=1)
    atr20 = tr.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(20, min_periods=16).mean())
    volume_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    volume_std = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).std())
    volume_cv20 = volume_std / volume_mean.replace(0, np.nan)
    amount_mean20 = by["amount"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    above20 = (close > ma20).where(ma20.notna())
    breadth_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth_by_date)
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
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret120"] = ret120
    out["efficiency60"] = efficiency60
    out["vol40"] = vol40
    out["atr20_pct"] = atr20 / close.replace(0, np.nan)
    out["volume_ratio"] = volume / volume_mean.replace(0, np.nan)
    out["volume_cv20"] = volume_cv20
    out["amount_cny_thousand"] = amount_thousand
    out["amount_ratio"] = amount_thousand / amount_mean20.replace(0, np.nan)
    out["gap_return"] = open_ / prior_close.replace(0, np.nan) - 1
    out["breadth20"] = breadth20
    out["ret60_rank"] = ret60_rank
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["ma20_gap"] = close / ma20.replace(0, np.nan) - 1
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    broad = out["breadth20"] > 0.54
    shared_trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.01)
        & (out["ret60"] > 0.08)
    )

    # A sleeve: low-volatility slow trend, first 40-session break and orderly gap.
    a_raw = (
        broad
        & shared_trend
        & (out["ret120"] > 0.25)
        & (out["ma120"] > out["ma120_lag"] * 1.005)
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

    # B sleeve: strong gap/liquidity continuation, candidates ranked once per date.
    b_raw = (
        broad
        & shared_trend
        & (out["gap_return"].between(0.03, 0.06))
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
    b_strength = (
        out["ret60_rank"].fillna(0) * 0.45
        + out["ret60"].clip(-0.2, 0.8).fillna(-1) * 0.25
        + out["gap_return"].clip(0, 0.1).fillna(0) * 1.2
        + out["close_location"].fillna(0) * 0.15
        + out["amount_ratio"].clip(0, 4).fillna(0) * 0.03
    )
    b_daily_rank = b_strength.where(b_raw).groupby(out["trade_date"], sort=False).rank(method="first", ascending=False)
    b_family = b_raw & (b_daily_rank <= 1)
    a_family = a_raw & ~b_family
    buy = a_family | b_family

    # Shared observable price exits; no account or entry-family state is reconstructed.
    trend_failure = out["close"] < out["ma30"]
    wide_peak_stop = out["close"] < out["peak60_prior"] * 0.84
    sell = trend_failure | wide_peak_stop

    # B candidates always rank above A but are capped at three per date; A fills the rest.
    a_priority = (
        2.10
        + out["efficiency60"].clip(0, 1).fillna(0) * 0.25
        + out["ret120"].clip(-0.2, 0.8).fillna(-1) * 0.18
        + out["breadth20"].fillna(0) * 0.12
        - out["vol40"].clip(upper=0.1).fillna(0.1) * 0.45
        - out["volume_cv20"].clip(0, 5).fillna(5) * 0.015
    )
    b_priority = 3.05 + b_strength.fillna(0) * 0.25
    out["candidate_priority"] = np.where(b_family, b_priority, a_priority)
    out["signal_family"] = np.where(b_family, 2.0, np.where(a_family, 1.0, 0.0))
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
