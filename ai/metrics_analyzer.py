"""[核心AI组件] 指标分析器

负责计算详细的回测性能指标，用于评估策略质量

计算的关键指标:
  - cum_return: 累计收益率
  - sharpe_ratio: 夏普比率（风险调整收益）
  - information_ratio: 信息比率
  - max_drawdown: 最大回撤
  - win_rate: 胜率
  - 以及其他...

使用示例:
    from ai import MetricsAnalyzer
    import pandas as pd

    analyzer = MetricsAnalyzer()
    net_value_df = pd.read_csv("output/net_value_unique_date/merged_net_value.csv")

    metrics = analyzer.compute(net_value_df)

    print(f"累计收益率: {metrics['cum_return']:.2%}")
    print(f"最大回撤: {metrics['max_drawdown']:.2%}")
    print(f"夏普比率: {metrics['sharpe_ratio']:.4f}")

详见: docs/ai/AI_ARCHITECTURE.md -> MetricsAnalyzer
"""

from __future__ import annotations

from typing import Dict
from pathlib import Path
import sys

import numpy as np
import pandas as pd

# 添加父目录到路径以导入 backtest 模块
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backtest.metrics import compute_max_drawdown


class MetricsAnalyzer:
    """指标分析器"""

    def compute(self, merged_df: pd.DataFrame) -> Dict[str, float]:
        """
        计算全面的回测指标

        Args:
            merged_df: 净值DataFrame（包含sum_net_value列）

        Returns:
            指标字典

        Raises:
            ValueError: 无法计算指标
        """
        if "sum_net_value" not in merged_df.columns:
            raise ValueError("缺少sum_net_value列")

        series = merged_df["sum_net_value"].astype(float)

        if series.empty or len(series) < 2:
            raise ValueError("数据不足，无法计算指标")

        # 基础指标
        final_net = float(series.iloc[-1])
        start_net = float(series.iloc[0])
        cum_return = (final_net / start_net - 1.0) if start_net > 0 else 0.0
        max_dd = compute_max_drawdown(series)

        # 日收益率
        daily_returns = series.pct_change().dropna()
        num_days = len(series)

        # 年化收益
        if num_days > 1:
            annualized_return = (1 + cum_return) ** (365.0 / num_days) - 1.0
        else:
            annualized_return = 0.0

        # 年化波动率
        if len(daily_returns) > 1:
            annualized_vol = daily_returns.std() * np.sqrt(252)
        else:
            annualized_vol = 0.0

        # 夏普比率（假设无风险利率=0）
        if annualized_vol > 0:
            sharpe_ratio = annualized_return / annualized_vol
        else:
            sharpe_ratio = 0.0

        # 索提诺比率（只考虑下行波动）
        downside_returns = daily_returns[daily_returns < 0]
        if len(downside_returns) > 1:
            downside_vol = downside_returns.std() * np.sqrt(252)
            sortino_ratio = annualized_return / downside_vol if downside_vol > 0 else 0.0
        else:
            sortino_ratio = 0.0

        # 卡玛比率
        if max_dd > 0:
            calmar_ratio = annualized_return / max_dd
        else:
            calmar_ratio = 0.0

        # 胜率
        if len(daily_returns) > 0:
            win_rate = (daily_returns > 0).sum() / len(daily_returns)
        else:
            win_rate = 0.0

        # 盈亏比
        gains = daily_returns[daily_returns > 0]
        losses = daily_returns[daily_returns < 0]
        if len(gains) > 0 and len(losses) > 0:
            avg_gain = gains.mean()
            avg_loss = abs(losses.mean())
            profit_loss_ratio = avg_gain / avg_loss if avg_loss > 0 else 0.0
        else:
            profit_loss_ratio = 0.0

        # 平均日收益
        avg_daily_return = daily_returns.mean() if len(daily_returns) > 0 else 0.0

        return {
            "cum_return": cum_return,
            "max_drawdown": max_dd,
            "final_net_value": final_net,
            "annualized_return": annualized_return,
            "annualized_volatility": annualized_vol,
            "sharpe_ratio": sharpe_ratio,
            "sortino_ratio": sortino_ratio,
            "calmar_ratio": calmar_ratio,
            "win_rate": win_rate,
            "profit_loss_ratio": profit_loss_ratio,
            "avg_daily_return": avg_daily_return,
            "num_days": float(num_days),
        }
