from __future__ import annotations

import numpy as np
import pandas as pd

from data.market_panel import _normalize_panel_frame
from strategies.api import BaseStrategy, finalize_signals, validate_sort_spec_columns


STRATEGY_META = {
    "execution_mode": "panel",
    "top_n": 10,
    "sort_spec": ["-score"],
    "portfolio_num_j": 5,
    "portfolio_num_i": 2,
}


def _group_rolling(grouped, column: str, window: int, operation: str):
    return grouped[column].transform(
        lambda values: getattr(values.rolling(window, min_periods=window), operation)()
    )


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    out = _normalize_panel_frame(panel.copy())
    grouped = out.groupby("stock_code", sort=False)
    close = pd.to_numeric(out["close"], errors="raise")
    volume = pd.to_numeric(out["volume"], errors="raise")
    out["prior_high_20"] = _group_rolling(grouped, "close", 20, "max").groupby(
        out["stock_code"], sort=False
    ).shift(1)
    out["prior_low_10"] = _group_rolling(grouped, "close", 10, "min").groupby(
        out["stock_code"], sort=False
    ).shift(1)
    out["ma20"] = _group_rolling(grouped, "close", 20, "mean")
    out["avg_volume_20"] = _group_rolling(grouped, "volume", 20, "mean")
    out["momentum_5"] = grouped["close"].pct_change(5)
    out["breakout_strength"] = (
        close / out["prior_high_20"] - 1.0
    ).replace([np.inf, -np.inf], np.nan)
    out["liquidity"] = (
        volume / out["avg_volume_20"]
    ).replace([np.inf, -np.inf], np.nan)
    return out


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    required = {"prior_high_20", "prior_low_10", "ma20", "avg_volume_20"}
    out = build_panel_features(panel) if not required.issubset(panel.columns) else panel.copy()
    out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    close = pd.to_numeric(out["close"], errors="raise")
    volume = pd.to_numeric(out["volume"], errors="raise")
    buy_cond = (close > out["prior_high_20"]) & (close >= out["ma20"]) & (
        volume >= out["avg_volume_20"].fillna(0.0)
    )
    sell_cond = (close < out["prior_low_10"]) | (close < out["ma20"])
    out["score"] = (
        out["breakout_strength"].fillna(-1.0) * 0.6
        + out["momentum_5"].fillna(-1.0) * 0.3
        + out["liquidity"].fillna(0.0).clip(lower=0.0, upper=5.0) * 0.1
    ).astype(float)
    out = finalize_signals(out, buy_cond, sell_cond)
    validate_sort_spec_columns(out, STRATEGY_META["sort_spec"])
    return out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    build_panel_features = staticmethod(build_panel_features)
    build_panel_signals = staticmethod(build_panel_signals)
