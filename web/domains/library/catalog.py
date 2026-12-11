"""Catalog cache facade and detail projection for the Web strategy library."""

from __future__ import annotations

import json
import threading
import time
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from core.strategy_catalog import publication_directories
from web.cache.contracts import meta_status
from web.cache.generation import WebCacheSnapshot, web_cache_current_pointer_path
from web.domains.library.catalog_entry import build_library_entry as _build_library_entry
from web.domains.library.catalog_entry import scan_library_entries as _scan_library_entries_impl
from web.domains.library.catalog_entry import (
    sort_library_entries as _sort_library_entries,  # noqa: F401 - test owner handle
)
from web.domains.library.catalog_views import (
    build_catalog_evaluation as _build_catalog_evaluation,  # noqa: F401 - test owner handle
)
from web.domains.library.catalog_views import build_catalog_filters as _build_catalog_filters
from web.domains.library.catalog_views import build_catalog_overview as _build_catalog_overview
from web.domains.library.catalog_views import build_catalog_summary
from web.library import cache as library_cache
from web.library.analysis import StrategyCurve, _round_optional, derive_curve_metrics
from web.library.analysis import normalize_drawdown_metric as _normalize_drawdown_metric
from web.library.metadata import (
    LIBRARY_ROOT,
    StrategyConfigSnapshot,
    _read_strategy_config_snapshot,
    _resolve_library_strategy_file,
)

_LIBRARY_CATALOG_CACHE_TTL_SEC = 2.0
_library_catalog_cache_lock = threading.Lock()
_ConfigSnapshots = dict[Path, tuple[tuple[int, int] | None, StrategyConfigSnapshot]]


@dataclass(frozen=True, slots=True)
class _CatalogSnapshot:
    built_at: float
    signature: tuple[Any, ...]
    configurations: _ConfigSnapshots
    catalog: dict[str, Any]
    summary: dict[str, Any]


_library_catalog_cache: _CatalogSnapshot | None = None


