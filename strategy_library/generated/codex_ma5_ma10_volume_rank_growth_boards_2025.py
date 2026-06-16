from __future__ import annotations

import pandas as pd

from strategy_library.builtin.common import finalize_signals, preprocess_ohlcv
from strategies.factory import create_strategy_class
from strategies.validation import validate_sort_spec_columns


STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
    },
}


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df.copy())
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(df["close"], errors="raise")
    volume = pd.to_numeric(df["volume"], errors="raise")

    ma5 = close.rolling(5, min_periods=5).mean()
    ma10 = close.rolling(10, min_periods=10).mean()

    df["ma5"] = ma5.astype(float)
    df["ma10"] = ma10.astype(float)

    buy_cond = (ma5 > ma10).fillna(False)
    sell_cond = (ma5 < ma10).fillna(False)

    # TopN ranking: prefer the highest-volume stocks among today's buy candidates.
    df["score"] = volume.fillna(0.0).astype(float)

    df = finalize_signals(df, buy_cond, sell_cond)
    validate_sort_spec_columns(df, STRATEGY_META.get("sort_spec"))
    return df


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
)
