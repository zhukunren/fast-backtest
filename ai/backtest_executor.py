"""回测执行器"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Optional

import pandas as pd

from backtest import run_portfolio_backtest
from config import get_config
from core import clear_memory_outputs, set_strategy_module, create_store
from strategies import load_strategy


class BacktestExecutor:
    """回测执行器"""

    def run(
        self,
        strategy_path: Path,
        start_time: str,
        end_time: str,
        *,
        fast_pipeline: bool = True,
    ) -> pd.DataFrame:
        """
        执行回测

        Args:
            strategy_path: 策略文件路径
            start_time: 开始日期 YYYYMMDD
            end_time: 结束日期 YYYYMMDD
            fast_pipeline: 是否使用快速模式

        Returns:
            merged_df: 包含sum_net_value列的净值DataFrame

        Raises:
            RuntimeError: 回测执行失败
        """
        # 清理内存缓存
        store = create_store()
        clear_memory_outputs(store=store)

        # 动态加载策略
        try:
            strategy = load_strategy(str(strategy_path))
            set_strategy_module(strategy)
        except Exception as e:
            raise RuntimeError(f"策略加载失败: {e}") from None

        # 执行回测
        try:
            merged_df = run_portfolio_backtest(
                start_time=start_time,
                end_time=end_time,
                trade_func=strategy.trade_function,
                fast_pipeline=fast_pipeline,
                store=store,
            )
        except Exception as e:
            raise RuntimeError(f"回测执行失败: {e}") from None

        if merged_df is None or merged_df.empty:
            raise RuntimeError("回测结果为空")

        if "sum_net_value" not in merged_df.columns:
            raise RuntimeError("回测结果缺少sum_net_value列")

        return merged_df
