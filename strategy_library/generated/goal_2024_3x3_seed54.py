"""Growth-board expansion, shallow consolidation, and first high reclaim."""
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
    "name": "goal_2024_3x3_seed54_growth_expansion_consolidation",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share_growth_board", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "On 20-percent-limit growth boards, strong expansion followed by a one-to-four-session shallow pause can resume when price first reclaims its short-term high on a strong close and healthy board breadth/liquidity.",
    "alternative": "A longer consolidation with a lower breakout threshold could capture slower continuations but may admit failed bases.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    amount = pd.to_numeric(df["amount"], errors="coerce")
    open_price = pd.to_numeric(df["open"], errors="coerce")
    r1 = by_stock["close"].pct_change(1)
    r5 = by_stock["close"].pct_change(5)
    r10 = by_stock["close"].pct_change(10)
    r20 = by_stock["close"].pct_change(20)
    ma10 = by_stock["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma50 = by_stock["close"].transform(lambda s: s.rolling(50, min_periods=50).mean())
    prior_high3 = by_stock["high"].transform(lambda s: s.rolling(3, min_periods=3).max().shift(1))
    prior_high15 = by_stock["high"].transform(lambda s: s.rolling(15, min_periods=10).max().shift(1))
    prior_close = by_stock["close"].shift(1)
    consolidation_days = (r1 < 0).astype(float).groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(4, min_periods=4).sum()
    )
    amount_mean5 = by_stock["amount"].transform(lambda s: s.rolling(5, min_periods=4).mean())
    amount_mean20 = by_stock["amount"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    day_range = (high - low).where((high - low) > 0)
    close_location = (close - low) / day_range
    breadth_input = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "r1": r1}
    )
    breadth = breadth_input.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    r20_rank = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["open_price"] = open_price.to_numpy()
    out["close_price"] = close.to_numpy()
    out["prior_close"] = prior_close.to_numpy()
    out["r1"] = r1.to_numpy()
    out["r5"] = r5.to_numpy()
    out["r10"] = r10.to_numpy()
    out["r20"] = r20.to_numpy()
    out["ma10"] = ma10.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma50"] = ma50.to_numpy()
    out["prior_high3"] = prior_high3.to_numpy()
    out["prior_high15"] = prior_high15.to_numpy()
    out["pullback15"] = (close / prior_high15 - 1.0).to_numpy()
    out["consolidation_days"] = consolidation_days.to_numpy()
    out["amount_now"] = amount.to_numpy()
    out["amount_mean5"] = amount_mean5.to_numpy()
    out["amount_mean20"] = amount_mean20.to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = out["close_price"]
    market_quality = (out["breadth20"] >= 0.55) & (out["breadth_delta5"] > 0.0)
    trend = (close > out["ma20"]) & (out["ma20"] > out["ma50"]) & (out["r20"] > 0.08)
    expansion = (out["r5"] >= 0.09) | (out["r10"] >= 0.18)
    shallow_pause = (
        out["consolidation_days"].between(1, 4)
        & out["pullback15"].between(-0.12, -0.015)
        & (close >= out["ma20"] * 0.97)
        & (close <= out["ma10"] * 1.10)
    )
    reclaim = (close > out["prior_high3"]) & (out["prior_close"] <= out["prior_high3"])
    liquidity = (out["amount_mean20"] >= 25000.0) & (out["amount_now"] >= out["amount_mean5"] * 1.05)
    buy = (
        market_quality
        & trend
        & expansion
        & shallow_pause
        & reclaim
        & liquidity
        & (out["close_location"] > 0.72)
    ).fillna(False).astype(bool)
    peak_drawdown = close / out["prior_high15"] - 1.0
    trend_break = (close < out["ma20"]) & (out["r5"] < 0)
    sell = (peak_drawdown <= -0.12) | trend_break | (close < out["ma50"])
    sell = sell.fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.38 * out["r20_rank"].fillna(0.0)
        + 0.22 * out["r10"].clip(-0.2, 0.3).fillna(0.0)
        + 0.18 * out["breadth20"].fillna(0.0)
        + 0.12 * out["close_location"].fillna(0.0)
        + 0.10 * (out["amount_now"] / out["amount_mean20"]).clip(0.0, 3.0).fillna(0.0)
    )
    return buy, sell, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
