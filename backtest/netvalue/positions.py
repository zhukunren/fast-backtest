"""Stable public facade for net-value position calculations."""
from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import (
    COL_TRADE_DATE,
    DEFAULT_LOT_SIZE,
    DIRECTION_BUY,
    DIRECTION_SELL,
    FLOAT_TOLERANCE,
    SIGNAL_COL_DIRECTION,
)
from core.exceptions import ConfigurationError
from core.logging import log_warn
from ..costs import get_tc, is_cost_enabled
from . import positions_cash as _cash
from . import positions_close as _close
from . import positions_next_open as _next_open
from . import positions_runtime_helpers as _runtime
from .positions_runtime_helpers import _compile_close_return_jit as _compile_close_return_jit_impl
from .positions_runtime_helpers import (
    NetValueRuntime,
    _NET_VALUE_RUNTIME,
    _apply_pending_open_exit_returns,
    _build_entry_exit_from_direction,
    _buy_exec_price_series,
    _clip_trailing_price_nan_rows,
    _filter_invalid_execution_prices,
    _normalize_buy_timing,
    _numeric_quote_array,
    _prepare_trade_frame,
    _stable_net_value,
    _use_net_value_jit,
)
from .positions_cost_helpers import (
    _apply_cash_accounting,
    _apply_costs_rate,
    _apply_position_costs,
    _apply_trade_return_cost_approx,
    _build_cost_summary,
    _build_frame_cost_summary,
    _build_trade_return,
    _force_final_exit_next_open,
    _infer_exec_flags_close,
    _infer_exec_flags_from_trade_prices,
    _infer_exec_flags_next_open,
    _safe_last_value,
)
from .result import PositionAccountingResult


def _compile_close_return_jit():
    return _compile_close_return_jit_impl()


def _get_close_return_jit(*, runtime: NetValueRuntime | None = None):
    _runtime.log_warn = log_warn
    _runtime._compile_close_return_jit = _compile_close_return_jit
    return _runtime._get_close_return_jit(runtime=runtime)


def create_net_value_runtime() -> NetValueRuntime:
    _runtime.log_warn = log_warn
    _runtime._compile_close_return_jit = _compile_close_return_jit
    return _runtime.create_net_value_runtime()


def reset_net_value_jit_warning() -> None:
    return _runtime.reset_net_value_jit_warning()


def _configure_implementations() -> None:
    helper_bindings = {
        "_apply_pending_open_exit_returns": _apply_pending_open_exit_returns,
        "_build_entry_exit_from_direction": _build_entry_exit_from_direction,
        "_buy_exec_price_series": _buy_exec_price_series,
        "_filter_invalid_execution_prices": _filter_invalid_execution_prices,
        "_get_close_return_jit": _get_close_return_jit,
        "_normalize_buy_timing": _normalize_buy_timing,
        "_numeric_quote_array": _numeric_quote_array,
        "_prepare_trade_frame": _prepare_trade_frame,
        "_stable_net_value": _stable_net_value,
        "_use_net_value_jit": _use_net_value_jit,
    }
    for module in (_next_open, _cash, _close):
        for name, value in helper_bindings.items():
            if hasattr(module, name):
                setattr(module, name, value)
    _close._build_trade_return = _build_trade_return
    _close._apply_position_costs = _apply_position_costs
    _close._build_frame_cost_summary = _build_frame_cost_summary
    _close._infer_exec_flags_close = _infer_exec_flags_close
    _close._infer_exec_flags_next_open = _infer_exec_flags_next_open
    _close._safe_last_value = _safe_last_value
    _next_open._apply_position_costs = _apply_position_costs
    _next_open._build_trade_return = _build_trade_return
    _next_open._force_final_exit_next_open = _force_final_exit_next_open
    _cash._apply_cash_accounting = _apply_cash_accounting
    _cash._build_frame_cost_summary = _build_frame_cost_summary


def add_position_and_returns(df: pd.DataFrame, *, execution_policy=None, apply_costs: bool = True, cfg=None) -> pd.DataFrame:
    _configure_implementations()
    return _next_open.add_position_and_returns(df, execution_policy=execution_policy, apply_costs=apply_costs, cfg=cfg)


