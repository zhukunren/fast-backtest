from __future__ import annotations

from functools import lru_cache

import pandas as pd

from trading.signal_guardrails import finalize_signals, preprocess_ohlcv
from strategies.factory import create_strategy_class
from strategies.validation import validate_sort_spec_columns


STRATEGY_META = {
    "top_n": 1,
    "sort_spec": ["-score"],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
    },
}


def build_time_ok(_stock_code: str) -> pd.DataFrame:
    return pd.DataFrame(columns=["trade_date", "time_ok"])


def build_board_time_ok(_board_code: str) -> pd.DataFrame:
    return pd.DataFrame(columns=["trade_date", "time_ok", "board_time_ok"])


@lru_cache(maxsize=16)
def _board_timing_builder(board_code: str):
    def _fn(_ignored_stock_code: str) -> pd.DataFrame:
        return build_board_time_ok(board_code)

    _fn._timing_cache_by_stock = False  # type: ignore[attr-defined]
    return _fn


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df).copy()
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ma_10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma_30"] = df["close"].rolling(30, min_periods=30).mean()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_ma_20"]
    df["score"] = (
        df["ret_5"].fillna(0.0) * 100.0
        + df["ret_3"].fillna(0.0) * 50.0
        + df["vol_ratio"].fillna(1.0)
    )

    buy_cond = (df["ma_10"] > df["ma_30"]) & (df["ret_5"] > 0.0)
    sell_cond = (df["ret_3"] < -0.03) | (df["ma_10"] < df["ma_30"])
    df = finalize_signals(df, buy_cond, sell_cond)
    validate_sort_spec_columns(df, STRATEGY_META.get("sort_spec"))
    return df


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)


__all__ = [
    "STRATEGY_META",
    "Strategy",
    "_board_timing_builder",
    "build_board_time_ok",
    "build_time_ok",
    "trade_function",
]
