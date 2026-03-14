"""
全局内存存储 - FAST_PIPELINE模式核心
用于跨模块内存数据共享
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from core.exceptions import ConfigurationError


@dataclass(slots=True)
class SignalStore:
    """信号相关内存数据。"""

    signal_data_dict: dict[str, pd.DataFrame] = field(default_factory=dict)
    merged_signals_df: pd.DataFrame | None = None
    merged_signals_candidates_df: pd.DataFrame | None = None
    signal_input_report_df: pd.DataFrame | None = None
    signal_daily_summary_df: pd.DataFrame | None = None
    all_trade_dates_df: pd.DataFrame | None = None
    all_trade_dates_report_df: pd.DataFrame | None = None
    topn_trade_segments_df: pd.DataFrame | None = None
    topn_trade_segments_summary_df: pd.DataFrame | None = None
    backtest_summary_df: pd.DataFrame | None = None

    def clear(self) -> None:
        self.signal_data_dict.clear()
        self.merged_signals_df = None
        self.merged_signals_candidates_df = None
        self.signal_input_report_df = None
        self.signal_daily_summary_df = None
        self.all_trade_dates_df = None
        self.all_trade_dates_report_df = None
        self.topn_trade_segments_df = None
        self.topn_trade_segments_summary_df = None
        self.backtest_summary_df = None


@dataclass(slots=True)
class PriceStore:
    """价格相关内存数据。"""

    stock_data_dict: dict[str, pd.DataFrame] = field(default_factory=dict)
    trade_data_dict: dict[str, pd.DataFrame] = field(default_factory=dict)

    def clear(self) -> None:
        self.stock_data_dict.clear()
        self.trade_data_dict.clear()


@dataclass(slots=True)
class PortfolioStore:
    """组合/净值相关内存数据。"""

    return_date_dict: dict[str, pd.DataFrame] = field(default_factory=dict)
    return_date_with_returns_dict: dict[str, pd.DataFrame] = field(default_factory=dict)
    merged_net_value_df: pd.DataFrame | None = None
    trade_segments_df: pd.DataFrame | None = None
    trade_segments_summary_df: pd.DataFrame | None = None
    risk_control_summary_df: pd.DataFrame | None = None
    risk_control_events_df: pd.DataFrame | None = None
    cost_summary_df: pd.DataFrame | None = None
    portfolio_orders_df: pd.DataFrame | None = None
    portfolio_fills_df: pd.DataFrame | None = None

    def clear(self) -> None:
        self.return_date_dict.clear()
        self.return_date_with_returns_dict.clear()
        self.merged_net_value_df = None
        self.trade_segments_df = None
        self.trade_segments_summary_df = None
        self.risk_control_summary_df = None
        self.risk_control_events_df = None
        self.cost_summary_df = None
        self.portfolio_orders_df = None
        self.portfolio_fills_df = None


@dataclass(slots=True)
class MemoryStore:
    """内存上下文；通过依赖注入显式传递。"""

    signals: SignalStore = field(default_factory=SignalStore)
    prices: PriceStore = field(default_factory=PriceStore)
    portfolio: PortfolioStore = field(default_factory=PortfolioStore)

    def clear(self) -> None:
        self.signals.clear()
        self.prices.clear()
        self.portfolio.clear()

    # Backward-compatible attribute accessors
    @property
    def signal_data_dict(self) -> dict[str, pd.DataFrame]:
        return self.signals.signal_data_dict

    @signal_data_dict.setter
    def signal_data_dict(self, value: dict[str, pd.DataFrame]) -> None:
        self.signals.signal_data_dict = value

    @property
    def stock_data_dict(self) -> dict[str, pd.DataFrame]:
        return self.prices.stock_data_dict

    @stock_data_dict.setter
    def stock_data_dict(self, value: dict[str, pd.DataFrame]) -> None:
        self.prices.stock_data_dict = value

    @property
    def trade_data_dict(self) -> dict[str, pd.DataFrame]:
        return self.prices.trade_data_dict

    @trade_data_dict.setter
    def trade_data_dict(self, value: dict[str, pd.DataFrame]) -> None:
        self.prices.trade_data_dict = value

    @property
    def backtest_summary_df(self) -> pd.DataFrame | None:
        return self.signals.backtest_summary_df

    @backtest_summary_df.setter
    def backtest_summary_df(self, value: pd.DataFrame | None) -> None:
        self.signals.backtest_summary_df = value

    @property
    def merged_signals_df(self) -> pd.DataFrame | None:
        return self.signals.merged_signals_df

    @merged_signals_df.setter
    def merged_signals_df(self, value: pd.DataFrame | None) -> None:
        self.signals.merged_signals_df = value

    @property
    def merged_signals_candidates_df(self) -> pd.DataFrame | None:
        return self.signals.merged_signals_candidates_df

    @merged_signals_candidates_df.setter
    def merged_signals_candidates_df(self, value: pd.DataFrame | None) -> None:
        self.signals.merged_signals_candidates_df = value

    @property
    def signal_input_report_df(self) -> pd.DataFrame | None:
        return self.signals.signal_input_report_df

    @signal_input_report_df.setter
    def signal_input_report_df(self, value: pd.DataFrame | None) -> None:
        self.signals.signal_input_report_df = value

    @property
    def signal_daily_summary_df(self) -> pd.DataFrame | None:
        return self.signals.signal_daily_summary_df

    @signal_daily_summary_df.setter
    def signal_daily_summary_df(self, value: pd.DataFrame | None) -> None:
        self.signals.signal_daily_summary_df = value

    @property
    def all_trade_dates_df(self) -> pd.DataFrame | None:
        return self.signals.all_trade_dates_df

    @all_trade_dates_df.setter
    def all_trade_dates_df(self, value: pd.DataFrame | None) -> None:
        self.signals.all_trade_dates_df = value

    @property
    def all_trade_dates_report_df(self) -> pd.DataFrame | None:
        return self.signals.all_trade_dates_report_df

    @all_trade_dates_report_df.setter
    def all_trade_dates_report_df(self, value: pd.DataFrame | None) -> None:
        self.signals.all_trade_dates_report_df = value

    @property
    def topn_trade_segments_df(self) -> pd.DataFrame | None:
        return self.signals.topn_trade_segments_df

    @topn_trade_segments_df.setter
    def topn_trade_segments_df(self, value: pd.DataFrame | None) -> None:
        self.signals.topn_trade_segments_df = value

    @property
    def topn_trade_segments_summary_df(self) -> pd.DataFrame | None:
        return self.signals.topn_trade_segments_summary_df

    @topn_trade_segments_summary_df.setter
    def topn_trade_segments_summary_df(self, value: pd.DataFrame | None) -> None:
        self.signals.topn_trade_segments_summary_df = value

    @property
    def return_date_dict(self) -> dict[str, pd.DataFrame]:
        return self.portfolio.return_date_dict

    @return_date_dict.setter
    def return_date_dict(self, value: dict[str, pd.DataFrame]) -> None:
        self.portfolio.return_date_dict = value

    @property
    def return_date_with_returns_dict(self) -> dict[str, pd.DataFrame]:
        return self.portfolio.return_date_with_returns_dict

    @return_date_with_returns_dict.setter
    def return_date_with_returns_dict(self, value: dict[str, pd.DataFrame]) -> None:
        self.portfolio.return_date_with_returns_dict = value

    @property
    def merged_net_value_df(self) -> pd.DataFrame | None:
        return self.portfolio.merged_net_value_df

    @merged_net_value_df.setter
    def merged_net_value_df(self, value: pd.DataFrame | None) -> None:
        self.portfolio.merged_net_value_df = value

    @property
    def trade_segments_df(self) -> pd.DataFrame | None:
        return self.portfolio.trade_segments_df

    @trade_segments_df.setter
    def trade_segments_df(self, value: pd.DataFrame | None) -> None:
        self.portfolio.trade_segments_df = value

    @property
    def trade_segments_summary_df(self) -> pd.DataFrame | None:
        return self.portfolio.trade_segments_summary_df

    @trade_segments_summary_df.setter
    def trade_segments_summary_df(self, value: pd.DataFrame | None) -> None:
        self.portfolio.trade_segments_summary_df = value

    @property
    def risk_control_summary_df(self) -> pd.DataFrame | None:
        return self.portfolio.risk_control_summary_df

    @risk_control_summary_df.setter
    def risk_control_summary_df(self, value: pd.DataFrame | None) -> None:
        self.portfolio.risk_control_summary_df = value

    @property
    def risk_control_events_df(self) -> pd.DataFrame | None:
        return self.portfolio.risk_control_events_df

    @risk_control_events_df.setter
    def risk_control_events_df(self, value: pd.DataFrame | None) -> None:
        self.portfolio.risk_control_events_df = value

    @property
    def cost_summary_df(self) -> pd.DataFrame | None:
        return self.portfolio.cost_summary_df

    @cost_summary_df.setter
    def cost_summary_df(self, value: pd.DataFrame | None) -> None:
        self.portfolio.cost_summary_df = value

    @property
    def portfolio_orders_df(self) -> pd.DataFrame | None:
        return self.portfolio.portfolio_orders_df

    @portfolio_orders_df.setter
    def portfolio_orders_df(self, value: pd.DataFrame | None) -> None:
        self.portfolio.portfolio_orders_df = value

    @property
    def portfolio_fills_df(self) -> pd.DataFrame | None:
        return self.portfolio.portfolio_fills_df

    @portfolio_fills_df.setter
    def portfolio_fills_df(self, value: pd.DataFrame | None) -> None:
        self.portfolio.portfolio_fills_df = value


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
        raise ConfigurationError(f"{name}: store 不能为空，请显式传入 MemoryStore。")
    return store
