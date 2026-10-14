"""Author timing helpers operating exclusively on a supplied public frame."""

from contextlib import contextmanager
from contextvars import ContextVar

import numpy as np
import pandas as pd

_CURRENT = ContextVar("public_timing_input", default=None)


@contextmanager
def timing_input(kind, code, frame):
    token = _CURRENT.set((kind, code, frame))
    try:
        yield
    finally:
        _CURRENT.reset(token)


def _frame(kind, code, columns):
    current = _CURRENT.get()
    if current is None or current[:2] != (kind, code):
        raise ValueError("timing inputs must be provided by the service")
    result = current[2].copy(deep=True)
    if columns is not None:
        result = result.loc[:, list(columns)]
    return result


def read_index_timing_frame(index_code, symbol_code, *, columns=None):
    return _frame("index", index_code, columns)


def read_board_timing_frame(board_code, *, columns=None):
    return _frame("board", board_code, columns)


def _flags(values, index):
    if isinstance(values, pd.Series) and not values.index.equals(index):
        raise ValueError("timing index is not aligned")
    values = np.asarray(values)
    if values.dtype != np.dtype(bool) or values.ndim != 1 or len(values) != len(index):
        raise ValueError("timing flags must be aligned boolean arrays")
    return values


def build_index_time_ok(*, strategy_meta, build_index_timing_signal, stock_code):
    frame = read_index_timing_frame(
        strategy_meta.get("index_code", "399006.SZ"), stock_code, columns=strategy_meta.get("index_timing_columns")
    )
    frame["time_ok"] = _flags(build_index_timing_signal(frame.copy(deep=True)), frame.index)
    return frame


def build_board_time_ok(*, strategy_meta, build_board_timing_signal, board_code):
    frame = read_board_timing_frame(board_code, columns=strategy_meta.get("board_timing_columns"))
    frame["board_time_ok"] = _flags(build_board_timing_signal(frame.copy(deep=True)), frame.index)
    frame["time_ok"] = frame["board_time_ok"]
    return frame.loc[:, ["trade_date", "time_ok", "board_time_ok"]]


__all__ = ("read_index_timing_frame", "read_board_timing_frame", "build_index_time_ok", "build_board_time_ok")
