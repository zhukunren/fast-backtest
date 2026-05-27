"""Minimal accounting policy implementation for Phase 6."""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import groupby
from typing import Sequence

import pandas as pd

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import (
    PendingCashBucket,
    add_pending_cash,
    pending_cash_total,
)
from engine_v2.domain.enums import ExecutionSide
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot
from engine_v2.domain.rejections import OrderRejection
from engine_v2.domain.snapshots import DailyLedgerSnapshot
from engine_v2.execution.margin import (
    accrue_margin_interest,
    apply_released_cash_with_credit_and_margin,
    close_intraday_credit_day,
    effective_max_margin_loan,
    resolve_intraday_credit_limit,
    resolve_long_maintenance_margin_ratio,
    resolve_margin_buffer_ratio,
    resolve_margin_interest_daily_rate,
    resolve_max_margin_loan,
    resolve_short_maintenance_margin_ratio,
    settle_pending_cash_with_margin,
    spend_cash_with_credit_and_margin,
)

from .lot_matcher import consume_long_lots, open_long_lot
from .snapshots import build_daily_snapshot
from .valuation import ClosePriceValuation


@dataclass(frozen=True, slots=True)
class _CashReservation:
    order_id: str
    trade_date: str
    release_date: str
    amount: float

    def active_on(self, trade_date: str) -> bool:
        return self.trade_date <= trade_date < self.release_date


