"""Human-readable exports for the Web strategy library."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from web.cache.generation import WebCacheSnapshot
from web.domains.library.catalog import get_library_catalog, read_library_detail_with_snapshot
from web.domains.library.report_views import render_catalog_csv, render_strategy_markdown
from web.insights.health import get_library_health
from web.insights.metrics import compute_derived_metrics
from web.insights.strategy_analysis import compute_library_strategy_analysis
from web.library.cache_identity import _cached_meta_window


def build_library_export_payload() -> dict[str, Any]:
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "catalog": get_library_catalog(),
        "health": get_library_health(),
    }


def build_library_catalog_csv() -> str:
    return render_catalog_csv(get_library_catalog())


def build_strategy_markdown_report(name: str, *, snapshot: WebCacheSnapshot | None = None) -> str | None:
    detail, snapshot = read_library_detail_with_snapshot(name, snapshot=snapshot)
    if detail is None:
        return None

    entry = detail.get("catalog_entry", {})
    window = _cached_meta_window(detail) if snapshot is not None else entry.get("evaluation_window") or {}
    metrics = (compute_derived_metrics(name, snapshot=snapshot) or {}) if snapshot is not None else {}
    analysis = compute_library_strategy_analysis(name, snapshot=snapshot) if snapshot is not None else None
    return render_strategy_markdown(
        name,
        detail=detail,
        window=window,
        metrics=metrics,
        analysis=analysis,
        generated_at=datetime.now().isoformat(timespec="seconds"),
    )


__all__ = ["build_library_catalog_csv", "build_library_export_payload", "build_strategy_markdown_report"]
