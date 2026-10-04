"""Metric normalization and comparable-window derivation for the Web catalog."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from web.library_analysis import _curve_max_drawdown, _extract_net_value_points


def normalize_drawdown_metric(value: Any) -> Any:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    return abs(number) if math.isfinite(number) else value


def derive_curve_metrics(nv_data: Any) -> dict[str, float]:
    if not isinstance(nv_data, dict):
        return {}
    points = _extract_net_value_points(nv_data)
    if not points:
        return {}
    values = [float(point["net_value"]) for point in points]
    derived = {"final_net_value": round(values[-1], 6), "cum_return": round(values[-1] - 1.0, 6)}
    if len(values) >= 2:
        derived["max_drawdown"] = round(_curve_max_drawdown([1.0, *values]), 6)
    return derived


def parse_metric(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def derive_comparable_metrics(result: dict[str, Any], window: dict[str, str]) -> dict[str, float | None]:
    cum_return = parse_metric(result.get("cum_return"))
    drawdown = parse_metric(result.get("max_drawdown"))
    ann_return = parse_metric(
        result.get("ann_return") if result.get("ann_return") is not None else result.get("annualized_return")
    )
    if ann_return is None and cum_return is not None and 1.0 + cum_return > 0:
        try:
            start = datetime.strptime(window.get("start_time", ""), "%Y%m%d")
            end = datetime.strptime(window.get("end_time", ""), "%Y%m%d")
            ann_return = (1.0 + cum_return) ** (365.25 / max(1, (end - start).days)) - 1.0
        except (TypeError, ValueError, OverflowError):
            ann_return = None
    calmar = parse_metric(result.get("calmar"))
    if calmar is None and ann_return is not None and drawdown is not None and abs(drawdown) > 1e-12:
        calmar = ann_return / abs(drawdown)
    return {"ann_return": ann_return, "sharpe": parse_metric(result.get("sharpe")), "calmar": calmar}


__all__ = ["derive_comparable_metrics", "derive_curve_metrics", "normalize_drawdown_metric", "parse_metric"]
