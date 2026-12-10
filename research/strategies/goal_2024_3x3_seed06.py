"""Short-horizon relative-value rebound within medium-term leaders."""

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
    "feature_scope": "cross_section",
    "name": "goal_2024_3x3_seed06",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_META["hypothesis"] = (
    "Short pullbacks in medium-term leaders can rebound; ranking controls relative-value selection."
)
STRATEGY_META["universe_assumption"] = {"source": "runtime"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Buy short-horizon pullbacks in stronger medium-term stocks after a positive close confirmation.",
        "buy_logic": "Use daily cross-sectional ranks of 3-day and 20-day returns, with price above its 60-day average.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    # Author contract guarantees stock/date stable ascending order before grouped shifts.
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    prev_close = grouped["close"].shift(1).astype(float)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["ret1"] = close / prev_close - 1.0
    out["ret3"] = grouped["close"].pct_change(3)
    out["ret20"] = grouped["close"].pct_change(20)
    out["ret60"] = grouped["close"].pct_change(60)
    out["ma5"] = grouped["close"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    out["ma10"] = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    out["ma20"] = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    out["ma60"] = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    out["prior_high20"] = grouped["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())
    # Ranks use only the same-date cross-section, then values are returned at original row positions.
    out["ret3_rank"] = out.groupby("trade_date", sort=False)["ret3"].rank(pct=True, method="average")
    out["ret20_rank"] = out.groupby("trade_date", sort=False)["ret20"].rank(pct=True, method="average")
    out["ret60_rank"] = out.groupby("trade_date", sort=False)["ret60"].rank(pct=True, method="average")
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    pullback = out["ret3_rank"] <= 0.12
    leader = (out["ret20_rank"] >= 0.75) & (out["ret60_rank"] >= 0.70)
    trend = (out["close"] > out["ma60"]) & (out["ma20"] > out["ma60"])
    reversal = out["ret1"] > 0
    buy = pullback & leader & trend & reversal
    sell = (out["close"] > out["ma5"] * 1.025) | (out["close"] < out["ma20"] * 0.95)
    out["candidate_priority"] = (
        (1.0 - out["ret3_rank"].fillna(1.0)) * 0.35
        + out["ret20_rank"].fillna(0.0) * 0.30
        + out["ret60_rank"].fillna(0.0) * 0.25
        + out["ret1"].clip(-0.1, 0.1).fillna(-0.1) * 0.1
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
