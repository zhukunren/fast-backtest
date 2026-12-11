"""Read artifacts from a captured strategy-library result."""

from __future__ import annotations

from typing import Any

from web.cache.contracts import normalize_benchmark_fields, normalize_net_value_payload
from web.cache.generation import WebCacheSnapshot
from web.library.cache import _cache_current_for_config, _read_snapshot_artifact, _resolve_library_cache_snapshot


def _read_snapshot_net_value(snapshot: WebCacheSnapshot, *, with_benchmark: bool = False) -> dict[str, Any] | None:
    payload = normalize_net_value_payload(_read_snapshot_artifact(snapshot, "net_value.json"))
    if payload is not None and with_benchmark:
        benchmark = _read_snapshot_artifact(snapshot, "benchmark.json")
        payload.update(normalize_benchmark_fields(benchmark, dates=payload["dates"]))
    return payload


def get_library_net_value(
    name: str, *, snapshot: WebCacheSnapshot | None = None, include_benchmark: bool = True
) -> dict[str, Any] | None:
    """Read stored curves. The legacy enrichment flag is accepted for existing callers."""
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_current_for_config(name, snapshot=snapshot):
        return None
    return _read_snapshot_net_value(snapshot, with_benchmark=True)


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


__all__ = [
    "get_library_daily_holdings",
    "get_library_market_state",
    "get_library_net_value",
    "get_library_position_changes",
    "get_library_positions",
    "get_library_trades",
]
