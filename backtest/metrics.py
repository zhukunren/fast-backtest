"""
回测指标计算模块 - 性能分析和指标计算

包含功能：
- 最大回撤计算
- 日度净值曲线构建
- 完整回测指标计算（20+指标）
"""
from __future__ import annotations

from typing import Tuple, Dict, Any, Optional

import pandas as pd

from core.validation import maybe_validate_metrics
from .trade_builder import build_trades_from_signals


def compute_max_drawdown(series: pd.Series) -> float:
    """
    计算最大回撤率
    """
    if len(series) == 0:
        return 0.0
    roll_max = series.cummax()
    drawdown = (series - roll_max) / roll_max
    return float(abs(drawdown.min()))


def build_daily_equity_curve(
    df: pd.DataFrame,
    trades_df: pd.DataFrame,
    initial_capital: float = 1,
    execution_policy=None,
) -> pd.DataFrame:
    """
    委托给 backtest.engine.build_daily_equity_curve，避免重复实现。
    """
    from .engine import build_daily_equity_curve as _core_build_daily_equity_curve

    return _core_build_daily_equity_curve(
        df,
        trades_df,
        initial_capital,
        execution_policy=execution_policy,
    )


def backtest_results(
    df: pd.DataFrame,
    initial_capital: float = 1,
    stock_code: str = None,
    signal_df: pd.DataFrame = None,
    execution_policy=None,
) -> Tuple[Dict[str, Any], pd.DataFrame, pd.DataFrame]:
    """
    委托给 backtest.engine.backtest_results，保持唯一实现。
    """
    from .engine import backtest_results as _core_backtest_results

    return _core_backtest_results(
        df,
        initial_capital=initial_capital,
        stock_code=stock_code,
        signal_df=signal_df,
        execution_policy=execution_policy,
    )
