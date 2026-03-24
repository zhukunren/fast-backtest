"""
Trade/equity/metrics helpers extracted from backtest.engine.
"""
from __future__ import annotations

import os
from typing import Any, Dict, Tuple

import numpy as np
import pandas as pd

from core.constants import (
    COL_TRADE_DATE,
    DIRECTION_BUY,
    DIRECTION_SELL,
    FLOAT_TOLERANCE,
    SIGNAL_COL_BUY,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL,
    STOP_LOSS_THRESHOLD,
)
from core.data_utils import assert_sorted_unique_index
from core.exceptions import DataValidationError
from core.execution_policy import ExecutionPolicy
from core.logging_utils import log_warn
from core.returns_calculator import compute_positions_and_returns
from core.validation import maybe_validate_trade_records
from core.normalizers import normalize_direction_series

from core.trade_state_machine import apply_trade_state_machine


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
) -> pd.DataFrame:
    """
    从买卖信号构建交易详细记录。
    """
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()
    if execution_policy is None:
        raise DataValidationError("build_trades_from_signals 需要显式传入 execution_policy。")
    policy = execution_policy

    if COL_TRADE_DATE in df.columns:
        df = df.set_index(COL_TRADE_DATE)
    df.index = pd.to_datetime(df.index)
    if not assume_sorted:
        df.sort_index(inplace=True)
    assert_sorted_unique_index(df, name="trade_date")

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
    elif SIGNAL_COL_DIRECTION not in df.columns:
        raise DataValidationError("df 必须包含 'direction' 列，或提供 signal_df（含 direction）。")

    directions = normalize_direction_series(df[SIGNAL_COL_DIRECTION]).to_numpy()
    dates = df.index.to_numpy()
    n = len(df)

    opens = df["open"].to_numpy(dtype="float64", copy=False)
    closes = df["close"].to_numpy(dtype="float64", copy=False)
    buy_timing = str(getattr(policy, "buy_timing", "")).strip().lower() or "next_open"
    sell_timing = str(getattr(policy, "sell_timing", "")).strip().lower()

    def _calc_return(entry_val: float, exit_val: float) -> float:
        entry_f = float(entry_val)
        if abs(entry_f) <= FLOAT_TOLERANCE:
            return 0.0
        return float(float(exit_val) / entry_f - 1.0)

    buy_exec = None
    sell_exec = None
    if buy_trade is not None or sell_trade is not None:
        if buy_trade is None or sell_trade is None:
            raise DataValidationError("buy_trade/sell_trade 必须同时提供。")
        buy_exec = np.asarray(buy_trade, dtype=bool)
        sell_exec = np.asarray(sell_trade, dtype=bool)
        if len(buy_exec) != n or len(sell_exec) != n:
            raise DataValidationError("buy_trade/sell_trade 长度与 df 不一致。")
    else:
        if signal_df is not None:
            if SIGNAL_COL_BUY in sig.columns and SIGNAL_COL_SELL in sig.columns:
                buy_exec = sig[SIGNAL_COL_BUY].reindex(df.index).fillna(False).to_numpy(dtype=bool)
                sell_exec = sig[SIGNAL_COL_SELL].reindex(df.index).fillna(False).to_numpy(dtype=bool)
        elif SIGNAL_COL_BUY in df.columns and SIGNAL_COL_SELL in df.columns:
            buy_exec = df[SIGNAL_COL_BUY].fillna(False).to_numpy(dtype=bool)
            sell_exec = df[SIGNAL_COL_SELL].fillna(False).to_numpy(dtype=bool)

        if buy_exec is None or sell_exec is None:
            buy_raw = directions == DIRECTION_BUY
            sell_raw = directions == DIRECTION_SELL
            trade_dates = df.index.strftime("%Y-%m-%d").to_numpy()
            shift_t1_sell = bool(getattr(policy, "shift_t1_sell", False))
            if str(getattr(policy, "sell_timing", "")).lower() == "next_open":
                shift_t1_sell = False
            buy_exec, sell_exec = apply_trade_state_machine(
                buy_raw,
                sell_raw,
                trade_dates=trade_dates,
                stock_code=stock_code,
                print_on_shift=False,
                shift_t1_sell=shift_t1_sell,
                aggregate_t1_stats=False,
                cfg=cfg,
            )

    trades = []
    holding = False
    entry_idx = entry_price = None
    skipped_last_buy = 0
    orphan_sell = 0
    direction_override = None
    if use_stop_loss:
        direction_override = np.asarray(directions, dtype=object).copy()
        stop_loss_signal_indices: list[int] = []

    for i in range(n):
        if not holding and buy_exec[i]:
            if buy_timing == "signal_close":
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

        if holding:
            if use_stop_loss:
                current_price = closes[i]
                drawdown = (current_price / entry_price - 1)
                if drawdown <= STOP_LOSS_THRESHOLD:
                    if sell_timing == "next_open" and i < n - 1:
                        exit_idx = i + 1
                        exit_price = opens[exit_idx]
                        sell_signal_idx = i
                    else:
                        exit_idx = i
                        exit_price = current_price
                        sell_signal_idx = i
                    trades.append(
                        {
                            "entry_date": dates[entry_idx],
                            "entry_price": entry_price,
                            "exit_date": dates[exit_idx],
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

            if sell_exec[i]:
                sell_reason = "signal"
                if sell_timing == "next_open" and i < n - 1:
                    exit_idx = i + 1
                    exit_price = opens[exit_idx]
                else:
                    exit_idx = i
                    exit_price = closes[exit_idx]
                    if sell_timing == "next_open":
                        sell_reason = "forced_final_exit"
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
                holding = False
                entry_idx = entry_price = None

    if holding:
        exit_idx = n - 1
        exit_price = closes[exit_idx]
        sell_reason = "final_exit"
        if str(getattr(policy, "sell_timing", "")) == "next_open":
            sell_reason = "forced_final_exit"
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

    if direction_override is not None and len(trades_df) > 0:
        if stop_loss_signal_indices:
            override_series = pd.Series(direction_override, index=df.index, name=SIGNAL_COL_DIRECTION)
            trades_df.attrs["direction_override"] = override_series

    maybe_validate_trade_records(
        trades_df,
        source=f"engine.build_trades_from_signals:{stock_code or ''}".strip(":"),
    )

    if stock_code is not None and cfg is not None:
        os.makedirs(cfg.paths.trade_data, exist_ok=True)
        path = os.path.join(str(cfg.paths.trade_data), f"{stock_code}_trades.csv")
        trades_df.to_csv(path, index=False)
    if skipped_last_buy or orphan_sell:
        msg = []
        if skipped_last_buy:
            msg.append(f"末日买信号无法T+1执行 {skipped_last_buy}")
        if orphan_sell:
            msg.append(f"无持仓卖信号 {orphan_sell}")
        log_warn(f"[WARN] build_trades_from_signals: {'; '.join(msg)} stock={stock_code or 'UNKNOWN'}")

    return trades_df


def build_daily_equity_curve(
    df: pd.DataFrame,
    trades_df: pd.DataFrame,
    initial_capital: float = 1,
    execution_policy: ExecutionPolicy | None = None,
    buy_trade: np.ndarray | None = None,
    sell_trade: np.ndarray | None = None,
    assume_sorted: bool = False,
    cfg=None,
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

    directions = None
    if buy_trade is None or sell_trade is None:
        if SIGNAL_COL_DIRECTION not in df.columns:
            raise DataValidationError("df 缺少 'direction' 列，无法构建净值曲线。")
        directions = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    n = len(df)

    if buy_trade is not None or sell_trade is not None:
        if buy_trade is None or sell_trade is None:
            raise DataValidationError("buy_trade/sell_trade 必须同时提供。")
        buy_trade = np.asarray(buy_trade, dtype=bool)
        sell_trade = np.asarray(sell_trade, dtype=bool)
        if len(buy_trade) != n or len(sell_trade) != n:
            raise DataValidationError("buy_trade/sell_trade 长度与 df 不一致。")
    else:
        if SIGNAL_COL_BUY in df.columns and SIGNAL_COL_SELL in df.columns:
            buy_trade = df[SIGNAL_COL_BUY].fillna(False).to_numpy(dtype=bool)
            sell_trade = df[SIGNAL_COL_SELL].fillna(False).to_numpy(dtype=bool)
        if buy_trade is None or sell_trade is None:
            buy_raw = directions.eq(DIRECTION_BUY).to_numpy(dtype=bool)
            sell_raw = directions.eq(DIRECTION_SELL).to_numpy(dtype=bool)
            trade_dates = df.index.strftime("%Y-%m-%d").to_numpy()
            shift_t1_sell = bool(getattr(policy, "shift_t1_sell", False))
            if str(getattr(policy, "sell_timing", "")).lower() == "next_open":
                shift_t1_sell = False
            buy_trade, sell_trade = apply_trade_state_machine(
                buy_raw,
                sell_raw,
                trade_dates=trade_dates,
                stock_code=None,
                print_on_shift=False,
                shift_t1_sell=shift_t1_sell,
                aggregate_t1_stats=False,
                cfg=cfg,
            )
            buy_trade = np.asarray(buy_trade, dtype=bool)
            sell_trade = np.asarray(sell_trade, dtype=bool)
    entry = np.zeros(n, dtype=bool)
    exit_ = np.zeros(n, dtype=bool)
    if n > 1:
        entry[1:] = buy_trade[:-1]
        sell_timing = str(getattr(policy, "sell_timing", ""))
        if sell_timing == "next_open":
            exit_[1:] = sell_trade[:-1]
        else:
            exit_[:] = sell_trade[:]

    allow_intraday = bool(getattr(policy, "allow_intraday", False))

    open_arr = df["open"].to_numpy(dtype="float64")
    close_arr = df["close"].to_numpy(dtype="float64")
    positions, _buy_exec, _sell_exec, daily_returns = compute_positions_and_returns(
        open_arr,
        close_arr,
        entry,
        exit_,
        allow_intraday=allow_intraday,
        buy_timing=str(getattr(policy, "buy_timing", "")),
        sell_timing=str(getattr(policy, "sell_timing", "")),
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
    n = len(open_arr)
    holding = False
    entry_price = 0.0
    returns: list[float] = []
    buy_timing = str(getattr(execution_policy, "buy_timing", "")).strip().lower() or "next_open"
    sell_timing = str(getattr(execution_policy, "sell_timing", ""))

    for i in range(n):
        if not holding and buy_trade[i]:
            if buy_timing == "signal_close":
                entry_price = float(close_arr[i])
                holding = True
            elif i < n - 1:
                entry_price = float(open_arr[i + 1])
                holding = True
            continue

        if (not holding) or (not sell_trade[i]):
            continue

        if sell_timing == "next_open" and i < n - 1:
            exit_price = float(open_arr[i + 1])
        else:
            exit_price = float(close_arr[i])
        if abs(entry_price) <= FLOAT_TOLERANCE:
            returns.append(0.0)
        else:
            returns.append(exit_price / entry_price - 1.0)
        holding = False

    if holding:
        exit_price = float(close_arr[-1])
        if abs(entry_price) <= FLOAT_TOLERANCE:
            returns.append(0.0)
        else:
            returns.append(exit_price / entry_price - 1.0)

    if not returns:
        return {
            "max_trade": None,
            "min_trade": None,
            "avg_trade": None,
            "num_trades": 0,
            "pos_trades": 0,
            "neg_trades": 0,
            "zero_trades": 0,
            "win_rate": None,
            "trade_mul": None,
        }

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
) -> dict[str, Any]:
    n = len(open_arr)
    entry = np.zeros(n, dtype=bool)
    exit_ = np.zeros(n, dtype=bool)
    if n > 1:
        entry[1:] = buy_trade[:-1]
        sell_timing = str(getattr(execution_policy, "sell_timing", ""))
        if sell_timing == "next_open":
            exit_[1:] = sell_trade[:-1]
        else:
            exit_[:] = sell_trade[:]

    positions, _buy_exec, _sell_exec, daily_returns = compute_positions_and_returns(
        open_arr,
        close_arr,
        entry,
        exit_,
        allow_intraday=bool(getattr(execution_policy, "allow_intraday", False)),
        buy_timing=str(getattr(execution_policy, "buy_timing", "")),
        sell_timing=str(getattr(execution_policy, "sell_timing", "")),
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


def backtest_results(
    df: pd.DataFrame,
    initial_capital: float = 1,
    stock_code: str | None = None,
    signal_df: pd.DataFrame | None = None,
    execution_policy: ExecutionPolicy | None = None,
    use_stop_loss: bool = False,
    return_details: bool = True,
    cfg=None,
) -> Tuple[Dict[str, Any], pd.DataFrame, pd.DataFrame]:
    """
    计算回测综合指标。
    """
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()

    if COL_TRADE_DATE in df.columns:
        df[COL_TRADE_DATE] = pd.to_datetime(df[COL_TRADE_DATE], errors="raise")
        if df[COL_TRADE_DATE].isna().any():
            bad = df.loc[df[COL_TRADE_DATE].isna()].head(5).to_dict(orient="records")
            raise DataValidationError(f"df.trade_date 存在 NaT: {bad}")
        df = df.set_index(COL_TRADE_DATE)

    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    df.sort_index(inplace=True)

    if execution_policy is None:
        raise DataValidationError("backtest_results 需要显式传入 execution_policy。")
    policy = execution_policy

    if signal_df is not None:
        sig = signal_df.copy()
        sig.columns = sig.columns.astype(str).str.lower()
        if COL_TRADE_DATE in sig.columns:
            sig[COL_TRADE_DATE] = pd.to_datetime(sig[COL_TRADE_DATE], errors="raise")
            sig = sig.set_index(COL_TRADE_DATE)
        if not isinstance(sig.index, pd.DatetimeIndex):
            sig.index = pd.to_datetime(sig.index)
        sig.sort_index(inplace=True)
        if SIGNAL_COL_DIRECTION not in sig.columns:
            raise DataValidationError("signal_df 必须包含 'direction' 列。")
        df[SIGNAL_COL_DIRECTION] = sig[SIGNAL_COL_DIRECTION].reindex(df.index)

    buy_trade = None
    sell_trade = None
    if signal_df is not None:
        if SIGNAL_COL_BUY in sig.columns and SIGNAL_COL_SELL in sig.columns:
            buy_trade = sig[SIGNAL_COL_BUY].reindex(df.index).fillna(False).to_numpy(dtype=bool)
            sell_trade = sig[SIGNAL_COL_SELL].reindex(df.index).fillna(False).to_numpy(dtype=bool)
    elif SIGNAL_COL_BUY in df.columns and SIGNAL_COL_SELL in df.columns:
        buy_trade = df[SIGNAL_COL_BUY].fillna(False).to_numpy(dtype=bool)
        sell_trade = df[SIGNAL_COL_SELL].fillna(False).to_numpy(dtype=bool)

    if buy_trade is None or sell_trade is None:
        if SIGNAL_COL_DIRECTION not in df.columns:
            raise DataValidationError("df 缺少 'direction' 列，无法推断交易信号。")
        directions = normalize_direction_series(df[SIGNAL_COL_DIRECTION]).to_numpy()
        buy_raw = directions == DIRECTION_BUY
        sell_raw = directions == DIRECTION_SELL
        trade_dates = df.index.strftime("%Y-%m-%d").to_numpy()
        shift_t1_sell = bool(getattr(policy, "shift_t1_sell", False))
        if str(getattr(policy, "sell_timing", "")).lower() == "next_open":
            shift_t1_sell = False
        buy_trade, sell_trade = apply_trade_state_machine(
            buy_raw,
            sell_raw,
            trade_dates=trade_dates,
            stock_code=stock_code,
            print_on_shift=False,
            shift_t1_sell=shift_t1_sell,
            aggregate_t1_stats=True,
            cfg=cfg,
        )

    trades_df = pd.DataFrame()
    equity_curve = pd.DataFrame()
    if return_details or use_stop_loss:
        trades_df = build_trades_from_signals(
            df,
            stock_code=stock_code,
            execution_policy=execution_policy,
            use_stop_loss=bool(use_stop_loss),
            buy_trade=buy_trade,
            sell_trade=sell_trade,
            assume_sorted=True,
            cfg=cfg,
        )
        df_equity = df
        if use_stop_loss:
            override = trades_df.attrs.get("direction_override")
            if override is not None and len(override) == len(df):
                df_equity = df.copy()
                df_equity[SIGNAL_COL_DIRECTION] = override
                directions = normalize_direction_series(df_equity[SIGNAL_COL_DIRECTION]).to_numpy()
                buy_raw = directions == DIRECTION_BUY
                sell_raw = directions == DIRECTION_SELL
                trade_dates = df_equity.index.strftime("%Y-%m-%d").to_numpy()
                shift_t1_sell = bool(getattr(policy, "shift_t1_sell", False))
                if str(getattr(policy, "sell_timing", "")).lower() == "next_open":
                    shift_t1_sell = False
                buy_trade, sell_trade = apply_trade_state_machine(
                    buy_raw,
                    sell_raw,
                    trade_dates=trade_dates,
                    stock_code=stock_code,
                    print_on_shift=False,
                    shift_t1_sell=shift_t1_sell,
                    aggregate_t1_stats=False,
                    cfg=cfg,
                )
        equity_curve = build_daily_equity_curve(
            df_equity,
            trades_df,
            initial_capital=initial_capital,
            execution_policy=execution_policy,
            buy_trade=buy_trade,
            sell_trade=sell_trade,
            assume_sorted=True,
            cfg=cfg,
        )
        trade_stats = None
        equity_stats = None
    else:
        open_arr = df["open"].to_numpy(dtype="float64", copy=False)
        close_arr = df["close"].to_numpy(dtype="float64", copy=False)
        trade_stats = _summarize_trades_from_exec_flags(
            open_arr=open_arr,
            close_arr=close_arr,
            buy_trade=np.asarray(buy_trade, dtype=bool),
            sell_trade=np.asarray(sell_trade, dtype=bool),
            execution_policy=policy,
        )
        equity_stats = _summarize_equity_from_exec_flags(
            open_arr=open_arr,
            close_arr=close_arr,
            buy_trade=np.asarray(buy_trade, dtype=bool),
            sell_trade=np.asarray(sell_trade, dtype=bool),
            initial_capital=initial_capital,
            execution_policy=policy,
        )

    first_day = df.index[0]
    last_day = df.index[-1]
    if "close" in df.columns:
        start_price = df.loc[first_day, "close"]
        end_price = df.loc[last_day, "close"]
        benchmark_return = end_price / start_price - 1 if start_price != 0 else np.nan
    else:
        benchmark_return = np.nan

    if equity_stats is None:
        equity_values = equity_curve["equity"].to_numpy(dtype="float64", copy=False)
        positions = equity_curve["position"].to_numpy(dtype=int, copy=False) if "position" in equity_curve.columns else None
        daily_returns_arr = (
            equity_curve["daily_return"].fillna(0.0).to_numpy(dtype="float64", copy=False)
            if "daily_return" in equity_curve.columns
            else None
        )
        max_drawdown = abs(float((equity_values / np.maximum.accumulate(equity_values) - 1.0).min())) if len(equity_values) else 0.0
    else:
        equity_values = equity_stats["equity_curve"]
        positions = equity_stats["positions"]
        daily_returns_arr = equity_stats["daily_returns"]
        max_drawdown = equity_stats["max_drawdown"]

    start_equity = float(equity_values[0])
    end_equity = float(equity_values[-1])
    strategy_return = end_equity / start_equity - 1
    excess_return = strategy_return - benchmark_return if not np.isnan(benchmark_return) else np.nan

    if trade_stats is not None:
        max_trade = trade_stats["max_trade"]
        min_trade = trade_stats["min_trade"]
        avg_trade = trade_stats["avg_trade"]
        num_trades = trade_stats["num_trades"]
        pos_trades = trade_stats["pos_trades"]
        neg_trades = trade_stats["neg_trades"]
        zero_trades = trade_stats["zero_trades"]
        win_rate = trade_stats["win_rate"]
        trade_mul = trade_stats["trade_mul"]
    elif trades_df.empty:
        max_trade = min_trade = avg_trade = None
        num_trades = pos_trades = neg_trades = zero_trades = 0
        win_rate = None
        trade_mul = None
    else:
        eps = 1e-8
        max_trade = trades_df["盈亏"].max()
        min_trade = trades_df["盈亏"].min()
        avg_trade = trades_df["盈亏"].mean()
        num_trades = len(trades_df)
        pos_trades = (trades_df["盈亏"] > 0).sum()
        neg_trades = (trades_df["盈亏"] < 0).sum()
        zero_trades = (trades_df["盈亏"].abs() <= eps).sum()
        win_rate = pos_trades / num_trades if num_trades else None
        trade_mul = avg_trade * num_trades if avg_trade is not None else None

    if positions is not None:
        holding_days = int((positions == 1).sum())
        noholding_days = int((positions == 0).sum())
    else:
        holding_days = noholding_days = 0

    daily_returns = pd.Series(daily_returns_arr, dtype="float64")
    daily_std = float(daily_returns.std())
    daily_mean = float(daily_returns.mean())
    sharpe_ratio = (daily_mean / daily_std) * np.sqrt(252) if daily_std != 0 else np.nan

    annual_volatility = daily_std * np.sqrt(252)
    benchmark_daily = df["close"].pct_change().fillna(0)
    daily_excess = daily_returns - benchmark_daily
    info_ratio = (daily_excess.mean() / daily_excess.std()) * np.sqrt(252) if daily_excess.std() != 0 else np.nan
    cov_val = np.cov(daily_returns.to_numpy(), benchmark_daily.to_numpy())[0, 1]
    var_bench = benchmark_daily.var()
    beta = cov_val / var_bench if var_bench != 0 else np.nan

    result = {
        "代码": stock_code,
        "同期标的涨跌幅": benchmark_return,
        "累计收益率": strategy_return,
        "超额收益率": excess_return,
        "单笔交易最大收益": max_trade,
        "单笔交易最低收益": min_trade,
        "单笔平均收益率": avg_trade,
        "收益率为正的交易笔数": pos_trades,
        "收益率为负的交易笔数": neg_trades,
        "收益率为0的交易笔数": zero_trades,
        "持仓天数": holding_days,
        "空仓天数": noholding_days,
        "交易笔数": num_trades,
        "胜率": win_rate,
        "最大回撤": max_drawdown,
        "年化夏普比率": sharpe_ratio,
        "年化波动率": annual_volatility,
        "信息比率": info_ratio,
        "贝塔系数": beta,
        "单笔平均收益率*交易笔数": trade_mul,
    }

    return result, trades_df, equity_curve
