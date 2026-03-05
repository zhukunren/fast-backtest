"""
全局内存存储 - FAST_PIPELINE模式核心
用于跨模块内存数据共享
"""
from __future__ import annotations

from dataclasses import MISSING, dataclass, field, fields

import pandas as pd


@dataclass(slots=True)
class MemoryStore:
    """内存上下文；通过依赖注入显式传递。"""

    # Backtest 阶段（单票输出）
    signal_data_dict: dict[str, pd.DataFrame] = field(default_factory=dict)
    stock_data_dict: dict[str, pd.DataFrame] = field(default_factory=dict)
    trade_data_dict: dict[str, pd.DataFrame] = field(default_factory=dict)
    backtest_summary_df: pd.DataFrame | None = None

    # Paper 流水线（组合输出）
    merged_signals_df: pd.DataFrame | None = None
    merged_signals_candidates_df: pd.DataFrame | None = None
    signal_input_report_df: pd.DataFrame | None = None
    signal_daily_summary_df: pd.DataFrame | None = None
    all_trade_dates_df: pd.DataFrame | None = None
    all_trade_dates_report_df: pd.DataFrame | None = None
    return_date_dict: dict[str, pd.DataFrame] = field(default_factory=dict)
    return_date_with_returns_dict: dict[str, pd.DataFrame] = field(default_factory=dict)
    merged_net_value_df: pd.DataFrame | None = None
    risk_control_summary_df: pd.DataFrame | None = None
    risk_control_events_df: pd.DataFrame | None = None
    cost_summary_df: pd.DataFrame | None = None
    portfolio_orders_df: pd.DataFrame | None = None
    portfolio_fills_df: pd.DataFrame | None = None

    def clear(self) -> None:
        for f in fields(self):
            current = getattr(self, f.name)
            if isinstance(current, dict):
                current.clear()
                continue
            if f.default_factory is not MISSING:
                setattr(self, f.name, f.default_factory())
                continue
            if f.default is not MISSING:
                setattr(self, f.name, f.default)
                continue
            setattr(self, f.name, None)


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
