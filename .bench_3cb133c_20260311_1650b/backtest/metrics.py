"""
回测指标计算模块 - 性能分析和指标计算

包含功能：
- 最大回撤计算
- 日度净值曲线构建
- 完整回测指标计算（20+指标）
"""
from __future__ import annotations

import pandas as pd


def compute_max_drawdown(series: pd.Series) -> float:
    """
    计算最大回撤率
    """
    if len(series) == 0:
        return 0.0
    roll_max = series.cummax()
    drawdown = (series - roll_max) / roll_max
    return float(abs(drawdown.min()))
