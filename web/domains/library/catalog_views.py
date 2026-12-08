"""Read-only filters, overview, and evaluation projections for the Web catalog."""

from __future__ import annotations

from typing import Any

from web.library_analysis import _coerce_finite_float as parse_metric
from web.library_metadata import _FAMILY_FILTER_ORDER, _STATUS_LABELS, _normalize_yyyymmdd_text

# The catalog route is a navigation index. Keep source-level strategy prose in
# the detail endpoint so a list refresh does not transfer every full manifest.
_CATALOG_SUMMARY_EXCLUDED_FIELDS = frozenset(
    {"buy_logic", "sell_logic", "position_text", "strategy_description", "description_diagnostics"}
)


def build_catalog_filters(entries: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    families = [{"value": "all", "label": "全部来源", "count": len(entries)}]
    for family, label in _FAMILY_FILTER_ORDER:
        count = sum(1 for item in entries if item.get("family") == family)
        if count > 0:
            families.append({"value": family, "label": label, "count": count})

    status_order = ("completed", "no_signal", "stale", "config_failed", "failed", "error", "idle")
    statuses = [{"value": "all", "label": "全部状态", "count": len(entries)}]
    for status in status_order:
        count = sum(1 for item in entries if item.get("status") == status)
        if count > 0:
            statuses.append({"value": status, "label": _STATUS_LABELS.get(status, status), "count": count})

    def facet(field: str, *, all_label: str, value_label: Any = None) -> list[dict[str, Any]]:
        counts: dict[str, int] = {}
        labels: dict[str, str] = {}
        for item in entries:
            value = str(item.get(field) or "").strip()
            if not value:
                continue
            counts[value] = counts.get(value, 0) + 1
            labels[value] = str(value_label(value) if callable(value_label) else value)
        options = [{"value": "all", "label": all_label, "count": len(entries)}]
        options.extend(
            {"value": value, "label": labels[value], "count": counts[value]}
            for value in sorted(counts, key=lambda candidate: labels[candidate].casefold())
        )
        return options

    return {
        "families": families,
        "statuses": statuses,
        "styles": facet("style", all_label="全部风格"),
        "portfolios": facet(
            "portfolio",
            all_label="全部持仓",
            value_label=lambda value: {
                "slot_broker": "独立槽位",
                "fixed_rebalance": "固定权重再平衡",
                "target_weight": "动态目标权重",
            }.get(value, value),
        ),
        "evaluation_windows": facet("evaluation_window_label", all_label="全部评估区间"),
    }


def build_catalog_overview(entries: list[dict[str, Any]]) -> dict[str, Any]:
    valid = [
        item
        for item in entries
        if item.get("cache_status") == "valid"
        and item.get("status") in {"completed", "no_signal", "cached"}
        and item.get("cum_return") is not None
    ]
    completed = [item for item in valid if item.get("status") == "completed"]
    failed = [
        item
        for item in entries
        if item.get("status") in {"failed", "config_failed", "error"}
        or item.get("latest_attempt_status") in {"failed", "config_failed", "error"}
    ]
    stale = [item for item in entries if item.get("status") == "stale" or item.get("cache_status") == "invalid"]
    idle = [item for item in entries if item.get("status") == "idle"]
    positive = [item for item in valid if (item.get("cum_return") or 0) > 0]
    high_risk = [item for item in valid if abs(item.get("max_drawdown") or 0) >= 0.25]
    best = max(
        valid,
        key=lambda item: (
            parse_metric(item.get("sharpe"))
            if parse_metric(item.get("sharpe")) is not None
            else parse_metric(item.get("calmar"))
            if parse_metric(item.get("calmar")) is not None
            else parse_metric(item.get("ann_return"))
            if parse_metric(item.get("ann_return")) is not None
            else parse_metric(item.get("cum_return")) or float("-inf")
        ),
        default=None,
    )
    avg_return = None
    if completed:
        avg_return = round(
            sum(float(item["cum_return"]) for item in completed if item["cum_return"] is not None) / len(completed), 6
        )
    latest_ts = max((str(item["timestamp"]) for item in valid if item.get("timestamp")), default=None)

    evaluation = build_catalog_evaluation(valid)

    return {
        "total": len(entries),
        "cached": len(valid),
        "completed": len(completed),
        "valid": len(valid),
        "failed": len(failed),
        "stale": len(stale),
        "idle": len(idle),
        "waiting": len(idle),
        "positive": len(positive),
        "high_risk": len(high_risk),
        "completion_rate": round(len(valid) / len(entries), 4) if entries else 0.0,
        "avg_return": avg_return,
        "avg_ann_return": round(
            sum(float(item["ann_return"]) for item in valid if item.get("ann_return") is not None)
            / max(1, sum(1 for item in valid if item.get("ann_return") is not None)),
            6,
        )
        if any(item.get("ann_return") is not None for item in valid)
        else None,
        "latest_timestamp": latest_ts,
        "best": {
            "name": best.get("name"),
            "title": best.get("title"),
            "cum_return": best.get("cum_return"),
            "ann_return": best.get("ann_return"),
            "sharpe": best.get("sharpe"),
            "calmar": best.get("calmar"),
            "max_drawdown": best.get("max_drawdown"),
            "timestamp": best.get("timestamp"),
        }
        if best
        else None,
        "_evaluation": evaluation,
    }


def build_catalog_evaluation(entries: list[dict[str, Any]]) -> dict[str, Any]:
    contexts = {
        str(item.get("evaluation_context_id"))
        for item in entries
        if str(item.get("evaluation_context_id") or "").strip()
    }
    window_keys: set[tuple[str, str]] = set()
    missing_window = False
    for item in entries:
        window = item.get("evaluation_window")
        if not isinstance(window, dict):
            missing_window = True
            continue
        start = _normalize_yyyymmdd_text(window.get("start_time") or window.get("start"))
        end = _normalize_yyyymmdd_text(window.get("end_time") or window.get("end"))
        if not start or not end:
            missing_window = True
            continue
        window_keys.add((start, end))

    if len(entries) >= 2 and not missing_window and len(window_keys) == 1:
        comparable: bool | None = True
    elif len(window_keys) > 1:
        comparable = False
    else:
        comparable = None

    common_window = None
    if len(window_keys) == 1:
        first_window = next(
            (item.get("evaluation_window") for item in entries if isinstance(item.get("evaluation_window"), dict)), None
        )
        if isinstance(first_window, dict):
            common_window = first_window
    first_identity_value: Any = next(
        (item.get("evaluation_identity") for item in entries if isinstance(item.get("evaluation_identity"), dict)), {}
    )
    first_identity: dict[str, Any] = dict(first_identity_value) if isinstance(first_identity_value, dict) else {}
    return {
        "comparable": comparable,
        "status": "comparable" if comparable is True else "incompatible" if comparable is False else "unknown",
        "status_label": "回测区间一致"
        if comparable is True
        else "回测区间不一致"
        if comparable is False
        else "回测区间待确认",
        "context_count": len(contexts),
        "window_count": len(window_keys),
        "effective_window": common_window,
        "data_cutoff": first_identity.get("data_cutoff"),
        "execution_config_hash": (
            first_identity.get("execution_config_hash") or first_identity.get("resolved_config_hash")
        ),
    }


def build_catalog_summary(catalog: dict[str, Any]) -> dict[str, Any]:
    items = catalog["items"]
    return {
        "overview": catalog.get("overview", {}),
        "filters": catalog.get("filters", {}),
        "evaluation": build_catalog_evaluation(
            [item for item in items if isinstance(item, dict) and item.get("cache_status") == "valid"]
        ),
        "items": [
            {key: value for key, value in item.items() if key not in _CATALOG_SUMMARY_EXCLUDED_FIELDS}
            for item in items
            if isinstance(item, dict)
        ],
    }


__all__ = ["build_catalog_evaluation", "build_catalog_filters", "build_catalog_overview", "build_catalog_summary"]
