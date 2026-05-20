"""Cash settlement, margin, and closeout helpers for Engine V2 execution simulators."""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Sequence

import pandas as pd

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import (
    PendingCashBucket,
    add_pending_cash,
    pending_cash_total,
)
from engine_v2.domain.enums import ExecutionSide, OrderType, TimeInForce
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection

from .fill_model import build_fill
from .margin import (
    accrue_margin_interest,
    apply_released_cash_with_credit_and_margin,
    close_intraday_credit_day,
    maintenance_margin_excess,
    maintenance_margin_excess_threshold,
    maintenance_margin_is_satisfied,
    maintenance_margin_requirement,
    remaining_intraday_credit_headroom,
    remaining_margin_headroom,
    resolve_house_maintenance_margin_buffer_ratio,
    resolve_intraday_credit_limit,
    resolve_long_maintenance_margin_ratio,
    resolve_margin_buffer_ratio,
    resolve_margin_interest_daily_rate,
    resolve_max_margin_loan,
    resolve_short_maintenance_margin_ratio,
    settle_pending_cash_with_margin,
    spend_cash_with_credit_and_margin,
    total_buying_power,
)
from .rejections import build_execution_rejection


@dataclass(frozen=True, slots=True)
class _ForcedLiquidationCandidate:
    side: ExecutionSide
    symbol: str
    quantity: float
    maintenance_burden: float
    candidate_rank: int
    candidate_count: int


def _resolve_cash_settlement_date(
    *,
    trade_date: str,
    trade_dates: Sequence[str],
    settlement_lag: int,
) -> str | None:
    if settlement_lag <= 0:
        return trade_date
    if trade_date not in trade_dates:
        return None
    current_index = trade_dates.index(trade_date)
    release_index = current_index + settlement_lag
    if release_index >= len(trade_dates):
        return None
    return trade_dates[release_index]


def _trade_dates_after(
    *,
    trade_dates: Sequence[str],
    start_date: str,
    end_date: str,
) -> tuple[str, ...]:
    if start_date == end_date:
        return ()
    try:
        start_index = list(trade_dates).index(start_date)
        end_index = list(trade_dates).index(end_date)
    except ValueError as exc:
        raise InvalidEngineRequestError("Execution date was not present in the trading calendar.") from exc
    if end_index < start_index:
        raise InvalidEngineRequestError("Execution dates must be monotonic.")
    return tuple(trade_dates[start_index + 1:end_index + 1])


