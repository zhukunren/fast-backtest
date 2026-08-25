"""Next-open net-value calculation."""
from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import COL_TRADE_DATE, SIGNAL_COL_DIRECTION
from core.exceptions import ConfigurationError
from core.normalizers import normalize_direction_series
from core.returns_calculator import compute_positions_and_returns
from .positions_cost_helpers import _apply_position_costs, _build_trade_return, _force_final_exit_next_open
from .positions_runtime_helpers import (
    _apply_pending_open_exit_returns,
    _build_entry_exit_from_direction,
    _buy_exec_price_series,
    _filter_invalid_execution_prices,
    _normalize_buy_timing,
    _numeric_quote_array,
    _prepare_trade_frame,
    _stable_net_value,
    _use_net_value_jit,
)
from .quote_utils import build_last_valid_mark_prices


def add_position_and_returns(
    df: pd.DataFrame,
    *,
    execution_policy=None,
    apply_costs: bool = True,
    cfg=None,
) -> pd.DataFrame:
    """Calculate next-open position and return series."""
    df = _prepare_trade_frame(df, date_col=COL_TRADE_DATE)
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    df[SIGNAL_COL_DIRECTION] = direction
    buy_timing = _normalize_buy_timing(execution_policy)
    entry, exit_, allow_intraday = _build_entry_exit_from_direction(
        direction,
        buy_timing=buy_timing,
        sell_timing="next_open",
        allow_intraday=False,
        shift_t1_sell=False,
    )
    raw_open_arr = _numeric_quote_array(df, "open")
    raw_close_arr = _numeric_quote_array(df, "close")
    entry, exit_, exit_price_types = _filter_invalid_execution_prices(
        entry,
        exit_,
        open_arr=raw_open_arr,
        close_arr=raw_close_arr,
        buy_timing=buy_timing,
        sell_timing="next_open",
        allow_intraday=allow_intraday,
    )
    close_arr = build_last_valid_mark_prices(raw_open_arr, raw_close_arr)
    positions, buy_exec, sell_exec, daily_returns = compute_positions_and_returns(
        raw_open_arr,
        close_arr,
        entry,
        exit_,
        allow_intraday=allow_intraday,
        buy_timing=buy_timing,
        sell_timing="next_open",
        prefer_jit=_use_net_value_jit(cfg),
    )
    daily_returns = _apply_pending_open_exit_returns(
        daily_returns,
        sell_exec=sell_exec,
        exit_price_types=exit_price_types,
        open_arr=raw_open_arr,
        mark_close_arr=close_arr,
    )
    df["position"] = positions
    df["buy_price"] = _buy_exec_price_series(df, buy_exec=buy_exec, buy_timing=buy_timing)
    sell_price_arr = np.full(len(df), np.nan, dtype="float64")
    for idx in np.flatnonzero(sell_exec):
        sell_price_arr[idx] = raw_open_arr[idx] if exit_price_types[idx] == "open" else raw_close_arr[idx]
    df["sell_price"] = sell_price_arr
    df["daily_return"] = daily_returns
    df["net_value"] = _stable_net_value(daily_returns)
    final_close = raw_close_arr[-1] if len(raw_close_arr) else None
    df = _force_final_exit_next_open(df, force_sell_price=final_close)
    buy_exec_ser = pd.Series(buy_exec, index=df.index, dtype=bool)
    sell_exec_ser = pd.Series(sell_exec, index=df.index, dtype=bool)
    if len(df) and pd.notna(df["sell_price"].iloc[-1]) and not bool(sell_exec_ser.iloc[-1]):
        sell_exec_ser.iloc[-1] = True
    df["trade_return"] = _build_trade_return(df["buy_price"], df["sell_price"], sell_exec=sell_exec_ser)
    if apply_costs:
        if cfg is None:
            raise ConfigurationError("add_position_and_returns 需要显式传入 cfg（当 apply_costs=True）。")
        df = _apply_position_costs(df, buy_exec=buy_exec_ser, sell_exec=sell_exec_ser, cfg=cfg)
    return df


__all__ = ["add_position_and_returns"]
