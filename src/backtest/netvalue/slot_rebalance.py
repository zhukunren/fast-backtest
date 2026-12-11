"""Synchronize flat-slot cash transfers before a day's reentry orders."""

from __future__ import annotations

import math
from collections.abc import Callable, Generator
from dataclasses import dataclass
from typing import TypeVar

import pandas as pd

from core.exceptions import DataValidationError
from core.frames.invariants import ensure_trade_date_normalized

T = TypeVar("T")


@dataclass(slots=True)
class CashReentryPoint:
    trade_date: str
    cash: float
    flat: bool
    buy_requested: bool
    stage: int = 0
    had_position: bool = False
    transfer: float = 0.0
    rebalanced: bool = False


def finish_cash_steps(steps: Generator[CashReentryPoint, None, T]) -> T:
    """Run an independent account without changing its cash at a boundary."""
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def run_rebalanced_slots(
    streams: dict[str, Generator[CashReentryPoint, None, T]], *, check_cancelled: Callable[[], None] | None = None
) -> dict[str, T]:
    """Advance every slot to the same pre-order boundary, then transfer cash.

    A sale on this date cannot fund an earlier buy on this date: only accounts
    already flat at the start of the date qualify. Cost-free comparisons use a
    separate stage and independently determine their own flat/reentry dates.
    """
    names = sorted(streams, key=str.casefold)
    results: dict[str, T] = {}
    armed = False
    previous_stage = None
    try:
        while len(results) < len(names):
            if check_cancelled is not None:
                check_cancelled()
            points = []
            for name in names:
                if name in results:
                    continue
                try:
                    points.append(next(streams[name]))
                except StopIteration as done:
                    results[name] = done.value
            if not points:
                break
            boundaries = {(point.stage, point.trade_date) for point in points}
            if len(points) != len(names) or len(boundaries) != 1:
                raise DataValidationError("rebalance_on_reentry requires a complete, aligned slot calendar.")
            stage = points[0].stage
            if stage != previous_stage:
                armed = False
                previous_stage = stage
            armed = armed or any(point.had_position for point in points)
            if not all(point.flat for point in points):
                armed = True
                continue
            if not armed or not any(point.buy_requested for point in points):
                continue
            balances = [point.cash for point in points]
            if any(not math.isfinite(cash) or cash < 0 for cash in balances):
                raise DataValidationError("rebalance_on_reentry requires finite, non-negative slot cash.")
            total = math.fsum(balances)
            budgets = [total / len(points)] * len(points)
            budgets[-1] = total - math.fsum(budgets[:-1])
            for point, budget in zip(points, budgets):
                point.transfer = budget - point.cash
                point.cash = budget
                point.rebalanced = True
            armed = False
    finally:
        for stream in streams.values():
            stream.close()
    return results


def align_action_slot_frames(frames, *, trade_days, schedule):
    """Only a missing corporate-action date needs extra calendar rows on a regular slot."""
    aligned = dict(frames)
    for name in sorted(frames, key=str.casefold):
        frame = frames[name]
        required = set()
        for code in frame["stock_code"].dropna().unique():
            required.update(schedule.dates_by_code.get(code, ()))
        if required and not required.issubset(pd.DatetimeIndex(frame["trade_date"])):
            aligned.update(align_cash_slot_frames({name: frame}, trade_days=trade_days, slot_count=1))
    return aligned


def align_cash_slot_frames(
    frames: dict[str, pd.DataFrame], *, trade_days: pd.DatetimeIndex, slot_count: int
) -> dict[str, pd.DataFrame]:
    """Include idle slots and calendar gaps without fabricating trade quotes."""
    if len(frames) != slot_count:
        raise DataValidationError("rebalance_on_reentry requires all configured slots, including idle slots.")
    calendar = pd.DataFrame({"trade_date": trade_days})
    aligned = {}
    for name in sorted(frames, key=str.casefold):
        frame = ensure_trade_date_normalized(frames[name].copy(), col="trade_date")
        if frame["trade_date"].isna().any() or not frame["trade_date"].isin(trade_days).all():
            raise DataValidationError(f"{name}: slot dates must belong to the supplied trade calendar.")
        if pd.DatetimeIndex(frame["trade_date"]).equals(trade_days):
            frame["direction"] = frame["direction"].fillna("")
            aligned[name] = frame
            continue
        frame = calendar.merge(frame, on="trade_date", how="left", sort=True, indicator=True)
        inserted = frame.pop("_merge").eq("left_only")
        for column in ("stock_code", "stock_name"):
            if column in frame:
                frame.loc[inserted, column] = frame[column].ffill().loc[inserted]
        frame["direction"] = frame["direction"].fillna("")
        aligned[name] = frame
    return aligned
