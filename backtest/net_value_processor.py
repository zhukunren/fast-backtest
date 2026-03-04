"""
Net value processing public facade.
"""
from __future__ import annotations

from .net_value_merge import merge_net_value_from_trading_dfs
from .net_value_plot import plot_net_value
from .net_value_positions import (
    add_position_and_returns,
    add_position_and_returns_cash,
    add_position_and_returns_close,
    add_position_and_returns_close_auto,
    add_position_and_returns_close_jit,
)

__all__ = [
    "add_position_and_returns",
    "add_position_and_returns_cash",
    "add_position_and_returns_close",
    "add_position_and_returns_close_auto",
    "add_position_and_returns_close_jit",
    "merge_net_value_from_trading_dfs",
    "plot_net_value",
]
