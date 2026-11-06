"""Minimal stock-isolation fixture retaining the tested rolling/candle columns."""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, compute_feature_batch, compute_signal_batch

FEATURE_COLUMNS = (
    "ret_1",
    "ret_3",
    "ret_5",
    "ret_20",
    "ret_60",
    "prev_ret_1",
    "ma5",
    "ma10",
    "ma_fast",
    "ma_mid",
    "ma_slow",
    "ma20",
    "ma60",
    "high_20_prior",
    "vol_ma_20",
    "vol_ma_30",
    "vol_ratio20",
    "vol_ratio",
    "range_pct",
    "close_pos",
    "body_pct",
    "body_pct_abs",
    "lower_shadow_pct",
    "upper_shadow_pct",
)


def _group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _group_shifted_rolling_max(panel: pd.DataFrame, grouped, column: str, window: int) -> pd.Series:
    shifted = grouped[column].shift(1)
    return (
        shifted.groupby(panel["stock_code"], sort=False)
        .rolling(window, min_periods=window)
        .max()
        .reset_index(level=0, drop=True)
    )


def _compute_panel_features(panel):
    panel = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    grouped = panel.groupby("stock_code", sort=False)
    close = panel["close"]
    panel["ret_1"] = close / grouped["close"].shift(1) - 1.0
    panel["ret_3"] = close / grouped["close"].shift(3) - 1.0
    panel["ret_5"] = close / grouped["close"].shift(5) - 1.0
    panel["ret_20"] = close / grouped["close"].shift(20) - 1.0
    panel["ret_60"] = close / grouped["close"].shift(60) - 1.0
    panel["prev_ret_1"] = panel["ret_1"].groupby(panel["stock_code"], sort=False).shift(1)

    panel["ma5"] = _group_rolling_mean(grouped, "close", 5)
    panel["ma10"] = _group_rolling_mean(grouped, "close", 10)
    panel["ma_fast"] = _group_rolling_mean(grouped, "close", 20)
    panel["ma_mid"] = _group_rolling_mean(grouped, "close", 60)
    panel["ma_slow"] = _group_rolling_mean(grouped, "close", 120)
    panel["ma20"] = panel["ma_fast"]
    panel["ma60"] = panel["ma_mid"]

    panel["high_20_prior"] = _group_shifted_rolling_max(panel, grouped, "high", 20)
    panel["vol_ma_20"] = _group_rolling_mean(grouped, "volume", 20)
    panel["vol_ma_30"] = _group_rolling_mean(grouped, "volume", 30)
    panel["vol_ratio20"] = (panel["volume"] / panel["vol_ma_20"]).replace([np.inf, -np.inf], np.nan)
    panel["vol_ratio"] = (panel["volume"] / panel["vol_ma_30"]).replace([np.inf, -np.inf], np.nan)
    panel["range_pct"] = (panel["high"] - panel["low"]) / panel["close"]

    candle_range = (panel["high"] - panel["low"]).replace(0, np.nan)
    panel["close_pos"] = ((panel["close"] - panel["low"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["body_pct"] = ((panel["close"] - panel["open"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    body_abs = (panel["close"] - panel["open"]).abs()
    panel["body_pct_abs"] = (body_abs / candle_range).replace([np.inf, -np.inf], np.nan)
    lower_shadow = (panel[["open", "close"]].min(axis=1) - panel["low"]).clip(lower=0)
    upper_shadow = (panel["high"] - panel[["open", "close"]].max(axis=1)).clip(lower=0)
    panel["lower_shadow_pct"] = (lower_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    return panel


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "sort_spec": ["-score"],
        "portfolio_num_j": 2,
        "portfolio_num_i": 2,
        "use_index_timing": True,
        "use_board_timing": False,
    }

    def compute_features(self, panel):
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def build_time_ok(self, _stock_code):
        return pd.DataFrame({"trade_date": pd.Series(dtype="datetime64[ns]"), "time_ok": pd.Series(dtype=bool)})

    def compute_signals(self, panel):
        return compute_signal_batch(panel, _signals)


def _signals(frame):
    out = frame.copy()
    out["score"] = out["ret_20"].fillna(0.0)
    return (out["ma20"] > out["ma60"]).fillna(False), (out["ma20"] < out["ma60"]).fillna(False), out
