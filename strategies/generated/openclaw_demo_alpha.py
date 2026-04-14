from __future__ import annotations

import pandas as pd

from strategies.builtin.common import finalize_signals, preprocess_ohlcv
from strategies.factory import create_strategy_class
from strategies.validation import validate_sort_spec_columns

STRATEGY_META = {
    "top_n": 1,
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
}


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df)

    buy_cond = pd.Series(False, index=df.index)
    sell_cond = pd.Series(False, index=df.index)

    for start in range(0, len(df), 12):
        if start < len(df):
            buy_cond.iloc[start] = True
        exit_idx = min(start + 6, len(df) - 1)
        if exit_idx >= 0:
            sell_cond.iloc[exit_idx] = True

    df["score"] = 1.0
    df = finalize_signals(df, buy_cond, sell_cond)
    validate_sort_spec_columns(df, STRATEGY_META.get("sort_spec"))
    return df


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
)
