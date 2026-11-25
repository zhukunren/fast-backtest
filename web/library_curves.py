"""Cached curve, trade, and holding readers for the web library."""

from __future__ import annotations

from typing import Any

from config import get_config
from web.cache_generation import WebCacheSnapshot
from web.cache_payload_contracts import normalize_benchmark_fields, normalize_net_value_payload
from web.library_cache import _cache_current_for_config, _read_snapshot_artifact, _resolve_library_cache_snapshot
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


def _read_snapshot_net_value(snapshot: WebCacheSnapshot) -> dict[str, Any] | None:
    return normalize_net_value_payload(_read_snapshot_artifact(snapshot, "net_value.json"))


def get_library_net_value(
    name: str, *, snapshot: WebCacheSnapshot | None = None, include_benchmark: bool = True
) -> dict[str, Any] | None:
    """Read stored curves. The legacy enrichment flag is accepted for existing callers."""
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_current_for_config(name, snapshot=snapshot):
        return None
    payload = _read_snapshot_net_value(snapshot)
    if payload is None:
        return None
    benchmark = _read_snapshot_artifact(snapshot, "benchmark.json")
    payload.update(normalize_benchmark_fields(benchmark, dates=payload["dates"]))
    return payload


def get_library_trades(name: str, *, snapshot: WebCacheSnapshot | None = None) -> dict[str, Any] | None:
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_current_for_config(name, snapshot=snapshot):
        return None
    payload = _read_snapshot_artifact(snapshot, "trades.json")
    if payload is None:
        return None
    return {**payload, "generation_id": snapshot.generation_id}


def get_library_positions(name: str, *, snapshot: WebCacheSnapshot | None = None) -> dict[str, Any] | None:
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_current_for_config(name, snapshot=snapshot):
        return None
    payload = _read_snapshot_artifact(snapshot, "positions.json")
    if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
        return None
    return {**payload, "generation_id": snapshot.generation_id}


def get_library_daily_holdings(name: str, *, snapshot: WebCacheSnapshot | None = None) -> dict[str, Any] | None:
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_current_for_config(name, snapshot=snapshot):
        return None
    payload = _read_snapshot_artifact(snapshot, "daily_holdings.json")
    if payload is None:
        return None
    if not isinstance(payload.get("dates"), list):
        return None
    if not isinstance(payload.get("holdings_by_date"), dict):
        return None
    if not isinstance(payload.get("summary_by_date"), dict):
        return None
    return {**payload, "generation_id": snapshot.generation_id}


def get_library_position_changes(name: str, *, snapshot: WebCacheSnapshot | None = None) -> list[dict[str, Any]] | None:
    """获取策略的仓位变化事件记录。"""
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_current_for_config(name, snapshot=snapshot):
        return None
    payload = _read_snapshot_artifact(snapshot, "position_changes.json")
    if payload is None:
        return None
    records = payload.get("records")
    if not isinstance(records, list):
        return None
    return [item for item in records if isinstance(item, dict)]


def get_library_market_state(name: str, *, snapshot: WebCacheSnapshot | None = None) -> dict[str, Any] | None:
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_current_for_config(name, snapshot=snapshot):
        return None
    return _read_snapshot_artifact(snapshot, "market_state.json")
