from __future__ import annotations

from collections.abc import Callable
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
    curves: dict[str, list[Any]] = {}
    dates_ref = None
    for name in names:
        net_value = load_net_value(name)
        if net_value is None or "net_value" not in net_value:
            continue
        curves[name] = net_value["net_value"]
        if dates_ref is None:
            dates_ref = net_value.get("dates")
    if not curves:
        return None
    return {"dates": dates_ref, "curves": curves}


__all__ = [
    "build_curve_compare_payload",
    "normalize_client_log_event",
    "parse_bounded_int",
    "parse_compare_names",
]
