"""[核心AI组件] 回测执行器

负责在生成的策略上执行完整回测，计算性能指标

功能:
  - 加载策略代码
  - 执行回测引擎
  - 收集性能指标
  - 返回回测摘要

使用示例:
    from ai import BacktestExecutor
    from pathlib import Path

    executor = BacktestExecutor()
    summary = executor.run(
        strategy_path=Path("ai/output/ai_runs/my_strategy.py"),
        start_time="2023-01-01",
        end_time="2025-01-01",
        fast_pipeline=True
    )

    print(f"累计收益率: {summary['cum_return']:.2%}")
    print(f"夏普比率: {summary['sharpe_ratio']:.4f}")

详见: docs/ai/AI_ARCHITECTURE.md -> BacktestExecutor
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Optional

import pandas as pd

from backtest import run_portfolio_backtest
from config import get_config
from core import clear_memory_outputs, set_strategy_module, create_store, MemoryStore
from strategies import load_strategy
from .logger import get_logger
from .strategy_security import validate_strategy_path_security


class BacktestExecutor:
    """回测执行器"""

    def __init__(self):
        self.logger = get_logger("ai_backtest")
        self._store: Optional[MemoryStore] = None

    def get_summary_df(self) -> Optional[pd.DataFrame]:
        store = self._store
        if store is None or store.backtest_summary_df is None:
            return None
        return store.backtest_summary_df.copy()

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
        self._store = store
        clear_memory_outputs(store=store)

        # 动态加载策略
        try:
            validate_strategy_path_security(strategy_path)
            self.logger.info(
                "回测开始: strategy=%s start=%s end=%s fast=%s",
                strategy_path,
                start_time,
                end_time,
                fast_pipeline,
            )
            strategy = load_strategy(str(strategy_path))
            set_strategy_module(strategy)
        except Exception as e:
            self.logger.exception("策略加载失败: %s", e)
            if isinstance(e, ValueError):
                raise RuntimeError(f"策略安全校验失败: {e}") from None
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
            self.logger.exception("回测执行失败: %s", e)
            raise RuntimeError(f"回测执行失败: {e}") from None

        if merged_df is None or merged_df.empty:
            self.logger.error("回测结果为空")
            raise RuntimeError("回测结果为空")

        if "sum_net_value" not in merged_df.columns:
            self.logger.error("回测结果缺少sum_net_value列")
            raise RuntimeError("回测结果缺少sum_net_value列")

        self.logger.info("回测完成: rows=%s", len(merged_df))
        return merged_df
