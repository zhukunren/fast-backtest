"""Minimal OHLCV-only example for AI strategy authors.

Copy `strategies/templates/template.py` for real strategies. This compact
example only demonstrates the signal contract.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails
from trading.signal_guardrails import preprocess_ohlcv


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_features": False,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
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


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
)
