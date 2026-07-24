"""
Shared stats helpers for backtest metrics.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _empty_trade_stats() -> dict[str, Any]:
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


def _resolve_trade_stats(
    *,
    trade_stats: dict[str, Any] | None = None,
    trades_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    if trade_stats is not None:
        return trade_stats
    if trades_df is None or trades_df.empty:
        return _empty_trade_stats()

    eps = 1e-8
    max_trade = trades_df["盈亏"].max()
    min_trade = trades_df["盈亏"].min()
    avg_trade = trades_df["盈亏"].mean()
    num_trades = len(trades_df)
    pos_trades = int((trades_df["盈亏"] > 0).sum())
    neg_trades = int((trades_df["盈亏"] < 0).sum())
    zero_trades = int((trades_df["盈亏"].abs() <= eps).sum())
    win_rate = pos_trades / num_trades if num_trades else None
    trade_mul = avg_trade * num_trades if avg_trade is not None else None
    return {
        "max_trade": max_trade,
        "min_trade": min_trade,
        "avg_trade": avg_trade,
        "num_trades": int(num_trades),
        "pos_trades": pos_trades,
        "neg_trades": neg_trades,
        "zero_trades": zero_trades,
        "win_rate": win_rate,
        "trade_mul": trade_mul,
    }


def _compute_benchmark_return(close_arr: np.ndarray) -> float:
    if len(close_arr) == 0:
        return np.nan
    start_price = float(close_arr[0])
    end_price = float(close_arr[-1])
    return end_price / start_price - 1 if start_price != 0 else np.nan


def _build_benchmark_daily_from_close(close_arr: np.ndarray) -> np.ndarray:
    benchmark_daily_arr = np.zeros(len(close_arr), dtype="float64")
    if len(close_arr) > 1:
        prev_close = close_arr[:-1]
        valid = prev_close != 0
        benchmark_daily_tail = benchmark_daily_arr[1:]
        benchmark_daily_tail[valid] = close_arr[1:][valid] / prev_close[valid] - 1.0
    return benchmark_daily_arr


def _sample_mean(values: np.ndarray) -> float:
    if len(values) == 0:
        return np.nan
    return float(values.mean())


def _sample_std(values: np.ndarray) -> float:
    if len(values) <= 1:
        return np.nan
    return float(values.std(ddof=1))


def _sample_var(values: np.ndarray) -> float:
    if len(values) <= 1:
        return np.nan
    return float(values.var(ddof=1))


def _sample_cov(left: np.ndarray, right: np.ndarray) -> float:
    if len(left) <= 1 or len(right) <= 1:
        return np.nan
    left_mean = float(left.mean())
    right_mean = float(right.mean())
    return float(np.dot(left - left_mean, right - right_mean) / (len(left) - 1))


def _build_backtest_summary_result(
    *,
    stock_code: str | None,
    close_arr: np.ndarray,
    equity_values: np.ndarray,
    positions: np.ndarray | None,
    daily_returns_arr: np.ndarray,
    max_drawdown: float,
    trade_stats: dict[str, Any],
    benchmark_daily_arr: np.ndarray,
) -> dict[str, Any]:
    benchmark_return = _compute_benchmark_return(close_arr)
    start_equity = float(equity_values[0])
    end_equity = float(equity_values[-1])
    strategy_return = end_equity / start_equity - 1
    excess_return = strategy_return - benchmark_return if not np.isnan(benchmark_return) else np.nan

    if positions is not None:
        holding_days = int((positions == 1).sum())
        noholding_days = int((positions == 0).sum())
    else:
        holding_days = 0
        noholding_days = 0

    daily_returns = np.asarray(daily_returns_arr, dtype="float64")
    benchmark_daily = np.asarray(benchmark_daily_arr, dtype="float64")
    daily_std = _sample_std(daily_returns)
    daily_mean = _sample_mean(daily_returns)
    sharpe_ratio = (daily_mean / daily_std) * np.sqrt(252) if daily_std != 0 else np.nan

    annual_volatility = daily_std * np.sqrt(252)
    daily_excess = daily_returns - benchmark_daily
    daily_excess_std = _sample_std(daily_excess)
    daily_excess_mean = _sample_mean(daily_excess)
    info_ratio = (daily_excess_mean / daily_excess_std) * np.sqrt(252) if daily_excess_std != 0 else np.nan
    cov_val = _sample_cov(daily_returns, benchmark_daily)
    var_bench = _sample_var(benchmark_daily)
    beta = cov_val / var_bench if var_bench != 0 else np.nan

    return {
        "代码": stock_code,
        "同期标的涨跌幅": benchmark_return,
        "累计收益率": strategy_return,
        "超额收益率": excess_return,
        "单笔交易最大收益": trade_stats["max_trade"],
        "单笔交易最低收益": trade_stats["min_trade"],
        "单笔平均收益率": trade_stats["avg_trade"],
        "收益率为正的交易笔数": trade_stats["pos_trades"],
        "收益率为负的交易笔数": trade_stats["neg_trades"],
        "收益率为0的交易笔数": trade_stats["zero_trades"],
        "持仓天数": holding_days,
        "空仓天数": noholding_days,
        "交易笔数": trade_stats["num_trades"],
        "胜率": trade_stats["win_rate"],
        "最大回撤": max_drawdown,
        "年化夏普比率": sharpe_ratio,
        "年化波动率": annual_volatility,
        "信息比率": info_ratio,
        "贝塔系数": beta,
        "单笔平均收益率*交易笔数": trade_stats["trade_mul"],
    }


__all__ = [
    "_build_backtest_summary_result",
    "_build_benchmark_daily_from_close",
    "_empty_trade_stats",
    "_resolve_trade_stats",
]
