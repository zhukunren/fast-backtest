"""Cost, accounting, and execution-flag helpers for net-value positions."""
from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import DIRECTION_BUY, DIRECTION_SELL, FLOAT_TOLERANCE, SIGNAL_COL_DIRECTION
from core.exceptions import ConfigurationError
from core.normalizers import normalize_direction_series
from ..costs import get_tc, is_cost_enabled
from .positions_runtime_helpers import _stable_net_value
from .quote_utils import is_valid_quote_price


def _apply_trade_return_cost_approx(
    trade_return: pd.Series,
    *,
    buy_exec: pd.Series,
    sell_exec: pd.Series,
    cfg,
) -> pd.Series:
    from .cost_helpers import _trade_cost_rates_from_config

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


def _apply_position_costs(
    df: pd.DataFrame,
    *,
    buy_exec: pd.Series,
    sell_exec: pd.Series,
    cfg,
) -> pd.DataFrame:
    if not is_cost_enabled(cfg):
        return df
    df = _apply_costs_rate(df, buy_exec=buy_exec, sell_exec=sell_exec, cfg=cfg)
    df["trade_return"] = _apply_trade_return_cost_approx(
        df["trade_return"], buy_exec=buy_exec, sell_exec=sell_exec, cfg=cfg
    )
    return df


def _apply_cash_accounting(
    *,
    shares_arr: np.ndarray,
    cash_arr: np.ndarray,
    close_arr: np.ndarray,
    initial_capital: float,
) -> dict:
    marks = np.asarray(close_arr, dtype="float64")
    position_value_arr = np.zeros(len(shares_arr), dtype="float64")
    held = shares_arr > 0
    if bool(held.any()):
        position_value_arr[held] = shares_arr[held] * marks[held]
    equity_arr = cash_arr + position_value_arr
    try:
        initial_capital_value = float(initial_capital)
    except Exception:
        initial_capital_value = np.nan
    init_cap = initial_capital_value if np.isfinite(initial_capital_value) and initial_capital_value > 0 else np.nan
    daily_return = np.zeros(len(equity_arr), dtype="float64")
    if len(equity_arr) > 0 and np.isfinite(init_cap):
        daily_return[0] = equity_arr[0] / init_cap - 1.0
    if len(equity_arr) > 1:
        prev = equity_arr[:-1]
        curr = equity_arr[1:]
        valid = prev != 0
        daily_return[1:][valid] = curr[valid] / prev[valid] - 1.0
    net_value = equity_arr / init_cap
    utilization_rate = np.zeros(len(equity_arr), dtype="float64")
    np.divide(position_value_arr, equity_arr, out=utilization_rate, where=equity_arr != 0)
    return {
        "position_value_abs": position_value_arr,
        "equity": equity_arr,
        "daily_return": daily_return,
        "net_value": net_value,
        "utilization_rate": utilization_rate,
        "position": (shares_arr > 0).astype(int),
    }


def _apply_costs_rate(
    df: pd.DataFrame,
    *,
    buy_exec: pd.Series,
    sell_exec: pd.Series,
    cfg=None,
) -> pd.DataFrame:
    if cfg is None:
        raise ConfigurationError("_apply_costs_rate 需要显式传入 cfg。")
    tc = get_tc(cfg)
    if not is_cost_enabled(cfg):
        return df
    buy_rate = 0.0
    sell_rate = 0.0
    if bool(getattr(tc, "include_buy_commission", True)):
        buy_rate += float(getattr(tc, "commission_rate", 0.0))
    if bool(getattr(tc, "include_sell_commission", True)):
        sell_rate += float(getattr(tc, "commission_rate", 0.0))
    sell_rate += float(getattr(tc, "stamp_duty_rate", 0.0))
    slippage_rate = float(getattr(tc, "slippage_bps", 0.0)) / 10000.0
    if slippage_rate > 0:
        buy_rate += slippage_rate
        sell_rate += slippage_rate
    df["cost_rate"] = 0.0
    if buy_rate:
        df.loc[buy_exec, "cost_rate"] = df.loc[buy_exec, "cost_rate"] + buy_rate
    if sell_rate:
        df.loc[sell_exec, "cost_rate"] = df.loc[sell_exec, "cost_rate"] + sell_rate
    df["daily_return"] = (1 + df["daily_return"]) * (1 - df["cost_rate"]) - 1
    df["net_value"] = _stable_net_value(df["daily_return"])
    return df


def _safe_last_value(series: pd.Series) -> float:
    if series is None or len(series) == 0:
        return np.nan
    try:
        return float(series.iloc[-1])
    except Exception:
        return np.nan


