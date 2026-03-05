"""
策略基类定义
"""
from abc import ABC, abstractmethod
from typing import Dict, Any
import pandas as pd


class BaseStrategy(ABC):
    """策略基类 - 所有策略必须实现此接口"""

    @property
    @abstractmethod
    def STRATEGY_META(self) -> Dict[str, Any]:
        """
        策略元信息，必须包含以下字段:
        - top_n: 不再显式配置，等于 portfolio_num_j * portfolio_num_i
        - sort_spec: 必填，排序规则，如 ["-score"]
        - portfolio_num_j: int, 仓位数
        - portfolio_num_i: int, 每仓位子仓数
        """
        pass

    @abstractmethod
    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        策略交易函数

        输入:
            df: DataFrame，必须包含 trade_date, stock_code, open, high, low, close, volume

        输出:
            df: DataFrame，必须包含 buy_signal_raw/sell_signal_raw（仅原始信号）
                同时包含 direction（"buy"/"sell"/""）
                sort_spec 对应排序指标列必需
        """
        pass

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}>"
