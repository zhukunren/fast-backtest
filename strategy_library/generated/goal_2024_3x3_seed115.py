"""Market breadth thrust with cross-sectional trend-diffusion entries."""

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
    "name": "goal_2024_3x3_seed115_breadth_thrust_diffusion",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "A rapid rise in the share of stocks above MA20 can signal a breadth thrust; cross-sectional leaders breaking short-term highs during that thrust may capture trend diffusion.",
    "alternative": "A slower breadth improvement gate could enter earlier in a gradual recovery but may trade more during choppy markets.",
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    daily_return = by_stock["close"].pct_change(1)
    r5 = by_stock["close"].pct_change(5)
    r20 = by_stock["close"].pct_change(20)
    r60 = by_stock["close"].pct_change(60)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=18).mean())
    ma60 = by_stock["close"].transform(lambda s: s.rolling(60, min_periods=50).mean())
    ma60_lag10 = ma60.groupby(df["stock_code"], sort=False).shift(10)
    prior_high5 = by_stock["high"].transform(lambda s: s.shift(1).rolling(5, min_periods=4).max())
    prior_close = by_stock["close"].shift(1)
    prior_peak20 = by_stock["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).max())
    volume_mean20 = by_stock["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    day_range = (high - low).where((high - low) > 0.0)
    close_location = (close - low) / day_range
    breadth_data = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "r1": daily_return}
    )
    breadth = breadth_data.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    breadth["breadth_delta10"] = breadth["breadth20"] - breadth["breadth20"].shift(10)
    r20_rank = pd.Series(r20, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    r60_rank = pd.Series(r60, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["r5"] = r5.to_numpy()
    out["r20"] = r20.to_numpy()
    out["r60"] = r60.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma60"] = ma60.to_numpy()
    out["ma60_slope10"] = (ma60 / ma60_lag10 - 1.0).to_numpy()
    out["prior_high5"] = prior_high5.to_numpy()
    out["prior_close"] = prior_close.to_numpy()
    out["drawdown20"] = (close / prior_peak20 - 1.0).to_numpy()
    out["volume_ratio"] = (volume / volume_mean20.replace(0.0, float("nan"))).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["r20_rank"] = r20_rank.to_numpy()
    out["r60_rank"] = r60_rank.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["breadth_delta10"] = df["trade_date"].map(breadth["breadth_delta10"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    breadth_thrust = (out["breadth20"] >= 0.52) & (out["breadth_delta5"] >= 0.08)
    long_trend = (
        (close > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60_slope10"] > 0)
        & (out["r20"] > 0.03)
        & (out["r60"] > 0.08)
    )
    leader = (out["r20_rank"] >= 0.85) & (out["r60_rank"] >= 0.90)
    thrust_entry = (
        (close > out["prior_high5"] * 1.01)
        & (out["prior_close"] <= out["prior_high5"])
        & (out["r5"] > 0)
        & (out["close_location"] > 0.82)
        & (out["volume_ratio"] > 1.20)
    )
    buy = (breadth_thrust & long_trend & leader & thrust_entry).fillna(False).astype(bool)
    trend_failure = (close < out["ma20"]) & (out["r5"] < 0)
    long_failure = close < out["ma60"]
    breadth_failure = out["breadth20"] < 0.34
    high_drawdown = out["drawdown20"] <= -0.15
    sell = (trend_failure | long_failure | breadth_failure | high_drawdown).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.40 * out["r60_rank"].fillna(0.0)
        + 0.26 * out["r20_rank"].fillna(0.0)
        + 0.18 * out["close_location"].fillna(0.0)
        + 0.10 * out["breadth_delta5"].clip(-0.1, 0.2).fillna(0.0)
        + 0.06 * out["volume_ratio"].clip(0.0, 3.0).fillna(0.0)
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
