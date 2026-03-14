"""
Signal pipeline package.
"""

from .board_cache import clear_board_time_cache, get_board_time_series_cached
from .inputs import get_trade_days, read_and_concat_signal_dict, read_and_concat_signal_files
from .precheck import precheck_tradable
from .processor import (
    _precheck_tradable,
    build_all_trade_segments,
    save_signal_data,
)

__all__ = [
    "clear_board_time_cache",
    "get_board_time_series_cached",
    "get_trade_days",
    "read_and_concat_signal_dict",
    "read_and_concat_signal_files",
    "precheck_tradable",
    "_precheck_tradable",
    "build_all_trade_segments",
    "save_signal_data",
]

