"""Moving-average compression release and trend-reset entries."""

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
    "name": "goal_2024_3x3_seed88",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "When a rising 60/120-session backbone remains intact, a long compression of the 20/60-session moving-average spread followed by its first bullish recross can signal a trend reset before a mature price breakout.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A single-family trend-reset strategy enters at a first MA20/MA60 recross after sustained moving-average compression, requiring breadth, liquidity and a rising MA60/MA120 backbone; it does not use a new price-high breakout as entry.",
        "buy_logic": "Require a positive long backbone and a narrow prior spread between MA20 and MA60, then buy the first close recross above MA60 with limited opening gap, moderate volume and cross-sectional relative strength.",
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
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma120 = by["close"].transform(lambda s: s.rolling(120, min_periods=90).mean())
    prior_ma20 = ma20.groupby(df["stock_code"], sort=False).shift(1)
    prior_ma60 = ma60.groupby(df["stock_code"], sort=False).shift(1)
    ma60_lag = by["close"].transform(lambda s: s.shift(20).rolling(60, min_periods=45).mean())
    ma120_lag = by["close"].transform(lambda s: s.shift(40).rolling(120, min_periods=90).mean())
    prior_peak60 = by["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    ret1 = by["close"].pct_change()
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    ret120 = by["close"].pct_change(120)
    spread = ma20 / ma60.replace(0, np.nan) - 1
    abs_spread = spread.abs()
    prior_compression = abs_spread.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(10, min_periods=8).max()
    )
    volume_mean20 = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    amount_median20 = by["amount"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).median())
    above20 = (close > ma20).where(ma20.notna())
    breadth_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth_by_date)
    ret60_rank = ret60.groupby(df["trade_date"], sort=False).rank(pct=True, method="average")
    out["prior_close"] = prior_close
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["prior_ma20"] = prior_ma20
    out["prior_ma60"] = prior_ma60
    out["ma60_lag"] = ma60_lag
    out["ma120_lag"] = ma120_lag
    out["prior_peak60"] = prior_peak60
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret120"] = ret120
    out["ma_spread"] = spread
    out["prior_compression"] = prior_compression
    out["volume_ratio"] = volume / volume_mean20.replace(0, np.nan)
    out["amount_cny_thousand"] = amount_thousand
    out["amount_ratio"] = amount_thousand / amount_median20.replace(0, np.nan)
    out["gap_return"] = open_ / prior_close.replace(0, np.nan) - 1
    out["breadth20"] = breadth20
    out["ret60_rank"] = ret60_rank
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    broad = out["breadth20"] > 0.52
    backbone = (
        (out["close"] > out["ma120"])
        & (out["ma60"] > out["ma120"])
        & (out["ma60"] > out["ma60_lag"] * 1.01)
        & (out["ma120"] > out["ma120_lag"])
        & (out["ret120"] > 0.08)
    )
    compression = out["prior_compression"] < 0.055
    first_recross = (out["ma20"] > out["ma60"]) & (out["prior_ma20"] <= out["prior_ma60"])
    positive_close = (out["close"] > out["ma20"]) & (out["close"] > out["prior_close"]) & (out["close_location"] > 0.62)
    trading_quality = (
        out["gap_return"].between(-0.025, 0.035)
        & out["volume_ratio"].between(0.9, 2.5)
        & (out["amount_cny_thousand"] > 40_000)
        & (out["amount_ratio"] > 0.9)
        & (out["ret60_rank"] > 0.62)
    )
    buy = broad & backbone & compression & first_recross & positive_close & trading_quality
    trend_failure = out["close"] < out["ma60"]
    peak_failure = out["close"] < out["prior_peak60"] * 0.85
    sell = trend_failure | peak_failure
    out["candidate_priority"] = (
        out["ret60_rank"].fillna(0) * 0.28
        + out["ret120"].clip(-0.2, 0.7).fillna(-1) * 0.24
        + out["ret60"].clip(-0.2, 0.5).fillna(-1) * 0.20
        + (0.055 - out["prior_compression"].clip(0, 0.3).fillna(0.3)).clip(-0.3, 0.055) * 1.5
        + out["amount_ratio"].clip(0, 3).fillna(0) * 0.05
        + out["close_location"].fillna(0) * 0.10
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
