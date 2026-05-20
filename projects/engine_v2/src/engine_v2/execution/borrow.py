"""Borrow helpers for short-side execution and accounting."""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Iterable, Mapping, Sequence

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import PendingCashBucket
from engine_v2.domain.enums import PositionSide
from engine_v2.domain.positions import PositionLot

from .margin import spend_cash_with_credit_and_margin, total_buying_power


def resolve_short_borrow_daily_rate(*, run_spec, override: float | None) -> float:
    if override is not None:
        if override < 0:
            raise InvalidEngineRequestError("short_borrow_daily_rate override must be non-negative.")
        return float(override)
    value = float(getattr(run_spec, "short_borrow_daily_rate", 0.0))
    if value < 0:
        raise InvalidEngineRequestError("RunSpec.short_borrow_daily_rate must be non-negative.")
    return value


def resolve_short_borrow_rate_tiers(
    *,
    run_spec,
    daily_rate_override: float | None,
) -> tuple[tuple[float, float], ...]:
    if daily_rate_override is not None:
        resolve_short_borrow_daily_rate(run_spec=run_spec, override=daily_rate_override)
        return ()

    raw_tiers = tuple(getattr(run_spec, "short_borrow_rate_tiers", ()))
    normalized_tiers: list[tuple[float, float]] = []
    previous_up_to_quantity = 0.0

    for tier in raw_tiers:
        up_to_quantity = float(getattr(tier, "up_to_quantity"))
        daily_rate = float(getattr(tier, "daily_rate"))
        if up_to_quantity <= 0:
            raise InvalidEngineRequestError("Short borrow tier up_to_quantity must be positive.")
        if daily_rate < 0:
            raise InvalidEngineRequestError("Short borrow tier daily_rate must be non-negative.")
        if up_to_quantity <= previous_up_to_quantity:
            raise InvalidEngineRequestError(
                "RunSpec.short_borrow_rate_tiers must use strictly increasing up_to_quantity values."
            )
        normalized_tiers.append((up_to_quantity, daily_rate))
        previous_up_to_quantity = up_to_quantity

    return tuple(normalized_tiers)


def allocate_short_borrow_rate_tiers(
    *,
    existing_short_quantity: float,
    short_quantity: float,
    rate_tiers: Sequence[tuple[float, float]],
    default_daily_rate: float,
) -> tuple[dict[str, object], ...]:
    if existing_short_quantity < 0:
        raise InvalidEngineRequestError("existing_short_quantity must be non-negative.")
    if short_quantity <= 0:
        raise InvalidEngineRequestError("short_quantity must be positive.")
    if default_daily_rate < 0:
        raise InvalidEngineRequestError("default_daily_rate must be non-negative.")

    if not rate_tiers:
        return (
            {
                "quantity": float(short_quantity),
                "daily_rate": float(default_daily_rate),
                "tier_index": None,
                "up_to_quantity": None,
                "rate_source": "flat",
            },
        )

    remaining_quantity = float(short_quantity)
    cumulative_short_quantity = float(existing_short_quantity)
    allocations: list[dict[str, object]] = []

    for tier_index, (up_to_quantity, daily_rate) in enumerate(rate_tiers, start=1):
        if cumulative_short_quantity >= up_to_quantity:
            continue
        tier_available = float(up_to_quantity - cumulative_short_quantity)
        allocated_quantity = min(remaining_quantity, tier_available)
        if allocated_quantity <= 0:
            continue
        allocations.append(
            {
                "quantity": float(allocated_quantity),
                "daily_rate": float(daily_rate),
                "tier_index": tier_index,
                "up_to_quantity": float(up_to_quantity),
                "rate_source": "tier",
            }
        )
        remaining_quantity -= allocated_quantity
        cumulative_short_quantity += allocated_quantity
        if remaining_quantity <= 1e-9:
            break

    if remaining_quantity > 1e-9:
        allocations.append(
            {
                "quantity": float(remaining_quantity),
                "daily_rate": float(rate_tiers[-1][1]),
                "tier_index": len(rate_tiers),
                "up_to_quantity": None,
                "rate_source": "overflow_last_tier",
            }
        )

    return tuple(allocations)


