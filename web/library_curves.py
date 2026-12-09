"""Build the benchmark for publication and expose legacy result imports."""

from __future__ import annotations

from typing import Any

from config import get_config
from web.cache_payload_contracts import normalize_net_value_payload
from web.domains.library.results import _read_snapshot_net_value as _read_snapshot_net_value
from web.domains.library.results import (
    get_library_daily_holdings,
    get_library_market_state,
    get_library_net_value,
    get_library_position_changes,
    get_library_positions,
    get_library_trades,
)
from web.library_metadata import _BENCHMARK_DISPLAY_CODE, _BENCHMARK_NAME, _BENCHMARK_SOURCE_CODES


def _read_benchmark_daily(symbol_code: str, trade_dates: list[str], *, start_date: str, end_date: str):
    import pandas as pd

    request_df = pd.DataFrame({"trade_date": pd.to_datetime(trade_dates, errors="coerce")})

    from data.timing_readers import read_index_for_timing

    return read_index_for_timing(
        symbol_code,
        request_df,
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close"],
        cfg=get_config(reload=True),
    )


def _build_benchmark_curves(payload: dict[str, Any]) -> dict[str, Any]:
    from backtest.reporting.benchmark import build_benchmark_curves

    validated = normalize_net_value_payload(payload)
    if validated is None:
        return {}
    return build_benchmark_curves(
        validated,
        benchmark_name=_BENCHMARK_NAME,
        benchmark_display_code=_BENCHMARK_DISPLAY_CODE,
        benchmark_source_codes=_BENCHMARK_SOURCE_CODES,
        read_daily=_read_benchmark_daily,
    )


__all__ = [
    "get_library_daily_holdings",
    "get_library_market_state",
    "get_library_net_value",
    "get_library_position_changes",
    "get_library_positions",
    "get_library_trades",
]
