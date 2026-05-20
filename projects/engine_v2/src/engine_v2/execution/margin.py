"""Funding helpers shared by execution and accounting."""
from __future__ import annotations

from typing import Sequence

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import PendingCashBucket, pending_cash_total, spend_cash


def resolve_max_margin_loan(*, run_spec, override: float | None) -> float:
    if override is not None:
        if override < 0:
            raise InvalidEngineRequestError("max_margin_loan override must be non-negative.")
        return float(override)
    value = float(getattr(run_spec, "max_margin_loan", 0.0))
    if value < 0:
        raise InvalidEngineRequestError("RunSpec.max_margin_loan must be non-negative.")
    return value


def resolve_margin_interest_daily_rate(*, run_spec, override: float | None) -> float:
    if override is not None:
        if override < 0:
            raise InvalidEngineRequestError("margin_interest_daily_rate override must be non-negative.")
        return float(override)
    value = float(getattr(run_spec, "margin_interest_daily_rate", 0.0))
    if value < 0:
        raise InvalidEngineRequestError("RunSpec.margin_interest_daily_rate must be non-negative.")
    return value


def resolve_intraday_credit_limit(*, run_spec, override: float | None) -> float:
    if override is not None:
        if override < 0:
            raise InvalidEngineRequestError("intraday_credit_limit override must be non-negative.")
        return float(override)
    value = float(getattr(run_spec, "intraday_credit_limit", 0.0))
    if value < 0:
        raise InvalidEngineRequestError("RunSpec.intraday_credit_limit must be non-negative.")
    return value


def resolve_margin_buffer_ratio(*, run_spec, override: float | None) -> float:
    if override is not None:
        if not 0 <= override <= 1:
            raise InvalidEngineRequestError("margin_buffer_ratio override must be between 0 and 1.")
        return float(override)
    value = float(getattr(run_spec, "margin_buffer_ratio", 0.0))
    if not 0 <= value <= 1:
        raise InvalidEngineRequestError("RunSpec.margin_buffer_ratio must be between 0 and 1.")
    return value


def resolve_long_maintenance_margin_ratio(*, run_spec, override: float | None) -> float:
    if override is not None:
        if override < 0:
            raise InvalidEngineRequestError("long_maintenance_margin_ratio override must be non-negative.")
        return float(override)
    value = float(getattr(run_spec, "long_maintenance_margin_ratio", 0.0))
    if value < 0:
        raise InvalidEngineRequestError("RunSpec.long_maintenance_margin_ratio must be non-negative.")
    return value


def resolve_short_maintenance_margin_ratio(*, run_spec, override: float | None) -> float:
    if override is not None:
        if override < 0:
            raise InvalidEngineRequestError("short_maintenance_margin_ratio override must be non-negative.")
        return float(override)
    value = float(getattr(run_spec, "short_maintenance_margin_ratio", 0.0))
    if value < 0:
        raise InvalidEngineRequestError("RunSpec.short_maintenance_margin_ratio must be non-negative.")
    return value


def resolve_house_maintenance_margin_buffer_ratio(*, run_spec, override: float | None) -> float:
    if override is not None:
        if override < 0:
            raise InvalidEngineRequestError("house_maintenance_margin_buffer_ratio override must be non-negative.")
        return float(override)
    value = float(getattr(run_spec, "house_maintenance_margin_buffer_ratio", 0.0))
    if value < 0:
        raise InvalidEngineRequestError("RunSpec.house_maintenance_margin_buffer_ratio must be non-negative.")
    return value


def effective_max_margin_loan(*, max_margin_loan: float, margin_buffer_ratio: float) -> float:
    if max_margin_loan < 0:
        raise InvalidEngineRequestError("max_margin_loan must be non-negative.")
    if not 0 <= margin_buffer_ratio <= 1:
        raise InvalidEngineRequestError("margin_buffer_ratio must be between 0 and 1.")
    return float(max_margin_loan * (1.0 - margin_buffer_ratio))


