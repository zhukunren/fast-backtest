"""
回测模块
"""
from .engine import backtest_one_stock, backtest_all_stocks
from .trade_builder import build_trades_from_signals
from .metrics import build_daily_equity_curve, backtest_results, compute_max_drawdown
from .portfolio import run_portfolio_backtest

__all__ = [
    'backtest_one_stock',
    'backtest_all_stocks',
    'build_trades_from_signals',
    'build_daily_equity_curve',
    'backtest_results',
    'compute_max_drawdown',
    'run_portfolio_backtest',
]