def add_position_and_returns_cash(
    df: pd.DataFrame,
    *,
    initial_capital: float,
    portfolio_initial_capital: float | None = None,
    allow_intraday: bool | None = None,
    execution_policy=None,
    cfg=None,
) -> pd.DataFrame:
    _configure_implementations()
    return _cash.add_position_and_returns_cash(
        df,
        initial_capital=initial_capital,
        portfolio_initial_capital=portfolio_initial_capital,
        allow_intraday=allow_intraday,
        execution_policy=execution_policy,
        cfg=cfg,
    )


def build_position_and_returns_cash_result(
    df: pd.DataFrame,
    *,
    initial_capital: float,
    portfolio_initial_capital: float | None = None,
    allow_intraday: bool | None = None,
    execution_policy=None,
    cfg=None,
    quote_store=None,
) -> PositionAccountingResult:
    _configure_implementations()
    return _cash.build_position_and_returns_cash_result(
        df,
        initial_capital=initial_capital,
        portfolio_initial_capital=portfolio_initial_capital,
        allow_intraday=allow_intraday,
        execution_policy=execution_policy,
        cfg=cfg,
        quote_store=quote_store,
    )


def add_position_and_returns_close_jit(
    df: pd.DataFrame,
    *,
    allow_intraday: bool = False,
    shift_t1_sell: bool = False,
    runtime: NetValueRuntime | None = None,
) -> pd.DataFrame:
    _configure_implementations()
    return _close.add_position_and_returns_close_jit(
        df,
        allow_intraday=allow_intraday,
        shift_t1_sell=shift_t1_sell,
        runtime=runtime,
    )


def build_position_and_returns_close_result(
    df: pd.DataFrame,
    *,
    execution_policy=None,
    cfg=None,
    runtime: NetValueRuntime | None = None,
) -> PositionAccountingResult:
    _configure_implementations()
    return _close.build_position_and_returns_close_result(
        df,
        execution_policy=execution_policy,
        cfg=cfg,
        runtime=runtime,
    )


def add_position_and_returns_close_auto(
    df: pd.DataFrame,
    *,
    execution_policy=None,
    cfg=None,
    runtime: NetValueRuntime | None = None,
) -> pd.DataFrame:
    return build_position_and_returns_close_result(
        df,
        execution_policy=execution_policy,
        cfg=cfg,
        runtime=runtime,
    ).frame


def add_position_and_returns_close(
    df: pd.DataFrame,
    *,
    allow_intraday: bool | None = None,
    execution_policy=None,
    apply_costs: bool = True,
    cfg=None,
) -> pd.DataFrame:
    _configure_implementations()
    return _close.add_position_and_returns_close(
        df,
        allow_intraday=allow_intraday,
        execution_policy=execution_policy,
        apply_costs=apply_costs,
        cfg=cfg,
    )


__all__ = [
    "COL_TRADE_DATE",
    "DEFAULT_LOT_SIZE",
    "DIRECTION_BUY",
    "DIRECTION_SELL",
    "FLOAT_TOLERANCE",
    "NetValueRuntime",
    "PositionAccountingResult",
    "SIGNAL_COL_DIRECTION",
    "add_position_and_returns",
    "add_position_and_returns_cash",
    "add_position_and_returns_close",
    "add_position_and_returns_close_auto",
    "add_position_and_returns_close_jit",
    "build_position_and_returns_cash_result",
    "build_position_and_returns_close_result",
    "create_net_value_runtime",
    "reset_net_value_jit_warning",
    "ConfigurationError",
    "get_tc",
    "is_cost_enabled",
    "log_warn",
    "np",
    "pd",
    "_NET_VALUE_RUNTIME",
    "_apply_cash_accounting",
    "_apply_costs_rate",
    "_apply_trade_return_cost_approx",
    "_build_cost_summary",
    "_clip_trailing_price_nan_rows",
    "_infer_exec_flags_from_trade_prices",
    "_compile_close_return_jit",
    "_get_close_return_jit",
]
