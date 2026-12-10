"""Read comparable timing and peak RSS fields from current and historical smoke reports."""

from __future__ import annotations


def _coerce_positive_float(value: object) -> float:
    try:
        out = float(value)
    except Exception:
        return 0.0
    return out if out > 0 else 0.0


def _resolve_comparison_elapsed(record: dict | None) -> tuple[float, str]:
    if isinstance(record, dict):
        comparison_elapsed = _coerce_positive_float(record.get("comparison_elapsed_sec"))
        if comparison_elapsed > 0:
            return comparison_elapsed, "comparison_elapsed_sec"
        profile = record.get("profile")
        if isinstance(profile, dict):
            backtest_elapsed = _coerce_positive_float(profile.get("backtest_elapsed_sec"))
            if backtest_elapsed > 0:
                return backtest_elapsed, "profile.backtest_elapsed_sec"
            profile_elapsed = _coerce_positive_float(profile.get("elapsed_sec"))
            if profile_elapsed > 0:
                return profile_elapsed, "profile.elapsed_sec"
        outer_elapsed = _coerce_positive_float(record.get("elapsed_sec"))
        if outer_elapsed > 0:
            return outer_elapsed, "elapsed_sec"
    return 0.0, "elapsed_sec"


def _resolve_comparison_peak_rss(record: dict | None) -> tuple[int, str]:
    if isinstance(record, dict):
        for field in ("comparison_peak_rss_bytes", "peak_rss_bytes"):
            value = _coerce_positive_float(record.get(field))
            if value > 0:
                return int(value), field
    return 0, "comparison_peak_rss_bytes"
