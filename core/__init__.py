"""
核心模块
"""
from .global_store import (
    signal_data_dict, stock_data_dict, trade_data_dict, backtest_summary_df,
    merged_signals_df, signal_input_report_df, signal_daily_summary_df,
    all_trade_dates_df, all_trade_dates_report_df,
    return_date_dict, return_date_with_returns_dict, merged_net_value_df,
    clear_memory_outputs
)
from .strategy_spec import (
    get_strategy_spec,
    StrategySpec,
    parse_sort_spec,
    write_strategy_spec,
    set_strategy_module,
    get_strategy_module,
    resolve_trade_function,
)

__all__ = [
    # global_store
    'signal_data_dict', 'stock_data_dict', 'trade_data_dict', 'backtest_summary_df',
    'merged_signals_df', 'signal_input_report_df', 'signal_daily_summary_df',
    'all_trade_dates_df', 'all_trade_dates_report_df',
    'return_date_dict', 'return_date_with_returns_dict', 'merged_net_value_df',
    'clear_memory_outputs',
    # strategy_spec
    'get_strategy_spec', 'StrategySpec', 'parse_sort_spec', 'write_strategy_spec', 'set_strategy_module',
    'get_strategy_module', 'resolve_trade_function',
]
