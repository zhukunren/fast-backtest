"""Keep the historical strategy result imports and benchmark call signatures."""

from __future__ import annotations

from typing import Any

from config import get_config
from web.domains.library.results import _read_snapshot_net_value as _read_snapshot_net_value
from web.domains.library.results import (
    get_library_daily_holdings,
    get_library_market_state,
    get_library_net_value,
    get_library_position_changes,
    get_library_positions,
    get_library_trades,
)
from web.library import benchmark


def _read_benchmark_daily(symbol_code: str, trade_dates: list[str], *, start_date: str, end_date: str):
    return benchmark._read_benchmark_daily(
        symbol_code, trade_dates, start_date=start_date, end_date=end_date, load_config=get_config
    )


def _build_benchmark_curves(payload: dict[str, Any]) -> dict[str, Any]:
    return benchmark._build_benchmark_curves(payload, read_daily=_read_benchmark_daily)


__all__ = [
    "get_library_daily_holdings",
    "get_library_market_state",
    "get_library_net_value",
    "get_library_position_changes",
    "get_library_positions",
    "get_library_trades",
]
