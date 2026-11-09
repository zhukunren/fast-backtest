"""Long-window price discovery breakout with a volatility-aware trailing exit."""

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
    "name": "goal_2024_3x3_seed17",
    "hypothesis": "A 120-session closing-price breakout after a quiet base, when confirmed by aligned intermediate trends and controlled turnover expansion, may capture persistent leaders.",
    "universe_assumption": {"source": "runtime"},
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A long-window closing breakout with intermediate trend alignment, quiet-base qualification, and a close-based trailing failure exit.",
        "alternative": "A 60-session breakout would trade more often but may admit more false starts.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=48).mean())
    ma120 = grouped["close"].transform(lambda s: s.rolling(120, min_periods=96).mean())
    prior_high120 = grouped["close"].transform(lambda s: s.shift(1).rolling(120, min_periods=96).max())
    prior_high120_prev = prior_high120.groupby(df["stock_code"], sort=False).shift(1)
    recent_high20 = grouped["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    recent_high60 = grouped["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=48).max())
    vol20 = grouped["close"].transform(lambda s: s.pct_change().rolling(20, min_periods=16).std())
    vol60 = grouped["close"].transform(lambda s: s.pct_change().rolling(60, min_periods=48).std())
    volume_base = grouped["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    volume_long = grouped["volume"].transform(lambda s: s.shift(1).rolling(60, min_periods=48).mean())
    prior_close = grouped["close"].shift(1)
    close_location = (close - low) / (high - low).where(high > low)
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma120"] = ma120
    out["prior_high120"] = prior_high120
    out["recent_high20"] = recent_high20
    out["prior_high120_prev"] = prior_high120_prev
    out["recent_high60"] = recent_high60
    out["vol20"] = vol20
    out["vol60"] = vol60
    out["volume_ratio20"] = volume / volume_base.where(volume_base > 0)
    out["volume_ratio60"] = volume / volume_long.where(volume_long > 0)
    out["close_location"] = close_location
    out["prior_close"] = prior_close
    out["ret20"] = close / grouped["close"].shift(20) - 1.0
    out["ret60"] = close / grouped["close"].shift(60) - 1.0
    out["ret120"] = close / grouped["close"].shift(120) - 1.0
    out["one_day_return"] = close / prior_close - 1.0
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    aligned = (out["close"] > out["ma20"]) & (out["ma20"] > out["ma60"]) & (out["ma60"] > out["ma120"])
    breakout = (out["close"] > out["prior_high120"]) & (out["prior_close"] <= out["prior_high120_prev"])
    quiet_base = out["vol20"] < out["vol60"] * 0.9
    participation = out["volume_ratio20"].between(1.15, 4.0) & (out["volume_ratio60"] > 1.05)
    buy = (
        aligned
        & breakout
        & quiet_base
        & participation
        & (out["close_location"] > 0.75)
        & (out["ret20"] > 0.12)
        & (out["ret60"] > 0.22)
        & (out["ret120"] > 0.30)
    )
    trailing_failure = out["close"] < out["recent_high60"] * 0.86
    trend_failure = (out["close"] < out["ma20"]) | (out["close"] < out["ma60"] * 0.95)
    sell = trailing_failure | trend_failure
    out["candidate_priority"] = (
        out["ret120"].fillna(-1.0)
        + 0.65 * out["ret60"].fillna(-1.0)
        + 0.30 * out["ret20"].fillna(-1.0)
        + 0.05 * out["close_location"].fillna(0.0)
        - 0.2 * out["vol20"].fillna(1.0)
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
