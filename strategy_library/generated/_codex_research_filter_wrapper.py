from __future__ import annotations

import os

import pandas as pd

from core.constants import (
    DIRECTION_BUY,
    DIRECTION_NONE,
    SIGNAL_COL_BUY,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
)
from strategies.factory import create_strategy_class
from strategy_library.generated import codex_chase_dd_control_breakout as _base


STRATEGY_META = dict(_base.STRATEGY_META)
STRATEGY_META["portfolio_num_j"] = int(os.environ.get("CODEX_RESEARCH_PORT_J", "2"))
STRATEGY_META["portfolio_num_i"] = int(os.environ.get("CODEX_RESEARCH_PORT_I", "2"))
_base.STRATEGY_META = STRATEGY_META


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return _base.build_time_ok(stock_code)


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _base.build_board_time_ok(board_code)


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    out = _base.trade_function(df)
    min_score = float(os.environ.get("CODEX_2026_MIN_SCORE", "-1000000000"))
    if min_score <= -1e8:
        return out
    dates = pd.to_datetime(out["trade_date"], errors="raise").dt.normalize()
    score = pd.to_numeric(out["score"], errors="coerce").fillna(-1e9)
    remove = dates.ge(pd.Timestamp("2026-01-01")) & score.lt(min_score) & out[SIGNAL_COL_DIRECTION].eq(DIRECTION_BUY)
    if bool(remove.any()):
        out.loc[remove, SIGNAL_COL_BUY_RAW] = False
        out.loc[remove, SIGNAL_COL_BUY] = False
        out.loc[remove, SIGNAL_COL_DIRECTION] = DIRECTION_NONE
    return out


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