@dataclass(slots=True)
class LongOnlyAccountingPolicy:
    """
    Build daily snapshots and end positions from executed fills.

    The first implementation is intentionally narrow:
    - long-only
    - FIFO lot matching
    - daily close valuation
    """

    close_col: str = "close"
    sell_settlement_lag: int | None = None
    max_margin_loan: float | None = None
    margin_interest_daily_rate: float | None = None
    intraday_credit_limit: float | None = None
    margin_buffer_ratio: float | None = None
    long_maintenance_margin_ratio: float | None = None
    short_maintenance_margin_ratio: float | None = None
    valuation: ClosePriceValuation = field(init=False)

    def __post_init__(self) -> None:
        if self.sell_settlement_lag is not None and self.sell_settlement_lag < 0:
            raise InvalidEngineRequestError("LongOnlyAccountingPolicy.sell_settlement_lag must be non-negative.")
        if self.max_margin_loan is not None and self.max_margin_loan < 0:
            raise InvalidEngineRequestError("LongOnlyAccountingPolicy.max_margin_loan must be non-negative.")
        if self.margin_interest_daily_rate is not None and self.margin_interest_daily_rate < 0:
            raise InvalidEngineRequestError(
                "LongOnlyAccountingPolicy.margin_interest_daily_rate must be non-negative."
            )
        if self.intraday_credit_limit is not None and self.intraday_credit_limit < 0:
            raise InvalidEngineRequestError("LongOnlyAccountingPolicy.intraday_credit_limit must be non-negative.")
        if self.margin_buffer_ratio is not None and not 0 <= self.margin_buffer_ratio <= 1:
            raise InvalidEngineRequestError("LongOnlyAccountingPolicy.margin_buffer_ratio must be between 0 and 1.")
        if self.long_maintenance_margin_ratio is not None and self.long_maintenance_margin_ratio < 0:
            raise InvalidEngineRequestError(
                "LongOnlyAccountingPolicy.long_maintenance_margin_ratio must be non-negative."
            )
        if self.short_maintenance_margin_ratio is not None and self.short_maintenance_margin_ratio < 0:
            raise InvalidEngineRequestError(
                "LongOnlyAccountingPolicy.short_maintenance_margin_ratio must be non-negative."
            )
        self.valuation = ClosePriceValuation(close_col=self.close_col)

    def build_ledger(
        self,
        *,
        orders: Sequence[Order] = (),
        fills: Sequence[Fill],
        rejections: Sequence[OrderRejection] = (),
        market_data,
        run_spec,
    ) -> tuple[tuple[DailyLedgerSnapshot, ...], tuple[PositionLot, ...]]:
        self.valuation.clear_cache()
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
        long_maintenance_margin_ratio = self._resolve_long_maintenance_margin_ratio(run_spec=run_spec)

        settled_cash = float(run_spec.initial_cash)
        pending_proceeds: tuple[PendingCashBucket, ...] = ()
        margin_loan = 0.0
        realized_pnl = 0.0
        open_lots: dict[str, tuple[PositionLot, ...]] = {}
        ledger: list[DailyLedgerSnapshot] = []

        for trade_date in trade_dates:
            settled_cash, pending_proceeds, margin_loan = settle_pending_cash_with_margin(
                settled_cash=settled_cash,
                buckets=pending_proceeds,
                margin_loan=margin_loan,
                trade_date=trade_date,
            )
            intraday_credit_used = 0.0
            for fill in fills_by_date.get(trade_date, ()):
                settled_cash, pending_proceeds, realized_delta, open_lots, intraday_credit_used, margin_loan = self._apply_fill(
                    fill=fill,
                    settled_cash=settled_cash,
                    pending_proceeds=pending_proceeds,
                    open_lots=open_lots,
                    intraday_credit_used=intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    trade_dates=trade_dates,
                    settlement_lag=settlement_lag,
                )
                realized_pnl += realized_delta
            settled_cash, pending_proceeds, intraday_credit_used, margin_loan = close_intraday_credit_day(
                settled_cash=settled_cash,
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

            flat_positions = _flatten_open_lots(open_lots)
            market_value, unrealized_pnl = (
                self._value_positions(
                    positions=flat_positions,
                    trade_date=trade_date,
                    market_data=market_data,
                )
                if flat_positions
                else (0.0, 0.0)
            )
            ledger.append(
                build_daily_snapshot(
                    trade_date=trade_date,
                    cash=settled_cash,
                    market_value_long=market_value,
                    realized_pnl=realized_pnl,
                    unrealized_pnl=unrealized_pnl,
                    blocked_cash=_blocked_cash_for_date(reservations=reservations, trade_date=trade_date),
                    pending_proceeds=pending_cash_total(pending_proceeds),
                    intraday_credit_used=intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                )
            )

        return tuple(ledger), _flatten_open_lots(open_lots)

    def _value_positions(
        self,
        *,
        positions: Sequence[PositionLot],
        trade_date: str,
        market_data,
    ) -> tuple[float, float]:
        market_value = 0.0
        unrealized_pnl = 0.0
        for lot in positions:
            close_price = self.valuation.close_price(
                symbol=lot.symbol,
                trade_date=trade_date,
                market_data=market_data,
            )
            quantity = float(lot.quantity)
            market_value += quantity * close_price
            unrealized_pnl += (close_price - float(lot.cost_basis)) * quantity
        return float(market_value), float(unrealized_pnl)

    def _apply_fill(
        self,
        *,
        fill: Fill,
        settled_cash: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
    ) -> tuple[float, tuple[PendingCashBucket, ...], float, dict[str, tuple[PositionLot, ...]], float, float]:
        next_open_lots = dict(open_lots)
        if fill.side is ExecutionSide.BUY:
            total_cost = float(fill.gross_amount + fill.fees + fill.taxes)
            settled_cash, pending_proceeds, intraday_credit_used, margin_loan = spend_cash_with_credit_and_margin(
                amount=total_cost,
                settled_cash=settled_cash,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
            )
            next_open_lots[fill.symbol] = next_open_lots.get(fill.symbol, ()) + (open_long_lot(fill=fill),)
            return (
                float(settled_cash),
                pending_proceeds,
                0.0,
                next_open_lots,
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
                settled_cash, intraday_credit_used, margin_loan = apply_released_cash_with_credit_and_margin(
                    amount=net_proceeds,
                    settled_cash=settled_cash,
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
                open_lots=next_open_lots.get(fill.symbol, ()),
                fill=fill,
            )
            next_open_lots[fill.symbol] = remaining_lots
            if not remaining_lots:
                next_open_lots.pop(fill.symbol, None)
            return (
                float(settled_cash),
                pending_proceeds,
                float(realized_pnl),
                next_open_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        raise InvalidEngineRequestError("LongOnlyAccountingPolicy only supports BUY/SELL fills.")

    def _resolve_settlement_lag(self, *, run_spec) -> int:
        if self.sell_settlement_lag is not None:
            return int(self.sell_settlement_lag)
        return int(getattr(run_spec, "sell_cash_settlement_lag", 1))

    def _resolve_max_margin_loan(self, *, run_spec) -> float:
        return resolve_max_margin_loan(run_spec=run_spec, override=self.max_margin_loan)

    def _resolve_margin_interest_daily_rate(self, *, run_spec) -> float:
        return resolve_margin_interest_daily_rate(run_spec=run_spec, override=self.margin_interest_daily_rate)

    def _resolve_intraday_credit_limit(self, *, run_spec) -> float:
        return resolve_intraday_credit_limit(run_spec=run_spec, override=self.intraday_credit_limit)

    def _resolve_margin_buffer_ratio(self, *, run_spec) -> float:
        return resolve_margin_buffer_ratio(run_spec=run_spec, override=self.margin_buffer_ratio)

    def _resolve_long_maintenance_margin_ratio(self, *, run_spec) -> float:
        return resolve_long_maintenance_margin_ratio(run_spec=run_spec, override=self.long_maintenance_margin_ratio)

    def _resolve_short_maintenance_margin_ratio(self, *, run_spec) -> float:
        return resolve_short_maintenance_margin_ratio(run_spec=run_spec, override=self.short_maintenance_margin_ratio)


def _group_fills_by_date(fills: Sequence[Fill]) -> dict[str, tuple[Fill, ...]]:
    grouped_rows: dict[str, list[Fill]] = {}
    for fill in fills:
        grouped_rows.setdefault(fill.trade_date, []).append(fill)
    return {trade_date: tuple(items) for trade_date, items in grouped_rows.items()}


def _group_fills_by_order_id(fills: Sequence[Fill]) -> dict[str, tuple[Fill, ...]]:
    ordered = sorted(fills, key=lambda item: (item.order_id, item.trade_date, item.fill_id))
    groups: dict[str, tuple[Fill, ...]] = {}
    for order_id, grouped in groupby(ordered, key=lambda item: item.order_id):
        groups[order_id] = tuple(grouped)
    return groups


def _group_rejections_by_order_id(rejections: Sequence[OrderRejection]) -> dict[str, tuple[OrderRejection, ...]]:
    ordered = sorted(rejections, key=lambda item: (item.order_id, item.trade_date, item.rejection_id))
    groups: dict[str, tuple[OrderRejection, ...]] = {}
    for order_id, grouped in groupby(ordered, key=lambda item: item.order_id):
        groups[order_id] = tuple(grouped)
    return groups


def _resolve_trade_dates(
    *,
    market_data,
    run_spec,
    fills: Sequence[Fill] = (),
    rejections: Sequence[OrderRejection] = (),
    settlement_lag: int = 0,
) -> tuple[str, ...]:
    if market_data.calendar.trade_dates:
        dates = pd.to_datetime(list(market_data.calendar.trade_dates), errors="raise")
        start = pd.Timestamp(run_spec.start_date)
        end = _resolve_ledger_end_date(
            calendar_trade_dates=tuple(pd.Timestamp(value).strftime("%Y-%m-%d") for value in sorted(dates)),
            run_spec=run_spec,
            fills=fills,
            rejections=rejections,
            settlement_lag=settlement_lag,
        )
        filtered = dates[(dates >= start) & (dates <= end)]
        return tuple(pd.Timestamp(value).strftime("%Y-%m-%d") for value in filtered)

    raise InvalidEngineRequestError("LongOnlyAccountingPolicy requires market_data.calendar.trade_dates.")


def _resolve_ledger_end_date(
    *,
    calendar_trade_dates: Sequence[str],
    run_spec,
    fills: Sequence[Fill],
    rejections: Sequence[OrderRejection],
    settlement_lag: int,
) -> pd.Timestamp:
    end = pd.Timestamp(run_spec.end_date)

    for fill in fills:
        fill_date = _normalize_trade_date(fill.trade_date)
        end = max(end, pd.Timestamp(fill_date))
        if fill.side is not ExecutionSide.SELL:
            continue
        release_date = _resolve_cash_settlement_date(
            trade_date=fill_date,
            trade_dates=calendar_trade_dates,
            settlement_lag=settlement_lag,
        )
        if release_date is not None:
            end = max(end, pd.Timestamp(release_date))

    for rejection in rejections:
        rejection_date = _effective_rejection_date(rejection=rejection, trade_dates=calendar_trade_dates)
        if rejection_date:
            end = max(end, pd.Timestamp(rejection_date))

    return end


def _build_cash_reservations(
    *,
    orders: Sequence[Order],
    fills: Sequence[Fill],
    rejections: Sequence[OrderRejection],
    trade_dates: Sequence[str],
) -> tuple[_CashReservation, ...]:
    fills_by_order = _group_fills_by_order_id(fills)
    rejections_by_order = _group_rejections_by_order_id(rejections)
    reservations: list[_CashReservation] = []

    for order in sorted(orders, key=lambda item: (item.trade_date, item.order_id)):
        if order.side is not ExecutionSide.BUY:
            continue
        reserved_cash = _resolve_reserved_cash(order=order, fills=fills_by_order.get(order.order_id, ()))
        if reserved_cash <= 0:
            continue
        release_date = _resolve_release_date(
            order=order,
            fills=fills_by_order.get(order.order_id, ()),
            rejections=rejections_by_order.get(order.order_id, ()),
            trade_dates=trade_dates,
        )
        if release_date is None:
            continue
        reservations.append(
            _CashReservation(
                order_id=order.order_id,
                trade_date=_normalize_trade_date(order.trade_date),
                release_date=release_date,
                amount=float(reserved_cash),
            )
        )

    return tuple(reservations)


def _resolve_reserved_cash(*, order: Order, fills: Sequence[Fill]) -> float:
    raw_reserved_cash = order.metadata.get("reserved_cash") if order.metadata else None
    if raw_reserved_cash is not None:
        try:
            reserved_cash = float(raw_reserved_cash)
        except (TypeError, ValueError) as exc:
            raise InvalidEngineRequestError(f"Order {order.order_id!r} reserved_cash must be numeric.") from exc
        if reserved_cash < 0:
            raise InvalidEngineRequestError(f"Order {order.order_id!r} reserved_cash must be non-negative.")
        return reserved_cash

    if fills:
        return float(sum(fill.gross_amount + fill.fees + fill.taxes for fill in fills))

    return 0.0


def _resolve_release_date(
    *,
    order: Order,
    fills: Sequence[Fill],
    rejections: Sequence[OrderRejection],
    trade_dates: Sequence[str],
) -> str | None:
    candidate_dates = [_normalize_trade_date(fill.trade_date) for fill in fills]
    candidate_dates.extend(
        _effective_rejection_date(rejection=rejection, trade_dates=trade_dates)
        for rejection in rejections
    )
    filtered = [date for date in candidate_dates if date]
    if filtered:
        return max(filtered)
    order_trade_date = _normalize_trade_date(order.trade_date)
    if trade_dates:
        for trade_date in trade_dates:
            if trade_date > order_trade_date:
                return trade_date
    return order_trade_date


def _effective_rejection_date(*, rejection: OrderRejection, trade_dates: Sequence[str]) -> str:
    raw_date = rejection.metadata.get("next_bar_trade_date") if rejection.metadata else None
    if raw_date is None or str(raw_date).strip() == "":
        return _normalize_trade_date(rejection.trade_date)
    normalized = _normalize_trade_date(str(raw_date))
    if trade_dates and normalized > trade_dates[-1]:
        return trade_dates[-1]
    return normalized


def _blocked_cash_for_date(*, reservations: Sequence[_CashReservation], trade_date: str) -> float:
    return float(
        sum(reservation.amount for reservation in reservations if reservation.active_on(trade_date))
    )


def _resolve_cash_settlement_date(
    *,
    trade_date: str,
    trade_dates: Sequence[str],
    settlement_lag: int,
) -> str | None:
    if settlement_lag <= 0:
        return trade_date
    try:
        current_index = list(trade_dates).index(trade_date)
    except ValueError:
        return None
    release_index = current_index + settlement_lag
    if release_index >= len(trade_dates):
        return None
    return trade_dates[release_index]


def _flatten_open_lots(open_lots: dict[str, tuple[PositionLot, ...]]) -> tuple[PositionLot, ...]:
    flattened: list[PositionLot] = []
    for symbol in sorted(open_lots, key=str.casefold):
        flattened.extend(open_lots[symbol])
    return tuple(flattened)


def _normalize_trade_date(value: str) -> str:
    return pd.Timestamp(value).strftime("%Y-%m-%d")


__all__ = ["LongOnlyAccountingPolicy"]
