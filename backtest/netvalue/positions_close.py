"""Signal-close net-value calculation with optional JIT acceleration."""
from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import COL_TRADE_DATE, SIGNAL_COL_DIRECTION
from core.exceptions import ConfigurationError
from core.normalizers import normalize_direction_series
from core.returns_calculator import compute_positions_and_returns
from .positions_cost_helpers import (
    _apply_position_costs,
    _build_frame_cost_summary,
    _build_trade_return,
    _infer_exec_flags_close,
    _infer_exec_flags_next_open,
    _safe_last_value,
)
from .positions_next_open import add_position_and_returns
from .positions_runtime_helpers import (
    NetValueRuntime,
    _NET_VALUE_RUNTIME,
    _apply_pending_open_exit_returns,
    _build_entry_exit_from_direction,
    _filter_invalid_execution_prices,
    _get_close_return_jit,
    _normalize_buy_timing,
    _numeric_quote_array,
    _prepare_trade_frame,
    _stable_net_value,
    _use_net_value_jit,
)
from .quote_utils import build_last_valid_mark_prices, is_valid_quote_price
from .result import PositionAccountingResult


def add_position_and_returns_close_jit(
    df: pd.DataFrame,
    *,
    allow_intraday: bool = False,
    shift_t1_sell: bool = False,
    runtime: NetValueRuntime | None = None,
) -> pd.DataFrame:
    calc_position_returns_close_jit = _get_close_return_jit(runtime=runtime)
    if calc_position_returns_close_jit is None:
        raise ConfigurationError("numba not available")
    df = _prepare_trade_frame(df, date_col=COL_TRADE_DATE)
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    df[SIGNAL_COL_DIRECTION] = direction
    entry, exit_, allow_intraday = _build_entry_exit_from_direction(
        direction,
        buy_timing="next_open",
        sell_timing="signal_close",
        allow_intraday=allow_intraday,
        shift_t1_sell=shift_t1_sell,
    )
    entry = entry.astype(np.bool_, copy=False)
    exit_ = exit_.astype(np.bool_, copy=False)
    raw_open_arr = _numeric_quote_array(df, "open")
    raw_close_arr = _numeric_quote_array(df, "close")
    entry, exit_, exit_price_types = _filter_invalid_execution_prices(
        entry,
        exit_,
        open_arr=raw_open_arr,
        close_arr=raw_close_arr,
        buy_timing="next_open",
        sell_timing="signal_close",
        allow_intraday=allow_intraday,
    )
    close_arr = build_last_valid_mark_prices(raw_open_arr, raw_close_arr)
    has_pending_open_exit = bool(np.any(exit_price_types == "open"))
    if has_pending_open_exit:
        positions, buy_exec, sell_exec, daily_return = compute_positions_and_returns(
            raw_open_arr,
            close_arr,
            entry,
            exit_,
            allow_intraday=bool(allow_intraday),
            buy_timing="next_open",
            sell_timing="signal_close",
            prefer_jit=False,
        )
        daily_return = _apply_pending_open_exit_returns(
            daily_return,
            sell_exec=sell_exec,
            exit_price_types=exit_price_types,
            open_arr=raw_open_arr,
            mark_close_arr=close_arr,
        )
        buy_price = np.where(buy_exec, raw_open_arr, np.nan)
        sell_price = np.full(len(df), np.nan, dtype="float64")
        for idx in np.flatnonzero(sell_exec):
            sell_price[idx] = raw_open_arr[idx] if exit_price_types[idx] == "open" else raw_close_arr[idx]
        trade_return = np.full(len(df), np.nan, dtype="float64")
        last_entry = np.nan
        for idx in range(len(df)):
            if buy_exec[idx]:
                last_entry = buy_price[idx]
            if sell_exec[idx] and is_valid_quote_price(last_entry):
                trade_return[idx] = sell_price[idx] / last_entry - 1.0
        net_value = _stable_net_value(daily_return)
    else:
        positions, buy_price, sell_price, daily_return, trade_return, net_value = calc_position_returns_close_jit(
            raw_open_arr,
            close_arr,
            entry,
            exit_,
            bool(allow_intraday),
        )
    df["position"] = positions
    df["buy_price"] = buy_price
    df["sell_price"] = sell_price
    df["daily_return"] = daily_return
    df["net_value"] = net_value
    df["trade_return"] = trade_return
    return df


