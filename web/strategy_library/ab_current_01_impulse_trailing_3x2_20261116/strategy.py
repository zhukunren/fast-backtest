"""Causal price/volume continuation; native framework owns execution."""

from __future__ import annotations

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
    "feature_scope": "cross_section",
    "name": "ab_current_01_impulse_trailing_3x2_20261116",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "impulse_quality_parameters": "{'minimum_return': 0.06, 'volume_ratio': 1.5, 'close_location': 0.8}",
    "hypothesis": "Volume-confirmed 6%-19% price impulses above the twenty-session mean may continue when the full-pool daily median return exceeds 0.5% and breadth exceeds 60%. Rank by lower mean amount with an intraday-strength adjustment.",
    "exit_rule": "Use the open following the latest qualifying price pattern as a reference. Exit after a 6% reference loss, after 12 sessions, or when the high since that reference has reached +6% and the close then falls at least 4% below that high. A fresh qualifying pattern suppresses the same-day exit intent.",
    "reference_semantics": "Causal price-pattern statistics for every stock; no actual holdings, selection, cash, orders or fills are read or simulated. The framework owns execution and T+1.",
    "alternative": "Fixed profit targets and nearby event horizons were compared with native execution; results were sensitive to the horizon.",
}


def _qualifying_impulse(out, close, amount):
    entry = out["ret1"].between(0.06, 0.19) & out["volume_ratio"].gt(1.5) & out["close_location"].gt(0.8)
    liquid = amount.gt(30000) & out["amount20"].gt(30000)
    trend = close.gt(out["ma20"])
    market = out["market_ret1"].gt(0.005) & out["breadth"].gt(0.6)
    return (entry & liquid & trend & market).fillna(False)


def _compute_panel_features(df):
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    groups = df.groupby("stock_code", sort=False)
    close = df["close"]
    for window in (5, 10, 20, 60):
        out[f"ma{window}"] = groups["close"].transform(lambda s: s.rolling(window, min_periods=window).mean())
    for window in (1, 5, 20, 60):
        out[f"ret{window}"] = close / groups["close"].shift(window) - 1.0
    out["prior_high20"] = groups["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=20).max())
    out["volume_ratio"] = df["volume"] / groups["volume"].transform(
        lambda s: s.shift(1).rolling(20, min_periods=20).mean()
    )
    out["amount20"] = groups["amount"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    out["close_location"] = (close - df["low"]) / (df["high"] - df["low"]).replace(0, np.nan)
    valid = out["ma60"].notna() & close.gt(0) & df["volume"].gt(0)
    sample = out.loc[valid, ["trade_date", "ret1"]].copy()
    sample["above20"] = close.loc[valid].gt(out.loc[valid, "ma20"]).astype(float)
    market = sample.groupby("trade_date", sort=True).agg(median_ret1=("ret1", "median"), breadth=("above20", "mean"))
    out["market_ret1"] = out["trade_date"].map(market["median_ret1"])
    out["breadth"] = out["trade_date"].map(market["breadth"])
    out["breadth_change3"] = out["trade_date"].map(market["breadth"].diff(3))
    impulse = _qualifying_impulse(out, close, df["amount"])
    out["impulse"] = impulse.astype(float)
    previous_impulse = impulse.groupby(df["stock_code"], sort=False).shift(1).fillna(False).astype(bool)
    event_open = df["open"].where(previous_impulse)
    out["event_open"] = event_open.groupby(df["stock_code"], sort=False).ffill()
    row_number = groups.cumcount().astype(float)
    event_row = row_number.where(previous_impulse).groupby(df["stock_code"], sort=False).ffill()
    out["event_age"] = row_number - event_row
    event_number = previous_impulse.astype(np.int64).groupby(df["stock_code"], sort=False).cumsum()
    out["event_peak"] = df["high"].groupby([df["stock_code"], event_number], sort=False).cummax()
    return out


def _compute_panel_signals(df):
    out = df.copy(deep=False)
    close = out["close"]
    buy = out["impulse"].gt(0.5)
    sell = (
        (
            (out["event_peak"] / out["event_open"] - 1.0).ge(0.06) & (close / out["event_peak"] - 1.0).le(-0.04)
            | (close / out["event_open"] - 1.0).le(-0.06)
            | out["event_age"].ge(12)
        )
        & ~buy
    ).fillna(False)
    score = -np.log(out["amount20"].where(out["amount20"].gt(0))) + 2 * (close / out["open"] - 1.0)
    out["candidate_priority"] = score.replace([np.inf, -np.inf], np.nan).fillna(0.0)
    return (buy, sell, out)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
