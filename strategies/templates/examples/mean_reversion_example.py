"""Mean-reversion example for AI strategy authors."""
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
    df["ret_5"] = df["close"].pct_change(5)
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()
    df["discount_to_ma20"] = (df["close"] / df["ma20"] - 1.0).replace([np.inf, -np.inf], np.nan)

    rebound_room = (-df["discount_to_ma20"]).clip(lower=0.0, upper=0.25)
    trend_filter = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.20, upper=0.20)
    vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.15)
    df["score"] = (rebound_room + 0.3 * trend_filter - 0.5 * vol_penalty).fillna(-1e9).astype(float)

    buy_cond = (
        (df["discount_to_ma20"] <= -0.06)
        & (df["ret_5"] <= -0.03)
        & (df["ma20"] >= df["ma60"] * 0.97)
        & (pd.to_numeric(df["volume"], errors="coerce").fillna(0.0) > 0)
    )
    sell_cond = (df["close"] >= df["ma20"]) | (df["discount_to_ma20"] <= -0.14)
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    return apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
)
