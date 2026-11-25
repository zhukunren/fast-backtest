"""Catalog cache facade and detail projection for the Web strategy library."""

from __future__ import annotations

import json
import threading
import time
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from web import library_cache
from web.cache_generation import web_cache_current_pointer_path
from web.library_analysis import derive_curve_metrics as _derive_curve_metrics
from web.library_analysis import normalize_drawdown_metric as _normalize_drawdown_metric
from web.library_catalog_entry import build_library_entry as _build_library_entry
from web.library_catalog_entry import scan_library_entries as _scan_library_entries_impl
from web.library_catalog_entry import sort_library_entries as _sort_library_entries  # noqa: F401 - test owner handle
from web.library_catalog_views import build_catalog_evaluation as _build_catalog_evaluation
from web.library_catalog_views import build_catalog_filters as _build_catalog_filters
from web.library_catalog_views import build_catalog_overview as _build_catalog_overview
from web.library_metadata import (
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

# The catalog route is a navigation index. Keep source-level strategy prose in
# the detail endpoint so a list refresh does not transfer every full manifest.
_CATALOG_SUMMARY_EXCLUDED_FIELDS = frozenset(
    {"buy_logic", "sell_logic", "position_text", "strategy_description", "description_diagnostics"}
)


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
        directories = sorted(LIBRARY_ROOT.iterdir(), key=lambda path: path.name.casefold())
    except OSError:
        return (str(LIBRARY_ROOT), None), {}

    children: list[tuple[Any, ...]] = []
    configurations: _ConfigSnapshots = {}
    for directory in directories:
        try:
            if not directory.is_dir() or directory.name.startswith(("_", ".")):
                continue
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
            time.monotonic(), source_signature, configurations, canonical, _build_catalog_summary(canonical)
        )
        _library_catalog_cache = snapshot
        return snapshot


def _build_catalog_summary(catalog: dict[str, Any]) -> dict[str, Any]:
    items = catalog["items"]
    return {
        "overview": catalog.get("overview", {}),
        "filters": catalog.get("filters", {}),
        "evaluation": _build_catalog_evaluation(
            [item for item in items if isinstance(item, dict) and item.get("cache_status") == "valid"]
        ),
        "items": [
            {key: value for key, value in item.items() if key not in _CATALOG_SUMMARY_EXCLUDED_FIELDS}
            for item in items
            if isinstance(item, dict)
        ],
    }


def get_library_catalog() -> dict[str, Any]:
    return deepcopy(_catalog_snapshot().catalog)


def get_library_catalog_summary() -> dict[str, Any]:
    """Return the lightweight catalog projection used by list consumers."""
    return deepcopy(_catalog_snapshot().summary)


# ---------------------------------------------------------------------------
# Single-strategy detail reads
# ---------------------------------------------------------------------------


def _definition_detail(directory: Path) -> dict[str, Any] | None:
    """Expose a registered strategy's rules without implying a backtest result."""
    if not directory.is_dir() or not (directory / "config.ini").is_file():
        return None
    entry = _build_library_entry(directory)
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


def get_library_detail(name: str) -> dict[str, Any] | None:
    if not name or name in {".", ".."} or "/" in name or "\\" in name:
        return None
    directory = LIBRARY_ROOT / name
    if directory.resolve().parent != LIBRARY_ROOT.resolve():
        return None
    cfg_path = directory / "config.ini"
    snapshot = library_cache._resolve_library_cache_snapshot(name)
    if snapshot is None:
        return _definition_detail(directory)
    meta = library_cache._read_cached_meta_raw(name, snapshot=snapshot)
    if meta is None:
        return _definition_detail(directory)
    cached_status = library_cache._cached_status(meta)
    detail = dict(meta)
    if cached_status in {"failed", "config_failed", "error"}:
        # A failed generation must not expose scalar metrics from an older run.
        for key in (
            "ann_return",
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
    # Curves own artifact reads; keep the import lazy to avoid an import cycle.
    from web.library_curves import get_library_net_value

    curve_metrics = _derive_curve_metrics(get_library_net_value(name, snapshot=snapshot, include_benchmark=False))
    if curve_metrics:
        detail.update(curve_metrics)
    if "max_drawdown" in detail:
        detail["max_drawdown"] = _normalize_drawdown_metric(detail.get("max_drawdown"))
    result = detail.get("result")
    if isinstance(result, dict):
        normalized_result = dict(result)
        if "max_drawdown" in normalized_result:
            normalized_result["max_drawdown"] = _normalize_drawdown_metric(normalized_result.get("max_drawdown"))
        if curve_metrics:
            normalized_result.update(curve_metrics)
        detail["result"] = normalized_result
    if directory.is_dir() and cfg_path.is_file():
        detail["catalog_entry"] = _build_library_entry(directory)
    return detail


__all__ = [
    "get_library_catalog",
    "get_library_catalog_summary",
    "get_library_detail",
    "invalidate_library_catalog_cache",
    "list_library",
]
