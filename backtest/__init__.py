"""
回测模块
"""
from __future__ import annotations

from importlib import import_module
from typing import Any


_LAZY_IMPORTS = {
    "backtest_one_stock": (".engine_one_stock", "backtest_one_stock"),
    "backtest_all_stocks": (".engine_batch", "run_backtest_all_stocks"),
    "build_trades_from_signals": (".engine_metrics", "build_trades_from_signals"),
    "build_daily_equity_curve": (".engine_metrics", "build_daily_equity_curve"),
    "backtest_results": (".engine_metrics", "backtest_results"),
    "compute_max_drawdown": (".results", "compute_max_drawdown"),
    "run_portfolio_backtest": (".portfolio_runner", "run_portfolio_backtest"),
}


def __getattr__(name: str) -> Any:
    target = _LAZY_IMPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    value = getattr(import_module(module_name, __name__), attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

__all__ = [
    'backtest_one_stock',
    'backtest_all_stocks',
    'build_trades_from_signals',
    'build_daily_equity_curve',
    'backtest_results',
    'compute_max_drawdown',
    'run_portfolio_backtest',
]

