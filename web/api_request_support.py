from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
import math
from typing import Any


def parse_bounded_int(
    raw: object,
    *,
    label: str,
    minimum: int = 1,
    maximum: int = 200,
) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {label}") from exc
    return min(max(value, minimum), maximum)


def normalize_client_log_event(data: object) -> tuple[str, str, str, str, dict[str, Any]]:
    if not isinstance(data, dict):
        raise ValueError("payload must be an object")
    message = str(data.get("message") or "client event").strip()
    level = str(data.get("level") or "INFO").strip().upper()
    event = str(data.get("event") or "").strip()
    page = str(data.get("page") or "").strip()
    fields = data.get("fields")
    return message, level, event, page, fields if isinstance(fields, dict) else {}


def parse_compare_names(
    raw: object,
    *,
    valid_name: Callable[[object], bool],
) -> list[str]:
    names = [name.strip() for name in str(raw or "").split(",") if name.strip()]
    if len(names) < 2:
        raise ValueError("need >=2 names")
    for name in names:
        if not valid_name(name):
            raise ValueError(f"invalid name: {name}")
    return names


def build_curve_compare_payload(
    names: list[str],
    *,
    load_net_value: Callable[[str], dict[str, Any] | None],
) -> dict[str, Any] | None:
    payloads: list[tuple[str, dict[str, Any]]] = []
    for name in names:
        net_value = load_net_value(name)
        if not isinstance(net_value, dict):
            continue
        payloads.append((name, net_value))
    return build_aligned_curve_payload(payloads)


def _canonical_compare_date(value: object) -> str | None:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value or "").strip()
    if not text:
        return None
    compact = text.replace("/", "-")
    if len(compact) == 8 and compact.isdigit():
        compact = f"{compact[:4]}-{compact[4:6]}-{compact[6:]}"
    try:
        return datetime.fromisoformat(compact.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None


def _curve_points(payload: dict[str, Any]) -> dict[str, float] | None:
    dates = payload.get("dates")
    values = payload.get("net_value")
    if not isinstance(dates, list) or not isinstance(values, list):
        return None
    if not dates or len(dates) != len(values):
        return None

    points: dict[str, float] = {}
    for raw_date, raw_value in zip(dates, values, strict=True):
        canonical_date = _canonical_compare_date(raw_date)
        if canonical_date is None:
            return None
        try:
            number = float(raw_value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number) or number <= 0:
            return None
        # Keep the final record for a duplicated date, matching cache readers.
        points[canonical_date] = number
    return points or None


def build_aligned_curve_payload(
    payloads: list[tuple[str, dict[str, Any]]],
) -> dict[str, Any] | None:
    """Align strategy net-value curves to the sorted union of their dates."""
    points_by_name: dict[str, dict[str, float]] = {}
    all_dates: set[str] = set()
    for name, payload in payloads:
        points = _curve_points(payload)
        if points is None:
            continue
        points_by_name[name] = points
        all_dates.update(points)
    if not points_by_name:
        return None

    dates = sorted(all_dates)
    curves = {
        name: [points.get(trade_date) for trade_date in dates]
        for name, points in points_by_name.items()
    }
    return {"dates": dates, "curves": curves}


__all__ = [
    "build_aligned_curve_payload",
    "build_curve_compare_payload",
    "normalize_client_log_event",
    "parse_bounded_int",
    "parse_compare_names",
]
