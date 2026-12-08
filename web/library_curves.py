"""Compatibility imports for Web strategy result readers and benchmark enrichment."""

from web.domains.library.results import _read_snapshot_net_value as _read_snapshot_net_value
from web.domains.library.results import (
    get_library_daily_holdings,
    get_library_market_state,
    get_library_net_value,
    get_library_position_changes,
    get_library_positions,
    get_library_trades,
)
from web.library_benchmark import _build_benchmark_curves as _build_benchmark_curves
from web.library_benchmark import _read_benchmark_daily as _read_benchmark_daily

__all__ = [
    "get_library_daily_holdings",
    "get_library_market_state",
    "get_library_net_value",
    "get_library_position_changes",
    "get_library_positions",
    "get_library_trades",
]
