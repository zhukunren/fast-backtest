"""REFERENCE_ONLY: compact formula-bearing OHLCV example.

Use `strategies/templates/iterative_template.py` as the unique default for real
strategies. This file directly wires panel hooks only to demonstrate and regress
the public signal contract; its formula and layout are not defaults to copy.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import create_strategy_class, preprocess_ohlcv
from strategies.api import apply_guardrails


STRATEGY_META = {
    "execution_mode": "panel",
    "sort_spec": ["-score"],
    "use_market_features": False,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}


def _build_signal_frame(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df.copy())
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    df["ret_1"] = df["close"].pct_change(1)
    df["mom_20"] = df["close"].pct_change(20)
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)

    trend = (df["ma20"] / df["ma60"] - 1.0).replace([np.inf, -np.inf], np.nan)
    df["score"] = (trend + df["mom_20"] + 0.2 * (df["vol_ratio"] - 1.0)).fillna(-1e9).astype(float)

    buy_cond = (df["ma20"] > df["ma60"]) & (df["mom_20"] > 0.03) & (df["vol_ratio"] > 1.1)
    sell_cond = (df["ma20"] < df["ma60"]) | (df["mom_20"] < -0.05)
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    return apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


def _panel_apply(panel: pd.DataFrame) -> pd.DataFrame:
    ordered = panel.sort_values(["stock_code", "trade_date"], kind="mergesort")
    frames = [_build_signal_frame(group.copy()) for _, group in ordered.groupby("stock_code", sort=False)]
    return pd.concat(frames, ignore_index=True) if frames else ordered.iloc[0:0].copy()


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    return _panel_apply(panel)


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    return _panel_apply(panel)


Strategy = create_strategy_class(
    strategy_meta=STRATEGY_META,
    build_panel_features=build_panel_features,
    build_panel_signals=build_panel_signals,
)
