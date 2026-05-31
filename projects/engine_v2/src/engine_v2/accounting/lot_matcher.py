"""FIFO lot matching helpers for the minimal V2 accounting engine."""
from __future__ import annotations

from dataclasses import replace
from typing import Iterable

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.enums import PositionSide
from engine_v2.domain.fills import Fill
from engine_v2.domain.positions import PositionLot


def open_long_lot(*, fill: Fill) -> PositionLot:
    """Create a new long lot from a buy fill."""
    metadata = {"source_fill_id": fill.fill_id}
    metadata.update({key: value for key, value in fill.metadata.items() if str(key).startswith("grid_")})
    metadata.update({key: value for key, value in fill.metadata.items() if str(key).startswith("pyramid_")})
    if "grid_add_count_after" in metadata:
        metadata["grid_add_count"] = metadata["grid_add_count_after"]
    if "pyramid_add_count_after" in metadata:
        metadata["pyramid_add_count"] = metadata["pyramid_add_count_after"]
    return PositionLot(
        symbol=fill.symbol,
        side=PositionSide.LONG,
        open_date=fill.trade_date,
        quantity=float(fill.quantity),
        cost_basis=_buy_cost_per_share(fill),
        metadata=metadata,
    )


def open_short_lot(*, fill: Fill) -> tuple[PositionLot, ...]:
    """Create one or more short lots from a short-sell fill."""
    proceeds_per_share = _short_sale_proceeds_per_share(fill)
    if proceeds_per_share < 0:
        raise InvalidEngineRequestError(
            f"Short fill for symbol={fill.symbol!r} cannot have negative net proceeds per share."
        )
    return tuple(
        PositionLot(
            symbol=fill.symbol,
            side=PositionSide.SHORT,
            open_date=fill.trade_date,
            quantity=allocation["quantity"],
            cost_basis=proceeds_per_share,
            borrow_daily_rate=allocation["daily_rate"],
            metadata={
                "source_fill_id": fill.fill_id,
                "borrow_tier_index": allocation["tier_index"],
                "borrow_up_to_quantity": allocation["up_to_quantity"],
                "borrow_rate_source": allocation["rate_source"],
            },
        )
        for allocation in _resolve_short_borrow_allocations(fill=fill)
    )


def consume_long_lots(
    *,
    open_lots: Iterable[PositionLot],
    fill: Fill,
) -> tuple[tuple[PositionLot, ...], float]:
    """
    Match a sell fill against FIFO long lots.

    Returns the remaining lots plus realized PnL contribution.
    """
    remaining_qty = float(fill.quantity)
    realized_pnl = 0.0
    remaining_lots: list[PositionLot] = []
    proceeds_per_share = _sell_proceeds_per_share(fill)

    for lot in open_lots:
        if remaining_qty <= 0:
            remaining_lots.append(lot)
            continue

        matched_qty = min(remaining_qty, float(lot.quantity))
        realized_pnl += (proceeds_per_share - float(lot.cost_basis)) * matched_qty
        left_qty = float(lot.quantity) - matched_qty
        if left_qty > 0:
            remaining_lots.append(_residual_lot(lot=lot, left_qty=left_qty))
        remaining_qty -= matched_qty

    if remaining_qty > 1e-9:
        raise InvalidEngineRequestError(
            f"Sell fill for symbol={fill.symbol!r} exceeds open long quantity by {remaining_qty}."
        )

    return tuple(remaining_lots), float(realized_pnl)


def consume_short_lots(
    *,
    open_lots: Iterable[PositionLot],
    fill: Fill,
) -> tuple[tuple[PositionLot, ...], float, float]:
    """
    Match a buy-to-cover fill against FIFO short lots.

    Returns the remaining lots, realized PnL contribution, and released short-sale collateral.
    """
    remaining_qty = float(fill.quantity)
    realized_pnl = 0.0
    released_collateral = 0.0
    remaining_lots: list[PositionLot] = []
    cover_cost_per_share = _buy_cost_per_share(fill)

    for lot in open_lots:
        if remaining_qty <= 0:
            remaining_lots.append(lot)
            continue

        matched_qty = min(remaining_qty, float(lot.quantity))
        realized_pnl += (float(lot.cost_basis) - cover_cost_per_share) * matched_qty
        released_collateral += float(lot.cost_basis) * matched_qty
        left_qty = float(lot.quantity) - matched_qty
        if left_qty > 0:
            remaining_lots.append(_residual_lot(lot=lot, left_qty=left_qty))
        remaining_qty -= matched_qty

    if remaining_qty > 1e-9:
        raise InvalidEngineRequestError(
            f"Buy-to-cover fill for symbol={fill.symbol!r} exceeds open short quantity by {remaining_qty}."
        )

    return tuple(remaining_lots), float(realized_pnl), float(released_collateral)


def _buy_cost_per_share(fill: Fill) -> float:
    total_cash_cost = float(fill.gross_amount + fill.fees + fill.taxes)
    return total_cash_cost / float(fill.quantity)


def _sell_proceeds_per_share(fill: Fill) -> float:
    total_net_proceeds = float(fill.gross_amount - fill.fees - fill.taxes)
    return total_net_proceeds / float(fill.quantity)


def _short_sale_proceeds_per_share(fill: Fill) -> float:
    total_net_proceeds = float(fill.gross_amount - fill.fees - fill.taxes)
    return total_net_proceeds / float(fill.quantity)


def _resolve_short_borrow_allocations(fill: Fill) -> tuple[dict[str, float | int | str | None], ...]:
    raw_allocations = fill.metadata.get("borrow_rate_tier_allocations")
    if raw_allocations is None:
        return (
            {
                "quantity": float(fill.quantity),
                "daily_rate": float(fill.metadata.get("short_borrow_daily_rate", 0.0) or 0.0),
                "tier_index": None,
                "up_to_quantity": None,
                "rate_source": "flat",
            },
        )

    allocations: list[dict[str, float | int | str | None]] = []
    total_quantity = 0.0
    for allocation in raw_allocations:
        quantity = float(allocation["quantity"])
        daily_rate = float(allocation["daily_rate"])
        tier_index_raw = allocation.get("tier_index")
        up_to_quantity_raw = allocation.get("up_to_quantity")
        rate_source = str(allocation.get("rate_source", "tier"))
        if quantity <= 0:
            raise InvalidEngineRequestError("borrow_rate_tier_allocations quantity must be positive.")
        if daily_rate < 0:
            raise InvalidEngineRequestError("borrow_rate_tier_allocations daily_rate must be non-negative.")
        allocations.append(
            {
                "quantity": quantity,
                "daily_rate": daily_rate,
                "tier_index": None if tier_index_raw is None else int(tier_index_raw),
                "up_to_quantity": None if up_to_quantity_raw is None else float(up_to_quantity_raw),
                "rate_source": rate_source,
            }
        )
        total_quantity += quantity

    if abs(total_quantity - float(fill.quantity)) > 1e-9:
        raise InvalidEngineRequestError(
            "borrow_rate_tier_allocations must sum to the short fill quantity."
        )
    return tuple(allocations)


def _residual_lot(*, lot: PositionLot, left_qty: float) -> PositionLot:
    if left_qty <= 0:
        raise InvalidEngineRequestError("Residual lot quantity must be positive.")
    residual_ratio = float(left_qty / float(lot.quantity))
    return replace(
        lot,
        quantity=float(left_qty),
        financing_cost=float(lot.financing_cost * residual_ratio),
        borrow_cost=float(lot.borrow_cost * residual_ratio),
    )


__all__ = ["consume_long_lots", "consume_short_lots", "open_long_lot", "open_short_lot"]
