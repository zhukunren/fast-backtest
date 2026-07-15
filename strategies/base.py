"""
策略基类定义
"""
from abc import ABC, abstractmethod
from typing import Dict, Any
import pandas as pd


class BaseStrategy(ABC):
    """策略基类 - 所有策略必须实现此接口"""

    STRATEGY_META: Dict[str, Any] = {}
    STRATEGY_SEMANTICS: Dict[str, Any] = {}
    STRATEGY_DESCRIPTION: Dict[str, Any] = {}
    STRATEGY_LIMITS: Dict[str, Any] = {}

    @abstractmethod
    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        策略交易函数

        输入:
            df: DataFrame，必须包含 trade_date, stock_code, open, high, low, close, volume

        输出:
            df: DataFrame，必须包含 buy_signal_raw/sell_signal_raw（仅原始信号）
                sort_spec 对应排序指标列必需

        标准 direction/buy_signal/sell_signal 由框架状态机统一生成，策略不得手写。
        """
        pass

    def reset_runtime_state(self) -> None:
        """Optional per-run cache reset hook for strategy-local globals."""
        return None

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}>"
