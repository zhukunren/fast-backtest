"""Long-short accounting policy for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Sequence

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import PendingCashBucket, add_pending_cash, pending_cash_total
from engine_v2.domain.enums import ExecutionSide
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot
from engine_v2.domain.rejections import OrderRejection
from engine_v2.domain.snapshots import DailyLedgerSnapshot
from engine_v2.execution.borrow import (
    allocate_short_borrow_rate_tiers,
    accrue_short_borrow_costs,
    apply_cover_against_short_collateral,
    apply_short_borrow_fee,
    resolve_short_borrow_daily_rate,
    resolve_short_borrow_rate_tiers,
)
from engine_v2.execution.margin import (
    accrue_margin_interest,
    apply_released_cash_with_credit_and_margin,
    close_intraday_credit_day,
    effective_max_margin_loan,
    resolve_intraday_credit_limit,
    resolve_margin_buffer_ratio,
    resolve_margin_interest_daily_rate,
    resolve_max_margin_loan,
    settle_pending_cash_with_margin,
    spend_cash_with_credit_and_margin,
)

from .book import (
    LongOnlyAccountingPolicy,
    _blocked_cash_for_date,
    _build_cash_reservations,
    _flatten_open_lots,
    _group_fills_by_date,
    _normalize_trade_date,
    _resolve_cash_settlement_date,
    _resolve_trade_dates,
)
from .lot_matcher import consume_long_lots, consume_short_lots, open_long_lot, open_short_lot
from .pnl import calculate_unrealized_pnl
from .snapshots import build_daily_snapshot


@dataclass(slots=True)
class LongShortAccountingPolicy(LongOnlyAccountingPolicy):
    """Build daily snapshots for long + short books with basic borrow accrual."""

    short_borrow_daily_rate: float | None = None

    def __post_init__(self) -> None:
        LongOnlyAccountingPolicy.__post_init__(self)
        if self.short_borrow_daily_rate is not None and self.short_borrow_daily_rate < 0:
            raise InvalidEngineRequestError(
                "LongShortAccountingPolicy.short_borrow_daily_rate must be non-negative."
            )

    def build_ledger(
        self,
        *,
        orders: Sequence[Order] = (),
        fills: Sequence[Fill],
        rejections: Sequence[OrderRejection] = (),
        market_data,
        run_spec,
    ) -> tuple[tuple[DailyLedgerSnapshot, ...], tuple[PositionLot, ...]]:
        settlement_lag = self._resolve_settlement_lag(run_spec=run_spec)
        trade_dates = _resolve_trade_dates(
            market_data=market_data,
            run_spec=run_spec,
            fills=fills,
            rejections=rejections,
            settlement_lag=settlement_lag,
        )
        fills_by_date = _group_fills_by_date(fills)
        reservations = _build_cash_reservations(
            orders=orders,
            fills=fills,
            rejections=rejections,
            trade_dates=trade_dates,
        )
        max_margin_loan = effective_max_margin_loan(
            max_margin_loan=self._resolve_max_margin_loan(run_spec=run_spec),
            margin_buffer_ratio=self._resolve_margin_buffer_ratio(run_spec=run_spec),
        )
        margin_interest_daily_rate = self._resolve_margin_interest_daily_rate(run_spec=run_spec)
        intraday_credit_limit = self._resolve_intraday_credit_limit(run_spec=run_spec)
        short_borrow_daily_rate = self._resolve_short_borrow_daily_rate(run_spec=run_spec)
        short_borrow_rate_tiers = resolve_short_borrow_rate_tiers(
            run_spec=run_spec,
            daily_rate_override=self.short_borrow_daily_rate,
        )
        long_maintenance_margin_ratio = self._resolve_long_maintenance_margin_ratio(run_spec=run_spec)
        short_maintenance_margin_ratio = self._resolve_short_maintenance_margin_ratio(run_spec=run_spec)

        free_cash = float(run_spec.initial_cash)
        held_short_proceeds = 0.0
        pending_proceeds: tuple[PendingCashBucket, ...] = ()
        margin_loan = 0.0
        realized_pnl = 0.0
        open_long_lots: dict[str, tuple[PositionLot, ...]] = {}
        open_short_lots: dict[str, tuple[PositionLot, ...]] = {}
        ledger: list[DailyLedgerSnapshot] = []
        all_positions: tuple[PositionLot, ...] = ()

        for trade_date in trade_dates:
            free_cash, pending_proceeds, margin_loan = settle_pending_cash_with_margin(
                settled_cash=free_cash,
                buckets=pending_proceeds,
                margin_loan=margin_loan,
                trade_date=trade_date,
            )
            intraday_credit_used = 0.0
            for fill in fills_by_date.get(trade_date, ()):
                (
                    free_cash,
                    held_short_proceeds,
                    pending_proceeds,
                    realized_delta,
                    open_long_lots,
                    open_short_lots,
                    intraday_credit_used,
                    margin_loan,
                ) = self._apply_fill(
                    fill=fill,
                    free_cash=free_cash,
                    held_short_proceeds=held_short_proceeds,
                    pending_proceeds=pending_proceeds,
                    open_long_lots=open_long_lots,
                    open_short_lots=open_short_lots,
                    intraday_credit_used=intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    trade_dates=trade_dates,
                    settlement_lag=settlement_lag,
                    short_borrow_daily_rate=short_borrow_daily_rate,
                    short_borrow_rate_tiers=short_borrow_rate_tiers,
                )
                realized_pnl += realized_delta

            free_cash, pending_proceeds, intraday_credit_used, margin_loan = close_intraday_credit_day(
                settled_cash=free_cash,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
            )
            margin_loan, financing_cost = accrue_margin_interest(
                margin_loan=margin_loan,
                daily_interest_rate=margin_interest_daily_rate,
            )
            realized_pnl -= financing_cost
            open_short_lots, borrow_cost = self._accrue_short_borrow_cost(
                open_short_lots=open_short_lots,
                trade_date=trade_date,
                market_data=market_data,
                daily_borrow_rate=short_borrow_daily_rate,
            )
            free_cash, margin_loan = apply_short_borrow_fee(
                fee=borrow_cost,
                free_cash=free_cash,
                margin_loan=margin_loan,
            )
            realized_pnl -= borrow_cost

            flat_long_lots = _flatten_open_lots(open_long_lots)
            flat_short_lots = _flatten_open_lots(open_short_lots)
            all_positions = _flatten_all_lots(
                long_lots=flat_long_lots,
                short_lots=flat_short_lots,
            )
            market_value_long = (
                self.valuation.market_value(
                    positions=flat_long_lots,
                    trade_date=trade_date,
                    market_data=market_data,
                )
                if flat_long_lots
                else 0.0
            )
            market_value_short = (
                self.valuation.market_value(
                    positions=flat_short_lots,
                    trade_date=trade_date,
                    market_data=market_data,
                )
                if flat_short_lots
                else 0.0
            )
            unrealized_pnl = (
                calculate_unrealized_pnl(
                    positions=all_positions,
                    trade_date=trade_date,
                    market_data=market_data,
                    valuation=self.valuation,
                )
                if all_positions
                else 0.0
            )
            blocked_cash = _blocked_cash_for_date(reservations=reservations, trade_date=trade_date) + held_short_proceeds
            total_cash = float(free_cash + held_short_proceeds)
            ledger.append(
                build_daily_snapshot(
                    trade_date=trade_date,
                    cash=total_cash,
                    market_value_long=market_value_long,
                    market_value_short=market_value_short,
                    realized_pnl=realized_pnl,
                    unrealized_pnl=unrealized_pnl,
                    blocked_cash=blocked_cash,
                    pending_proceeds=pending_cash_total(pending_proceeds),
                    intraday_credit_used=intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                    short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                )
            )

        return tuple(ledger), all_positions if trade_dates else ()

    def _apply_fill(
        self,
        *,
        fill: Fill,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_long_lots: dict[str, tuple[PositionLot, ...]],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        short_borrow_daily_rate: float,
        short_borrow_rate_tiers: Sequence[tuple[float, float]],
    ) -> tuple[
        float,
        float,
        tuple[PendingCashBucket, ...],
        float,
        dict[str, tuple[PositionLot, ...]],
        dict[str, tuple[PositionLot, ...]],
        float,
        float,
    ]:
        next_long_lots = dict(open_long_lots)
        next_short_lots = dict(open_short_lots)

        if fill.side is ExecutionSide.BUY:
            total_cost = float(fill.gross_amount + fill.fees + fill.taxes)
            free_cash, pending_proceeds, intraday_credit_used, margin_loan = spend_cash_with_credit_and_margin(
                amount=total_cost,
                settled_cash=free_cash,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
            )
            next_long_lots[fill.symbol] = next_long_lots.get(fill.symbol, ()) + (open_long_lot(fill=fill),)
            return (
                float(free_cash),
                float(held_short_proceeds),
                pending_proceeds,
                0.0,
                next_long_lots,
                next_short_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        if fill.side is ExecutionSide.SELL:
            net_proceeds = float(fill.gross_amount - fill.fees - fill.taxes)
            fill_trade_date = _normalize_trade_date(fill.trade_date)
            release_date = _resolve_cash_settlement_date(
                trade_date=fill_trade_date,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
            )
            if release_date is None:
                pending_proceeds = add_pending_cash(
                    amount=net_proceeds,
                    release_date="9999-12-31",
                    buckets=pending_proceeds,
                )
            elif release_date <= fill_trade_date:
                free_cash, intraday_credit_used, margin_loan = apply_released_cash_with_credit_and_margin(
                    amount=net_proceeds,
                    settled_cash=free_cash,
                    intraday_credit_used=intraday_credit_used,
                    margin_loan=margin_loan,
                )
            else:
                pending_proceeds = add_pending_cash(
                    amount=net_proceeds,
                    release_date=release_date,
                    buckets=pending_proceeds,
                )
            remaining_lots, realized_pnl = consume_long_lots(
                open_lots=next_long_lots.get(fill.symbol, ()),
                fill=fill,
            )
            next_long_lots[fill.symbol] = remaining_lots
            if not remaining_lots:
                next_long_lots.pop(fill.symbol, None)
            return (
                float(free_cash),
                float(held_short_proceeds),
                pending_proceeds,
                float(realized_pnl),
                next_long_lots,
                next_short_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        if fill.side is ExecutionSide.SHORT_SELL:
            net_proceeds = float(fill.gross_amount - fill.fees - fill.taxes)
            if net_proceeds < 0:
                raise InvalidEngineRequestError(
                    f"Short sell fill for symbol={fill.symbol!r} cannot have negative net proceeds."
                )
            fill = _fill_with_short_borrow_tier_allocations(
                fill=fill,
                existing_short_quantity=_short_position_quantity(next_short_lots.get(fill.symbol, ())),
                short_borrow_rate_tiers=short_borrow_rate_tiers,
                short_borrow_daily_rate=short_borrow_daily_rate,
            )
            next_short_lots[fill.symbol] = next_short_lots.get(fill.symbol, ()) + open_short_lot(fill=fill)
            return (
                float(free_cash),
                float(held_short_proceeds + net_proceeds),
                tuple(sorted(pending_proceeds, key=lambda item: (item.release_date, item.amount))),
                0.0,
                next_long_lots,
                next_short_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        if fill.side is ExecutionSide.BUY_TO_COVER:
            remaining_lots, realized_pnl, released_collateral = consume_short_lots(
                open_lots=next_short_lots.get(fill.symbol, ()),
                fill=fill,
            )
            next_held_short_proceeds = float(held_short_proceeds - released_collateral)
            if next_held_short_proceeds < -1e-9:
                raise InvalidEngineRequestError("Released short collateral exceeded held short proceeds.")
            next_held_short_proceeds = max(0.0, next_held_short_proceeds)
            cover_cost = float(fill.gross_amount + fill.fees + fill.taxes)
            free_cash, pending_proceeds, intraday_credit_used, margin_loan = apply_cover_against_short_collateral(
                cover_cost=cover_cost,
                released_collateral=released_collateral,
                free_cash=free_cash,
                pending_proceeds=pending_proceeds,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
            )
            next_short_lots[fill.symbol] = remaining_lots
            if not remaining_lots:
                next_short_lots.pop(fill.symbol, None)
            return (
                float(free_cash),
                float(next_held_short_proceeds),
                pending_proceeds,
                float(realized_pnl),
                next_long_lots,
                next_short_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        raise InvalidEngineRequestError(
            "LongShortAccountingPolicy only supports BUY/SELL/SHORT_SELL/BUY_TO_COVER fills."
        )

    def _resolve_short_borrow_daily_rate(self, *, run_spec) -> float:
        return resolve_short_borrow_daily_rate(run_spec=run_spec, override=self.short_borrow_daily_rate)

    def _accrue_short_borrow_cost(
        self,
        *,
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        trade_date: str,
        market_data,
        daily_borrow_rate: float,
    ) -> tuple[dict[str, tuple[PositionLot, ...]], float]:
        if not open_short_lots:
            return dict(open_short_lots), 0.0

        next_short_lots = dict(open_short_lots)
        total_cost = 0.0
        for symbol in sorted(next_short_lots, key=str.casefold):
            updated_lots, borrow_cost = accrue_short_borrow_costs(
                open_lots=next_short_lots[symbol],
                trade_date=trade_date,
                market_data=market_data,
                valuation=self.valuation,
                daily_borrow_rate=daily_borrow_rate,
            )
            next_short_lots[symbol] = updated_lots
            total_cost += borrow_cost
        return next_short_lots, float(total_cost)


def _flatten_all_lots(
    *,
    long_lots: Sequence[PositionLot],
    short_lots: Sequence[PositionLot],
    ) -> tuple[PositionLot, ...]:
    combined = [*long_lots, *short_lots]
    return tuple(
        sorted(
            combined,
            key=lambda item: (item.symbol.casefold(), item.side.value, item.open_date, item.quantity),
        )
    )


def _fill_with_short_borrow_tier_allocations(
    *,
    fill: Fill,
    existing_short_quantity: float,
    short_borrow_rate_tiers: Sequence[tuple[float, float]],
    short_borrow_daily_rate: float,
) -> Fill:
    metadata = dict(fill.metadata)
    if "borrow_rate_tier_allocations" not in metadata:
        metadata["borrow_rate_tier_allocations"] = allocate_short_borrow_rate_tiers(
            existing_short_quantity=existing_short_quantity,
            short_quantity=float(fill.quantity),
            rate_tiers=short_borrow_rate_tiers,
            default_daily_rate=short_borrow_daily_rate,
        )
    metadata.setdefault("short_borrow_daily_rate", float(short_borrow_daily_rate))
    metadata.setdefault(
        "short_borrow_daily_rate_effective",
        _effective_short_borrow_daily_rate(metadata["borrow_rate_tier_allocations"]),
    )
    return replace(fill, metadata=metadata)


def _effective_short_borrow_daily_rate(
    allocations: Sequence[dict[str, object]],
) -> float:
    total_quantity = sum(float(allocation["quantity"]) for allocation in allocations)
    if total_quantity <= 0:
        return 0.0
    weighted_sum = sum(float(allocation["quantity"]) * float(allocation["daily_rate"]) for allocation in allocations)
    return float(weighted_sum / total_quantity)


def _short_position_quantity(open_lots: Sequence[PositionLot]) -> float:
    return float(sum(lot.quantity for lot in open_lots))


__all__ = ["LongShortAccountingPolicy"]
