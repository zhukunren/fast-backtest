"""
全局内存存储 - FAST_PIPELINE模式核心
用于跨模块内存数据共享
"""
from __future__ import annotations

import pandas as pd

_STORE_DEFAULTS = {
    # Backtest 阶段（单票输出）
    "signal_data_dict": dict,
    "stock_data_dict": dict,
    "trade_data_dict": dict,
    "backtest_summary_df": lambda: None,
    # Paper 流水线（组合输出）
    "merged_signals_df": lambda: None,
    "signal_input_report_df": lambda: None,
    "signal_daily_summary_df": lambda: None,
    "all_trade_dates_df": lambda: None,
    "all_trade_dates_report_df": lambda: None,
    "return_date_dict": dict,
    "return_date_with_returns_dict": dict,
    "merged_net_value_df": lambda: None,
    "risk_control_summary_df": lambda: None,
    "risk_control_events_df": lambda: None,
    "portfolio_orders_df": lambda: None,
    "portfolio_fills_df": lambda: None,
}
_STORE_FIELDS = set(_STORE_DEFAULTS.keys())


class MemoryStore:
    """内存上下文；通过依赖注入显式传递。"""

    def __init__(self) -> None:
        for name, factory in _STORE_DEFAULTS.items():
            object.__setattr__(self, name, factory())

    def clear(self) -> None:
        self.signal_data_dict.clear()
        self.stock_data_dict.clear()
        self.trade_data_dict.clear()
        self.return_date_dict.clear()
        self.return_date_with_returns_dict.clear()

        self.backtest_summary_df = None
        self.merged_signals_df = None
        self.signal_input_report_df = None
        self.signal_daily_summary_df = None
        self.all_trade_dates_df = None
        self.all_trade_dates_report_df = None
        self.merged_net_value_df = None
        self.risk_control_summary_df = None
        self.risk_control_events_df = None
        self.portfolio_orders_df = None
        self.portfolio_fills_df = None


def clear_memory_outputs(*, store: MemoryStore) -> None:
    """清理所有内存数据"""
    require_store(store, name="clear_memory_outputs").clear()
    try:
        from strategies.strategy_utils import clear_timing_cache
    except Exception:
        clear_timing_cache = None
    if clear_timing_cache is not None:
        clear_timing_cache()


def create_store() -> MemoryStore:
    return MemoryStore()


def require_store(store: MemoryStore | None, *, name: str) -> MemoryStore:
    if store is None:
        raise ValueError(f"{name}: store 不能为空，请显式传入 MemoryStore。")
    return store
