"""Long-short borrow, locate, and recall closeout helpers for Engine V2 execution."""
from __future__ import annotations

from typing import Sequence

from engine_v2.accounting.lot_matcher import consume_short_lots, open_short_lot
from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import PendingCashBucket, add_pending_cash, pending_cash_total
from engine_v2.domain.enums import ExecutionSide, OrderType, TimeInForce
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot
from engine_v2.domain.rejections import OrderRejection

from .borrow import (
    accrue_short_borrow_costs,
    apply_cover_against_short_collateral,
    apply_short_borrow_fee,
    resolve_short_borrow_capacity,
    resolve_short_borrow_daily_rate,
    resolve_short_locate_capacity,
    total_covering_power,
)
from .cash_margin_closeout import _resolve_cash_settlement_date, _trade_dates_after
from .fill_model import build_fill
from .margin import (
    accrue_margin_interest,
    apply_released_cash_with_credit_and_margin,
    close_intraday_credit_day,
    remaining_intraday_credit_headroom,
    remaining_margin_headroom,
    settle_pending_cash_with_margin,
    spend_cash_with_credit_and_margin,
)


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


class LongShortBorrowLocateMixin:
    """Shared long-short fill state, borrow, locate, and recall closeout helpers."""

    def _apply_fill_to_state(
        self,
        *,
        fill: Fill,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
    ) -> tuple[
        float,
        float,
        tuple[PendingCashBucket, ...],
        dict[str, float],
        dict[str, tuple[PositionLot, ...]],
        float,
        float,
    ]:
        next_long_positions = dict(open_long_positions)
        next_short_lots = dict(open_short_lots)

        if fill.side is ExecutionSide.BUY:
            free_cash, pending_proceeds, intraday_credit_used, margin_loan = spend_cash_with_credit_and_margin(
                amount=float(fill.gross_amount + fill.fees + fill.taxes),
                settled_cash=free_cash,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
            )
            next_long_positions[fill.symbol] = next_long_positions.get(fill.symbol, 0.0) + float(fill.quantity)
            return (
                float(free_cash),
                float(held_short_proceeds),
                pending_proceeds,
                next_long_positions,
                next_short_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        if fill.side is ExecutionSide.SELL:
            release_date = _resolve_cash_settlement_date(
                trade_date=fill.trade_date,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
            )
            net_proceeds = float(fill.gross_amount - fill.fees - fill.taxes)
            if release_date is None:
                pending_proceeds = add_pending_cash(
                    amount=net_proceeds,
                    release_date="9999-12-31",
                    buckets=pending_proceeds,
                )
            elif release_date <= fill.trade_date:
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
            remaining_qty = max(0.0, next_long_positions.get(fill.symbol, 0.0) - float(fill.quantity))
            if remaining_qty > 0:
                next_long_positions[fill.symbol] = remaining_qty
            else:
                next_long_positions.pop(fill.symbol, None)
            return (
                float(free_cash),
                float(held_short_proceeds),
                pending_proceeds,
                next_long_positions,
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
            next_short_lots[fill.symbol] = next_short_lots.get(fill.symbol, ()) + open_short_lot(fill=fill)
            return (
                float(free_cash),
                float(held_short_proceeds + net_proceeds),
                tuple(sorted(pending_proceeds, key=lambda item: (item.release_date, item.amount))),
                next_long_positions,
                next_short_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        if fill.side is ExecutionSide.BUY_TO_COVER:
            remaining_lots, _, released_collateral = consume_short_lots(
                open_lots=next_short_lots.get(fill.symbol, ()),
                fill=fill,
            )
            next_held_short_proceeds = float(held_short_proceeds - released_collateral)
            if next_held_short_proceeds < -1e-9:
                raise InvalidEngineRequestError("Released short collateral exceeded held short proceeds.")
            next_held_short_proceeds = max(0.0, next_held_short_proceeds)
            free_cash, pending_proceeds, intraday_credit_used, margin_loan = apply_cover_against_short_collateral(
                cover_cost=float(fill.gross_amount + fill.fees + fill.taxes),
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
                next_long_positions,
                next_short_lots,
                float(intraday_credit_used),
                float(margin_loan),
            )

        raise InvalidEngineRequestError(
            "LongShortNextOpenExecutionPolicy only supports BUY/SELL/SHORT_SELL/BUY_TO_COVER fills."
        )

    def _apply_forced_locate_closeouts_for_date(
        self,
        *,
        trade_date: str,
        market_data,
        free_cash: float,
        held_short_proceeds: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        remaining_liquidity_by_bar: dict[tuple[str, str, str], float],
    ) -> tuple[
        float,
        float,
        tuple[PendingCashBucket, ...],
        dict[str, float],
        dict[str, tuple[PositionLot, ...]],
        float,
        float,
        tuple[Fill, ...],
        tuple[OrderRejection, ...],
        dict[tuple[str, str, str], float],
    ]:
        if self.short_locate_available_col is None or not open_short_lots:
            return (
                float(free_cash),
                float(held_short_proceeds),
                tuple(pending_proceeds),
                dict(open_long_positions),
                dict(open_short_lots),
                float(intraday_credit_used),
                float(margin_loan),
                (),
                (),
                dict(remaining_liquidity_by_bar),
            )

        next_free_cash = float(free_cash)
        next_held_short_proceeds = float(held_short_proceeds)
        next_pending = tuple(pending_proceeds)
        next_open_long_positions = dict(open_long_positions)
        next_open_short_lots = dict(open_short_lots)
        next_intraday_credit_used = float(intraday_credit_used)
        next_margin_loan = float(margin_loan)
        next_remaining_liquidity = dict(remaining_liquidity_by_bar)
        generated_fills: list[Fill] = []
        generated_rejections = []

        while next_open_short_lots:
            closeout_executed = False
            unresolved_rejection = None
            for symbol in sorted(next_open_short_lots, key=str.casefold):
                short_quantity = float(_short_position_quantity(next_open_short_lots[symbol]))
                if short_quantity <= 0:
                    continue
                bar = self._lookup_bar_on_date(symbol=symbol, trade_date=trade_date, market_data=market_data)
                locate_limit = resolve_short_locate_capacity(
                    bar=bar,
                    quantity_col=self.short_locate_available_col,
                )
                if locate_limit == float("inf") or short_quantity <= locate_limit + 1e-9:
                    continue

                required_closeout_quantity = float(short_quantity - locate_limit)
                locate_recall_order = Order(
                    order_id=f"locate-recall:{trade_date}:{symbol}:buy_to_cover:{len(generated_fills) + 1}",
                    trade_date=trade_date,
                    symbol=symbol,
                    side=ExecutionSide.BUY_TO_COVER,
                    quantity=required_closeout_quantity,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="locate_recall_closeout",
                    metadata={
                        "system_generated": True,
                        "forced_closeout": True,
                        "locate_recall": True,
                        "closeout_reason": "locate_recall",
                    },
                )
                blocking_reason_code = self.tradability_guard.rejection_reason(side=ExecutionSide.BUY_TO_COVER, bar=bar)
                liquidity_key = self._liquidity_key(
                    symbol=symbol,
                    trade_date=trade_date,
                    side=ExecutionSide.BUY_TO_COVER,
                    bar=bar,
                )
                remaining_liquidity_before = next_remaining_liquidity.get(
                    liquidity_key,
                    self._bar_liquidity_capacity(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                )
                reference_price, _ = self._current_reference_price(
                    symbol=symbol,
                    side=ExecutionSide.BUY_TO_COVER,
                    bar=bar,
                    remaining_liquidity=remaining_liquidity_before,
                )
                max_liquidity_qty = self._max_liquidity_quantity(
                    side=ExecutionSide.BUY_TO_COVER,
                    bar=bar,
                    requested_quantity=required_closeout_quantity,
                    remaining_liquidity=remaining_liquidity_before,
                )
                covering_power_before = total_covering_power(
                    free_cash=next_free_cash,
                    held_short_proceeds=next_held_short_proceeds,
                    buckets=next_pending,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
                )
                max_cash_qty = self._max_affordable_quantity_from_depth(
                    side=ExecutionSide.BUY_TO_COVER,
                    symbol=symbol,
                    bar=bar,
                    remaining_liquidity=remaining_liquidity_before,
                    buying_power=covering_power_before,
                )
                if blocking_reason_code:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=locate_recall_order,
                            reason_code="forced_closeout_untradable",
                            message=(
                                "Locate recall closeout remained unresolved because the short position "
                                "was not tradable on the current bar."
                            ),
                            closeout_reason="locate_recall",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            blocking_reason_code=blocking_reason_code,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            covering_power=covering_power_before,
                            extra_metadata={
                                "locate_limit_before": None if locate_limit == float("inf") else float(locate_limit),
                                "locate_required_reduction_before": required_closeout_quantity,
                                "short_position_quantity_before": short_quantity,
                                "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                            },
                        )
                    continue
                if max_liquidity_qty <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=locate_recall_order,
                            reason_code="forced_closeout_insufficient_liquidity",
                            message=(
                                "Locate recall closeout remained unresolved because bar liquidity "
                                "could not satisfy the minimum executable lot."
                            ),
                            closeout_reason="locate_recall",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            covering_power=covering_power_before,
                            extra_metadata={
                                "locate_limit_before": None if locate_limit == float("inf") else float(locate_limit),
                                "locate_required_reduction_before": required_closeout_quantity,
                                "short_position_quantity_before": short_quantity,
                                "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                            },
                        )
                    continue
                if max_cash_qty <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=locate_recall_order,
                            reason_code="forced_closeout_insufficient_cash",
                            message=(
                                "Locate recall closeout remained unresolved because covering power "
                                "could not fund the minimum executable lot."
                            ),
                            closeout_reason="locate_recall",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            covering_power=covering_power_before,
                            extra_metadata={
                                "locate_limit_before": None if locate_limit == float("inf") else float(locate_limit),
                                "locate_required_reduction_before": required_closeout_quantity,
                                "short_position_quantity_before": short_quantity,
                                "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                            },
                        )
                    continue
                fill_quantity = self._normalize_fill_quantity(
                    min(required_closeout_quantity, short_quantity, max_liquidity_qty, max_cash_qty)
                )
                if fill_quantity <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=locate_recall_order,
                            reason_code="forced_closeout_unresolved",
                            message=(
                                "Locate recall closeout remained unresolved after evaluating the "
                                "currently executable quantity."
                            ),
                            closeout_reason="locate_recall",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            available_cash=next_free_cash,
                            held_short_proceeds=next_held_short_proceeds,
                            pending_proceeds=float(pending_cash_total(next_pending)),
                            intraday_credit_used=next_intraday_credit_used,
                            intraday_credit_headroom=remaining_intraday_credit_headroom(
                                intraday_credit_limit=intraday_credit_limit,
                                intraday_credit_used=next_intraday_credit_used,
                            ),
                            margin_loan=next_margin_loan,
                            margin_headroom=remaining_margin_headroom(
                                max_margin_loan=max_margin_loan,
                                margin_loan=next_margin_loan,
                            ),
                            covering_power=covering_power_before,
                            extra_metadata={
                                "locate_limit_before": None if locate_limit == float("inf") else float(locate_limit),
                                "locate_required_reduction_before": required_closeout_quantity,
                                "short_position_quantity_before": short_quantity,
                                "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                            },
                        )
                    continue

                priced_execution = self._price_execution_from_depth(
                    symbol=symbol,
                    side=ExecutionSide.BUY_TO_COVER,
                    bar=bar,
                    requested_quantity=fill_quantity,
                    remaining_liquidity=remaining_liquidity_before,
                )
                fill_price = priced_execution.average_fill_price
                gross_amount = priced_execution.gross_amount
                fees = priced_execution.fees
                taxes = priced_execution.taxes
                slippage = priced_execution.slippage
                fill_metadata = {
                    "requested_quantity": required_closeout_quantity,
                    "filled_quantity": fill_quantity,
                    "unfilled_quantity": float(required_closeout_quantity - fill_quantity),
                    "partial_fill": bool(fill_quantity + 1e-9 < required_closeout_quantity),
                    "reference_open": priced_execution.reference_price,
                    "execution_timing": "locate_recall_closeout",
                    "system_generated": True,
                    "forced_closeout": True,
                    "locate_recall": True,
                    "closeout_reason": "locate_recall",
                    "cash_before": float(next_free_cash + next_held_short_proceeds),
                    "available_cash_before": float(next_free_cash),
                    "settled_cash_before": float(next_free_cash),
                    "pending_proceeds_before": float(pending_cash_total(next_pending)),
                    "held_short_proceeds_before": float(next_held_short_proceeds),
                    "intraday_credit_used_before": float(next_intraday_credit_used),
                    "intraday_credit_headroom_before": remaining_intraday_credit_headroom(
                        intraday_credit_limit=intraday_credit_limit,
                        intraday_credit_used=next_intraday_credit_used,
                    ),
                    "margin_loan_before": float(next_margin_loan),
                    "margin_headroom_before": remaining_margin_headroom(
                        max_margin_loan=max_margin_loan,
                        margin_loan=next_margin_loan,
                    ),
                    "covering_power_before": covering_power_before,
                    "bar_liquidity_before": (
                        None if remaining_liquidity_before == float("inf") else float(remaining_liquidity_before)
                    ),
                    "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.BUY_TO_COVER, bar=bar),
                    "locate_capacity_before": 0.0,
                    "locate_limit_before": (
                        None if locate_limit == float("inf") else float(locate_limit)
                    ),
                    "locate_required_reduction_before": required_closeout_quantity,
                    "closeout_target_quantity_before": required_closeout_quantity,
                    "position_quantity_before": float(next_open_long_positions.get(symbol, 0.0)),
                    "short_position_quantity_before": short_quantity,
                    "closeout_executable_quantity_before": float(min(max_liquidity_qty, max_cash_qty)),
                    "closeout_liquidity_gap_before": float(max(0.0, required_closeout_quantity - max_liquidity_qty)),
                    "closeout_cash_gap_before": float(max(0.0, required_closeout_quantity - max_cash_qty)),
                    "depth_levels_consumed": priced_execution.consumed_levels,
                    "depth_level_count_consumed": int(len(priced_execution.consumed_levels)),
                    "source": "locate_recall_closeout",
                }
                provisional_fill = build_fill(
                    order=locate_recall_order,
                    quantity=fill_quantity,
                    fill_date=trade_date,
                    fill_price=fill_price,
                    gross_amount=gross_amount,
                    fees=fees,
                    slippage=slippage,
                    taxes=taxes,
                    metadata=fill_metadata,
                )
                (
                    next_free_cash,
                    next_held_short_proceeds,
                    next_pending,
                    next_open_long_positions,
                    next_open_short_lots,
                    next_intraday_credit_used,
                    next_margin_loan,
                ) = self._apply_fill_to_state(
                    fill=provisional_fill,
                    free_cash=next_free_cash,
                    held_short_proceeds=next_held_short_proceeds,
                    pending_proceeds=next_pending,
                    open_long_positions=next_open_long_positions,
                    open_short_lots=next_open_short_lots,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
                    trade_dates=trade_dates,
                    settlement_lag=settlement_lag,
                )
                remaining_liquidity_after = self._consume_bar_liquidity(
                    remaining_liquidity=remaining_liquidity_before,
                    consumed_quantity=fill_quantity,
                )
                next_remaining_liquidity[liquidity_key] = remaining_liquidity_after
                short_quantity_after = float(_short_position_quantity(next_open_short_lots.get(symbol, ())))
                locate_required_reduction_after = max(0.0, float(short_quantity_after - locate_limit))
                fill_metadata["cash_after"] = float(next_free_cash + next_held_short_proceeds)
                fill_metadata["available_cash_after"] = float(next_free_cash)
                fill_metadata["settled_cash_after"] = float(next_free_cash)
                fill_metadata["pending_proceeds_after"] = float(pending_cash_total(next_pending))
                fill_metadata["held_short_proceeds_after"] = float(next_held_short_proceeds)
                fill_metadata["intraday_credit_used_after"] = float(next_intraday_credit_used)
                fill_metadata["intraday_credit_headroom_after"] = remaining_intraday_credit_headroom(
                    intraday_credit_limit=intraday_credit_limit,
                    intraday_credit_used=next_intraday_credit_used,
                )
                fill_metadata["margin_loan_after"] = float(next_margin_loan)
                fill_metadata["margin_headroom_after"] = remaining_margin_headroom(
                    max_margin_loan=max_margin_loan,
                    margin_loan=next_margin_loan,
                )
                fill_metadata["covering_power_after"] = total_covering_power(
                    free_cash=next_free_cash,
                    held_short_proceeds=next_held_short_proceeds,
                    buckets=next_pending,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
                )
                fill_metadata["bar_liquidity_after"] = (
                    None if remaining_liquidity_after == float("inf") else float(remaining_liquidity_after)
                )
                fill_metadata["locate_capacity_after"] = max(0.0, float(locate_limit - short_quantity_after))
                fill_metadata["locate_limit_after"] = (
                    None if locate_limit == float("inf") else float(locate_limit)
                )
                fill_metadata["locate_required_reduction_after"] = locate_required_reduction_after
                fill_metadata["closeout_remaining_quantity_after"] = locate_required_reduction_after
                fill_metadata["closeout_status_after"] = "resolved" if locate_required_reduction_after <= 1e-9 else "partial"
                fill_metadata["position_quantity_after"] = float(next_open_long_positions.get(symbol, 0.0))
                fill_metadata["short_position_quantity_after"] = short_quantity_after
                generated_fills.append(
                    build_fill(
                        order=locate_recall_order,
                        quantity=fill_quantity,
                        fill_date=trade_date,
                        fill_price=fill_price,
                        gross_amount=gross_amount,
                        fees=fees,
                        slippage=slippage,
                        taxes=taxes,
                        metadata=fill_metadata,
                    )
                )
                closeout_executed = True
                break

            if not closeout_executed:
                if unresolved_rejection is not None:
                    generated_rejections.append(unresolved_rejection)
                break

        return (
            float(next_free_cash),
            float(next_held_short_proceeds),
            next_pending,
            next_open_long_positions,
            next_open_short_lots,
            float(next_intraday_credit_used),
            float(next_margin_loan),
            tuple(generated_fills),
            tuple(generated_rejections),
            next_remaining_liquidity,
        )

    def _resolve_short_borrow_daily_rate(self, *, run_spec) -> float:
        return resolve_short_borrow_daily_rate(run_spec=run_spec, override=self.short_borrow_daily_rate)

    def _locate_capacity_before_order(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
    ) -> float:
        if order.side is not ExecutionSide.SHORT_SELL:
            return float("inf")
        locate_limit = resolve_short_locate_capacity(
            bar=next_bar,
            quantity_col=self.short_locate_available_col,
        )
        if locate_limit == float("inf"):
            return float("inf")
        current_short_quantity = float(_short_position_quantity(open_short_lots.get(order.symbol, ())))
        return max(0.0, float(locate_limit - current_short_quantity))

    def _locate_capacity_after_fill(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
    ) -> float:
        if order.side is not ExecutionSide.SHORT_SELL:
            return float("inf")
        locate_limit = resolve_short_locate_capacity(
            bar=next_bar,
            quantity_col=self.short_locate_available_col,
        )
        if locate_limit == float("inf"):
            return float("inf")
        current_short_quantity = float(_short_position_quantity(open_short_lots.get(order.symbol, ())))
        return max(0.0, float(locate_limit - current_short_quantity))

    def _borrow_capacity_before_order(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
        borrow_key: tuple[str, str],
        remaining_borrow_by_bar: dict[tuple[str, str], float],
    ) -> float:
        if order.side is not ExecutionSide.SHORT_SELL:
            return float("inf")
        if borrow_key in remaining_borrow_by_bar:
            return float(remaining_borrow_by_bar[borrow_key])
        return resolve_short_borrow_capacity(
            bar=next_bar,
            quantity_col=self.short_borrow_available_col,
        )

    def _consume_borrow_capacity(
        self,
        *,
        order: Order,
        borrow_key: tuple[str, str],
        borrow_capacity_before: float,
        consumed_quantity: float,
        remaining_borrow_by_bar: dict[tuple[str, str], float],
    ) -> float:
        if order.side is not ExecutionSide.SHORT_SELL or borrow_capacity_before == float("inf"):
            return float("inf")
        remaining_capacity = max(0.0, float(borrow_capacity_before - consumed_quantity))
        remaining_borrow_by_bar[borrow_key] = remaining_capacity
        return float(remaining_capacity)

    def _roll_cash_state_to_execution_date(
        self,
        *,
        free_cash: float,
        pending_proceeds: Sequence[PendingCashBucket],
        intraday_credit_used: float,
        margin_loan: float,
        max_margin_loan: float,
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        from_date: str | None,
        to_date: str,
        trade_dates: Sequence[str],
        market_data,
        margin_interest_daily_rate: float,
        short_borrow_daily_rate: float,
    ) -> tuple[float, tuple[PendingCashBucket, ...], float, float, dict[str, tuple[PositionLot, ...]]]:
        if from_date is None or from_date == to_date:
            free_cash, pending_proceeds, margin_loan = settle_pending_cash_with_margin(
                settled_cash=free_cash,
                buckets=pending_proceeds,
                margin_loan=margin_loan,
                trade_date=to_date,
            )
            return free_cash, pending_proceeds, float(intraday_credit_used), margin_loan, dict(open_short_lots)

        transition_dates = _trade_dates_after(
            trade_dates=trade_dates,
            start_date=from_date,
            end_date=to_date,
        )
        next_free_cash = float(free_cash)
        next_pending = tuple(pending_proceeds)
        next_intraday_credit_used = float(intraday_credit_used)
        next_margin_loan = float(margin_loan)
        next_open_short_lots = dict(open_short_lots)

        next_free_cash, next_pending, next_intraday_credit_used, next_margin_loan = close_intraday_credit_day(
            settled_cash=next_free_cash,
            buckets=next_pending,
            intraday_credit_used=next_intraday_credit_used,
            margin_loan=next_margin_loan,
            max_margin_loan=max_margin_loan,
        )
        next_margin_loan, _ = accrue_margin_interest(
            margin_loan=next_margin_loan,
            daily_interest_rate=margin_interest_daily_rate,
        )
        next_free_cash, next_margin_loan, next_open_short_lots = self._accrue_short_borrow_fee_for_date(
            free_cash=next_free_cash,
            margin_loan=next_margin_loan,
            open_short_lots=next_open_short_lots,
            trade_date=from_date,
            market_data=market_data,
            short_borrow_daily_rate=short_borrow_daily_rate,
        )

        for trade_date in transition_dates[:-1]:
            next_free_cash, next_pending, next_margin_loan = settle_pending_cash_with_margin(
                settled_cash=next_free_cash,
                buckets=next_pending,
                margin_loan=next_margin_loan,
                trade_date=trade_date,
            )
            next_margin_loan, _ = accrue_margin_interest(
                margin_loan=next_margin_loan,
                daily_interest_rate=margin_interest_daily_rate,
            )
            next_free_cash, next_margin_loan, next_open_short_lots = self._accrue_short_borrow_fee_for_date(
                free_cash=next_free_cash,
                margin_loan=next_margin_loan,
                open_short_lots=next_open_short_lots,
                trade_date=trade_date,
                market_data=market_data,
                short_borrow_daily_rate=short_borrow_daily_rate,
            )

        next_free_cash, next_pending, next_margin_loan = settle_pending_cash_with_margin(
            settled_cash=next_free_cash,
            buckets=next_pending,
            margin_loan=next_margin_loan,
            trade_date=to_date,
        )
        return next_free_cash, next_pending, 0.0, next_margin_loan, next_open_short_lots

    def _accrue_short_borrow_fee_for_date(
        self,
        *,
        free_cash: float,
        margin_loan: float,
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        trade_date: str,
        market_data,
        short_borrow_daily_rate: float,
    ) -> tuple[float, float, dict[str, tuple[PositionLot, ...]]]:
        if not open_short_lots:
            return float(free_cash), float(margin_loan), dict(open_short_lots)

        next_open_short_lots = dict(open_short_lots)
        total_fee = 0.0
        for symbol in sorted(next_open_short_lots, key=str.casefold):
            updated_lots, borrow_fee = accrue_short_borrow_costs(
                open_lots=next_open_short_lots[symbol],
                trade_date=trade_date,
                market_data=market_data,
                valuation=self.borrow_valuation,
                daily_borrow_rate=short_borrow_daily_rate,
            )
            next_open_short_lots[symbol] = updated_lots
            total_fee += borrow_fee
        next_free_cash, next_margin_loan = apply_short_borrow_fee(
            fee=total_fee,
            free_cash=free_cash,
            margin_loan=margin_loan,
        )
        return float(next_free_cash), float(next_margin_loan), next_open_short_lots


__all__ = [
    "LongShortBorrowLocateMixin",
    "_effective_short_borrow_daily_rate",
    "_short_position_quantity",
]
