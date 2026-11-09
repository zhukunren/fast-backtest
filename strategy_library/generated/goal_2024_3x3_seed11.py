"""Low-volatility trend pullback with price-volume absorption confirmation."""

from __future__ import annotations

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
    "name": "goal_2024_3x3_seed11",
    "hypothesis": "A shallow pullback inside a medium-term uptrend, followed by a close recovery on stabilizing volume, may favor continuation.",
    "universe_assumption": {"source": "runtime"},
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Medium trend pullback with lower-volume retracement and renewed close strength; an alternative is a clean range breakout.",
        "buy_logic": "Require a 20-day uptrend, recent moderate drawdown from the 20-day high, a one-day recovery, and volume support.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma20_prev = grouped["close"].transform(lambda s: s.shift(5).rolling(20, min_periods=15).mean())
    prior_high20 = grouped["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())
    prior_high3 = grouped["high"].transform(lambda s: s.shift(1).rolling(3, min_periods=3).max())
    pullback_low = grouped["low"].transform(lambda s: s.rolling(5, min_periods=4).min())
    volume_base = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    ret1 = grouped["close"].pct_change()
    ret5 = grouped["close"].pct_change(5)
    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)
    vol20 = grouped["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=15).std())
    out["ma20"] = ma20
    out["ma10"] = ma10
    out["ma60"] = ma60
    out["ma20_slope"] = ma20 / ma20_prev.replace(0, pd.NA) - 1
    out["prior_high20"] = prior_high20
    out["prior_high3"] = prior_high3
    out["pullback_depth"] = pullback_low / prior_high20.replace(0, pd.NA) - 1
    out["volume_ratio"] = volume / volume_base.replace(0, pd.NA)
    out["ret1"] = ret1
    out["ret5"] = ret5
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["vol20"] = vol20
    out["close_location"] = (close - low) / (high - low).replace(0, pd.NA)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma20_slope"] > 0.035)
        & (out["ret20"] > 0.12)
        & (out["ret60"] > 0.18)
    )
    pullback = out["pullback_depth"].between(-0.10, -0.025) & (out["ret5"] < 0.015)
    recovery = (out["close"] > out["prior_high3"]) & (out["close_location"] > 0.72)
    absorption = out["volume_ratio"].between(0.75, 2.6) & (out["vol20"] < 0.07)
    buy = trend & pullback & recovery & absorption
    sell = (out["close"] < out["ma10"] * 0.99) | (out["ret5"] < -0.07) | (out["ret5"] > 0.10)
    out["candidate_priority"] = (
        out["ret20"].fillna(-1) * 0.35
        + out["ret60"].fillna(-1) * 0.25
        + out["ma20_slope"].fillna(-1) * 0.35
        - out["vol20"].fillna(1) * 1.5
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