def _force_final_exit_next_open(df: pd.DataFrame, *, force_sell_price: object | None = None) -> pd.DataFrame:
    if df.empty or "position" not in df.columns or "sell_price" not in df.columns:
        return df
    if int(pd.to_numeric(df["position"], errors="coerce").fillna(0).iloc[-1]) != 1:
        return df
    sell_price = pd.to_numeric(df["sell_price"], errors="coerce")
    if pd.notna(sell_price.iloc[-1]):
        return df
    close_price = force_sell_price if force_sell_price is not None else pd.to_numeric(df["close"], errors="coerce").iloc[-1]
    if not is_valid_quote_price(close_price):
        return df
    last_idx = df.index[-1]
    df.loc[last_idx, "position"] = 0
    df.loc[last_idx, "sell_price"] = float(close_price)
    return df


def _build_cost_summary(
    df: pd.DataFrame,
    *,
    buy_exec: pd.Series,
    sell_exec: pd.Series,
    pre_net_value: float,
    post_net_value: float,
) -> dict:
    buy_cnt = int(pd.to_numeric(buy_exec, errors="coerce").fillna(0).astype(int).sum())
    sell_cnt = int(pd.to_numeric(sell_exec, errors="coerce").fillna(0).astype(int).sum())
    cost_drag = np.nan
    if np.isfinite(pre_net_value) and pre_net_value and np.isfinite(post_net_value):
        cost_drag = 1.0 - (post_net_value / pre_net_value)
    cost_rate_sum = float(pd.to_numeric(df["cost_rate"], errors="coerce").fillna(0.0).sum()) if "cost_rate" in df.columns else 0.0
    return {
        "buy_cnt": buy_cnt,
        "sell_cnt": sell_cnt,
        "net_value_pre_cost": pre_net_value,
        "net_value_post_cost": post_net_value,
        "cost_drag": cost_drag,
        "cost_rate_sum": cost_rate_sum,
    }


def _build_frame_cost_summary(
    df: pd.DataFrame,
    *,
    buy_exec: pd.Series,
    sell_exec: pd.Series,
    pre_net_value: float,
) -> dict[str, object]:
    return _build_cost_summary(
        df,
        buy_exec=buy_exec,
        sell_exec=sell_exec,
        pre_net_value=pre_net_value,
        post_net_value=_safe_last_value(df["net_value"]) if "net_value" in df.columns else np.nan,
    )


def _build_trade_return(
    buy_price: pd.Series,
    sell_price: pd.Series,
    *,
    sell_exec: pd.Series,
) -> pd.Series:
    numeric_buy_price = pd.to_numeric(buy_price, errors="coerce")
    numeric_sell_price = pd.to_numeric(sell_price, errors="coerce")
    entry_price_ffill = numeric_buy_price.ffill()
    trade_return = pd.Series(np.nan, index=numeric_buy_price.index, dtype="float64")
    valid_entry = entry_price_ffill.notna() & (entry_price_ffill.abs() > FLOAT_TOLERANCE)
    mask_sell_valid = sell_exec & valid_entry
    trade_return.loc[mask_sell_valid] = numeric_sell_price.loc[mask_sell_valid] / entry_price_ffill.loc[mask_sell_valid] - 1
    trade_return.loc[sell_exec & (~valid_entry)] = 0.0
    return trade_return


def _infer_exec_flags_from_trade_prices(df: pd.DataFrame) -> tuple[pd.Series, pd.Series] | None:
    if "buy_price" not in df.columns or "sell_price" not in df.columns:
        return None
    return (
        pd.to_numeric(df["buy_price"], errors="coerce").notna(),
        pd.to_numeric(df["sell_price"], errors="coerce").notna(),
    )


def _infer_exec_flags_close(df: pd.DataFrame, *, allow_intraday: bool) -> tuple[pd.Series, pd.Series]:
    inferred = _infer_exec_flags_from_trade_prices(df)
    if inferred is not None:
        return inferred
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    entry = direction.shift(1).eq(DIRECTION_BUY)
    exit_ = direction.eq(DIRECTION_SELL)
    prev_pos = df["position"].shift(1).fillna(0).astype(int)
    buy_exec = (prev_pos == 0) & entry
    sell_exec = ((prev_pos == 1) & exit_) | ((prev_pos == 0) & entry & exit_) if allow_intraday else (prev_pos == 1) & exit_
    return buy_exec, sell_exec


def _infer_exec_flags_next_open(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    inferred = _infer_exec_flags_from_trade_prices(df)
    if inferred is not None:
        return inferred
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    prev_pos = df["position"].shift(1).fillna(0).astype(int)
    return direction.shift(1).eq(DIRECTION_BUY) & (prev_pos == 0), direction.shift(1).eq(DIRECTION_SELL) & (prev_pos == 1)


__all__ = [
    "_apply_cash_accounting",
    "_apply_costs_rate",
    "_apply_position_costs",
    "_apply_trade_return_cost_approx",
    "_build_cost_summary",
    "_build_frame_cost_summary",
    "_build_trade_return",
    "_force_final_exit_next_open",
    "_infer_exec_flags_close",
    "_infer_exec_flags_from_trade_prices",
    "_infer_exec_flags_next_open",
    "_safe_last_value",
]
