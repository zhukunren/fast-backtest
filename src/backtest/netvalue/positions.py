"""Return-based position accounting and the public net-value entry points."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from core.constants import (
    COL_TRADE_DATE,
    DEFAULT_LOT_SIZE,
    DIRECTION_BUY,
    DIRECTION_SELL,
    FLOAT_TOLERANCE,
    SIGNAL_COL_DIRECTION,
)
from core.exceptions import ConfigurationError, DataValidationError
from core.frames.normalizers import normalize_direction_series
from core.logging import log_warn
from core.market.returns import compute_positions_and_returns

from ..constraints import check_execution_quote_at
from ..costs import get_tc, is_cost_enabled
from ..execution_semantics import build_position_requests as _build_entry_exit_from_direction
from ..execution_semantics import exit_attempt_price_type
from ..execution_semantics import resolve_buy_timing as _normalize_buy_timing
from .cash_accounting import (
    _apply_cash_accounting,
    add_position_and_returns_cash,
    build_position_and_returns_cash_result,
    iter_position_cash_result,
)
from .close_jit import compile_close_return_jit
from .cost_helpers import (
    _build_cost_summary,
    _build_frame_cost_summary,
    _safe_last_value,
    _trade_cost_rates_from_config,
)
from .quote_utils import build_last_valid_mark_prices, is_valid_quote_price
from .quote_utils import numeric_quote_array as _numeric_quote_array
from .quote_utils import prepare_trade_frame as _prepare_trade_frame
from .quote_utils import stock_code_array as _stock_code_array
from .result import PositionAccountingResult


class NetValueRuntime:
    """Own net-value JIT warning and compiled-function state for one scope."""

    def __init__(self) -> None:
        self.jit_warned = False
        self.close_jit_resolved = False
        self.calc_position_returns_close_jit = None

    def reset_jit_warning(self) -> None:
        self.jit_warned = False

    def warn_once(self, message: str) -> None:
        if not self.jit_warned:
            log_warn(message)
            self.jit_warned = True

    def get_close_return_jit(self):
        if self.close_jit_resolved:
            return self.calc_position_returns_close_jit
        self.calc_position_returns_close_jit = _compile_close_return_jit()
        self.close_jit_resolved = True
        return self.calc_position_returns_close_jit


_NET_VALUE_RUNTIME = NetValueRuntime()


def create_net_value_runtime() -> NetValueRuntime:
    return NetValueRuntime()


def reset_net_value_jit_warning() -> None:
    _NET_VALUE_RUNTIME.reset_jit_warning()


def _use_net_value_jit(cfg=None) -> bool:
    performance = getattr(cfg, "performance", None)
    return bool(getattr(performance, "net_value_jit", False))


def _compile_close_return_jit():
    from core.numerics.jit_dispatch import resolve_jit_dispatcher

    return resolve_jit_dispatcher(compile_close_return_jit)


def _get_close_return_jit(*, runtime: NetValueRuntime | None = None):
    state_runtime = _NET_VALUE_RUNTIME if runtime is None else runtime
    return state_runtime.get_close_return_jit()


def _stable_net_value(daily_returns: pd.Series | np.ndarray) -> np.ndarray:
    growth = np.asarray(1.0 + np.asarray(daily_returns, dtype="float64"), dtype=np.longdouble)
    return np.cumprod(growth, dtype=np.longdouble).astype("float64")


def _execution_quote_meta(df: pd.DataFrame, open_arr: np.ndarray, close_arr: np.ndarray) -> dict[str, Any]:
    return {
        "open": open_arr,
        "close": close_arr,
        "stock_codes": _stock_code_array(df),
        "volume": _numeric_quote_array(df, "volume") if "volume" in df.columns else None,
        "pre_close": _numeric_quote_array(df, "pre_close") if "pre_close" in df.columns else None,
        "up_limit": _numeric_quote_array(df, "up_limit") if "up_limit" in df.columns else None,
        "down_limit": _numeric_quote_array(df, "down_limit") if "down_limit" in df.columns else None,
        "stock_names": df["stock_name"].fillna("").astype(str).to_numpy() if "stock_name" in df.columns else None,
    }


def _resolve_execution_requests(
    entry: np.ndarray,
    exit_: np.ndarray,
    *,
    quotes: dict[str, Any],
    constraints: object,
    buy_timing: str,
    sell_timing: str,
    allow_intraday: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    open_arr, close_arr = quotes["open"], quotes["close"]
    stock_codes = quotes["stock_codes"]
    entry_arr = np.asarray(entry, dtype=bool)
    exit_arr = np.asarray(exit_, dtype=bool)
    if entry_arr.shape != exit_arr.shape:
        raise ValueError(f"entry/exit shape mismatch: {entry_arr.shape} vs {exit_arr.shape}")
    if len(entry_arr) != len(open_arr) or len(entry_arr) != len(close_arr):
        raise ValueError("entry/exit and quote arrays must have the same length")
    buy_prices = close_arr if str(buy_timing).strip().lower() == "signal_close" else open_arr
    default_sell_price_type = "open" if str(sell_timing).strip().lower() == "next_open" else "close"
    buy_valid = np.isfinite(buy_prices) & (buy_prices > FLOAT_TOLERANCE)
    effective_entry: NDArray[np.bool_] = np.zeros(len(entry_arr), dtype=bool)
    effective_exit: NDArray[np.bool_] = np.zeros(len(exit_arr), dtype=bool)
    exit_price_type: NDArray[np.object_] = np.full(len(exit_arr), "", dtype=object)
    held = False
    pending_exit = False
    active_stock_code = None
    for idx in range(len(entry_arr)):
        was_held = held
        code = stock_codes[idx] if stock_codes is not None else None
        if was_held and stock_codes is not None and code != active_stock_code:
            raise DataValidationError(
                "legacy stock_code switch before an executed sell: "
                f"held={active_stock_code!r}, row={code!r}, row_index={idx}"
            )
        buy_now = (not was_held) and bool(entry_arr[idx]) and bool(buy_valid[idx])
        if buy_now and stock_codes is not None:
            if not code or (buy_timing == "next_open" and idx > 0 and code != stock_codes[idx - 1]):
                raise DataValidationError(f"legacy buy signal/quote stock_code mismatch at row_index={idx}")
        if buy_now:
            buy_now, _ = check_execution_quote_at(
                quotes,
                idx=idx,
                price_type="close" if buy_timing == "signal_close" else "open",
                side="buy",
                constraints=constraints,
            )
        if buy_now:
            active_stock_code = code
        effective_entry[idx] = buy_now
        explicit_exit_requested = bool(exit_arr[idx])
        exit_requested = explicit_exit_requested or pending_exit
        terminal_fresh_exit = idx == len(entry_arr) - 1 and buy_now and bool(exit_arr[idx]) and not allow_intraday
        can_sell = was_held or (buy_now and allow_intraday) or terminal_fresh_exit
        sell_now = False
        if can_sell and exit_requested:
            price_type = exit_attempt_price_type(default_sell_price_type, pending=pending_exit)
            allowed, _ = check_execution_quote_at(
                quotes, idx=idx, price_type=price_type, side="sell", constraints=constraints
            )
            pending_exit = not allowed
            if allowed:
                sell_now = True
                effective_exit[idx] = True
                exit_price_type[idx] = price_type
        elif buy_now and exit_requested:
            pending_exit = True
        if was_held:
            held = not sell_now
        elif buy_now:
            held = not sell_now
        if not held:
            active_stock_code = None
    return effective_entry, effective_exit, exit_price_type


def _apply_pending_open_exit_returns(
    daily_return: np.ndarray,
    *,
    sell_exec: np.ndarray,
    exit_price_types: np.ndarray,
    open_arr: np.ndarray,
    mark_close_arr: np.ndarray,
) -> np.ndarray:
    out = np.asarray(daily_return, dtype="float64").copy()
    for idx in np.flatnonzero(
        np.asarray(sell_exec, dtype=bool) & (np.asarray(exit_price_types, dtype=object) == "open")
    ):
        if idx <= 0:
            out[idx] = 0.0
            continue
        previous_mark = mark_close_arr[idx - 1]
        open_price = open_arr[idx]
        if is_valid_quote_price(previous_mark) and is_valid_quote_price(open_price):
            out[idx] = float(open_price) / float(previous_mark) - 1.0
        else:
            out[idx] = 0.0
    return out


def _buy_exec_price_series(df: pd.DataFrame, *, buy_exec: pd.Series | np.ndarray, buy_timing: str) -> pd.Series:
    price_col = "close" if str(buy_timing).strip().lower() == "signal_close" else "open"
    buy_exec_ser = pd.Series(buy_exec, index=df.index, dtype=bool)
    prices = pd.to_numeric(df[price_col], errors="coerce")
    return prices.where(buy_exec_ser, np.nan)


def _apply_trade_return_cost_approx(
    trade_return: pd.Series, *, buy_exec: pd.Series, sell_exec: pd.Series, cfg
) -> pd.Series:
    buy_rate, sell_rate = _trade_cost_rates_from_config(cfg)
    if buy_rate <= FLOAT_TOLERANCE and sell_rate <= FLOAT_TOLERANCE:
        return trade_return
    gross = pd.to_numeric(trade_return, errors="coerce")
    out = pd.Series(np.nan, index=gross.index, dtype="float64")
    entry_factor = pd.Series(np.nan, index=gross.index, dtype="float64")
    entry_factor.loc[buy_exec.astype(bool)] = 1.0 - buy_rate
    entry_factor = entry_factor.ffill().fillna(1.0)
    mask = sell_exec.astype(bool)
    out.loc[mask] = (1.0 + gross.loc[mask].fillna(0.0)) * entry_factor.loc[mask] * (1.0 - sell_rate) - 1.0
    return out


def _apply_position_costs(df: pd.DataFrame, *, buy_exec: pd.Series, sell_exec: pd.Series, cfg) -> pd.DataFrame:
    if not is_cost_enabled(cfg):
        return df
    df = _apply_costs_rate(df, buy_exec=buy_exec, sell_exec=sell_exec, cfg=cfg)
    df["trade_return"] = _apply_trade_return_cost_approx(
        df["trade_return"], buy_exec=buy_exec, sell_exec=sell_exec, cfg=cfg
    )
    return df


def _apply_costs_rate(df: pd.DataFrame, *, buy_exec: pd.Series, sell_exec: pd.Series, cfg=None) -> pd.DataFrame:
    if cfg is None:
        raise ConfigurationError("_apply_costs_rate 需要显式传入 cfg。")
    if not is_cost_enabled(cfg):
        return df
    buy_rate, sell_rate = _trade_cost_rates_from_config(cfg)
    df["cost_rate"] = 0.0
    if buy_rate:
        df.loc[buy_exec, "cost_rate"] = df.loc[buy_exec, "cost_rate"] + buy_rate
    if sell_rate:
        df.loc[sell_exec, "cost_rate"] = df.loc[sell_exec, "cost_rate"] + sell_rate
    df["daily_return"] = (1 + df["daily_return"]) * (1 - df["cost_rate"]) - 1
    df["net_value"] = _stable_net_value(df["daily_return"])
    return df


def _build_trade_return(buy_price: pd.Series, sell_price: pd.Series, *, sell_exec: pd.Series) -> pd.Series:
    numeric_buy_price = pd.to_numeric(buy_price, errors="coerce")
    numeric_sell_price = pd.to_numeric(sell_price, errors="coerce")
    entry_price_ffill = numeric_buy_price.ffill()
    trade_return = pd.Series(np.nan, index=numeric_buy_price.index, dtype="float64")
    valid_entry = entry_price_ffill.notna() & (entry_price_ffill.abs() > FLOAT_TOLERANCE)
    mask_sell_valid = sell_exec & valid_entry
    trade_return.loc[mask_sell_valid] = (
        numeric_sell_price.loc[mask_sell_valid] / entry_price_ffill.loc[mask_sell_valid] - 1
    )
    trade_return.loc[sell_exec & (~valid_entry)] = 0.0
    return trade_return


def _infer_exec_flags_from_trade_prices(df: pd.DataFrame) -> tuple[pd.Series, pd.Series] | None:
    if "buy_price" not in df.columns or "sell_price" not in df.columns:
        return None
    return (
        pd.to_numeric(df["buy_price"], errors="coerce").notna(),
        pd.to_numeric(df["sell_price"], errors="coerce").notna(),
    )


def _executed_order_masks(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    masks = _infer_exec_flags_from_trade_prices(df)
    if masks is None:
        raise DataValidationError("position accounting requires buy_price and sell_price columns")
    return masks


def _build_position_returns_frame(
    df: pd.DataFrame,
    *,
    buy_timing: str,
    sell_timing: str,
    allow_intraday: bool,
    shift_t1_sell: bool,
    cfg,
    close_jit=None,
) -> pd.DataFrame:
    """Resolve execution once, then project it through the selected return kernel.

    The optional close JIT only calculates returns. It does not bypass quote
    checks, and pending open exits use the same projection as the Python path.
    """
    df = _prepare_trade_frame(df, date_col=COL_TRADE_DATE)
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    df[SIGNAL_COL_DIRECTION] = direction
    entry, exit_, allow_intraday = _build_entry_exit_from_direction(
        direction,
        buy_timing=buy_timing,
        sell_timing=sell_timing,
        allow_intraday=allow_intraday,
        shift_t1_sell=shift_t1_sell,
    )
    raw_open_arr = _numeric_quote_array(df, "open")
    raw_close_arr = _numeric_quote_array(df, "close")
    quotes = _execution_quote_meta(df, raw_open_arr, raw_close_arr)
    entry, exit_, exit_price_types = _resolve_execution_requests(
        entry,
        exit_,
        quotes=quotes,
        constraints=cfg.trade_constraints,
        buy_timing=buy_timing,
        sell_timing=sell_timing,
        allow_intraday=allow_intraday,
    )
    close_arr = build_last_valid_mark_prices(raw_open_arr, raw_close_arr, stock_codes=quotes["stock_codes"])
    df["mark_price"] = close_arr
    if close_jit is not None and not np.any(exit_price_types == "open"):
        positions, buy_price, sell_price, daily_return, trade_return, net_value = close_jit(
            raw_open_arr, close_arr, entry, exit_, allow_intraday
        )
        df["position"] = positions
        df["buy_price"] = buy_price
        df["sell_price"] = sell_price
        df["daily_return"] = daily_return
        df["net_value"] = net_value
        df["trade_return"] = trade_return
        return df

    positions, buy_exec, sell_exec, daily_return = compute_positions_and_returns(
        raw_open_arr,
        close_arr,
        entry,
        exit_,
        allow_intraday=allow_intraday,
        buy_timing=buy_timing,
        sell_timing=sell_timing,
        prefer_jit=close_jit is None and _use_net_value_jit(cfg),
    )
    daily_return = _apply_pending_open_exit_returns(
        daily_return,
        sell_exec=sell_exec,
        exit_price_types=exit_price_types,
        open_arr=raw_open_arr,
        mark_close_arr=close_arr,
    )
    df["position"] = positions
    df["buy_price"] = (
        np.where(buy_exec, raw_open_arr, np.nan)
        if close_jit is not None
        else _buy_exec_price_series(df, buy_exec=buy_exec, buy_timing=buy_timing)
    )
    sell_price_arr: NDArray[np.float64] = np.full(len(df), np.nan, dtype="float64")
    for idx in np.flatnonzero(sell_exec):
        sell_price_arr[idx] = raw_open_arr[idx] if exit_price_types[idx] == "open" else raw_close_arr[idx]
    df["sell_price"] = sell_price_arr
    df["daily_return"] = daily_return
    df["net_value"] = _stable_net_value(daily_return)
    df["trade_return"] = _build_trade_return(
        df["buy_price"], df["sell_price"], sell_exec=pd.Series(sell_exec, index=df.index, dtype=bool)
    )
    return df


def add_position_and_returns(
    df: pd.DataFrame, *, execution_policy=None, apply_costs: bool = True, cfg=None
) -> pd.DataFrame:
    """Calculate next-open position and return series."""
    if cfg is None:
        raise ConfigurationError("add_position_and_returns 需要显式传入 cfg，以校验成交约束。")
    df = _build_position_returns_frame(
        df,
        buy_timing=_normalize_buy_timing(execution_policy),
        sell_timing="next_open",
        allow_intraday=False,
        shift_t1_sell=False,
        cfg=cfg,
    )
    if apply_costs:
        buy_exec, sell_exec = _executed_order_masks(df)
        df = _apply_position_costs(df, buy_exec=buy_exec, sell_exec=sell_exec, cfg=cfg)
    return df


def add_position_and_returns_close_jit(
    df: pd.DataFrame,
    *,
    allow_intraday: bool = False,
    shift_t1_sell: bool = False,
    runtime: NetValueRuntime | None = None,
    cfg=None,
) -> pd.DataFrame:
    if cfg is None:
        raise ConfigurationError("add_position_and_returns_close_jit 需要显式传入 cfg，以校验成交约束。")
    calc_position_returns_close_jit = _get_close_return_jit(runtime=runtime)
    if calc_position_returns_close_jit is None:
        raise ConfigurationError("numba not available")
    return _build_position_returns_frame(
        df,
        buy_timing="next_open",
        sell_timing="signal_close",
        allow_intraday=allow_intraday,
        shift_t1_sell=shift_t1_sell,
        cfg=cfg,
        close_jit=calc_position_returns_close_jit,
    )


def build_position_and_returns_close_result(
    df: pd.DataFrame, *, execution_policy=None, cfg=None, runtime: NetValueRuntime | None = None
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
    out: pd.DataFrame | None
    if policy.sell_timing == "next_open":
        out = add_position_and_returns(df, execution_policy=policy, apply_costs=False, cfg=cfg)
    else:
        out = None
        if use_jit and buy_timing == "next_open":
            try:
                out = add_position_and_returns_close_jit(
                    df,
                    allow_intraday=allow_intraday,
                    shift_t1_sell=bool(getattr(policy, "shift_t1_sell", False)),
                    runtime=state_runtime,
                    cfg=cfg,
                )
            except Exception as exc:
                state_runtime.warn_once(f"add_position_and_returns_close_jit 失败，已回退到纯 Python：{exc}")
        elif use_jit:
            state_runtime.warn_once("NET_VALUE_JIT=1 但 buy_timing=signal_close 尚未提供 JIT 版本，已回退到纯 Python。")
        if out is None:
            out = add_position_and_returns_close(
                df, allow_intraday=allow_intraday, execution_policy=policy, apply_costs=False, cfg=cfg
            )
    buy_exec, sell_exec = _executed_order_masks(out)
    pre_nv = _safe_last_value(out["net_value"]) if "net_value" in out.columns else np.nan
    out = _apply_position_costs(out, buy_exec=buy_exec, sell_exec=sell_exec, cfg=cfg)
    return PositionAccountingResult(
        frame=out,
        cost_summary=_build_frame_cost_summary(out, buy_exec=buy_exec, sell_exec=sell_exec, pre_net_value=pre_nv),
    )


def add_position_and_returns_close(
    df: pd.DataFrame, *, allow_intraday: bool | None = None, execution_policy=None, apply_costs: bool = True, cfg=None
) -> pd.DataFrame:
    """Calculate next-open buys and signal-close sells."""
    if cfg is None:
        raise ConfigurationError("add_position_and_returns_close 需要显式传入 cfg。")
    if execution_policy is None:
        raise ConfigurationError("add_position_and_returns_close 需要显式传入 execution_policy。")
    if allow_intraday is None:
        allow_intraday = bool(execution_policy.allow_intraday)
    df = _build_position_returns_frame(
        df,
        buy_timing=_normalize_buy_timing(execution_policy),
        sell_timing=str(getattr(execution_policy, "sell_timing", "")),
        allow_intraday=allow_intraday,
        shift_t1_sell=bool(getattr(execution_policy, "shift_t1_sell", False)),
        cfg=cfg,
    )
    if apply_costs:
        buy_exec, sell_exec = _executed_order_masks(df)
        df = _apply_position_costs(df, buy_exec=buy_exec, sell_exec=sell_exec, cfg=cfg)
    return df


def add_position_and_returns_close_auto(
    df: pd.DataFrame, *, execution_policy=None, cfg=None, runtime: NetValueRuntime | None = None
) -> pd.DataFrame:
    return build_position_and_returns_close_result(
        df, execution_policy=execution_policy, cfg=cfg, runtime=runtime
    ).frame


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
    "iter_position_cash_result",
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
    "_infer_exec_flags_from_trade_prices",
    "_compile_close_return_jit",
    "_get_close_return_jit",
]