def build_position_and_returns_close_result(
    df: pd.DataFrame,
    *,
    execution_policy=None,
    cfg=None,
    runtime: NetValueRuntime | None = None,
) -> PositionAccountingResult:
    state_runtime = _NET_VALUE_RUNTIME if runtime is None else runtime
    if cfg is None:
        raise ConfigurationError("add_position_and_returns_close_auto 需要显式传入 cfg。")
    use_jit = _use_net_value_jit(cfg)
    if execution_policy is None:
        raise ConfigurationError("add_position_and_returns_close_auto 需要显式传入 execution_policy。")
    policy = execution_policy
    buy_timing = _normalize_buy_timing(policy)
    allow_intraday = bool(getattr(policy, "allow_intraday", False))
    if policy.sell_timing == "next_open":
        out = add_position_and_returns(df, execution_policy=policy, apply_costs=False, cfg=cfg)
        buy_exec, sell_exec = _infer_exec_flags_next_open(out)
        pre_nv = _safe_last_value(out["net_value"]) if "net_value" in out.columns else np.nan
        out = _apply_position_costs(out, buy_exec=buy_exec, sell_exec=sell_exec, cfg=cfg)
        return PositionAccountingResult(
            frame=out,
            cost_summary=_build_frame_cost_summary(out, buy_exec=buy_exec, sell_exec=sell_exec, pre_net_value=pre_nv),
        )
    out: pd.DataFrame | None = None
    if use_jit and buy_timing == "next_open":
        try:
            out = add_position_and_returns_close_jit(
                df,
                allow_intraday=allow_intraday,
                shift_t1_sell=bool(getattr(policy, "shift_t1_sell", False)),
                runtime=state_runtime,
            )
        except Exception as exc:
            state_runtime.warn_once(f"add_position_and_returns_close_jit 失败，已回退到纯 Python：{exc}")
    elif use_jit and buy_timing != "next_open":
        state_runtime.warn_once("NET_VALUE_JIT=1 但 buy_timing=signal_close 尚未提供 JIT 版本，已回退到纯 Python。")
    if out is None:
        out = add_position_and_returns_close(
            df,
            allow_intraday=allow_intraday,
            execution_policy=policy,
            apply_costs=False,
            cfg=cfg,
        )
    buy_exec, sell_exec = _infer_exec_flags_close(out, allow_intraday=allow_intraday)
    pre_nv = _safe_last_value(out["net_value"]) if "net_value" in out.columns else np.nan
    out = _apply_position_costs(out, buy_exec=buy_exec, sell_exec=sell_exec, cfg=cfg)
    return PositionAccountingResult(
        frame=out,
        cost_summary=_build_frame_cost_summary(out, buy_exec=buy_exec, sell_exec=sell_exec, pre_net_value=pre_nv),
    )


def add_position_and_returns_close_auto(
    df: pd.DataFrame,
    *,
    execution_policy=None,
    cfg=None,
    runtime: NetValueRuntime | None = None,
) -> pd.DataFrame:
    return build_position_and_returns_close_result(df, execution_policy=execution_policy, cfg=cfg, runtime=runtime).frame


def add_position_and_returns_close(
    df: pd.DataFrame,
    *,
    allow_intraday: bool | None = None,
    execution_policy=None,
    apply_costs: bool = True,
    cfg=None,
) -> pd.DataFrame:
    """Calculate next-open buys and signal-close sells."""
    df = _prepare_trade_frame(df, date_col="trade_date")
    if cfg is None:
        raise ConfigurationError("add_position_and_returns_close 需要显式传入 cfg。")
    if execution_policy is None:
        raise ConfigurationError("add_position_and_returns_close 需要显式传入 execution_policy。")
    if allow_intraday is None:
        allow_intraday = bool(execution_policy.allow_intraday)
    buy_timing = _normalize_buy_timing(execution_policy)
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    df[SIGNAL_COL_DIRECTION] = direction
    entry, exit_, allow_intraday = _build_entry_exit_from_direction(
        direction,
        buy_timing=buy_timing,
        sell_timing=str(getattr(execution_policy, "sell_timing", "")),
        allow_intraday=allow_intraday,
        shift_t1_sell=bool(getattr(execution_policy, "shift_t1_sell", False)),
    )
    raw_open_arr = _numeric_quote_array(df, "open")
    raw_close_arr = _numeric_quote_array(df, "close")
    entry, exit_, exit_price_types = _filter_invalid_execution_prices(
        entry,
        exit_,
        open_arr=raw_open_arr,
        close_arr=raw_close_arr,
        buy_timing=buy_timing,
        sell_timing=str(getattr(execution_policy, "sell_timing", "")),
        allow_intraday=bool(allow_intraday),
    )
    close_arr = build_last_valid_mark_prices(raw_open_arr, raw_close_arr)
    positions, buy_exec, sell_exec, daily_return = compute_positions_and_returns(
        raw_open_arr,
        close_arr,
        entry,
        exit_,
        allow_intraday=bool(allow_intraday),
        buy_timing=buy_timing,
        sell_timing=str(getattr(execution_policy, "sell_timing", "")),
        prefer_jit=_use_net_value_jit(cfg),
    )
    daily_return = _apply_pending_open_exit_returns(
        daily_return,
        sell_exec=sell_exec,
        exit_price_types=exit_price_types,
        open_arr=raw_open_arr,
        mark_close_arr=close_arr,
    )
    df["position"] = positions
    sell_exec_ser = pd.Series(sell_exec, index=df.index, dtype=bool)
    buy_exec_ser = pd.Series(buy_exec, index=df.index, dtype=bool)
    df["buy_price"] = pd.to_numeric(df["open" if buy_timing != "signal_close" else "close"], errors="coerce").where(buy_exec_ser, np.nan)
    sell_price_arr = np.full(len(df), np.nan, dtype="float64")
    for idx in np.flatnonzero(sell_exec):
        sell_price_arr[idx] = raw_open_arr[idx] if exit_price_types[idx] == "open" else raw_close_arr[idx]
    df["sell_price"] = sell_price_arr
    df["daily_return"] = daily_return
    df["net_value"] = _stable_net_value(daily_return)
    df["trade_return"] = _build_trade_return(df["buy_price"], df["sell_price"], sell_exec=sell_exec_ser)
    if apply_costs:
        df = _apply_position_costs(df, buy_exec=buy_exec_ser, sell_exec=sell_exec_ser, cfg=cfg)
    return df


__all__ = [
    "add_position_and_returns_close",
    "add_position_and_returns_close_auto",
    "add_position_and_returns_close_jit",
    "build_position_and_returns_close_result",
]
