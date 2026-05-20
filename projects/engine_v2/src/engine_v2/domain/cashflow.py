"""Internal helpers for broker-like cash settlement state."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from engine_v2.core.errors import InvalidEngineRequestError


@dataclass(frozen=True, slots=True)
class PendingCashBucket:
    release_date: str
    amount: float


def pending_cash_total(buckets: Sequence[PendingCashBucket]) -> float:
    return float(sum(bucket.amount for bucket in buckets))


def settle_pending_cash(
    *,
    settled_cash: float,
    buckets: Sequence[PendingCashBucket],
    trade_date: str,
) -> tuple[float, tuple[PendingCashBucket, ...]]:
    released = 0.0
    remaining: list[PendingCashBucket] = []
    for bucket in sorted(buckets, key=lambda item: (item.release_date, item.amount)):
        if bucket.release_date <= trade_date:
            released += float(bucket.amount)
            continue
        remaining.append(bucket)
    return float(settled_cash + released), tuple(remaining)


def spend_cash(
    *,
    amount: float,
    settled_cash: float,
    buckets: Sequence[PendingCashBucket],
) -> tuple[float, tuple[PendingCashBucket, ...]]:
    if amount < 0:
        raise InvalidEngineRequestError("spend_cash amount must be non-negative.")
    if amount == 0:
        return float(settled_cash), tuple(sorted(buckets, key=lambda item: (item.release_date, item.amount)))

    total_buying_power = float(settled_cash + pending_cash_total(buckets))
    if amount > total_buying_power + 1e-9:
        raise InvalidEngineRequestError("spend_cash amount exceeded total buying power.")

    remaining_amount = float(amount)
    next_settled_cash = float(settled_cash)
    if next_settled_cash >= remaining_amount:
        return float(next_settled_cash - remaining_amount), tuple(
            sorted(buckets, key=lambda item: (item.release_date, item.amount))
        )

    remaining_amount -= next_settled_cash
    next_settled_cash = 0.0
    next_buckets: list[PendingCashBucket] = []
    for bucket in sorted(buckets, key=lambda item: (item.release_date, item.amount)):
        if remaining_amount <= 0:
            next_buckets.append(bucket)
            continue
        if bucket.amount <= remaining_amount + 1e-9:
            remaining_amount -= float(bucket.amount)
            continue
        next_buckets.append(
            PendingCashBucket(
                release_date=bucket.release_date,
                amount=float(bucket.amount - remaining_amount),
            )
        )
        remaining_amount = 0.0

    return float(next_settled_cash), tuple(next_buckets)


def add_pending_cash(
    *,
    amount: float,
    release_date: str,
    buckets: Sequence[PendingCashBucket],
) -> tuple[PendingCashBucket, ...]:
    if amount < 0:
        raise InvalidEngineRequestError("add_pending_cash amount must be non-negative.")
    if amount == 0:
        return tuple(sorted(buckets, key=lambda item: (item.release_date, item.amount)))
    return tuple(
        sorted(
            (*buckets, PendingCashBucket(release_date=release_date, amount=float(amount))),
            key=lambda item: (item.release_date, item.amount),
        )
    )


__all__ = [
    "PendingCashBucket",
    "add_pending_cash",
    "pending_cash_total",
    "settle_pending_cash",
    "spend_cash",
]
