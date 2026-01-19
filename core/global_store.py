"""
全局内存存储 - FAST_PIPELINE模式核心
用于跨模块内存数据共享
"""
from __future__ import annotations

from typing import Dict, Optional

import pandas as pd

# ==========
# Backtest 阶段（单票输出）
# ==========
# signal_data/{stock}_signal.csv
signal_data_dict: Dict[str, pd.DataFrame] = {}

# stock_data/{stock}_data.csv
stock_data_dict: Dict[str, pd.DataFrame] = {}

# trade_data/{stock}_trades.csv
trade_data_dict: Dict[str, pd.DataFrame] = {}

# backtest_summary.csv
backtest_summary_df: Optional[pd.DataFrame] = None

# ==========
# Paper 流水线（组合输出）
# ==========
# signal_data/merged_signals.csv
merged_signals_df: Optional[pd.DataFrame] = None

# signal_data/signal_input_report.csv
signal_input_report_df: Optional[pd.DataFrame] = None

# signal_data/signal_daily_summary.csv
signal_daily_summary_df: Optional[pd.DataFrame] = None

# signal_data/all_trade_dates.csv / all_trade_dates_report.csv
all_trade_dates_df: Optional[pd.DataFrame] = None
all_trade_dates_report_df: Optional[pd.DataFrame] = None

# return_date/{df_1_1,...}.csv
return_date_dict: Dict[str, pd.DataFrame] = {}

# return_date_with_returns/{df_1_1,...}_with_returns.csv
return_date_with_returns_dict: Dict[str, pd.DataFrame] = {}

# net_value_unique_date/merged_net_value_with_sum.csv
merged_net_value_df: Optional[pd.DataFrame] = None


def clear_memory_outputs() -> None:
    """清理所有内存数据"""
    signal_data_dict.clear()
    stock_data_dict.clear()
    trade_data_dict.clear()
    return_date_dict.clear()
    return_date_with_returns_dict.clear()

    global backtest_summary_df
    global merged_signals_df, signal_input_report_df, signal_daily_summary_df
    global all_trade_dates_df, all_trade_dates_report_df
    global merged_net_value_df

    backtest_summary_df = None
    merged_signals_df = None
    signal_input_report_df = None
    signal_daily_summary_df = None
    all_trade_dates_df = None
    all_trade_dates_report_df = None
    merged_net_value_df = None
