"""
全局内存存储 - FAST_PIPELINE模式核心
用于跨模块内存数据共享
"""
from __future__ import annotations

from typing import Dict, Optional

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

# ==========
# Backtest 阶段（单票输出）
# ==========
signal_data_dict: Dict[str, pd.DataFrame] = _STORE_DEFAULTS["signal_data_dict"]()
stock_data_dict: Dict[str, pd.DataFrame] = _STORE_DEFAULTS["stock_data_dict"]()
trade_data_dict: Dict[str, pd.DataFrame] = _STORE_DEFAULTS["trade_data_dict"]()
backtest_summary_df: Optional[pd.DataFrame] = None

# ==========
# Paper 流水线（组合输出）
# ==========
merged_signals_df: Optional[pd.DataFrame] = None
signal_input_report_df: Optional[pd.DataFrame] = None
signal_daily_summary_df: Optional[pd.DataFrame] = None
all_trade_dates_df: Optional[pd.DataFrame] = None
all_trade_dates_report_df: Optional[pd.DataFrame] = None
return_date_dict: Dict[str, pd.DataFrame] = _STORE_DEFAULTS["return_date_dict"]()
return_date_with_returns_dict: Dict[str, pd.DataFrame] = _STORE_DEFAULTS["return_date_with_returns_dict"]()
merged_net_value_df: Optional[pd.DataFrame] = None
risk_control_summary_df: Optional[pd.DataFrame] = None
risk_control_events_df: Optional[pd.DataFrame] = None
portfolio_orders_df: Optional[pd.DataFrame] = None
portfolio_fills_df: Optional[pd.DataFrame] = None


class MemoryStore:
    """可选内存上下文；默认代理到模块级全局变量。"""

    def __init__(self, *, use_global: bool = False) -> None:
        object.__setattr__(self, "_use_global", use_global)
        if not use_global:
            for name, factory in _STORE_DEFAULTS.items():
                object.__setattr__(self, name, factory())

    def __getattr__(self, name: str):
        if name in _STORE_FIELDS and object.__getattribute__(self, "_use_global"):
            return globals()[name]
        raise AttributeError(name)

    def __setattr__(self, name: str, value) -> None:
        if name in _STORE_FIELDS and object.__getattribute__(self, "_use_global"):
            globals()[name] = value
            return
        object.__setattr__(self, name, value)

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


_GLOBAL_STORE = MemoryStore(use_global=True)


def get_store() -> MemoryStore:
    return _GLOBAL_STORE


def create_store() -> MemoryStore:
    return MemoryStore(use_global=False)


def clear_memory_outputs(store: MemoryStore | None = None) -> None:
    """清理所有内存数据"""
    (store or get_store()).clear()
    try:
        from strategies.strategy_utils import clear_timing_cache
    except Exception:
        clear_timing_cache = None
    if clear_timing_cache is not None:
        clear_timing_cache()
