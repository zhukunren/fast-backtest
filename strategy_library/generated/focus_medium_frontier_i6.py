from __future__ import annotations

from strategy_library.builtin.codex_focus_medium_frontier_ge2 import (
    STRATEGY_META,
    Strategy,
    _board_timing_builder,
    build_board_time_ok as _base_build_board_time_ok,
    build_time_ok as _base_build_time_ok,
    trade_function as _base_trade_function,
)


def trade_function(df):
    return _base_trade_function(df)


def build_time_ok(stock_code: str):
    return _base_build_time_ok(stock_code)


def build_board_time_ok(board_code: str):
    return _base_build_board_time_ok(board_code)


__all__ = [
    "STRATEGY_META",
    "Strategy",
    "_board_timing_builder",
    "build_board_time_ok",
    "build_time_ok",
    "trade_function",
]
