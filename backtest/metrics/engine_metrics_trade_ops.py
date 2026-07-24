"""
Trade/equity helpers for backtest metrics.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from core.constants import (
    COL_TRADE_DATE,
    DIRECTION_SELL,
    FLOAT_TOLERANCE,
    SIGNAL_COL_DIRECTION,
    STOP_LOSS_THRESHOLD,
)
from core.exceptions import DataValidationError
from core.execution_policy import ExecutionPolicy
from core.invariants import assert_sorted_unique_index
from core.logging import log_warn
from core.returns_calculator import compute_positions_and_returns
from core.validation import maybe_validate_trade_records

from ..execution_semantics import (
    iterate_trade_windows_from_flags,
    normalize_direction_array,
    resolve_trade_flags,
    resolve_trade_flags_from_frames,
    resolve_execution_semantics,
    resolve_exit_execution,
)
from .engine_metrics_stats import _empty_trade_stats


@dataclass(frozen=True, slots=True)
class TradeBuildResult:
    trades_df: pd.DataFrame
    direction_override: pd.Series | None = None


def _prefer_returns_jit(cfg=None) -> bool:
    performance = getattr(cfg, "performance", None)
    return bool(getattr(performance, "net_value_jit", False))


def build_trades_result_from_signals(
    df: pd.DataFrame,
    signal_df: pd.DataFrame | None = None,
    stock_code: str | None = None,
    use_stop_loss: bool = False,
    execution_policy: ExecutionPolicy | None = None,
    buy_trade: np.ndarray | None = None,
    sell_trade: np.ndarray | None = None,
    assume_sorted: bool = False,
    cfg=None,
    trade_state_runtime: object | None = None,
) -> TradeBuildResult:
    """
    从买卖信号构建交易详细记录。
    """
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()
    if execution_policy is None:
        raise DataValidationError("build_trades_from_signals 需要显式传入 execution_policy。")
    policy = execution_policy
    semantics = resolve_execution_semantics(policy)

    if COL_TRADE_DATE in df.columns:
        df = df.set_index(COL_TRADE_DATE)
    df.index = pd.to_datetime(df.index)
    if not assume_sorted:
        df.sort_index(inplace=True)
    assert_sorted_unique_index(df, name="trade_date")

    sig = None
    if signal_df is not None:
        sig = signal_df.copy()
        sig.columns = sig.columns.astype(str).str.lower()
        if COL_TRADE_DATE in sig.columns:
            sig = sig.set_index(COL_TRADE_DATE)
        sig.index = pd.to_datetime(sig.index)
        sig.sort_index(inplace=True)
        assert_sorted_unique_index(sig, name="trade_date")
        if SIGNAL_COL_DIRECTION not in sig.columns:
            raise DataValidationError("signal_df 必须包含 'direction' 列。")
        df[SIGNAL_COL_DIRECTION] = sig[SIGNAL_COL_DIRECTION].reindex(df.index)
    elif SIGNAL_COL_DIRECTION not in df.columns and (use_stop_loss or buy_trade is None or sell_trade is None):
        raise DataValidationError("df 必须包含 'direction' 列，或提供 signal_df（含 direction）。")

    directions = normalize_direction_array(df[SIGNAL_COL_DIRECTION]) if use_stop_loss else np.empty(0, dtype=object)
    dates = df.index
    n = len(df)

    opens = df["open"].to_numpy(dtype="float64", copy=False)
    closes = df["close"].to_numpy(dtype="float64", copy=False)
    date_series = pd.Series(dates, copy=False)

    def _calc_return(entry_val: float, exit_val: float) -> float:
        entry_f = float(entry_val)
        if abs(entry_f) <= FLOAT_TOLERANCE:
            return 0.0
        return float(float(exit_val) / entry_f - 1.0)

    resolved_flags = resolve_trade_flags_from_frames(
        df,
        execution_policy=policy,
        signal_df=sig,
        buy_trade=buy_trade,
        sell_trade=sell_trade,
        stock_code=stock_code,
        aggregate_t1_stats=False,
        cfg=cfg,
        runtime=trade_state_runtime,
    )
    buy_exec = resolved_flags.buy_trade
    sell_exec = resolved_flags.sell_trade

    trades = []
    skipped_last_buy = 0
    orphan_sell = 0
    direction_override = None
    if not use_stop_loss:
        windows = iterate_trade_windows_from_flags(
            buy_trade=buy_exec,
            sell_trade=sell_exec,
            dates=dates,
            opens=opens,
            closes=closes,
            execution_policy=policy,
            stock_code=stock_code or "UNKNOWN",
        )
        for window in windows:
            sell_reason = "signal"
            if window.sell_pos is None:
                sell_reason = "forced_final_exit" if semantics.sell_timing == "next_open" else "final_exit"
            elif semantics.sell_timing == "next_open" and window.sell_pos >= n - 1:
                sell_reason = "forced_final_exit"
            trades.append(
                {
                    "entry_date": window.entry_date,
                    "entry_price": window.entry_price,
                    "exit_date": window.exit_date,
                    "exit_price": window.exit_price,
                    "hold_days": window.exit_idx - window.entry_idx,
                    "return": _calc_return(window.entry_price, window.exit_price),
                    "buy_reason": "signal",
                    "sell_reason": sell_reason,
                }
            )
    else:
        direction_override = np.asarray(directions, dtype=object).copy()
        stop_loss_signal_indices: list[int] = []
        holding = False
        entry_idx = entry_price = None
        for i in range(n):
            if not holding and buy_exec[i]:
                if semantics.buy_timing == "signal_close":
                    entry_idx = i
                    entry_price = closes[entry_idx]
                    holding = True
                elif i < n - 1:
                    entry_idx = i + 1
                    entry_price = opens[entry_idx]
                    holding = True
                else:
                    skipped_last_buy += 1
                continue

            if not holding and sell_exec[i]:
                orphan_sell += 1
                continue

            if not holding:
                continue

            current_price = closes[i]
            drawdown = (current_price / entry_price - 1)
            if drawdown <= STOP_LOSS_THRESHOLD:
                exit_idx, exit_date, exit_price, _exit_price_type = resolve_exit_execution(
                    sell_pos=i,
                    entry_idx=int(entry_idx),
                    last_idx=n - 1,
                    dates=date_series,
                    opens=opens,
                    closes=closes,
                    execution_policy=policy,
                )
                sell_signal_idx = i
                trades.append(
                    {
                        "entry_date": dates[entry_idx],
                        "entry_price": entry_price,
                        "exit_date": exit_date,
                        "exit_price": exit_price,
                        "hold_days": exit_idx - entry_idx,
                        "return": _calc_return(entry_price, exit_price),
                        "buy_reason": "signal",
                        "sell_reason": "stop_loss",
                    }
                )
                if direction_override is not None:
                    direction_override[sell_signal_idx] = DIRECTION_SELL
                    stop_loss_signal_indices.append(sell_signal_idx)
                holding = False
                entry_idx = entry_price = None
                continue

            if not sell_exec[i]:
                continue

            sell_reason = "signal"
            exit_idx, exit_date, exit_price, _exit_price_type = resolve_exit_execution(
                sell_pos=i,
                entry_idx=int(entry_idx),
                last_idx=n - 1,
                dates=date_series,
                opens=opens,
                closes=closes,
                execution_policy=policy,
            )
            if semantics.sell_timing == "next_open" and i >= n - 1:
                sell_reason = "forced_final_exit"
            trades.append(
                {
                    "entry_date": dates[entry_idx],
                    "entry_price": entry_price,
                    "exit_date": exit_date,
                    "exit_price": exit_price,
                    "hold_days": exit_idx - entry_idx,
                    "return": _calc_return(entry_price, exit_price),
                    "buy_reason": "signal",
                    "sell_reason": sell_reason,
                }
            )
            holding = False
            entry_idx = entry_price = None

        if holding:
            exit_idx = n - 1
            exit_price = closes[exit_idx]
            sell_reason = "forced_final_exit" if semantics.sell_timing == "next_open" else "final_exit"
            trades.append(
                {
                    "entry_date": dates[entry_idx],
                    "entry_price": entry_price,
                    "exit_date": dates[exit_idx],
                    "exit_price": exit_price,
                    "hold_days": exit_idx - entry_idx,
                    "return": _calc_return(entry_price, exit_price),
                    "buy_reason": "signal",
                    "sell_reason": sell_reason,
                }
            )

    trades_df = pd.DataFrame(trades).rename(
        columns={
            "entry_date": "买入日",
            "buy_reason": "买入原因",
            "entry_price": "买入价",
            "exit_date": "卖出日",
            "sell_reason": "卖出原因",
            "exit_price": "卖出价",
            "hold_days": "持仓日",
            "return": "盈亏",
        }
    )

    direction_override_series = None
    if direction_override is not None and len(trades_df) > 0 and stop_loss_signal_indices:
        direction_override_series = pd.Series(
            direction_override,
            index=df.index,
            name=SIGNAL_COL_DIRECTION,
        )

    maybe_validate_trade_records(
        trades_df,
        source=f"engine.build_trades_from_signals:{stock_code or ''}".strip(":"),
    )

    if skipped_last_buy or orphan_sell:
        msg = []
        if skipped_last_buy:
            msg.append(f"末日买信号无法T+1执行 {skipped_last_buy}")
        if orphan_sell:
            msg.append(f"无持仓卖信号 {orphan_sell}")
        log_warn(f"[WARN] build_trades_from_signals: {'; '.join(msg)} stock={stock_code or 'UNKNOWN'}")

    return TradeBuildResult(
        trades_df=trades_df,
        direction_override=direction_override_series,
    )


def build_trades_from_signals(
    df: pd.DataFrame,
    signal_df: pd.DataFrame | None = None,
    stock_code: str | None = None,
    use_stop_loss: bool = False,
    execution_policy: ExecutionPolicy | None = None,
    buy_trade: np.ndarray | None = None,
    sell_trade: np.ndarray | None = None,
    assume_sorted: bool = False,
    cfg=None,
    trade_state_runtime: object | None = None,
) -> pd.DataFrame:
    return build_trades_result_from_signals(
        df,
        signal_df=signal_df,
        stock_code=stock_code,
        use_stop_loss=use_stop_loss,
        execution_policy=execution_policy,
        buy_trade=buy_trade,
        sell_trade=sell_trade,
        assume_sorted=assume_sorted,
        cfg=cfg,
        trade_state_runtime=trade_state_runtime,
    ).trades_df


def build_daily_equity_curve(
    df: pd.DataFrame,
    trades_df: pd.DataFrame,
    initial_capital: float = 1,
    execution_policy: ExecutionPolicy | None = None,
    buy_trade: np.ndarray | None = None,
    sell_trade: np.ndarray | None = None,
    assume_sorted: bool = False,
    cfg=None,
    trade_state_runtime: object | None = None,
) -> pd.DataFrame:
    """
    从信号数据构建日度净值曲线。
    """
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()
    if execution_policy is None:
        raise DataValidationError("build_daily_equity_curve 需要显式传入 execution_policy。")
    policy = execution_policy

    if COL_TRADE_DATE in df.columns:
        df = df.set_index(COL_TRADE_DATE)

    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    if not assume_sorted:
        df.sort_index(inplace=True)
    assert_sorted_unique_index(df, name="trade_date")

    resolved_flags = resolve_trade_flags_from_frames(
        df,
        execution_policy=policy,
        buy_trade=buy_trade,
        sell_trade=sell_trade,
        stock_code=None,
        aggregate_t1_stats=False,
        cfg=cfg,
        runtime=trade_state_runtime,
    )
    semantics = resolve_execution_semantics(policy)

    open_arr = df["open"].to_numpy(dtype="float64")
    close_arr = df["close"].to_numpy(dtype="float64")
    positions, _buy_exec, _sell_exec, daily_returns = compute_positions_and_returns(
        open_arr,
        close_arr,
        resolved_flags.entry_flags,
        resolved_flags.exit_flags,
        allow_intraday=semantics.allow_intraday,
        buy_timing=semantics.buy_timing,
        sell_timing=semantics.sell_timing,
        prefer_jit=_prefer_returns_jit(cfg),
    )

    growth = np.asarray(1.0 + daily_returns, dtype=np.longdouble)
    equity_curve = (
        np.cumprod(growth, dtype=np.longdouble) * np.longdouble(float(initial_capital))
    ).astype("float64")
    return pd.DataFrame(
        {"equity": equity_curve, "position": positions, "daily_return": daily_returns},
        index=df.index,
    )


def _summarize_trades_from_exec_flags(
    *,
    open_arr: np.ndarray,
    close_arr: np.ndarray,
    buy_trade: np.ndarray,
    sell_trade: np.ndarray,
    execution_policy: ExecutionPolicy,
) -> dict[str, Any]:
    windows = iterate_trade_windows_from_flags(
        buy_trade=buy_trade,
        sell_trade=sell_trade,
        dates=pd.date_range("2000-01-01", periods=len(open_arr), freq="D"),
        opens=open_arr,
        closes=close_arr,
        execution_policy=execution_policy,
        stock_code="SUMMARY",
    )
    returns: list[float] = []
    for window in windows:
        if abs(window.entry_price) <= FLOAT_TOLERANCE:
            returns.append(0.0)
        else:
            returns.append(window.exit_price / window.entry_price - 1.0)

    if not returns:
        return _empty_trade_stats()

    returns_arr = np.asarray(returns, dtype="float64")
    eps = 1e-8
    num_trades = int(len(returns_arr))
    pos_trades = int((returns_arr > 0).sum())
    neg_trades = int((returns_arr < 0).sum())
    zero_trades = int((np.abs(returns_arr) <= eps).sum())
    avg_trade = float(returns_arr.mean())
    return {
        "max_trade": float(returns_arr.max()),
        "min_trade": float(returns_arr.min()),
        "avg_trade": avg_trade,
        "num_trades": num_trades,
        "pos_trades": pos_trades,
        "neg_trades": neg_trades,
        "zero_trades": zero_trades,
        "win_rate": (pos_trades / num_trades) if num_trades else None,
        "trade_mul": avg_trade * num_trades,
    }


def _summarize_equity_from_exec_flags(
    *,
    open_arr: np.ndarray,
    close_arr: np.ndarray,
    buy_trade: np.ndarray,
    sell_trade: np.ndarray,
    initial_capital: float,
    execution_policy: ExecutionPolicy,
    cfg=None,
) -> dict[str, Any]:
    semantics = resolve_execution_semantics(execution_policy)
    resolved_flags = resolve_trade_flags(
        execution_policy=execution_policy,
        buy_trade=buy_trade,
        sell_trade=sell_trade,
        stock_code=None,
        aggregate_t1_stats=False,
    )
    positions, _buy_exec, _sell_exec, daily_returns = compute_positions_and_returns(
        open_arr,
        close_arr,
        resolved_flags.entry_flags,
        resolved_flags.exit_flags,
        allow_intraday=semantics.allow_intraday,
        buy_timing=semantics.buy_timing,
        sell_timing=semantics.sell_timing,
        prefer_jit=_prefer_returns_jit(cfg),
    )
    growth = np.asarray(1.0 + daily_returns, dtype=np.longdouble)
    equity_curve = (
        np.cumprod(growth, dtype=np.longdouble) * np.longdouble(float(initial_capital))
    ).astype("float64")
    rolling_max = np.maximum.accumulate(equity_curve)
    drawdown = equity_curve / rolling_max - 1.0
    return {
        "equity_curve": equity_curve,
        "positions": positions,
        "daily_returns": daily_returns,
        "holding_days": int((positions == 1).sum()),
        "noholding_days": int((positions == 0).sum()),
        "max_drawdown": abs(float(drawdown.min())) if len(drawdown) else 0.0,
    }


__all__ = [
    "_prefer_returns_jit",
    "_summarize_equity_from_exec_flags",
    "_summarize_trades_from_exec_flags",
    "build_daily_equity_curve",
    "build_trades_result_from_signals",
    "build_trades_from_signals",
    "TradeBuildResult",
]