def remaining_margin_headroom(*, max_margin_loan: float, margin_loan: float) -> float:
    if max_margin_loan < 0:
        raise InvalidEngineRequestError("max_margin_loan must be non-negative.")
    if margin_loan < 0:
        raise InvalidEngineRequestError("margin_loan must be non-negative.")
    return float(max(0.0, max_margin_loan - margin_loan))


def remaining_intraday_credit_headroom(*, intraday_credit_limit: float, intraday_credit_used: float) -> float:
    if intraday_credit_limit < 0:
        raise InvalidEngineRequestError("intraday_credit_limit must be non-negative.")
    if intraday_credit_used < 0:
        raise InvalidEngineRequestError("intraday_credit_used must be non-negative.")
    return float(max(0.0, intraday_credit_limit - intraday_credit_used))


def maintenance_margin_requirement(
    *,
    market_value_long: float,
    market_value_short: float,
    long_maintenance_margin_ratio: float,
    short_maintenance_margin_ratio: float,
) -> float:
    if market_value_long < 0 or market_value_short < 0:
        raise InvalidEngineRequestError("market values must be non-negative in maintenance margin checks.")
    if long_maintenance_margin_ratio < 0 or short_maintenance_margin_ratio < 0:
        raise InvalidEngineRequestError("maintenance margin ratios must be non-negative.")
    return float(
        market_value_long * long_maintenance_margin_ratio
        + market_value_short * short_maintenance_margin_ratio
    )


def maintenance_margin_excess(*, equity: float, maintenance_requirement: float) -> float:
    if maintenance_requirement < 0:
        raise InvalidEngineRequestError("maintenance_requirement must be non-negative.")
    return float(equity - maintenance_requirement)


def maintenance_margin_excess_threshold(*, maintenance_requirement: float, buffer_ratio: float) -> float:
    if maintenance_requirement < 0:
        raise InvalidEngineRequestError("maintenance_requirement must be non-negative.")
    if buffer_ratio < 0:
        raise InvalidEngineRequestError("buffer_ratio must be non-negative.")
    return float(maintenance_requirement * buffer_ratio)


def maintenance_margin_is_satisfied(
    *,
    maintenance_excess_value: float,
    maintenance_requirement: float,
    buffer_ratio: float = 0.0,
) -> bool:
    return bool(
        maintenance_excess_value
        >= maintenance_margin_excess_threshold(
            maintenance_requirement=maintenance_requirement,
            buffer_ratio=buffer_ratio,
        )
        - 1e-9
    )


def total_buying_power(
    *,
    settled_cash: float,
    buckets: Sequence[PendingCashBucket],
    margin_loan: float,
    max_margin_loan: float,
    intraday_credit_used: float = 0.0,
    intraday_credit_limit: float = 0.0,
) -> float:
    if settled_cash < 0:
        raise InvalidEngineRequestError("settled_cash must be non-negative in margin-aware cashflow.")
    return float(
        settled_cash
        + pending_cash_total(buckets)
        + remaining_intraday_credit_headroom(
            intraday_credit_limit=intraday_credit_limit,
            intraday_credit_used=intraday_credit_used,
        )
        + remaining_margin_headroom(
            max_margin_loan=max_margin_loan,
            margin_loan=margin_loan,
        )
    )


def apply_released_cash(
    *,
    amount: float,
    settled_cash: float,
    margin_loan: float,
) -> tuple[float, float]:
    if amount < 0:
        raise InvalidEngineRequestError("released cash amount must be non-negative.")
    if settled_cash < 0 or margin_loan < 0:
        raise InvalidEngineRequestError("settled_cash and margin_loan must be non-negative.")

    paydown = min(float(amount), float(margin_loan))
    return float(settled_cash + amount - paydown), float(margin_loan - paydown)