def resolve_short_borrow_capacity(
    *,
    bar: Mapping[str, Any],
    quantity_col: str | None,
) -> float:
    """
    Resolve same-bar short borrow availability.

    When no borrow-cap column is configured or present, the bar is treated as having unlimited borrow.
    """
    if quantity_col is None:
        return float("inf")
    raw_value = bar.get(quantity_col)
    if raw_value is None:
        return float("inf")
    try:
        capacity = float(raw_value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(f"Short borrow availability column {quantity_col!r} must be numeric.") from exc
    if capacity < 0:
        raise InvalidEngineRequestError(f"Short borrow availability column {quantity_col!r} must be non-negative.")
    return float(capacity)


def resolve_short_locate_capacity(
    *,
    bar: Mapping[str, Any],
    quantity_col: str | None,
) -> float:
    """
    Resolve per-bar short locate capacity.

    Unlike same-bar borrow availability, locate capacity is intended to cap the total open short
    quantity that can be carried on the execution date.
    """
    if quantity_col is None:
        return float("inf")
    raw_value = bar.get(quantity_col)
    if raw_value is None:
        return float("inf")
    try:
        capacity = float(raw_value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(f"Short locate availability column {quantity_col!r} must be numeric.") from exc
    if capacity < 0:
        raise InvalidEngineRequestError(f"Short locate availability column {quantity_col!r} must be non-negative.")
    return float(capacity)


def total_covering_power(
    *,
    free_cash: float,
    held_short_proceeds: float,
    buckets: Sequence[PendingCashBucket],
    margin_loan: float,
    max_margin_loan: float,
    intraday_credit_used: float = 0.0,
    intraday_credit_limit: float = 0.0,
) -> float:
    if free_cash < 0:
        raise InvalidEngineRequestError("free_cash must be non-negative for short covering power.")
    if held_short_proceeds < 0:
        raise InvalidEngineRequestError("held_short_proceeds must be non-negative.")
    return float(
        held_short_proceeds
        + total_buying_power(
            settled_cash=free_cash,
            buckets=buckets,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
        )
    )


def apply_cover_against_short_collateral(
    *,
    cover_cost: float,
    released_collateral: float,
    free_cash: float,
    pending_proceeds: Sequence[PendingCashBucket],
    intraday_credit_used: float,
    intraday_credit_limit: float,
    margin_loan: float,
    max_margin_loan: float,
) -> tuple[float, tuple[PendingCashBucket, ...], float, float]:
    if cover_cost < 0:
        raise InvalidEngineRequestError("cover_cost must be non-negative.")
    if released_collateral < 0:
        raise InvalidEngineRequestError("released_collateral must be non-negative.")

    if cover_cost <= released_collateral:
        return (
            float(free_cash + released_collateral - cover_cost),
            tuple(sorted(pending_proceeds, key=lambda item: (item.release_date, item.amount))),
            float(intraday_credit_used),
            float(margin_loan),
        )

    return spend_cash_with_credit_and_margin(
        amount=float(cover_cost - released_collateral),
        settled_cash=free_cash,
        buckets=pending_proceeds,
        intraday_credit_used=intraday_credit_used,
        intraday_credit_limit=intraday_credit_limit,
        margin_loan=margin_loan,
        max_margin_loan=max_margin_loan,
    )


def apply_short_borrow_fee(
    *,
    fee: float,
    free_cash: float,
    margin_loan: float,
) -> tuple[float, float]:
    if fee < 0:
        raise InvalidEngineRequestError("short borrow fee must be non-negative.")
    if free_cash < 0 or margin_loan < 0:
        raise InvalidEngineRequestError("free_cash and margin_loan must be non-negative.")
    if fee <= 0:
        return float(free_cash), float(margin_loan)

    cash_debit = min(float(free_cash), float(fee))
    remaining_fee = float(fee - cash_debit)
    return float(free_cash - cash_debit), float(margin_loan + remaining_fee)


def accrue_short_borrow_costs(
    *,
    open_lots: Iterable[PositionLot],
    trade_date: str,
    market_data,
    valuation,
    daily_borrow_rate: float,
) -> tuple[tuple[PositionLot, ...], float]:
    if daily_borrow_rate < 0:
        raise InvalidEngineRequestError("daily_borrow_rate must be non-negative.")

    updated_lots: list[PositionLot] = []
    total_fee = 0.0
    for lot in open_lots:
        if lot.side is not PositionSide.SHORT:
            raise InvalidEngineRequestError("accrue_short_borrow_costs only supports short lots.")
        lot_daily_rate = float(lot.borrow_daily_rate if lot.borrow_daily_rate > 0 else daily_borrow_rate)
        if lot_daily_rate <= 0:
            updated_lots.append(lot)
            continue
        market_value = float(lot.quantity) * valuation.close_price(
            symbol=lot.symbol,
            trade_date=trade_date,
            market_data=market_data,
        )
        borrow_fee = float(market_value * lot_daily_rate)
        total_fee += borrow_fee
        updated_lots.append(replace(lot, borrow_cost=float(lot.borrow_cost + borrow_fee)))
    return tuple(updated_lots), float(total_fee)


__all__ = [
    "allocate_short_borrow_rate_tiers",
    "accrue_short_borrow_costs",
    "apply_cover_against_short_collateral",
    "apply_short_borrow_fee",
    "resolve_short_borrow_rate_tiers",
    "resolve_short_borrow_capacity",
    "resolve_short_borrow_daily_rate",
    "resolve_short_locate_capacity",
    "total_covering_power",
]
