"""Long-short maintenance margin and forced closeout helpers for Engine V2 execution."""
from __future__ import annotations

from dataclasses import replace
from typing import Sequence

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import PendingCashBucket, pending_cash_total
from engine_v2.domain.enums import ExecutionSide, OrderType, TimeInForce
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot
from engine_v2.domain.rejections import OrderRejection

from .borrow import total_covering_power
from .fill_model import build_fill
from .long_short_borrow_locate import _short_position_quantity
from .margin import (
    maintenance_margin_excess,
    maintenance_margin_excess_threshold,
    maintenance_margin_is_satisfied,
    maintenance_margin_requirement,
    remaining_intraday_credit_headroom,
    remaining_margin_headroom,
    total_buying_power,
)
from .cash_margin_closeout import _ForcedLiquidationCandidate


class LongShortMaintenanceCloseoutMixin:
    """Shared long-short maintenance margin and forced closeout helpers."""

    def _apply_forced_maintenance_liquidations_for_date(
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
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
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
        if (
            long_maintenance_margin_ratio <= 0
            and short_maintenance_margin_ratio <= 0
        ) or (not open_long_positions and not open_short_lots):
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

        while next_open_long_positions or next_open_short_lots:
            maintenance_requirement_before, maintenance_excess_before = self._maintenance_margin_state(
                cash_balance=next_free_cash + next_held_short_proceeds,
                pending_proceeds=next_pending,
                margin_loan=next_margin_loan,
                open_long_positions=next_open_long_positions,
                open_short_positions=self._short_positions_by_symbol(next_open_short_lots),
                trade_date=trade_date,
                market_data=market_data,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            )
            maintenance_target_excess_before = maintenance_margin_excess_threshold(
                maintenance_requirement=maintenance_requirement_before,
                buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            if maintenance_margin_is_satisfied(
                maintenance_excess_value=maintenance_excess_before,
                maintenance_requirement=maintenance_requirement_before,
                buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                break
            closeout_trigger_kind = self._maintenance_closeout_trigger_kind(
                maintenance_excess=maintenance_excess_before,
                maintenance_target_excess=maintenance_target_excess_before,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            closeout_target_shortfall_before = self._closeout_target_shortfall(
                maintenance_excess=maintenance_excess_before,
                maintenance_target_excess=maintenance_target_excess_before,
            )

            liquidation_executed = False
            unresolved_rejection = None
            buying_power_before = total_buying_power(
                settled_cash=next_free_cash,
                buckets=next_pending,
                intraday_credit_used=next_intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=next_margin_loan,
                max_margin_loan=max_margin_loan,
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

            for candidate in self._forced_liquidation_candidates(
                trade_date=trade_date,
                market_data=market_data,
                open_long_positions=next_open_long_positions,
                open_short_lots=next_open_short_lots,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            ):
                side = candidate.side
                symbol = candidate.symbol
                position_quantity = float(candidate.quantity)
                bar = self._lookup_bar_on_date(symbol=symbol, trade_date=trade_date, market_data=market_data)
                liquidity_key = self._liquidity_key(
                    symbol=symbol,
                    trade_date=trade_date,
                    side=side,
                    bar=bar,
                )
                remaining_liquidity_before = next_remaining_liquidity.get(
                    liquidity_key,
                    self._bar_liquidity_capacity(side=side, bar=bar),
                )
                max_liquidity_qty = self._max_liquidity_quantity(
                    side=side,
                    bar=bar,
                    requested_quantity=position_quantity,
                    remaining_liquidity=remaining_liquidity_before,
                )
                liquidation_order = Order(
                    order_id=f"forced-maintenance:{trade_date}:{symbol}:{side.value}:{len(generated_fills) + 1}",
                    trade_date=trade_date,
                    symbol=symbol,
                    side=side,
                    quantity=position_quantity,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="forced_maintenance_liquidation",
                    metadata={
                        "system_generated": True,
                        "forced_closeout": True,
                        "forced_liquidation": True,
                        "closeout_reason": "maintenance_margin_call",
                        "closeout_trigger_kind": closeout_trigger_kind,
                        "liquidation_reason": "maintenance_margin_call",
                    },
                )
                max_cash_qty = (
                    self._max_affordable_quantity_from_depth(
                        side=side,
                        symbol=symbol,
                        bar=bar,
                        remaining_liquidity=remaining_liquidity_before,
                        buying_power=covering_power_before,
                    )
                    if side is ExecutionSide.BUY_TO_COVER
                    else position_quantity
                )
                required_closeout_quantity = self._required_maintenance_closeout_quantity(
                    order=liquidation_order,
                    execution_date=trade_date,
                    market_data=market_data,
                    bar=bar,
                    remaining_liquidity=remaining_liquidity_before,
                    upper_bound=position_quantity,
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
                    long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                    short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                    house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                )
                liquidation_order = replace(liquidation_order, quantity=float(required_closeout_quantity))
                extra_metadata = {
                    "position_quantity_before": float(next_open_long_positions.get(symbol, 0.0)),
                    "short_position_quantity_before": float(_short_position_quantity(next_open_short_lots.get(symbol, ()))),
                    "liquidity_pool": self._liquidity_pool_name(side=side, bar=bar),
                    "closeout_trigger_kind": closeout_trigger_kind,
                    "closeout_target_shortfall_before": closeout_target_shortfall_before,
                    "closeout_candidate_rank": int(candidate.candidate_rank),
                    "closeout_candidate_count": int(candidate.candidate_count),
                    "closeout_maintenance_burden_before": float(candidate.maintenance_burden),
                }
                blocking_reason_code = self.tradability_guard.rejection_reason(side=side, bar=bar)
                if blocking_reason_code:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=liquidation_order,
                            reason_code="forced_closeout_untradable",
                            message=(
                                "Forced maintenance closeout remained unresolved because the selected "
                                "position was not tradable on the current bar."
                            ),
                            closeout_reason="maintenance_margin_call",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            blocking_reason_code=blocking_reason_code,
                            maintenance_requirement=maintenance_requirement_before,
                            maintenance_excess=maintenance_excess_before,
                            maintenance_target_excess=maintenance_target_excess_before,
                            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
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
                            buying_power=buying_power_before,
                            covering_power=covering_power_before,
                            extra_metadata=extra_metadata,
                        )
                    continue
                if max_liquidity_qty <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=liquidation_order,
                            reason_code="forced_closeout_insufficient_liquidity",
                            message=(
                                "Forced maintenance closeout remained unresolved because bar liquidity "
                                "could not satisfy the minimum executable lot."
                            ),
                            closeout_reason="maintenance_margin_call",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            maintenance_requirement=maintenance_requirement_before,
                            maintenance_excess=maintenance_excess_before,
                            maintenance_target_excess=maintenance_target_excess_before,
                            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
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
                            buying_power=buying_power_before,
                            covering_power=covering_power_before,
                            extra_metadata=extra_metadata,
                        )
                    continue
                if side is ExecutionSide.BUY_TO_COVER and max_cash_qty <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=liquidation_order,
                            reason_code="forced_closeout_insufficient_cash",
                            message=(
                                "Forced maintenance closeout remained unresolved because covering power "
                                "could not fund the minimum executable lot."
                            ),
                            closeout_reason="maintenance_margin_call",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            maintenance_requirement=maintenance_requirement_before,
                            maintenance_excess=maintenance_excess_before,
                            maintenance_target_excess=maintenance_target_excess_before,
                            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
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
                            buying_power=buying_power_before,
                            covering_power=covering_power_before,
                            extra_metadata=extra_metadata,
                        )
                    continue

                liquidation_quantity = self._required_closeout_execution_quantity(
                    required_quantity=required_closeout_quantity,
                    max_executable_quantity=min(max_liquidity_qty, max_cash_qty),
                )
                if liquidation_quantity <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=liquidation_order,
                            reason_code="forced_closeout_unresolved",
                            message=(
                                "Forced maintenance closeout remained unresolved after evaluating the "
                                "currently executable quantity."
                            ),
                            closeout_reason="maintenance_margin_call",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            maintenance_requirement=maintenance_requirement_before,
                            maintenance_excess=maintenance_excess_before,
                            maintenance_target_excess=maintenance_target_excess_before,
                            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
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
                            buying_power=buying_power_before,
                            covering_power=covering_power_before,
                            extra_metadata=extra_metadata,
                        )
                    continue

                priced_execution = self._price_execution_from_depth(
                    symbol=symbol,
                    side=side,
                    bar=bar,
                    requested_quantity=liquidation_quantity,
                    remaining_liquidity=remaining_liquidity_before,
                )
                fill_price = priced_execution.average_fill_price
                gross_amount = priced_execution.gross_amount
                fees = priced_execution.fees
                taxes = priced_execution.taxes
                slippage = priced_execution.slippage
                requested_closeout_quantity = float(max(liquidation_order.quantity, liquidation_quantity))
                fill_metadata = {
                    "requested_quantity": requested_closeout_quantity,
                    "filled_quantity": liquidation_quantity,
                    "unfilled_quantity": float(max(0.0, requested_closeout_quantity - liquidation_quantity)),
                    "partial_fill": bool(liquidation_quantity + 1e-9 < requested_closeout_quantity),
                    "reference_open": priced_execution.reference_price,
                    "execution_timing": "forced_maintenance_liquidation",
                    "system_generated": True,
                    "forced_closeout": True,
                    "forced_liquidation": True,
                    "closeout_reason": "maintenance_margin_call",
                    "closeout_trigger_kind": closeout_trigger_kind,
                    "liquidation_reason": "maintenance_margin_call",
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
                    "buying_power_before": buying_power_before,
                    "covering_power_before": covering_power_before,
                    "maintenance_margin_requirement_before": maintenance_requirement_before,
                    "maintenance_margin_excess_before": maintenance_excess_before,
                    "maintenance_margin_target_excess_before": maintenance_target_excess_before,
                    "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
                    "bar_liquidity_before": (
                        None if remaining_liquidity_before == float("inf") else float(remaining_liquidity_before)
                    ),
                    "liquidity_pool": self._liquidity_pool_name(side=side, bar=bar),
                    "closeout_target_shortfall_before": closeout_target_shortfall_before,
                    "closeout_candidate_rank": int(candidate.candidate_rank),
                    "closeout_candidate_count": int(candidate.candidate_count),
                    "closeout_maintenance_burden_before": float(candidate.maintenance_burden),
                    "borrow_capacity_before": None,
                    "position_quantity_before": float(next_open_long_positions.get(symbol, 0.0)),
                    "short_position_quantity_before": float(_short_position_quantity(next_open_short_lots.get(symbol, ()))),
                    "closeout_target_quantity_before": required_closeout_quantity,
                    "closeout_executable_quantity_before": float(min(max_liquidity_qty, max_cash_qty)),
                    "closeout_liquidity_gap_before": float(max(0.0, required_closeout_quantity - max_liquidity_qty)),
                    "closeout_cash_gap_before": (
                        float(max(0.0, required_closeout_quantity - max_cash_qty))
                        if side is ExecutionSide.BUY_TO_COVER
                        else 0.0
                    ),
                    "depth_levels_consumed": priced_execution.consumed_levels,
                    "depth_level_count_consumed": int(len(priced_execution.consumed_levels)),
                    "source": "forced_maintenance_liquidation",
                }
                provisional_fill = build_fill(
                    order=liquidation_order,
                    quantity=liquidation_quantity,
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
                    consumed_quantity=liquidation_quantity,
                )
                next_remaining_liquidity[liquidity_key] = remaining_liquidity_after
                maintenance_requirement_after, maintenance_excess_after = self._maintenance_margin_state(
                    cash_balance=next_free_cash + next_held_short_proceeds,
                    pending_proceeds=next_pending,
                    margin_loan=next_margin_loan,
                    open_long_positions=next_open_long_positions,
                    open_short_positions=self._short_positions_by_symbol(next_open_short_lots),
                    trade_date=trade_date,
                    market_data=market_data,
                    long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                    short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                )
                maintenance_target_excess_after = maintenance_margin_excess_threshold(
                    maintenance_requirement=maintenance_requirement_after,
                    buffer_ratio=house_maintenance_margin_buffer_ratio,
                )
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
                fill_metadata["buying_power_after"] = total_buying_power(
                    settled_cash=next_free_cash,
                    buckets=next_pending,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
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
                fill_metadata["maintenance_margin_requirement_after"] = maintenance_requirement_after
                fill_metadata["maintenance_margin_excess_after"] = maintenance_excess_after
                fill_metadata["maintenance_margin_target_excess_after"] = maintenance_target_excess_after
                fill_metadata["bar_liquidity_after"] = (
                    None if remaining_liquidity_after == float("inf") else float(remaining_liquidity_after)
                )
                fill_metadata["borrow_capacity_after"] = None
                fill_metadata["position_quantity_after"] = float(next_open_long_positions.get(symbol, 0.0))
                fill_metadata["short_position_quantity_after"] = float(
                    _short_position_quantity(next_open_short_lots.get(symbol, ()))
                )
                fill_metadata["closeout_remaining_quantity_after"] = max(
                    0.0,
                    float(required_closeout_quantity - liquidation_quantity),
                )
                fill_metadata["closeout_status_after"] = (
                    "resolved"
                    if maintenance_margin_is_satisfied(
                        maintenance_excess_value=maintenance_excess_after,
                        maintenance_requirement=maintenance_requirement_after,
                        buffer_ratio=house_maintenance_margin_buffer_ratio,
                    )
                    else "partial"
                )
                generated_fills.append(
                    build_fill(
                        order=liquidation_order,
                        quantity=liquidation_quantity,
                        fill_date=trade_date,
                        fill_price=fill_price,
                        gross_amount=gross_amount,
                        fees=fees,
                        slippage=slippage,
                        taxes=taxes,
                        metadata=fill_metadata,
                    )
                )
                liquidation_executed = True
                break

            if not liquidation_executed:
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

    def _forced_liquidation_candidates(
        self,
        *,
        trade_date: str,
        market_data,
        open_long_positions: dict[str, float],
        open_short_lots: dict[str, tuple[PositionLot, ...]],
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
    ) -> tuple[_ForcedLiquidationCandidate, ...]:
        candidates: list[tuple[float, int, str, ExecutionSide, float]] = []
        if long_maintenance_margin_ratio > 0:
            for symbol in sorted(open_long_positions, key=str.casefold):
                quantity = float(open_long_positions[symbol])
                if quantity <= 0:
                    continue
                reference_price = self._margin_reference_price(
                    symbol=symbol,
                    trade_date=trade_date,
                    market_data=market_data,
                )
                burden = float(quantity * reference_price * long_maintenance_margin_ratio)
                candidates.append((-burden, 1, symbol, ExecutionSide.SELL, quantity))
        if short_maintenance_margin_ratio > 0:
            for symbol in sorted(open_short_lots, key=str.casefold):
                quantity = float(_short_position_quantity(open_short_lots[symbol]))
                if quantity <= 0:
                    continue
                reference_price = self._margin_reference_price(
                    symbol=symbol,
                    trade_date=trade_date,
                    market_data=market_data,
                )
                burden = float(quantity * reference_price * short_maintenance_margin_ratio)
                candidates.append((-burden, 0, symbol, ExecutionSide.BUY_TO_COVER, quantity))
        ordered = sorted(candidates, key=lambda item: (item[0], item[1], item[2]))
        candidate_count = len(ordered)
        return tuple(
            _ForcedLiquidationCandidate(
                side=side,
                symbol=symbol,
                quantity=float(quantity),
                maintenance_burden=float(-burden),
                candidate_rank=index,
                candidate_count=candidate_count,
            )
            for index, (burden, _, symbol, side, quantity) in enumerate(ordered, start=1)
        )

    def _minimum_liquidation_quantity(
        self,
        *,
        order: Order,
        execution_date: str,
        market_data,
        bar: dict[str, object] | None = None,
        remaining_liquidity: float | None = None,
        upper_bound: float,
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
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
    ) -> float:
        normalized_upper_bound = self._normalize_fill_quantity(upper_bound)
        if normalized_upper_bound <= 0:
            return 0.0
        if not self._passes_maintenance_check_for_quantity(
            order=order,
            execution_date=execution_date,
            quantity=normalized_upper_bound,
            market_data=market_data,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            free_cash=free_cash,
            held_short_proceeds=held_short_proceeds,
            pending_proceeds=pending_proceeds,
            open_long_positions=open_long_positions,
            open_short_lots=open_short_lots,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
        ):
            return float(normalized_upper_bound)

        low = 1
        high = int(normalized_upper_bound // self.lot_size)
        best = high
        while low <= high:
            mid = (low + high) // 2
            candidate = float(mid * self.lot_size)
            if self._passes_maintenance_check_for_quantity(
                order=order,
                execution_date=execution_date,
                quantity=candidate,
                market_data=market_data,
                bar=bar,
                remaining_liquidity=remaining_liquidity,
                free_cash=free_cash,
                held_short_proceeds=held_short_proceeds,
                pending_proceeds=pending_proceeds,
                open_long_positions=open_long_positions,
                open_short_lots=open_short_lots,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                best = mid
                high = mid - 1
            else:
                low = mid + 1
        return float(best * self.lot_size)

    def _max_maintenance_quantity(
        self,
        *,
        order: Order,
        execution_date: str,
        market_data,
        bar: dict[str, object] | None = None,
        remaining_liquidity: float | None = None,
        upper_bound: float,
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
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
    ) -> float:
        normalized_upper_bound = self._normalize_fill_quantity(upper_bound)
        if order.side not in {ExecutionSide.BUY, ExecutionSide.SHORT_SELL}:
            return float(order.quantity)
        if (
            (order.side is ExecutionSide.BUY and long_maintenance_margin_ratio <= 0)
            or (order.side is ExecutionSide.SHORT_SELL and short_maintenance_margin_ratio <= 0)
            or normalized_upper_bound <= 0
        ):
            return float(order.quantity)
        if self._passes_maintenance_check_for_quantity(
            order=order,
            execution_date=execution_date,
            quantity=normalized_upper_bound,
            market_data=market_data,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            free_cash=free_cash,
            held_short_proceeds=held_short_proceeds,
            pending_proceeds=pending_proceeds,
            open_long_positions=open_long_positions,
            open_short_lots=open_short_lots,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
        ):
            return float(order.quantity)

        low = 0
        high = int(normalized_upper_bound // self.lot_size)
        best = 0
        while low <= high:
            mid = (low + high) // 2
            candidate = float(mid * self.lot_size)
            if self._passes_maintenance_check_for_quantity(
                order=order,
                execution_date=execution_date,
                quantity=candidate,
                market_data=market_data,
                bar=bar,
                remaining_liquidity=remaining_liquidity,
                free_cash=free_cash,
                held_short_proceeds=held_short_proceeds,
                pending_proceeds=pending_proceeds,
                open_long_positions=open_long_positions,
                open_short_lots=open_short_lots,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                best = mid
                low = mid + 1
            else:
                high = mid - 1
        return float(best * self.lot_size)

    def _required_maintenance_closeout_quantity(
        self,
        *,
        order: Order,
        execution_date: str,
        market_data,
        bar: dict[str, object] | None = None,
        remaining_liquidity: float | None = None,
        upper_bound: float,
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
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
    ) -> float:
        if upper_bound <= 0:
            return 0.0
        if not self._passes_maintenance_check_for_quantity(
            order=order,
            execution_date=execution_date,
            quantity=float(upper_bound),
            market_data=market_data,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            free_cash=free_cash,
            held_short_proceeds=held_short_proceeds,
            pending_proceeds=pending_proceeds,
            open_long_positions=open_long_positions,
            open_short_lots=open_short_lots,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
        ):
            return float(upper_bound)

        low = 0.0
        high = float(upper_bound)
        for _ in range(40):
            candidate = (low + high) / 2.0
            if self._passes_maintenance_check_for_quantity(
                order=order,
                execution_date=execution_date,
                quantity=candidate,
                market_data=market_data,
                bar=bar,
                remaining_liquidity=remaining_liquidity,
                free_cash=free_cash,
                held_short_proceeds=held_short_proceeds,
                pending_proceeds=pending_proceeds,
                open_long_positions=open_long_positions,
                open_short_lots=open_short_lots,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                high = candidate
            else:
                low = candidate
        return float(high)

    def _passes_maintenance_check_for_quantity(
        self,
        *,
        order: Order,
        execution_date: str,
        quantity: float,
        market_data,
        bar: dict[str, object] | None = None,
        remaining_liquidity: float | None = None,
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
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
    ) -> bool:
        if quantity <= 0:
            return True
        try:
            (
                next_free_cash,
                next_held_short_proceeds,
                next_pending_proceeds,
                next_open_long_positions,
                next_open_short_lots,
                _,
                next_margin_loan,
            ) = self._preview_state_after_fill(
                order=order,
                execution_date=execution_date,
                quantity=quantity,
                market_data=market_data,
                bar=bar,
                remaining_liquidity=remaining_liquidity,
                free_cash=free_cash,
                held_short_proceeds=held_short_proceeds,
                pending_proceeds=pending_proceeds,
                open_long_positions=open_long_positions,
                open_short_lots=open_short_lots,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
            )
            maintenance_requirement_after, maintenance_excess_after = self._maintenance_margin_state(
                cash_balance=next_free_cash + next_held_short_proceeds,
                pending_proceeds=next_pending_proceeds,
                margin_loan=next_margin_loan,
                open_long_positions=next_open_long_positions,
                open_short_positions=self._short_positions_by_symbol(next_open_short_lots),
                trade_date=execution_date,
                market_data=market_data,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=short_maintenance_margin_ratio,
            )
        except InvalidEngineRequestError:
            return False
        return maintenance_margin_is_satisfied(
            maintenance_excess_value=maintenance_excess_after,
            maintenance_requirement=maintenance_requirement_after,
            buffer_ratio=house_maintenance_margin_buffer_ratio,
        )

    def _preview_state_after_fill(
        self,
        *,
        order: Order,
        execution_date: str,
        quantity: float,
        market_data,
        bar: dict[str, object] | None = None,
        remaining_liquidity: float | None = None,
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
        execution_bar = (
            bar
            if bar is not None
            else self._lookup_bar_on_date(symbol=order.symbol, trade_date=execution_date, market_data=market_data)
        )
        priced_execution = self._price_execution_from_depth(
            symbol=order.symbol,
            side=order.side,
            bar=execution_bar,
            requested_quantity=quantity,
            remaining_liquidity=remaining_liquidity,
            limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
            enforce_lot_size=False,
        )
        preview_fill = build_fill(
            order=order,
            quantity=quantity,
            fill_date=execution_date,
            fill_price=priced_execution.average_fill_price,
            gross_amount=priced_execution.gross_amount,
            fees=priced_execution.fees,
            slippage=0.0,
            taxes=priced_execution.taxes,
            metadata={"source": "maintenance_preview"},
        )
        return self._apply_fill_to_state(
            fill=preview_fill,
            free_cash=free_cash,
            held_short_proceeds=held_short_proceeds,
            pending_proceeds=pending_proceeds,
            open_long_positions=open_long_positions,
            open_short_lots=open_short_lots,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
        )

    def _maintenance_margin_state(
        self,
        *,
        cash_balance: float,
        pending_proceeds: Sequence[PendingCashBucket],
        margin_loan: float,
        open_long_positions: dict[str, float],
        open_short_positions: dict[str, float],
        trade_date: str,
        market_data,
        long_maintenance_margin_ratio: float,
        short_maintenance_margin_ratio: float,
    ) -> tuple[float, float]:
        market_value_long = self._position_market_value(
            positions=open_long_positions,
            trade_date=trade_date,
            market_data=market_data,
        )
        market_value_short = self._position_market_value(
            positions=open_short_positions,
            trade_date=trade_date,
            market_data=market_data,
        )
        equity = float(cash_balance + pending_cash_total(pending_proceeds) + market_value_long - market_value_short - margin_loan)
        requirement = maintenance_margin_requirement(
            market_value_long=market_value_long,
            market_value_short=market_value_short,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            short_maintenance_margin_ratio=short_maintenance_margin_ratio,
        )
        return requirement, maintenance_margin_excess(
            equity=equity,
            maintenance_requirement=requirement,
        )

    def _short_positions_by_symbol(
        self,
        open_short_lots: dict[str, tuple[PositionLot, ...]],
    ) -> dict[str, float]:
        return {
            symbol: _short_position_quantity(open_short_lots[symbol])
            for symbol in sorted(open_short_lots, key=str.casefold)
            if _short_position_quantity(open_short_lots[symbol]) > 0
        }


__all__ = ["LongShortMaintenanceCloseoutMixin"]
