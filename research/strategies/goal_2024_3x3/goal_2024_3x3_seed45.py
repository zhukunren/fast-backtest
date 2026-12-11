"""Short-horizon oversold recovery within an improving broad-market uptrend."""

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
    "name": "goal_2024_3x3_seed45_short_oversold_recovery",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "A sharp two-to-five session pullback that recovers a short moving average inside a medium-term uptrend has favorable mean-reversion odds when market breadth improves.",
    "alternative": "A slower ten-session pullback/reclaim could reduce noise but may enter after more of the rebound is complete.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    r2 = by_stock["close"].pct_change(2)
    r5 = by_stock["close"].pct_change(5)
    r20 = by_stock["close"].pct_change(20)
    ma5 = by_stock["close"].transform(lambda s: s.rolling(5, min_periods=5).mean())
    ma10 = by_stock["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    ma50 = by_stock["close"].transform(lambda s: s.rolling(50, min_periods=50).mean())
    prev_close = by_stock["close"].shift(1)
    prev_ma5 = ma5.groupby(df["stock_code"], sort=False).shift(1)
    peak10_prior = by_stock["close"].transform(lambda s: s.rolling(10, min_periods=7).max().shift(1))
    trough5 = by_stock["close"].transform(lambda s: s.rolling(5, min_periods=4).min())
    pullback = trough5 / peak10_prior - 1.0
    breadth_source = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "return5": r5}
    )
    breadth = breadth_source.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), market_return5=("return5", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    r20_rank = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["r2"] = r2.to_numpy()
    out["r5"] = r5.to_numpy()
    out["r20"] = r20.to_numpy()
    out["ma5"] = ma5.to_numpy()
    out["ma10"] = ma10.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma50"] = ma50.to_numpy()
    out["prev_close"] = prev_close.to_numpy()
    out["prev_ma5"] = prev_ma5.to_numpy()
    out["pullback5_from_peak10"] = pullback.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["market_return5"] = df["trade_date"].map(breadth["market_return5"]).to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    market_ok = (out["breadth20"] >= 0.54) & (out["breadth_delta5"] >= 0.0)
    medium_trend = (close > out["ma50"]) & (out["ma20"] > out["ma50"]) & (out["r20"] > 0.02)
    oversold = (out["r2"] <= -0.025) | (out["pullback5_from_peak10"] <= -0.06)
    reclaim_event = (close > out["ma5"]) & (out["prev_close"] <= out["prev_ma5"])
    reversal = (out["r2"] > 0.005) & (out["r5"] > -0.015)
    buy = (market_ok & medium_trend & oversold & reclaim_event & reversal).fillna(False).astype(bool)
    # Cut a failed short-term recovery only when medium-term momentum is weak;
    # stronger trends retain the wider MA20/MA50 exit to preserve the right tail.
    failed_recovery = (close < out["ma10"]) & (out["r2"] < -0.01) & (out["r20"] < 0.08)
    trend_failure = (close < out["ma20"]) & (out["r5"] < 0)
    sell = failed_recovery | trend_failure | (close < out["ma50"])
    sell = sell.fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.45 * out["r20_rank"].fillna(0.0)
        + 0.25 * out["breadth20"].fillna(0.0)
        + 0.20 * out["r2"].clip(-0.08, 0.08).fillna(0.0)
        + 0.10 * out["market_return5"].clip(-0.1, 0.1).fillna(0.0)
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
