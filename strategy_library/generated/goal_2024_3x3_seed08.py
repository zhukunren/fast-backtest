"""Liquidity expansion with accelerating price trend."""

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
    "name": "goal_2024_3x3_seed08",
    "hypothesis": "Stocks with rising turnover value and accelerating medium term price strength are more likely to sustain leadership.",
    "universe_assumption": {"source": "runtime"},
    "expected_market_regimes": ["broadening bull", "sector rotation"],
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Turnover expansion aligned with accelerating price strength; slower price trend confirmation is an alternative.",
        "buy_logic": "Enter new 20-session highs when current turnover value is elevated but not extreme and short momentum accelerates over the 20-session trend.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    amount = df["amount"].astype(float)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()

    def pct(period: int) -> pd.Series:
        return grouped["close"].pct_change(period)

    out["ret5"] = pct(5)
    out["ret1"] = grouped["close"].pct_change(1)
    out["ret10"] = pct(10)
    out["ret20"] = pct(20)
    out["prior_ret5"] = grouped["close"].transform(lambda s: s.pct_change(5).shift(5))
    out["prior_high20"] = grouped["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    out["ma20"] = grouped["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    out["ma10"] = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    out["prior_high5"] = grouped["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    out["ma60"] = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    amount_avg = grouped["amount"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    out["amount_ratio"] = amount / amount_avg.replace(0, float("nan"))
    out["amount_trend"] = amount_avg / grouped["amount"].transform(
        lambda s: s.shift(1).rolling(60, min_periods=40).mean()
    ).replace(0, float("nan"))
    out["close"] = close
    out["high"] = df["high"].astype(float)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["close"] > out["prior_high20"])
        & (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ret5"] > out["prior_ret5"])
        & (out["ret20"] > 0.04)
        & out["amount_ratio"].between(1.15, 3.5)
        & (out["amount_trend"] > 0.8)
    )
    sell = (out["close"] < out["ma20"] * 0.97) | (out["ret10"] < -0.12)
    out["candidate_priority"] = (
        out["ret20"].fillna(-1) * 0.6
        + out["ret5"].fillna(-1) * 0.8
        - out["prior_ret5"].fillna(0) * 0.4
        + (out["amount_ratio"].clip(upper=3).fillna(0) - 1.0) * 0.05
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