def apply_released_cash_with_credit_and_margin(
    *,
    amount: float,
    settled_cash: float,
    intraday_credit_used: float,
    margin_loan: float,
) -> tuple[float, float, float]:
    if amount < 0:
        raise InvalidEngineRequestError("released cash amount must be non-negative.")
    if settled_cash < 0 or intraday_credit_used < 0 or margin_loan < 0:
        raise InvalidEngineRequestError("settled_cash, intraday_credit_used, and margin_loan must be non-negative.")

    remaining_amount = float(amount)
    intraday_paydown = min(remaining_amount, float(intraday_credit_used))
    next_intraday_credit_used = float(intraday_credit_used - intraday_paydown)
    remaining_amount -= intraday_paydown
    next_settled_cash, next_margin_loan = apply_released_cash(
        amount=remaining_amount,
        settled_cash=settled_cash,
        margin_loan=margin_loan,
    )
    return float(next_settled_cash), float(next_intraday_credit_used), float(next_margin_loan)


def settle_pending_cash_with_margin(
    *,
    settled_cash: float,
    buckets: Sequence[PendingCashBucket],
    margin_loan: float,
    trade_date: str,
) -> tuple[float, tuple[PendingCashBucket, ...], float]:
    released = 0.0
    remaining: list[PendingCashBucket] = []
    for bucket in sorted(buckets, key=lambda item: (item.release_date, item.amount)):
        if bucket.release_date <= trade_date:
            released += float(bucket.amount)
            continue
        remaining.append(bucket)
    settled_cash, margin_loan = apply_released_cash(
        amount=released,
        settled_cash=settled_cash,
        margin_loan=margin_loan,
    )
    return float(settled_cash), tuple(remaining), float(margin_loan)


def spend_cash_with_margin(
    *,
    amount: float,
    settled_cash: float,
    buckets: Sequence[PendingCashBucket],
    margin_loan: float,
    max_margin_loan: float,
) -> tuple[float, tuple[PendingCashBucket, ...], float]:
    if amount < 0:
        raise InvalidEngineRequestError("spend_cash_with_margin amount must be non-negative.")
    if amount == 0:
        return float(settled_cash), tuple(sorted(buckets, key=lambda item: (item.release_date, item.amount))), float(margin_loan)

    if amount > total_buying_power(
        settled_cash=settled_cash,
        buckets=buckets,
        margin_loan=margin_loan,
        max_margin_loan=max_margin_loan,
    ) + 1e-9:
        raise InvalidEngineRequestError("spend_cash_with_margin amount exceeded total buying power.")

    remaining_amount = float(amount)
    next_settled_cash = float(settled_cash)
    if next_settled_cash >= remaining_amount:
        return float(next_settled_cash - remaining_amount), tuple(
            sorted(buckets, key=lambda item: (item.release_date, item.amount))
        ), float(margin_loan)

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

    next_margin_loan = float(margin_loan)
    if remaining_amount > 0:
        if next_margin_loan + remaining_amount > max_margin_loan + 1e-9:
            raise InvalidEngineRequestError("spend_cash_with_margin amount exceeded margin loan headroom.")
        next_margin_loan += remaining_amount

    return float(next_settled_cash), tuple(next_buckets), float(next_margin_loan)


