"""
全局内存存储 - FAST_PIPELINE模式核心
用于跨模块内存数据共享
"""
from __future__ import annotations

import threading
import threading
import contextvars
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


class MemoryStore:
    """内存上下文；线程/协程隔离。"""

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


_STORE_LOCAL = threading.local()  # 线程隔离
_STORE_CTX: contextvars.ContextVar[MemoryStore | None] = contextvars.ContextVar("codex_store", default=None)


def clear_memory_outputs(store: MemoryStore | None = None) -> None:
    """清理所有内存数据"""
    (store or get_store()).clear()
    try:
        from strategies.strategy_utils import clear_timing_cache
    except Exception:
        clear_timing_cache = None
    if clear_timing_cache is not None:
        clear_timing_cache()


def _get_thread_store() -> MemoryStore | None:
    return getattr(_STORE_LOCAL, "store", None)


def _set_thread_store(store: MemoryStore) -> None:
    _STORE_LOCAL.store = store


def get_store() -> MemoryStore:
    """
    懒初始化的 store：
    - 优先使用 asyncio ContextVar，保障协程隔离
    - 否则回退线程本地存储
    """
    store = _STORE_CTX.get()
    if store is None:
        store = _get_thread_store()
    if store is None:
        store = MemoryStore()
        _set_thread_store(store)
        _STORE_CTX.set(store)
    return store


def create_store() -> MemoryStore:
    store = MemoryStore()
    _STORE_CTX.set(store)
    _set_thread_store(store)
    return store


def require_store(store: MemoryStore | None, *, name: str) -> MemoryStore:
    if store is None:
        raise ValueError(f"{name}: store 不能为空，请显式传入 MemoryStore。")
    return store
