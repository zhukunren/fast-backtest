"""Long-trend narrow closing-range base with renewed turnover and first breakout."""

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
    "name": "goal_2024_3x3_seed71",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "In long trends, stocks with narrow 20-to-40-session closing ranges can resume upward when turnover and volume recover from a quiet base and price makes its first closing breakout.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A long-trend narrow-base breakout ranks cross-sectional relative strength and amount revival; `amount` is measured in CNY thousands and no opening-gap condition is used for entry. A slower alternative is a 40-session-only base.",
        "buy_logic": "Require a rising 60/120-session trend, narrow prior 20/40-session close ranges, muted base volume and amount followed by a turnover revival, then the first close beyond the prior 30-session high.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    amount_thousand = pd.to_numeric(df["amount"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(20).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(40).rolling(120, min_periods=90).mean())
    close_high30 = by["close"].transform(lambda s: s.shift(1).rolling(30, min_periods=24).max())
    close_low30 = by["close"].transform(lambda s: s.shift(1).rolling(30, min_periods=24).min())
    close_high20 = by["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    close_low20 = by["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).min())
    prior_close_high30 = by["close"].transform(lambda s: s.shift(2).rolling(30, min_periods=24).max())
    prior_high30 = by["high"].transform(lambda s: s.shift(1).rolling(30, min_periods=24).max())
    ret1 = by["close"].pct_change()
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    ret120 = by["close"].pct_change(120)
    vol10 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(10, min_periods=8).std())
    vol40 = ret1.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(10).rolling(40, min_periods=30).std()
    )
    volume_mean20_prior = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    volume_base20 = by["volume"].transform(lambda s: s.shift(5).rolling(20, min_periods=16).mean())
    volume_base5 = by["volume"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).mean())
    amount_mean20_prior = by["amount"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    amount_base20 = by["amount"].transform(lambda s: s.shift(5).rolling(20, min_periods=16).mean())
    amount_base5 = by["amount"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).mean())
    above20 = (close > ma20).where(ma20.notna())
    breadth_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth_by_date)
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    close_range30 = (close_high30 - close_low30) / close_low30.replace(0, np.nan)
    close_range20 = (close_high20 - close_low20) / close_low20.replace(0, np.nan)
    out["prior_close"] = prior_close
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["close_high30"] = close_high30
    out["prior_close_high30"] = prior_close_high30
    out["prior_high30"] = prior_high30
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret120"] = ret120
    out["vol10"] = vol10
    out["vol40"] = vol40
    out["volume_ratio"] = volume / volume_mean20_prior.replace(0, np.nan)
    out["volume_base_ratio"] = volume_base5 / volume_base20.replace(0, np.nan)
    out["amount_cny_thousand"] = amount_thousand
    out["amount_ratio"] = amount_thousand / amount_mean20_prior.replace(0, np.nan)
    out["amount_base_ratio"] = amount_base5 / amount_base20.replace(0, np.nan)
    out["breadth20"] = breadth20
    out["ret60_rank"] = ret60_rank
    out["close_range30"] = close_range30
    out["close_range20"] = close_range20
    out["close_location"] = (close - pd.to_numeric(df["low"], errors="coerce")) / (
        pd.to_numeric(df["high"], errors="coerce") - pd.to_numeric(df["low"], errors="coerce")
    ).replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    long_trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.015)
        & (out["ma120"] > out["ma120_lag"] * 1.005)
        & (out["ret60"] > 0.10)
        & (out["ret120"] > 0.18)
    )
    narrow_base = (
        (out["close_range20"] < 0.10)
        & (out["close_range30"] < 0.15)
        & (out["vol10"] < out["vol40"] * 0.82)
        & (out["volume_base_ratio"] < 0.90)
        & (out["amount_base_ratio"] < 0.92)
    )
    first_up_break = (out["close"] > out["prior_high30"]) & (out["prior_close"] <= out["prior_close_high30"])
    turnover_revival = (
        (out["amount_cny_thousand"] > 50_000)
        & (out["amount_ratio"] > 1.25)
        & (out["amount_base_ratio"] < 1.0)
        & (out["volume_ratio"].between(1.15, 3.5))
    )
    broad = out["breadth20"] > 0.53
    buy = (
        broad
        & long_trend
        & narrow_base
        & first_up_break
        & turnover_revival
        & (out["ret60_rank"] > 0.72)
        & (out["close_location"] > 0.72)
    )
    sell = (out["close"] < out["ma20"] * 0.97) | (out["close"] < out["ma60"])
    out["candidate_priority"] = (
        out["ret60_rank"].fillna(0) * 0.28
        + out["ret120"].clip(-0.2, 0.8).fillna(-1) * 0.25
        + out["ret60"].clip(-0.2, 0.6).fillna(-1) * 0.20
        + out["amount_ratio"].clip(0, 4).fillna(0) * 0.08
        + out["close_location"].fillna(0) * 0.10
        - out["vol10"].clip(upper=0.1).fillna(0.1) * 0.25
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
