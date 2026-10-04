"""Decision dates derived exclusively from the official trading calendar."""

from __future__ import annotations

import pandas as pd

from core.exceptions import DataValidationError
from strategies.advanced import PortfolioConstructionSpec


def build_decision_schedule(
    trade_days: pd.DatetimeIndex, construction: PortfolioConstructionSpec
) -> dict[pd.Timestamp, pd.Timestamp | None]:
    """Map close decisions to the next official session's open.

    The caller supplies the full covered calendar, including a successor beyond
    its execution window when available. Custom dates outside that calendar are
    rejected; callers may explicitly restrict configured dates to their window
    before constructing the spec. A truncated final day never proves period end.
    """
    days = pd.DatetimeIndex(trade_days)
    if (
        days.hasnans
        or days.tz is not None
        or not days.is_unique
        or not days.is_monotonic_increasing
        or not days.equals(days.normalize())
    ):
        raise DataValidationError("official trade_days must be sorted unique timezone-naive dates")
    if construction.mode != "target_weight":
        raise DataValidationError("decision schedule requires mode=target_weight")
    frequency = construction.rebalance_frequency
    custom = {pd.Timestamp(day) for day in construction.rebalance_dates}
    missing = sorted(custom - set(days))
    if missing:
        labels = [day.date().isoformat() for day in missing]
        raise DataValidationError(f"custom decision dates are outside the covered official calendar: {labels}")
    result: dict[pd.Timestamp, pd.Timestamp | None] = {}
    for index, day in enumerate(days):
        next_day = days[index + 1] if index + 1 < len(days) else None
        if frequency == "daily" or (frequency == "custom" and day in custom):
            result[day] = next_day
        elif next_day is not None:
            if frequency == "week_end" and day.to_period("W-SUN") != next_day.to_period("W-SUN"):
                result[day] = next_day
            elif frequency == "month_end" and (day.year, day.month) != (next_day.year, next_day.month):
                result[day] = next_day
    return result


__all__ = ["build_decision_schedule"]
