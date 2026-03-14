"""
Backtest engine public API.
"""
from __future__ import annotations

from core.global_store import MemoryStore

from .engine_batch import run_backtest_all_stocks
from .engine_metrics import (
    backtest_results,
    build_daily_equity_curve,
    build_trades_from_signals,
)
from .engine_one_stock import backtest_one_stock


def backtest_all_stocks(
    start_time: str,
    end_time: str,
    trade_func: callable,
    *,
    store: MemoryStore,
    execution_policy=None,
    compute_metrics_override: bool | None = None,
    ctx,
) -> list:
    return run_backtest_all_stocks(
        start_time,
        end_time,
        trade_func,
        single_stock_runner=backtest_one_stock,
        store=store,
        execution_policy=execution_policy,
        compute_metrics_override=compute_metrics_override,
        ctx=ctx,
    )


__all__ = [
    "backtest_one_stock",
    "backtest_all_stocks",
    "build_trades_from_signals",
    "build_daily_equity_curve",
    "backtest_results",
]