def _catalog_path_signature(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def _library_catalog_source_signature(
    previous_configurations: _ConfigSnapshots,
) -> tuple[tuple[Any, ...], _ConfigSnapshots]:
    """Track changes that can make a cached catalog entry stale."""
    try:
        root_key = str(LIBRARY_ROOT.resolve())
        directories = publication_directories(LIBRARY_ROOT)
    except OSError:
        return (str(LIBRARY_ROOT), None), {}

    children: list[tuple[Any, ...]] = []
    configurations: _ConfigSnapshots = {}
    for directory in directories:
        try:
            config_path = directory / "config.ini"
            config_stamp = _catalog_path_signature(config_path)
            previous = previous_configurations.get(config_path)
            if previous is not None and previous[0] == config_stamp:
                configuration = previous[1]
            else:
                configuration = _read_strategy_config_snapshot(config_path)
            configurations[config_path] = (config_stamp, configuration)
            source_path = _resolve_library_strategy_file(directory, configuration.values.get("strategy.module", ""))
            children.append(
                (
                    directory.name,
                    _catalog_path_signature(directory),
                    config_stamp,
                    _catalog_path_signature(source_path) if source_path is not None else None,
                    _catalog_path_signature(directory / "strategy_description.json"),
                    _catalog_path_signature(web_cache_current_pointer_path(directory)),
                )
            )
        except OSError:
            children.append((directory.name, "unreadable"))
    return (root_key, tuple(children)), configurations


def invalidate_library_catalog_cache() -> None:
    """Drop the short-lived catalog snapshot after cache mutations."""
    global _library_catalog_cache
    with _library_catalog_cache_lock:
        _library_catalog_cache = None


def _scan_library_entries(configurations: dict[Path, StrategyConfigSnapshot] | None = None) -> list[dict[str, Any]]:
    """Scan using the facade's patchable library root."""
    return _scan_library_entries_impl(LIBRARY_ROOT, configurations=configurations)


def list_library() -> list[dict[str, Any]]:
    """Scan the strategy library and return one summary entry per strategy."""
    return _scan_library_entries()


def _catalog_snapshot() -> _CatalogSnapshot:
    global _library_catalog_cache
    with _library_catalog_cache_lock:
        cached = _library_catalog_cache
        if cached is not None and time.monotonic() - cached.built_at >= _LIBRARY_CATALOG_CACHE_TTL_SEC:
            cached = None
        source_signature, configurations = _library_catalog_source_signature(cached.configurations if cached else {})
        if cached is not None and cached.signature == source_signature:
            return cached

        entries = _scan_library_entries({path: snapshot for path, (_, snapshot) in configurations.items()})
        overview = _build_catalog_overview(entries)
        overview.pop("_evaluation", None)
        catalog = {"overview": overview, "filters": _build_catalog_filters(entries), "items": entries}
        canonical = cast(dict[str, Any], json.loads(json.dumps(catalog, ensure_ascii=False)))
        snapshot = _CatalogSnapshot(
            time.monotonic(), source_signature, configurations, canonical, build_catalog_summary(canonical)
        )
        _library_catalog_cache = snapshot
        return snapshot


def get_library_catalog() -> dict[str, Any]:
    return deepcopy(_catalog_snapshot().catalog)


def get_library_catalog_summary() -> dict[str, Any]:
    """Return the lightweight catalog projection used by list consumers."""
    return deepcopy(_catalog_snapshot().summary)


# ---------------------------------------------------------------------------
# Single-strategy detail reads
# ---------------------------------------------------------------------------


def _definition_detail(directory: Path, cache: library_cache.LibraryCacheContext) -> dict[str, Any] | None:
    """Expose a registered strategy's rules without implying a backtest result."""
    if not directory.is_dir() or not (directory / "config.ini").is_file():
        return None
    entry = _build_library_entry(directory, cache=cache)
    for key in (
        "cum_return",
        "ann_return",
        "max_drawdown",
        "sharpe",
        "calmar",
        "win_rate",
        "trade_count",
        "final_net_value",
        "avg_trade_return",
    ):
        entry[key] = None
    entry["sparkline"] = []
    return {
        "name": directory.name,
        "view": "definition",
        "status": entry.get("status", "idle"),
        "status_label": entry.get("status_label", "待回测"),
        "catalog_entry": entry,
        "strategy_description": entry.get("strategy_description"),
        "result": {},
    }


def read_library_detail_with_curve(
    name: str, *, snapshot: WebCacheSnapshot | None = None, with_benchmark: bool = False
) -> tuple[dict[str, Any] | None, WebCacheSnapshot | None, StrategyCurve | None]:
    """Project the detail and retain its curve for analysis within the same request."""
    if not name or name in {".", ".."} or "/" in name or "\\" in name:
        return None, None, None
    directory = LIBRARY_ROOT / name
    if directory.resolve().parent != LIBRARY_ROOT.resolve():
        return None, None, None
    if snapshot is not None and snapshot.strategy_dir.resolve() != directory.resolve():
        return None, None, None
    cache = library_cache._resolve_library_cache_context(name, snapshot=snapshot)
    if snapshot is not None and cache.meta is None:
        return None, None, None
    snapshot, meta = cache.snapshot, cache.meta
    if snapshot is None or meta is None:
        return _definition_detail(directory, cache), None, None
    has_config = (directory / "config.ini").is_file()
    failed = meta_status(meta) in {"failed", "config_failed", "error"}
    detail = dict(meta)
    if failed:
        # A failed generation must not expose scalar metrics from an older run.
        for key in (
            "ann_return",
            "annualized_return",
            "calmar",
            "cum_return",
            "equity_curve",
            "final_net_value",
            "max_drawdown",
            "net_value",
            "result",
            "sharpe",
            "sparkline",
            "trade_count",
            "win_rate",
        ):
            detail.pop(key, None)
        detail["result"] = {}
    cached_library_strategy = detail.get("library_strategy")
    if isinstance(cached_library_strategy, dict):
        # A directory rename moves the immutable generation as-is. Present the
        # current library identity without rewriting cache artifacts on disk.
        detail["library_strategy"] = {**cached_library_strategy, "name": name}
    detail["name"] = name
    detail["cache_generation_id"] = snapshot.generation_id
    from web.domains.library.results import _read_snapshot_net_value

    curve = None
    curve_metrics: dict[str, Any] = {}
    result = detail.get("result")
    if has_config and not failed:
        curve = StrategyCurve.from_payload(_read_snapshot_net_value(snapshot, with_benchmark=with_benchmark))
        curve_metrics.update(derive_curve_metrics(curve))
        curve_metrics["ann_return"] = _round_optional(snapshot.annualized_return)
        if "annualized_return" in detail or (isinstance(result, dict) and "annualized_return" in result):
            curve_metrics["annualized_return"] = curve_metrics["ann_return"]
    detail.update(curve_metrics)
    if "max_drawdown" in detail:
        detail["max_drawdown"] = _normalize_drawdown_metric(detail.get("max_drawdown"))
    if isinstance(result, dict):
        normalized_result = dict(result)
        if "max_drawdown" in normalized_result:
            normalized_result["max_drawdown"] = _normalize_drawdown_metric(normalized_result.get("max_drawdown"))
        normalized_result.update(curve_metrics)
        detail["result"] = normalized_result
    if has_config:
        detail["catalog_entry"] = _build_library_entry(directory, cache=cache)
    return detail, snapshot, curve


def read_library_detail_with_snapshot(
    name: str, *, snapshot: WebCacheSnapshot | None = None
) -> tuple[dict[str, Any] | None, WebCacheSnapshot | None]:
    detail, selected, _ = read_library_detail_with_curve(name, snapshot=snapshot)
    return detail, selected


def get_library_detail(name: str, *, snapshot: WebCacheSnapshot | None = None) -> dict[str, Any] | None:
    detail, _ = read_library_detail_with_snapshot(name, snapshot=snapshot)
    if detail is None:
        return None

    metrics = (
        "cum_return",
        "ann_return",
        "annualized_return",
        "max_drawdown",
        "sharpe",
        "calmar",
        "win_rate",
        "trade_count",
        "final_net_value",
        "actual_segment_trade_count",
        "actual_segment_win_rate",
    )
    projected = {
        key: detail[key]
        for key in (
            "name",
            "view",
            "title",
            "run_id",
            "evaluation_id",
            "evaluation_context_id",
            "timestamp",
            "status_label",
            "cache_generation_id",
            "initial_cash",
            "initial_capital",
            "catalog_entry",
            "strategy_description",
            *metrics,
        )
        if key in detail
    }
    projected["status"] = meta_status(detail) or "cached"
    entry = detail.get("catalog_entry")
    if isinstance(entry, dict) and entry.get("error"):
        projected["error"] = entry["error"]
    result = detail.get("result")
    if isinstance(result, dict):
        projected["result"] = {key: result[key] for key in metrics if key in result}
    marker = detail.get("cache_projection")
    if isinstance(marker, dict):
        projected["cache_projection"] = {
            key: marker[key]
            for key in (
                "kind",
                "display_semantics",
                "execution_semantics",
                "execution_ledger",
                "previous_generation_id",
            )
            if isinstance(marker.get(key), str)
        }
    config = detail.get("config")
    if isinstance(config, dict):
        projected["config"] = {
            section: {key: config[section][key]}
            for section, key in (("portfolio", "initial_capital"), ("backtest", "benchmark_code"))
            if isinstance(config.get(section), dict) and key in config[section]
        }
    return projected


__all__ = [
    "get_library_catalog",
    "get_library_catalog_summary",
    "get_library_detail",
    "invalidate_library_catalog_cache",
    "list_library",
    "read_library_detail_with_curve",
    "read_library_detail_with_snapshot",
]
