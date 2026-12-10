"""Secondary repair after a sharp decline inside an established uptrend."""

from __future__ import annotations

import pandas as pd
import numpy as np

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
    "name": "goal_2024_3x3_seed10",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "A sharp pullback in a medium-term uptrend may create a repair entry when price closes strongly and reclaims short-term structure.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["uptrend with intermittent corrections"],
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Buy a strong close after a sharp pullback if the medium-term trend remains positive.",
        "buy_logic": "A 3–8 day decline or down gap is followed by a bullish close near the day's high, above the prior close and within a rising 60-day trend.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    open_ = df["open"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    prev_close = grouped["close"].shift(1).astype(float)
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma60_lag10 = grouped["close"].transform(lambda s: s.shift(10).rolling(60, min_periods=45).mean())
    ret3 = grouped["close"].pct_change(3)
    ret8 = grouped["close"].pct_change(8)
    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)
    prev_low5 = grouped["low"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).min())
    prev_high1 = grouped["high"].shift(1)
    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    close_location = (close - low) / (high - low).replace(0, np.nan)
    down_gap = open_ / prev_close - 1.0
    out["ma20"] = ma20
    out["ma10"] = ma10
    out["ma60"] = ma60
    out["ma60_lag10"] = ma60_lag10
    out["ret3"] = ret3
    out["ret8"] = ret8
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["down_gap"] = down_gap
    out["reclaim5"] = close / prev_low5 - 1.0
    out["prior_high1"] = prev_high1
    out["close_location"] = close_location
    out["daily_rebound"] = close / prev_close - 1.0
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma60_lag10"])
        & (out["ret60"] > 0.20)
    )
    pullback = out["ret8"].between(-0.10, -0.025) | out["ret3"].between(-0.07, -0.02)
    repair = (out["daily_rebound"] > 0.025) & (out["close"] > out["prior_high1"]) & (out["close_location"] > 0.80)
    buy = trend & pullback & repair & (out["ret20"] > -0.04) & (out["reclaim5"] > 0.04)
    sell = (out["close"] < out["ma10"] * 0.99) | (out["close"] < out["ma60"] * 0.96)
    out["candidate_priority"] = (
        out["ret60"].fillna(-1.0) * 0.45
        + out["daily_rebound"].clip(-0.05, 0.08).fillna(-1.0) * 1.8
        + out["close_location"].fillna(0.0) * 0.12
        - out["ret8"].abs().fillna(1.0) * 0.25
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
