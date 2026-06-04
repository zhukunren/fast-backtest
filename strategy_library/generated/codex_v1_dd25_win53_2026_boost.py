from __future__ import annotations

import pandas as pd

from strategies.factory import create_strategy_class
from strategy_library.generated import codex_chase_dd_control_breakout as _base


STRATEGY_META = dict(_base.STRATEGY_META)
STRATEGY_META.update(
    {
        "portfolio_num_j": 2,
        "portfolio_num_i": 2,
    }
)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return _base.build_time_ok(stock_code)


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _base.build_board_time_ok(board_code)


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    _base.STRATEGY_META = STRATEGY_META
    return _base.trade_function(df)


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