class LongOnlyCashMarginCloseoutMixin:
    """Shared long-only cash, margin, and maintenance closeout helpers."""

    def _forced_liquidation_candidates(
        self,
        *,
        trade_date: str,
        market_data,
        open_positions: dict[str, float],
        long_maintenance_margin_ratio: float,
    ) -> tuple[_ForcedLiquidationCandidate, ...]:
        candidates: list[tuple[float, str, float]] = []
        for symbol in sorted(open_positions, key=str.casefold):
            quantity = float(open_positions[symbol])
            if quantity <= 0:
                continue
            reference_price = self._margin_reference_price(
                symbol=symbol,
                trade_date=trade_date,
                market_data=market_data,
            )
            maintenance_burden = float(quantity * reference_price * long_maintenance_margin_ratio)
            candidates.append((-maintenance_burden, symbol, quantity))
        ordered = sorted(candidates, key=lambda item: (item[0], item[1]))
        candidate_count = len(ordered)
        return tuple(
            _ForcedLiquidationCandidate(
                side=ExecutionSide.SELL,
                symbol=symbol,
                quantity=float(quantity),
                maintenance_burden=float(-burden),
                candidate_rank=index,
                candidate_count=candidate_count,
            )
            for index, (burden, symbol, quantity) in enumerate(ordered, start=1)
        )

    def _required_closeout_execution_quantity(
        self,
        *,
        required_quantity: float,
        max_executable_quantity: float,
    ) -> float:
        normalized_max_executable = self._normalize_fill_quantity(max_executable_quantity)
        if normalized_max_executable <= 0 or required_quantity <= 0:
            return 0.0
        if float(required_quantity) + 1e-9 < float(self.lot_size):
            return 0.0
        desired_lots = max(1, int(math.ceil(float(required_quantity) / float(self.lot_size) - 1e-12)))
        desired_quantity = float(desired_lots * self.lot_size)
        return min(desired_quantity, normalized_max_executable)

    def _apply_fill_to_state(
        self,
        *,
        side: ExecutionSide,
        symbol: str,
        execution_date: str,
        fill_quantity: float,
        gross_amount: float,
        fees: float,
        taxes: float,
        settled_cash: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_positions: dict[str, float],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
    ) -> tuple[float, tuple[PendingCashBucket, ...], dict[str, float], float, float]:
        next_positions = dict(open_positions)
        if side is ExecutionSide.BUY:
            settled_cash, pending_proceeds, intraday_credit_used, margin_loan = spend_cash_with_credit_and_margin(
                amount=float(gross_amount + fees + taxes),
                settled_cash=settled_cash,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
            )
            next_positions[symbol] = next_positions.get(symbol, 0.0) + float(fill_quantity)
            return float(settled_cash), pending_proceeds, next_positions, float(intraday_credit_used), float(margin_loan)

        release_date = _resolve_cash_settlement_date(
            trade_date=execution_date,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
        )
        if release_date is None:
            pending_proceeds = add_pending_cash(
                amount=float(gross_amount - fees - taxes),
                release_date="9999-12-31",
                buckets=pending_proceeds,
            )
        elif release_date <= execution_date:
            settled_cash, intraday_credit_used, margin_loan = apply_released_cash_with_credit_and_margin(
                amount=float(gross_amount - fees - taxes),
                settled_cash=settled_cash,
                intraday_credit_used=intraday_credit_used,
                margin_loan=margin_loan,
            )
        else:
            pending_proceeds = add_pending_cash(
                amount=float(gross_amount - fees - taxes),
                release_date=release_date,
                buckets=pending_proceeds,
            )
        remaining_qty = max(0.0, next_positions.get(symbol, 0.0) - float(fill_quantity))
        if remaining_qty > 0:
            next_positions[symbol] = remaining_qty
        else:
            next_positions.pop(symbol, None)
        return float(settled_cash), pending_proceeds, next_positions, float(intraday_credit_used), float(margin_loan)

    def _apply_forced_maintenance_liquidations_for_date(
        self,
        *,
        trade_date: str,
        market_data,
        settled_cash: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_positions: dict[str, float],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        long_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
        remaining_liquidity_by_bar: dict[tuple[str, str, str], float],
    ) -> tuple[
        float,
        tuple[PendingCashBucket, ...],
        dict[str, float],
        float,
        float,
        tuple[Fill, ...],
        tuple[OrderRejection, ...],
        dict[tuple[str, str, str], float],
    ]:
        if long_maintenance_margin_ratio <= 0 or not open_positions:
            return (
                float(settled_cash),
                tuple(pending_proceeds),
                dict(open_positions),
                float(intraday_credit_used),
                float(margin_loan),
                (),
                (),
                dict(remaining_liquidity_by_bar),
            )

        next_settled_cash = float(settled_cash)
        next_pending = tuple(pending_proceeds)
        next_positions = dict(open_positions)
        next_intraday_credit_used = float(intraday_credit_used)
        next_margin_loan = float(margin_loan)
        next_remaining_liquidity = dict(remaining_liquidity_by_bar)
        generated_fills: list[Fill] = []
        generated_rejections = []

        while next_positions:
            maintenance_requirement_before, maintenance_excess_before = self._maintenance_margin_state(
                cash_balance=next_settled_cash,
                pending_proceeds=next_pending,
                margin_loan=next_margin_loan,
                open_long_positions=next_positions,
                open_short_positions={},
                trade_date=trade_date,
                market_data=market_data,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=0.0,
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
            for candidate in self._forced_liquidation_candidates(
                trade_date=trade_date,
                market_data=market_data,
                open_positions=next_positions,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            ):
                symbol = candidate.symbol
                position_quantity = float(candidate.quantity)
                if position_quantity <= 0:
                    continue
                bar = self._lookup_bar_on_date(symbol=symbol, trade_date=trade_date, market_data=market_data)
                liquidity_key = self._liquidity_key(
                    symbol=symbol,
                    trade_date=trade_date,
                    side=ExecutionSide.SELL,
                    bar=bar,
                )
                remaining_liquidity_before = next_remaining_liquidity.get(
                    liquidity_key,
                    self._bar_liquidity_capacity(side=ExecutionSide.SELL, bar=bar),
                )
                max_liquidity_qty = self._max_liquidity_quantity(
                    side=ExecutionSide.SELL,
                    bar=bar,
                    requested_quantity=position_quantity,
                    remaining_liquidity=remaining_liquidity_before,
                )
                liquidation_order = Order(
                    order_id=f"forced-maintenance:{trade_date}:{symbol}:sell:{len(generated_fills) + 1}",
                    trade_date=trade_date,
                    symbol=symbol,
                    side=ExecutionSide.SELL,
                    quantity=position_quantity,
                    order_type=OrderType.MARKET,
                    tif=TimeInForce.DAY,
                    reason="forced_maintenance_liquidation",
                    metadata={
                        "system_generated": True,
                        "forced_liquidation": True,
                        "closeout_reason": "maintenance_margin_call",
                        "closeout_trigger_kind": closeout_trigger_kind,
                        "liquidation_reason": "maintenance_margin_call",
                    },
                )
                required_closeout_quantity = self._required_maintenance_closeout_quantity(
                    order=liquidation_order,
                    execution_date=trade_date,
                    market_data=market_data,
                    bar=bar,
                    remaining_liquidity=remaining_liquidity_before,
                    upper_bound=position_quantity,
                    settled_cash=next_settled_cash,
                    pending_proceeds=next_pending,
                    open_positions=next_positions,
                    intraday_credit_used=next_intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=next_margin_loan,
                    max_margin_loan=max_margin_loan,
                    trade_dates=trade_dates,
                    settlement_lag=settlement_lag,
                    long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                    house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                )
                liquidation_order = replace(liquidation_order, quantity=float(required_closeout_quantity))
                blocking_reason_code = self.tradability_guard.rejection_reason(side=ExecutionSide.SELL, bar=bar)
                if blocking_reason_code:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=liquidation_order,
                            reason_code="forced_closeout_untradable",
                            message=(
                                "Forced maintenance closeout remained unresolved because the position "
                                "was not tradable on the current bar."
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
                            available_cash=next_settled_cash,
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
                            buying_power=total_buying_power(
                                settled_cash=next_settled_cash,
                                buckets=next_pending,
                                intraday_credit_used=next_intraday_credit_used,
                                intraday_credit_limit=intraday_credit_limit,
                                margin_loan=next_margin_loan,
                                max_margin_loan=max_margin_loan,
                            ),
                            extra_metadata={
                                "position_quantity_before": position_quantity,
                                "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.SELL, bar=bar),
                                "closeout_trigger_kind": closeout_trigger_kind,
                                "closeout_target_shortfall_before": closeout_target_shortfall_before,
                                "closeout_candidate_rank": int(candidate.candidate_rank),
                                "closeout_candidate_count": int(candidate.candidate_count),
                                "closeout_maintenance_burden_before": float(candidate.maintenance_burden),
                            },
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
                            available_cash=next_settled_cash,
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
                            buying_power=total_buying_power(
                                settled_cash=next_settled_cash,
                                buckets=next_pending,
                                intraday_credit_used=next_intraday_credit_used,
                                intraday_credit_limit=intraday_credit_limit,
                                margin_loan=next_margin_loan,
                                max_margin_loan=max_margin_loan,
                            ),
                            extra_metadata={
                                "position_quantity_before": position_quantity,
                                "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.SELL, bar=bar),
                                "closeout_trigger_kind": closeout_trigger_kind,
                                "closeout_target_shortfall_before": closeout_target_shortfall_before,
                                "closeout_candidate_rank": int(candidate.candidate_rank),
                                "closeout_candidate_count": int(candidate.candidate_count),
                                "closeout_maintenance_burden_before": float(candidate.maintenance_burden),
                            },
                        )
                    continue
                liquidation_quantity = self._required_closeout_execution_quantity(
                    required_quantity=required_closeout_quantity,
                    max_executable_quantity=max_liquidity_qty,
                )
                if liquidation_quantity <= 0:
                    if unresolved_rejection is None:
                        unresolved_rejection = self._build_forced_closeout_rejection(
                            order=liquidation_order,
                            reason_code="forced_closeout_unresolved",
                            message=(
                                "Forced maintenance closeout remained unresolved after evaluating the "
                                "currently tradable quantity."
                            ),
                            closeout_reason="maintenance_margin_call",
                            required_closeout_quantity=required_closeout_quantity,
                            remaining_closeout_quantity=required_closeout_quantity,
                            bar_liquidity_before=remaining_liquidity_before,
                            maintenance_requirement=maintenance_requirement_before,
                            maintenance_excess=maintenance_excess_before,
                            maintenance_target_excess=maintenance_target_excess_before,
                            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                            available_cash=next_settled_cash,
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
                            buying_power=total_buying_power(
                                settled_cash=next_settled_cash,
                                buckets=next_pending,
                                intraday_credit_used=next_intraday_credit_used,
                                intraday_credit_limit=intraday_credit_limit,
                                margin_loan=next_margin_loan,
                                max_margin_loan=max_margin_loan,
                            ),
                            extra_metadata={
                                "position_quantity_before": position_quantity,
                                "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.SELL, bar=bar),
                                "closeout_trigger_kind": closeout_trigger_kind,
                                "closeout_target_shortfall_before": closeout_target_shortfall_before,
                                "closeout_candidate_rank": int(candidate.candidate_rank),
                                "closeout_candidate_count": int(candidate.candidate_count),
                                "closeout_maintenance_burden_before": float(candidate.maintenance_burden),
                            },
                        )
                    continue

                priced_execution = self._price_execution_from_depth(
                    symbol=symbol,
                    side=ExecutionSide.SELL,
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
                    "settled_cash_before": float(next_settled_cash),
                    "pending_proceeds_before": float(pending_cash_total(next_pending)),
                    "intraday_credit_used_before": float(next_intraday_credit_used),
                    "margin_loan_before": float(next_margin_loan),
                    "maintenance_margin_requirement_before": maintenance_requirement_before,
                    "maintenance_margin_excess_before": maintenance_excess_before,
                    "maintenance_margin_target_excess_before": maintenance_target_excess_before,
                    "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
                    "bar_liquidity_before": (
                        None if remaining_liquidity_before == float("inf") else float(remaining_liquidity_before)
                    ),
                    "liquidity_pool": self._liquidity_pool_name(side=ExecutionSide.SELL, bar=bar),
                    "closeout_target_shortfall_before": closeout_target_shortfall_before,
                    "closeout_candidate_rank": int(candidate.candidate_rank),
                    "closeout_candidate_count": int(candidate.candidate_count),
                    "closeout_maintenance_burden_before": float(candidate.maintenance_burden),
                    "position_quantity_before": position_quantity,
                    "closeout_target_quantity_before": required_closeout_quantity,
                    "closeout_executable_quantity_before": float(max_liquidity_qty),
                    "closeout_liquidity_gap_before": float(max(0.0, required_closeout_quantity - max_liquidity_qty)),
                    "depth_levels_consumed": priced_execution.consumed_levels,
                    "depth_level_count_consumed": int(len(priced_execution.consumed_levels)),
                    "source": "forced_maintenance_liquidation",
                }
                (
                    next_settled_cash,
                    next_pending,
                    next_positions,
                    next_intraday_credit_used,
                    next_margin_loan,
                ) = self._apply_fill_to_state(
                    side=ExecutionSide.SELL,
                    symbol=symbol,
                    execution_date=trade_date,
                    fill_quantity=liquidation_quantity,
                    gross_amount=gross_amount,
                    fees=fees,
                    taxes=taxes,
                    settled_cash=next_settled_cash,
                    pending_proceeds=next_pending,
                    open_positions=next_positions,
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
                    cash_balance=next_settled_cash,
                    pending_proceeds=next_pending,
                    margin_loan=next_margin_loan,
                    open_long_positions=next_positions,
                    open_short_positions={},
                    trade_date=trade_date,
                    market_data=market_data,
                    long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                    short_maintenance_margin_ratio=0.0,
                )
                maintenance_target_excess_after = maintenance_margin_excess_threshold(
                    maintenance_requirement=maintenance_requirement_after,
                    buffer_ratio=house_maintenance_margin_buffer_ratio,
                )
                fill_metadata["settled_cash_after"] = float(next_settled_cash)
                fill_metadata["pending_proceeds_after"] = float(pending_cash_total(next_pending))
                fill_metadata["intraday_credit_used_after"] = float(next_intraday_credit_used)
                fill_metadata["margin_loan_after"] = float(next_margin_loan)
                fill_metadata["maintenance_margin_requirement_after"] = maintenance_requirement_after
                fill_metadata["maintenance_margin_excess_after"] = maintenance_excess_after
                fill_metadata["maintenance_margin_target_excess_after"] = maintenance_target_excess_after
                fill_metadata["bar_liquidity_after"] = (
                    None if remaining_liquidity_after == float("inf") else float(remaining_liquidity_after)
                )
                fill_metadata["position_quantity_after"] = float(next_positions.get(symbol, 0.0))
                remaining_closeout_quantity = max(0.0, float(required_closeout_quantity - liquidation_quantity))
                fill_metadata["closeout_remaining_quantity_after"] = remaining_closeout_quantity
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
            float(next_settled_cash),
            next_pending,
            next_positions,
            float(next_intraday_credit_used),
            float(next_margin_loan),
            tuple(generated_fills),
            tuple(generated_rejections),
            next_remaining_liquidity,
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
        settled_cash: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_positions: dict[str, float],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        long_maintenance_margin_ratio: float,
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
            settled_cash=settled_cash,
            pending_proceeds=pending_proceeds,
            open_positions=open_positions,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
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
                settled_cash=settled_cash,
                pending_proceeds=pending_proceeds,
                open_positions=open_positions,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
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
        settled_cash: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_positions: dict[str, float],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        long_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
    ) -> float:
        normalized_upper_bound = self._normalize_fill_quantity(upper_bound)
        if order.side is not ExecutionSide.BUY or long_maintenance_margin_ratio <= 0 or normalized_upper_bound <= 0:
            return float(order.quantity)
        if self._passes_maintenance_check_for_quantity(
            order=order,
            execution_date=execution_date,
            quantity=normalized_upper_bound,
            market_data=market_data,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            settled_cash=settled_cash,
            pending_proceeds=pending_proceeds,
            open_positions=open_positions,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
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
                settled_cash=settled_cash,
                pending_proceeds=pending_proceeds,
                open_positions=open_positions,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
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
        settled_cash: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_positions: dict[str, float],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        long_maintenance_margin_ratio: float,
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
            settled_cash=settled_cash,
            pending_proceeds=pending_proceeds,
            open_positions=open_positions,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            trade_dates=trade_dates,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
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
                settled_cash=settled_cash,
                pending_proceeds=pending_proceeds,
                open_positions=open_positions,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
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
        settled_cash: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_positions: dict[str, float],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
        long_maintenance_margin_ratio: float,
        house_maintenance_margin_buffer_ratio: float,
    ) -> bool:
        if quantity <= 0:
            return True
        try:
            next_settled_cash, next_pending_proceeds, next_positions, _, next_margin_loan = self._preview_state_after_fill(
                order=order,
                execution_date=execution_date,
                quantity=quantity,
                market_data=market_data,
                bar=bar,
                remaining_liquidity=remaining_liquidity,
                settled_cash=settled_cash,
                pending_proceeds=pending_proceeds,
                open_positions=open_positions,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=trade_dates,
                settlement_lag=settlement_lag,
            )
            maintenance_requirement_after, maintenance_excess_after = self._maintenance_margin_state(
                cash_balance=next_settled_cash,
                pending_proceeds=next_pending_proceeds,
                margin_loan=next_margin_loan,
                open_long_positions=next_positions,
                open_short_positions={},
                trade_date=execution_date,
                market_data=market_data,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=0.0,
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
        settled_cash: float,
        pending_proceeds: Sequence[PendingCashBucket],
        open_positions: dict[str, float],
        intraday_credit_used: float,
        intraday_credit_limit: float,
        margin_loan: float,
        max_margin_loan: float,
        trade_dates: Sequence[str],
        settlement_lag: int,
    ) -> tuple[float, tuple[PendingCashBucket, ...], dict[str, float], float, float]:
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
        return self._apply_fill_to_state(
            side=order.side,
            symbol=order.symbol,
            execution_date=execution_date,
            fill_quantity=quantity,
            gross_amount=priced_execution.gross_amount,
            fees=priced_execution.fees,
            taxes=priced_execution.taxes,
            settled_cash=settled_cash,
            pending_proceeds=pending_proceeds,
            open_positions=open_positions,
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

    def _position_market_value(
        self,
        *,
        positions: dict[str, float],
        trade_date: str,
        market_data,
    ) -> float:
        total = 0.0
        for symbol in sorted(positions, key=str.casefold):
            quantity = float(positions[symbol])
            if quantity <= 0:
                continue
            total += quantity * self._margin_reference_price(
                symbol=symbol,
                trade_date=trade_date,
                market_data=market_data,
            )
        return float(total)

    def _margin_reference_price(self, *, symbol: str, trade_date: str, market_data) -> float:
        frame = market_data.prices.frames.get(symbol)
        if not isinstance(frame, pd.DataFrame):
            raise InvalidEngineRequestError(f"Missing price frame for symbol={symbol!r}.")
        if "trade_date" not in frame.columns:
            raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing 'trade_date'.")

        normalized = frame.copy()
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
        normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        target_date = pd.Timestamp(trade_date)
        exact_rows = normalized.loc[normalized["trade_date"] == target_date]
        for column in (self.open_col, "close"):
            if column not in normalized.columns or exact_rows.empty:
                continue
            try:
                price = float(exact_rows.iloc[-1][column])
            except (TypeError, ValueError) as exc:
                raise InvalidEngineRequestError(f"Margin reference price for symbol={symbol!r} must be numeric.") from exc
            if not pd.isna(price) and price > 0:
                return price

        for column in ("close", self.open_col):
            if column not in normalized.columns:
                continue
            matches = normalized.loc[normalized["trade_date"] <= target_date, column]
            if matches.empty:
                continue
            try:
                price = float(matches.iloc[-1])
            except (TypeError, ValueError) as exc:
                raise InvalidEngineRequestError(f"Margin reference price for symbol={symbol!r} must be numeric.") from exc
            if not pd.isna(price) and price > 0:
                return price

        raise InvalidEngineRequestError(
            f"Price frame for symbol={symbol!r} has no positive margin reference price on/before {trade_date!r}."
        )

    def _lookup_bar_on_date(self, *, symbol: str, trade_date: str, market_data) -> dict[str, object]:
        frame = market_data.prices.frames.get(symbol)
        if not isinstance(frame, pd.DataFrame):
            raise InvalidEngineRequestError(f"Missing price frame for symbol={symbol!r}.")
        if "trade_date" not in frame.columns:
            raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing 'trade_date'.")

        normalized = frame.copy()
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
        normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        exact = normalized.loc[normalized["trade_date"] == pd.Timestamp(trade_date)]
        if exact.empty:
            raise InvalidEngineRequestError(
                f"Price frame for symbol={symbol!r} had no bar on execution date {trade_date!r}."
            )
        row = exact.iloc[-1].to_dict()
        row["trade_date"] = pd.Timestamp(row["trade_date"]).strftime("%Y-%m-%d")
        return row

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
        return resolve_long_maintenance_margin_ratio(
            run_spec=run_spec,
            override=self.long_maintenance_margin_ratio,
        )

    def _resolve_short_maintenance_margin_ratio(self, *, run_spec) -> float:
        return resolve_short_maintenance_margin_ratio(
            run_spec=run_spec,
            override=self.short_maintenance_margin_ratio,
        )

    def _resolve_house_maintenance_margin_buffer_ratio(self, *, run_spec) -> float:
        return resolve_house_maintenance_margin_buffer_ratio(
            run_spec=run_spec,
            override=self.house_maintenance_margin_buffer_ratio,
        )

    def _maintenance_closeout_trigger_kind(
        self,
        *,
        maintenance_excess: float,
        maintenance_target_excess: float,
        house_maintenance_margin_buffer_ratio: float,
    ) -> str:
        if (
            house_maintenance_margin_buffer_ratio > 0
            and maintenance_target_excess > 1e-9
            and maintenance_excess >= -1e-9
            and maintenance_excess + 1e-9 < maintenance_target_excess
        ):
            return "house_maintenance_buffer"
        return "maintenance_margin_call"

    def _closeout_target_shortfall(
        self,
        *,
        maintenance_excess: float,
        maintenance_target_excess: float,
    ) -> float:
        return float(max(0.0, maintenance_target_excess - maintenance_excess))

    def _build_forced_closeout_rejection(
        self,
        *,
        order: Order,
        reason_code: str,
        message: str,
        closeout_reason: str,
        required_closeout_quantity: float,
        remaining_closeout_quantity: float,
        bar_liquidity_before: float,
        blocking_reason_code: str | None = None,
        maintenance_requirement: float | None = None,
        maintenance_excess: float | None = None,
        maintenance_target_excess: float | None = None,
        house_maintenance_margin_buffer_ratio: float | None = None,
        available_cash: float | None = None,
        held_short_proceeds: float | None = None,
        pending_proceeds: float | None = None,
        intraday_credit_used: float | None = None,
        intraday_credit_headroom: float | None = None,
        margin_loan: float | None = None,
        margin_headroom: float | None = None,
        buying_power: float | None = None,
        covering_power: float | None = None,
        extra_metadata: dict[str, object] | None = None,
    ) -> OrderRejection:
        metadata: dict[str, object] = {
            "system_generated": True,
            "forced_closeout": True,
            "closeout_reason": closeout_reason,
            "required_closeout_quantity": float(required_closeout_quantity),
            "remaining_closeout_quantity": float(max(0.0, remaining_closeout_quantity)),
            "bar_liquidity_before": (
                None if bar_liquidity_before == float("inf") else float(bar_liquidity_before)
            ),
        }
        if blocking_reason_code is not None:
            metadata["blocking_reason_code"] = blocking_reason_code
        if maintenance_requirement is not None:
            metadata["maintenance_margin_requirement_before"] = float(maintenance_requirement)
        if maintenance_excess is not None:
            metadata["maintenance_margin_excess_before"] = float(maintenance_excess)
        if maintenance_target_excess is not None:
            metadata["maintenance_margin_target_excess_before"] = float(maintenance_target_excess)
        if house_maintenance_margin_buffer_ratio is not None:
            metadata["house_maintenance_margin_buffer_ratio"] = float(house_maintenance_margin_buffer_ratio)
        if available_cash is not None:
            metadata["available_cash_before"] = float(available_cash)
            metadata["settled_cash_before"] = float(available_cash)
        if held_short_proceeds is not None:
            metadata["held_short_proceeds_before"] = float(held_short_proceeds)
            metadata["cash_before"] = float(
                metadata.get("available_cash_before", 0.0) + float(held_short_proceeds)
            )
        if pending_proceeds is not None:
            metadata["pending_proceeds_before"] = float(pending_proceeds)
        if intraday_credit_used is not None:
            metadata["intraday_credit_used_before"] = float(intraday_credit_used)
        if intraday_credit_headroom is not None:
            metadata["intraday_credit_headroom_before"] = float(intraday_credit_headroom)
        if margin_loan is not None:
            metadata["margin_loan_before"] = float(margin_loan)
        if margin_headroom is not None:
            metadata["margin_headroom_before"] = float(margin_headroom)
        if buying_power is not None:
            metadata["buying_power_before"] = float(buying_power)
        if covering_power is not None:
            metadata["covering_power_before"] = float(covering_power)
        if extra_metadata:
            metadata.update(extra_metadata)
        return build_execution_rejection(
            order=order,
            reason_code=reason_code,
            message=message,
            metadata=metadata,
        )

    def _roll_cash_state_to_execution_date(
        self,
        *,
        settled_cash: float,
        pending_proceeds: Sequence[PendingCashBucket],
        intraday_credit_used: float,
        margin_loan: float,
        max_margin_loan: float,
        from_date: str | None,
        to_date: str,
        trade_dates: Sequence[str],
        margin_interest_daily_rate: float,
    ) -> tuple[float, tuple[PendingCashBucket, ...], float, float]:
        if from_date is None or from_date == to_date:
            settled_cash, pending_proceeds, margin_loan = settle_pending_cash_with_margin(
                settled_cash=settled_cash,
                buckets=pending_proceeds,
                margin_loan=margin_loan,
                trade_date=to_date,
            )
            return settled_cash, pending_proceeds, float(intraday_credit_used), margin_loan

        transition_dates = _trade_dates_after(
            trade_dates=trade_dates,
            start_date=from_date,
            end_date=to_date,
        )
        next_settled_cash = float(settled_cash)
        next_pending = tuple(pending_proceeds)
        next_intraday_credit_used = float(intraday_credit_used)
        next_margin_loan = float(margin_loan)
        next_settled_cash, next_pending, next_intraday_credit_used, next_margin_loan = close_intraday_credit_day(
            settled_cash=next_settled_cash,
            buckets=next_pending,
            intraday_credit_used=next_intraday_credit_used,
            margin_loan=next_margin_loan,
            max_margin_loan=max_margin_loan,
        )
        next_margin_loan, _ = accrue_margin_interest(
            margin_loan=next_margin_loan,
            daily_interest_rate=margin_interest_daily_rate,
        )
        for trade_date in transition_dates[:-1]:
            next_settled_cash, next_pending, next_margin_loan = settle_pending_cash_with_margin(
                settled_cash=next_settled_cash,
                buckets=next_pending,
                margin_loan=next_margin_loan,
                trade_date=trade_date,
            )
            next_margin_loan, _ = accrue_margin_interest(
                margin_loan=next_margin_loan,
                daily_interest_rate=margin_interest_daily_rate,
            )
        next_settled_cash, next_pending, next_margin_loan = settle_pending_cash_with_margin(
            settled_cash=next_settled_cash,
            buckets=next_pending,
            margin_loan=next_margin_loan,
            trade_date=to_date,
        )
        return next_settled_cash, next_pending, 0.0, next_margin_loan


__all__ = [
    "LongOnlyCashMarginCloseoutMixin",
    "_ForcedLiquidationCandidate",
    "_resolve_cash_settlement_date",
    "_trade_dates_after",
]