def spend_cash_with_credit_and_margin(
    *,
    amount: float,
    settled_cash: float,
    buckets: Sequence[PendingCashBucket],
    intraday_credit_used: float,
    intraday_credit_limit: float,
    margin_loan: float,
    max_margin_loan: float,
) -> tuple[float, tuple[PendingCashBucket, ...], float, float]:
    if amount < 0:
        raise InvalidEngineRequestError("spend_cash_with_credit_and_margin amount must be non-negative.")
    if amount == 0:
        return (
            float(settled_cash),
            tuple(sorted(buckets, key=lambda item: (item.release_date, item.amount))),
            float(intraday_credit_used),
            float(margin_loan),
        )

    if amount > total_buying_power(
        settled_cash=settled_cash,
        buckets=buckets,
        intraday_credit_used=intraday_credit_used,
        intraday_credit_limit=intraday_credit_limit,
        margin_loan=margin_loan,
        max_margin_loan=max_margin_loan,
    ) + 1e-9:
        raise InvalidEngineRequestError("spend_cash_with_credit_and_margin amount exceeded total buying power.")

    remaining_amount = float(amount)
    next_settled_cash = float(settled_cash)
    if next_settled_cash >= remaining_amount:
        return (
            float(next_settled_cash - remaining_amount),
            tuple(sorted(buckets, key=lambda item: (item.release_date, item.amount))),
            float(intraday_credit_used),
            float(margin_loan),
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

    next_intraday_credit_used = float(intraday_credit_used)
    if remaining_amount > 0:
        intraday_headroom = remaining_intraday_credit_headroom(
            intraday_credit_limit=intraday_credit_limit,
            intraday_credit_used=next_intraday_credit_used,
        )
        intraday_draw = min(remaining_amount, intraday_headroom)
        next_intraday_credit_used += intraday_draw
        remaining_amount -= intraday_draw

    next_margin_loan = float(margin_loan)
    if remaining_amount > 0:
        if next_margin_loan + remaining_amount > max_margin_loan + 1e-9:
            raise InvalidEngineRequestError("spend_cash_with_credit_and_margin amount exceeded margin loan headroom.")
        next_margin_loan += remaining_amount

    return float(next_settled_cash), tuple(next_buckets), float(next_intraday_credit_used), float(next_margin_loan)


def close_intraday_credit_day(
    *,
    settled_cash: float,
    buckets: Sequence[PendingCashBucket],
    intraday_credit_used: float,
    margin_loan: float,
    max_margin_loan: float,
) -> tuple[float, tuple[PendingCashBucket, ...], float, float]:
    if intraday_credit_used <= 0:
        return (
            float(settled_cash),
            tuple(sorted(buckets, key=lambda item: (item.release_date, item.amount))),
            0.0,
            float(margin_loan),
        )

    repay_amount = min(float(intraday_credit_used), float(settled_cash + pending_cash_total(buckets)))
    next_settled_cash, next_buckets = spend_cash(
        amount=repay_amount,
        settled_cash=settled_cash,
        buckets=buckets,
    )
    remaining_intraday_credit = float(intraday_credit_used - repay_amount)
    next_margin_loan = float(margin_loan)
    if remaining_intraday_credit > 0:
        if next_margin_loan + remaining_intraday_credit > max_margin_loan + 1e-9:
            raise InvalidEngineRequestError("Intraday credit could not be converted into overnight margin headroom.")
        next_margin_loan += remaining_intraday_credit
    return float(next_settled_cash), next_buckets, 0.0, float(next_margin_loan)


def accrue_margin_interest(
    *,
    margin_loan: float,
    daily_interest_rate: float,
) -> tuple[float, float]:
    if margin_loan < 0:
        raise InvalidEngineRequestError("margin_loan must be non-negative.")
    if daily_interest_rate < 0:
        raise InvalidEngineRequestError("daily_interest_rate must be non-negative.")
    if margin_loan <= 0 or daily_interest_rate <= 0:
        return float(margin_loan), 0.0
    interest_cost = float(margin_loan * daily_interest_rate)
    return float(margin_loan + interest_cost), interest_cost


__all__ = [
    "accrue_margin_interest",
    "apply_released_cash",
    "apply_released_cash_with_credit_and_margin",
    "close_intraday_credit_day",
    "effective_max_margin_loan",
    "maintenance_margin_excess_threshold",
    "maintenance_margin_excess",
    "maintenance_margin_is_satisfied",
    "maintenance_margin_requirement",
    "remaining_margin_headroom",
    "remaining_intraday_credit_headroom",
    "resolve_house_maintenance_margin_buffer_ratio",
    "resolve_intraday_credit_limit",
    "resolve_long_maintenance_margin_ratio",
    "resolve_margin_buffer_ratio",
    "resolve_margin_interest_daily_rate",
    "resolve_max_margin_loan",
    "resolve_short_maintenance_margin_ratio",
    "settle_pending_cash_with_margin",
    "spend_cash_with_credit_and_margin",
    "spend_cash_with_margin",
    "total_buying_power",
]
