"""Minimal long-only execution simulator for Phase 5."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Sequence

import pandas as pd

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import (
    PendingCashBucket,
    add_pending_cash,
    pending_cash_total,
)
from engine_v2.domain.enums import ExecutionSide, ExecutionTiming, OrderType, TimeInForce
from engine_v2.domain.events import OrderEvent
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection

from .fees import PercentageFeeModel
from .fill_model import build_fill
from .margin import (
    accrue_margin_interest,
    apply_released_cash_with_credit_and_margin,
    close_intraday_credit_day,
    effective_max_margin_loan,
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
from .protocols import ExecutionResult
from .rejections import build_execution_rejection
from .slippage import BpsSlippageModel
from .taxes import SellOnlyPercentageTaxModel
from .tradability import TradabilityGuard
from .order_control import (
    LongOnlyOrderControlMixin,
    _OrderControlAction,
    _SelectedOrderInteractions,
)
from .cash_margin_closeout import (
    LongOnlyCashMarginCloseoutMixin,
    _ForcedLiquidationCandidate,
    _resolve_cash_settlement_date,
    _trade_dates_after,
)
from .orderbook_liquidity import LongOnlyOrderbookLiquidityMixin


@dataclass(frozen=True, slots=True)
class _ResolvedOrderAttempt:
    order: Order
    next_bar: dict[str, object] | None
    execution_date: str | None
    attempt_index: int = 1
    attempt_count: int = 1
    candidate_trade_dates: tuple[str, ...] = ()
    is_final_attempt: bool = True

@dataclass(slots=True)
class LongOnlyNextOpenExecutionPolicy(
    LongOnlyCashMarginCloseoutMixin,
    LongOnlyOrderbookLiquidityMixin,
    LongOnlyOrderControlMixin,
):
    """Fill BUY/SELL orders on the next available bar open."""

    commission_rate: float = 0.0
    stamp_duty_rate: float = 0.0
    slippage_bps: float = 0.0
    lot_size: int = 1
    max_volume_fraction: float = 1.0
    open_col: str = "open"
    buy_price_col: str | None = "ask_price"
    sell_price_col: str | None = "bid_price"
    buy_volume_col: str | None = "ask_volume"
    sell_volume_col: str | None = "bid_volume"
    sell_settlement_lag: int | None = None
    max_margin_loan: float | None = None
    margin_interest_daily_rate: float | None = None
    intraday_credit_limit: float | None = None
    margin_buffer_ratio: float | None = None
    long_maintenance_margin_ratio: float | None = None
    short_maintenance_margin_ratio: float | None = None
    house_maintenance_margin_buffer_ratio: float | None = None
    slippage_model: BpsSlippageModel = field(init=False)
    fee_model: PercentageFeeModel = field(init=False)
    tax_model: SellOnlyPercentageTaxModel = field(init=False)
    tradability_guard: TradabilityGuard = field(default_factory=TradabilityGuard)

    def __post_init__(self) -> None:
        if self.lot_size <= 0:
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.lot_size must be positive.")
        if self.max_volume_fraction <= 0:
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.max_volume_fraction must be positive.")
        if self.buy_price_col is not None and not self.buy_price_col.strip():
            raise InvalidEngineRequestError(
                "LongOnlyNextOpenExecutionPolicy.buy_price_col must be non-empty when provided."
            )
        if self.sell_price_col is not None and not self.sell_price_col.strip():
            raise InvalidEngineRequestError(
                "LongOnlyNextOpenExecutionPolicy.sell_price_col must be non-empty when provided."
            )
        if self.buy_volume_col is not None and not self.buy_volume_col.strip():
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.buy_volume_col must be non-empty when provided.")
        if self.sell_volume_col is not None and not self.sell_volume_col.strip():
            raise InvalidEngineRequestError(
                "LongOnlyNextOpenExecutionPolicy.sell_volume_col must be non-empty when provided."
            )
        if self.sell_settlement_lag is not None and self.sell_settlement_lag < 0:
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.sell_settlement_lag must be non-negative.")
        if self.max_margin_loan is not None and self.max_margin_loan < 0:
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.max_margin_loan must be non-negative.")
        if self.margin_interest_daily_rate is not None and self.margin_interest_daily_rate < 0:
            raise InvalidEngineRequestError(
                "LongOnlyNextOpenExecutionPolicy.margin_interest_daily_rate must be non-negative."
            )
        if self.intraday_credit_limit is not None and self.intraday_credit_limit < 0:
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.intraday_credit_limit must be non-negative.")
        if self.margin_buffer_ratio is not None and not 0 <= self.margin_buffer_ratio <= 1:
            raise InvalidEngineRequestError(
                "LongOnlyNextOpenExecutionPolicy.margin_buffer_ratio must be between 0 and 1."
            )
        if self.long_maintenance_margin_ratio is not None and self.long_maintenance_margin_ratio < 0:
            raise InvalidEngineRequestError(
                "LongOnlyNextOpenExecutionPolicy.long_maintenance_margin_ratio must be non-negative."
            )
        if self.short_maintenance_margin_ratio is not None and self.short_maintenance_margin_ratio < 0:
            raise InvalidEngineRequestError(
                "LongOnlyNextOpenExecutionPolicy.short_maintenance_margin_ratio must be non-negative."
            )
        if (
            self.house_maintenance_margin_buffer_ratio is not None
            and self.house_maintenance_margin_buffer_ratio < 0
        ):
            raise InvalidEngineRequestError(
                "LongOnlyNextOpenExecutionPolicy.house_maintenance_margin_buffer_ratio must be non-negative."
            )
        self.slippage_model = BpsSlippageModel(bps=self.slippage_bps)
        self.fee_model = PercentageFeeModel(rate=self.commission_rate)
        self.tax_model = SellOnlyPercentageTaxModel(rate=self.stamp_duty_rate)

    def simulate(
        self,
        *,
        orders: Sequence[Order],
        market_data,
        run_spec,
    ) -> ExecutionResult:
        if run_spec.execution_timing is not ExecutionTiming.NEXT_OPEN:
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy only supports execution_timing=NEXT_OPEN.")

        fills: list[Fill] = []
        events: list[OrderEvent] = []
        rejections = []
        prepared_orders = self._prepare_orders_for_execution(orders=orders)
        selected_interactions = self._select_order_interactions(orders=prepared_orders)
        order_by_id = {order.order_id: order for order in prepared_orders}
        control_actions = selected_interactions.control_actions
        modify_actions_by_target = selected_interactions.modify_actions_by_target
        events.extend(
            self._build_modify_ack_events(
                orders=prepared_orders,
                modify_actions_by_target=modify_actions_by_target,
            )
        )
        rejections.extend(selected_interactions.control_rejections)
        executable_orders = tuple(
            order
            for order in prepared_orders
            if self._is_executable_order(
                order=order,
                executable_order_ids=selected_interactions.executable_order_ids,
            )
        )
        settled_cash = float(run_spec.initial_cash)
        pending_proceeds: tuple[PendingCashBucket, ...] = ()
        intraday_credit_used = 0.0
        margin_loan = 0.0
        open_positions: dict[str, float] = {}
        calendar_trade_dates = _resolve_calendar_trade_dates(market_data=market_data)
        settlement_lag = self._resolve_settlement_lag(run_spec=run_spec)
        max_margin_loan = effective_max_margin_loan(
            max_margin_loan=self._resolve_max_margin_loan(run_spec=run_spec),
            margin_buffer_ratio=self._resolve_margin_buffer_ratio(run_spec=run_spec),
        )
        margin_interest_daily_rate = self._resolve_margin_interest_daily_rate(run_spec=run_spec)
        intraday_credit_limit = self._resolve_intraday_credit_limit(run_spec=run_spec)
        long_maintenance_margin_ratio = self._resolve_long_maintenance_margin_ratio(run_spec=run_spec)
        house_maintenance_margin_buffer_ratio = self._resolve_house_maintenance_margin_buffer_ratio(run_spec=run_spec)
        run_trade_dates = tuple(
            trade_date
            for trade_date in calendar_trade_dates
            if run_spec.start_date <= trade_date <= run_spec.end_date
        )
        remaining_liquidity_by_bar: dict[tuple[str, str, str], float] = {}
        active_execution_date: str | None = None
        remaining_quantity_by_order = {order.order_id: float(order.quantity) for order in executable_orders}
        filled_quantity_by_order_id = {order.order_id: 0.0 for order in executable_orders}
        last_modify_action_by_order: dict[str, str] = {}

        for attempt in self._resolve_order_attempts(
            orders=prepared_orders,
            market_data=market_data,
            selected_interactions=selected_interactions,
        ):
            original_order = attempt.order
            control_action = control_actions.get(original_order.order_id)
            active_modify_action_order_id = (
                str(original_order.metadata.get("active_modify_action_order_id"))
                if original_order.metadata and original_order.metadata.get("active_modify_action_order_id") is not None
                else None
            )
            if active_modify_action_order_id is not None:
                if last_modify_action_by_order.get(original_order.order_id) != active_modify_action_order_id:
                    remaining_quantity_by_order[original_order.order_id] = self._lineage_remaining_quantity(
                        order=original_order,
                        filled_quantity_by_order_id=filled_quantity_by_order_id,
                    )
                    last_modify_action_by_order[original_order.order_id] = active_modify_action_order_id
            lineage_filled_quantity_before = self._lineage_filled_quantity_total(
                order=original_order,
                filled_quantity_by_order_id=filled_quantity_by_order_id,
            )
            remaining_quantity = min(
                float(remaining_quantity_by_order.get(original_order.order_id, original_order.quantity)),
                max(0.0, float(original_order.quantity - lineage_filled_quantity_before)),
            )
            if remaining_quantity <= 0:
                continue
            order = self._build_attempt_order(order=original_order, quantity=remaining_quantity)
            if original_order.side not in {ExecutionSide.BUY, ExecutionSide.SELL}:
                raise InvalidEngineRequestError("Phase 5 execution policy only supports BUY/SELL orders.")
            attempt_metadata = self._build_order_attempt_metadata(
                order=original_order,
                attempt=attempt,
                attempt_quantity=remaining_quantity,
            )
            attempt_metadata["lineage_requested_quantity"] = float(original_order.quantity)
            attempt_metadata["lineage_filled_quantity_before"] = float(lineage_filled_quantity_before)
            attempt_metadata["lineage_remaining_quantity_before"] = float(remaining_quantity)

            if attempt.execution_date is not None and attempt.execution_date != active_execution_date:
                settled_cash, pending_proceeds, intraday_credit_used, margin_loan = self._roll_cash_state_to_execution_date(
                    settled_cash=settled_cash,
                    pending_proceeds=pending_proceeds,
                    intraday_credit_used=intraday_credit_used,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    from_date=active_execution_date,
                    to_date=attempt.execution_date,
                    trade_dates=calendar_trade_dates,
                    margin_interest_daily_rate=margin_interest_daily_rate,
                )
                active_execution_date = attempt.execution_date
                (
                    settled_cash,
                    pending_proceeds,
                    open_positions,
                    intraday_credit_used,
                    margin_loan,
                    forced_liquidation_fills,
                    forced_liquidation_rejections,
                    remaining_liquidity_by_bar,
                ) = self._apply_forced_maintenance_liquidations_for_date(
                    trade_date=attempt.execution_date,
                    market_data=market_data,
                    settled_cash=settled_cash,
                    pending_proceeds=pending_proceeds,
                    open_positions=open_positions,
                    intraday_credit_used=intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    trade_dates=calendar_trade_dates,
                    settlement_lag=settlement_lag,
                    long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                    house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                    remaining_liquidity_by_bar=remaining_liquidity_by_bar,
                )
                fills.extend(forced_liquidation_fills)
                rejections.extend(forced_liquidation_rejections)

            next_bar = attempt.next_bar
            if next_bar is None:
                rejections.append(
                    self._build_attempt_rejection(
                        order=order,
                        attempt=attempt,
                        reason_code="no_next_bar",
                        message="No tradable next bar was available after the signal date.",
                        metadata=attempt_metadata,
                    )
                )
                remaining_quantity_by_order[original_order.order_id] = 0.0
                continue

            liquidity_key = self._liquidity_key(
                symbol=order.symbol,
                trade_date=str(next_bar["trade_date"]),
                side=order.side,
                bar=next_bar,
            )
            remaining_liquidity_before = remaining_liquidity_by_bar.get(
                liquidity_key,
                self._bar_liquidity_capacity(side=order.side, bar=next_bar),
            )
            reference_price, reference_price_source = self._current_reference_price(
                symbol=order.symbol,
                side=order.side,
                bar=next_bar,
                remaining_liquidity=remaining_liquidity_before,
            )
            attempt_metadata["reference_price"] = reference_price
            attempt_metadata["reference_price_source"] = reference_price_source
            attempt_metadata["next_bar_trade_date"] = str(next_bar["trade_date"])
            if order.order_type is OrderType.LIMIT and not self._limit_order_is_marketable(
                side=order.side,
                limit_price=order.limit_price,
                reference_price=reference_price,
            ):
                if order.tif is TimeInForce.GTC and (not attempt.is_final_attempt or control_action is not None):
                    continue
                limit_metadata = dict(attempt_metadata)
                limit_metadata["observed_price"] = reference_price
                if order.tif is TimeInForce.GTC:
                    rejections.append(
                        self._build_gtc_expired_rejection(
                            order=order,
                            attempt=attempt,
                            message="Limit order did not become marketable before the run ended.",
                            last_reason_code="limit_not_reached",
                            metadata=limit_metadata,
                        )
                    )
                else:
                    rejections.append(
                        self._build_attempt_rejection(
                            order=order,
                            attempt=attempt,
                            reason_code=self._limit_expiration_reason_code(order=order),
                            message=self._limit_expiration_message(order=order),
                            metadata=limit_metadata,
                        )
                    )
                remaining_quantity_by_order[original_order.order_id] = 0.0
                continue

            rejection_reason = self.tradability_guard.rejection_reason(side=order.side, bar=next_bar)
            if rejection_reason:
                rejection_metadata = dict(attempt_metadata)
                rejection_metadata["blocking_reason_code"] = rejection_reason
                if order.tif is TimeInForce.GTC and (not attempt.is_final_attempt or control_action is not None):
                    continue
                if order.tif is TimeInForce.GTC:
                    rejections.append(
                        self._build_gtc_expired_rejection(
                            order=order,
                            attempt=attempt,
                            message="Limit order expired while the execution bar remained untradable.",
                            last_reason_code=rejection_reason,
                            metadata=rejection_metadata,
                        )
                    )
                else:
                    rejections.append(
                        self._build_attempt_rejection(
                            order=order,
                            attempt=attempt,
                            reason_code=rejection_reason,
                            message=f"Order was rejected by tradability guard: {rejection_reason}.",
                            metadata=rejection_metadata,
                        )
                    )
                remaining_quantity_by_order[original_order.order_id] = 0.0
                continue

            settled_cash_before = float(settled_cash)
            pending_proceeds_before = float(pending_cash_total(pending_proceeds))
            intraday_credit_used_before = float(intraday_credit_used)
            intraday_credit_headroom_before = remaining_intraday_credit_headroom(
                intraday_credit_limit=intraday_credit_limit,
                intraday_credit_used=intraday_credit_used_before,
            )
            margin_loan_before = float(margin_loan)
            margin_headroom_before = remaining_margin_headroom(
                max_margin_loan=max_margin_loan,
                margin_loan=margin_loan_before,
            )
            buying_power_before = total_buying_power(
                settled_cash=settled_cash_before,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used_before,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan_before,
                max_margin_loan=max_margin_loan,
            )
            maintenance_requirement_before, maintenance_excess_before = self._maintenance_margin_state(
                cash_balance=settled_cash_before,
                pending_proceeds=pending_proceeds,
                margin_loan=margin_loan_before,
                open_long_positions=open_positions,
                open_short_positions={},
                trade_date=str(next_bar["trade_date"]),
                market_data=market_data,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=0.0,
            )
            maintenance_target_excess_before = maintenance_margin_excess_threshold(
                maintenance_requirement=maintenance_requirement_before,
                buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            max_liquidity_qty = self._max_liquidity_quantity(
                side=order.side,
                bar=next_bar,
                requested_quantity=order.quantity,
                remaining_liquidity=remaining_liquidity_before,
                limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
            )
            max_cash_qty = (
                self._max_affordable_quantity_from_depth(
                    side=order.side,
                    symbol=order.symbol,
                    bar=next_bar,
                    remaining_liquidity=remaining_liquidity_before,
                    buying_power=buying_power_before,
                    limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
                )
                if order.side is ExecutionSide.BUY
                else float(order.quantity)
            )
            max_position_qty = float(open_positions.get(order.symbol, 0.0)) if order.side is ExecutionSide.SELL else float(order.quantity)
            max_maintenance_qty = self._max_maintenance_quantity(
                order=order,
                execution_date=str(next_bar["trade_date"]),
                market_data=market_data,
                bar=next_bar,
                remaining_liquidity=remaining_liquidity_before,
                upper_bound=min(float(order.quantity), max_liquidity_qty, max_cash_qty, max_position_qty),
                settled_cash=settled_cash,
                pending_proceeds=pending_proceeds,
                open_positions=open_positions,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=calendar_trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )

            fill_quantity = min(float(order.quantity), max_liquidity_qty, max_cash_qty, max_position_qty, max_maintenance_qty)
            fill_quantity = self._normalize_fill_quantity(fill_quantity)
            if order.tif is TimeInForce.FOK and fill_quantity + 1e-9 < float(order.quantity):
                blocker_rejection = (
                    self._zero_fill_rejection(
                        order=order,
                        next_bar=next_bar,
                        max_liquidity_qty=max_liquidity_qty,
                        max_cash_qty=max_cash_qty,
                        max_position_qty=max_position_qty,
                        settled_cash=settled_cash_before,
                        pending_proceeds=pending_proceeds_before,
                        intraday_credit_used=intraday_credit_used_before,
                        intraday_credit_headroom=intraday_credit_headroom_before,
                        margin_loan=margin_loan_before,
                        margin_headroom=margin_headroom_before,
                        buying_power=buying_power_before,
                        maintenance_requirement=maintenance_requirement_before,
                        maintenance_excess=maintenance_excess_before,
                        maintenance_target_excess=maintenance_target_excess_before,
                        max_maintenance_qty=max_maintenance_qty,
                        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                    )
                    if fill_quantity <= 0
                    else self._partial_fill_rejection(
                        order=order,
                        next_bar=next_bar,
                        filled_quantity=fill_quantity,
                        max_liquidity_qty=max_liquidity_qty,
                        max_cash_qty=max_cash_qty,
                        max_position_qty=max_position_qty,
                        max_maintenance_qty=max_maintenance_qty,
                        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                        maintenance_target_excess=maintenance_target_excess_before,
                    )
                )
                fok_metadata = dict(blocker_rejection.metadata)
                fok_metadata.update(attempt_metadata)
                rejections.append(
                    self._build_fok_rejection(
                        order=order,
                        message="Fill-or-kill order could not be fully executed on the next execution bar.",
                        max_fillable_quantity=fill_quantity,
                        metadata=fok_metadata,
                    )
                )
                remaining_quantity_by_order[original_order.order_id] = 0.0
                continue
            if fill_quantity <= 0:
                zero_fill_rejection = self._zero_fill_rejection(
                    order=order,
                    next_bar=next_bar,
                    max_liquidity_qty=max_liquidity_qty,
                    max_cash_qty=max_cash_qty,
                    max_position_qty=max_position_qty,
                    settled_cash=settled_cash_before,
                    pending_proceeds=pending_proceeds_before,
                    intraday_credit_used=intraday_credit_used_before,
                    intraday_credit_headroom=intraday_credit_headroom_before,
                    margin_loan=margin_loan_before,
                    margin_headroom=margin_headroom_before,
                    buying_power=buying_power_before,
                    maintenance_requirement=maintenance_requirement_before,
                    maintenance_excess=maintenance_excess_before,
                    maintenance_target_excess=maintenance_target_excess_before,
                    max_maintenance_qty=max_maintenance_qty,
                    house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                )
                if order.tif is TimeInForce.GTC and (not attempt.is_final_attempt or control_action is not None):
                    continue
                if order.tif is TimeInForce.GTC:
                    zero_metadata = dict(zero_fill_rejection.metadata)
                    zero_metadata.update(attempt_metadata)
                    rejections.append(
                        self._build_gtc_expired_rejection(
                            order=order,
                            attempt=attempt,
                            message="Limit order expired without any executable quantity before the run ended.",
                            last_reason_code=zero_fill_rejection.reason_code,
                            metadata=zero_metadata,
                        )
                    )
                else:
                    rejections.append(zero_fill_rejection)
                remaining_quantity_by_order[original_order.order_id] = 0.0
                continue

            priced_execution = self._price_execution_from_depth(
                symbol=order.symbol,
                side=order.side,
                bar=next_bar,
                requested_quantity=fill_quantity,
                remaining_liquidity=remaining_liquidity_before,
                limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
            )
            fill_price = priced_execution.average_fill_price
            gross_amount = priced_execution.gross_amount
            fees = priced_execution.fees
            taxes = priced_execution.taxes
            slippage = priced_execution.slippage
            fill_metadata = {
                **attempt_metadata,
                "requested_quantity": float(order.quantity),
                "filled_quantity": float(fill_quantity),
                "unfilled_quantity": float(order.quantity - fill_quantity),
                "partial_fill": bool(fill_quantity < float(order.quantity)),
                "reference_open": priced_execution.reference_price,
                "execution_timing": run_spec.execution_timing.value,
                "available_cash_before": settled_cash_before,
                "settled_cash_before": settled_cash_before,
                "pending_proceeds_before": pending_proceeds_before,
                "intraday_credit_used_before": intraday_credit_used_before,
                "intraday_credit_headroom_before": intraday_credit_headroom_before,
                "margin_loan_before": margin_loan_before,
                "margin_headroom_before": margin_headroom_before,
                "buying_power_before": buying_power_before,
                "maintenance_margin_requirement_before": maintenance_requirement_before,
                "maintenance_margin_excess_before": maintenance_excess_before,
                "maintenance_margin_target_excess_before": maintenance_target_excess_before,
                "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
                "bar_liquidity_before": (
                    None if remaining_liquidity_before == float("inf") else float(remaining_liquidity_before)
                ),
                "liquidity_pool": self._liquidity_pool_name(side=order.side, bar=next_bar),
                "position_quantity_before": float(open_positions.get(order.symbol, 0.0)),
                "depth_levels_consumed": priced_execution.consumed_levels,
                "depth_level_count_consumed": int(len(priced_execution.consumed_levels)),
                "source": "long_only_next_open_execution",
            }
            filled_quantity_by_order_id[original_order.order_id] = float(
                filled_quantity_by_order_id.get(original_order.order_id, 0.0) + fill_quantity
            )
            lineage_filled_quantity_after = self._lineage_filled_quantity_total(
                order=original_order,
                filled_quantity_by_order_id=filled_quantity_by_order_id,
            )
            lineage_remaining_quantity_after = max(0.0, float(original_order.quantity - lineage_filled_quantity_after))
            fill_metadata["lineage_filled_quantity_after"] = float(lineage_filled_quantity_after)
            fill_metadata["lineage_remaining_quantity_after"] = float(lineage_remaining_quantity_after)

            settled_cash, pending_proceeds, open_positions, intraday_credit_used, margin_loan = self._apply_fill_to_state(
                side=order.side,
                symbol=order.symbol,
                execution_date=str(next_bar["trade_date"]),
                fill_quantity=fill_quantity,
                gross_amount=gross_amount,
                fees=fees,
                taxes=taxes,
                settled_cash=settled_cash,
                pending_proceeds=pending_proceeds,
                open_positions=open_positions,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                trade_dates=calendar_trade_dates,
                settlement_lag=settlement_lag,
            )
            remaining_liquidity_after = self._consume_bar_liquidity(
                remaining_liquidity=remaining_liquidity_before,
                consumed_quantity=fill_quantity,
            )
            remaining_liquidity_by_bar[liquidity_key] = remaining_liquidity_after
            fill_metadata["settled_cash_after"] = float(settled_cash)
            fill_metadata["pending_proceeds_after"] = float(pending_cash_total(pending_proceeds))
            fill_metadata["intraday_credit_used_after"] = float(intraday_credit_used)
            fill_metadata["intraday_credit_headroom_after"] = remaining_intraday_credit_headroom(
                intraday_credit_limit=intraday_credit_limit,
                intraday_credit_used=intraday_credit_used,
            )
            fill_metadata["margin_loan_after"] = float(margin_loan)
            fill_metadata["margin_headroom_after"] = remaining_margin_headroom(
                max_margin_loan=max_margin_loan,
                margin_loan=margin_loan,
            )
            fill_metadata["buying_power_after"] = total_buying_power(
                settled_cash=settled_cash,
                buckets=pending_proceeds,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
            )
            maintenance_requirement_after, maintenance_excess_after = self._maintenance_margin_state(
                cash_balance=settled_cash,
                pending_proceeds=pending_proceeds,
                margin_loan=margin_loan,
                open_long_positions=open_positions,
                open_short_positions={},
                trade_date=str(next_bar["trade_date"]),
                market_data=market_data,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                short_maintenance_margin_ratio=0.0,
            )
            maintenance_target_excess_after = maintenance_margin_excess_threshold(
                maintenance_requirement=maintenance_requirement_after,
                buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            fill_metadata["maintenance_margin_requirement_after"] = maintenance_requirement_after
            fill_metadata["maintenance_margin_excess_after"] = maintenance_excess_after
            fill_metadata["maintenance_margin_target_excess_after"] = maintenance_target_excess_after
            fill_metadata["bar_liquidity_after"] = (
                None if remaining_liquidity_after == float("inf") else float(remaining_liquidity_after)
            )
            fill_metadata["position_quantity_after"] = float(open_positions.get(order.symbol, 0.0))
            fills.append(
                build_fill(
                    order=order,
                    quantity=fill_quantity,
                    fill_date=str(next_bar["trade_date"]),
                    fill_id=self._build_fill_id(order=original_order, attempt=attempt),
                    fill_price=fill_price,
                    gross_amount=gross_amount,
                    fees=fees,
                    slippage=slippage,
                    taxes=taxes,
                    metadata=fill_metadata,
                )
            )
            remaining_quantity_after = float(lineage_remaining_quantity_after)
            remaining_quantity_by_order[original_order.order_id] = remaining_quantity_after
            if remaining_quantity_after > 1e-9:
                if order.tif is TimeInForce.GTC and (not attempt.is_final_attempt or control_action is not None):
                    continue
                if order.tif is TimeInForce.GTC:
                    partial_rejection = self._partial_fill_rejection(
                        order=order,
                        next_bar=next_bar,
                        filled_quantity=fill_quantity,
                        max_liquidity_qty=max_liquidity_qty,
                        max_cash_qty=max_cash_qty,
                        max_position_qty=max_position_qty,
                        max_maintenance_qty=max_maintenance_qty,
                        house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                        maintenance_target_excess=maintenance_target_excess_before,
                    )
                    partial_metadata = dict(partial_rejection.metadata)
                    partial_metadata.update(attempt_metadata)
                    partial_metadata["filled_quantity_total"] = float(lineage_filled_quantity_after)
                    partial_metadata["remaining_order_quantity"] = float(lineage_remaining_quantity_after)
                    partial_metadata["lineage_filled_quantity_after"] = float(lineage_filled_quantity_after)
                    partial_metadata["lineage_remaining_quantity_after"] = float(lineage_remaining_quantity_after)
                    rejections.append(
                        self._build_gtc_expired_rejection(
                            order=order,
                            attempt=attempt,
                            message="Limit order expired with unfilled residual quantity before the run ended.",
                            last_reason_code=partial_rejection.reason_code,
                            metadata=partial_metadata,
                        )
                    )
                else:
                    rejections.append(
                        self._partial_fill_rejection(
                            order=order,
                            next_bar=next_bar,
                            filled_quantity=fill_quantity,
                            max_liquidity_qty=max_liquidity_qty,
                            max_cash_qty=max_cash_qty,
                            max_position_qty=max_position_qty,
                            max_maintenance_qty=max_maintenance_qty,
                            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                            maintenance_target_excess=maintenance_target_excess_before,
                        )
                    )
                remaining_quantity_by_order[original_order.order_id] = 0.0
        if active_execution_date is not None and run_trade_dates and active_execution_date in run_trade_dates:
            for trade_date in _trade_dates_after(
                trade_dates=run_trade_dates,
                start_date=active_execution_date,
                end_date=run_trade_dates[-1],
            ):
                settled_cash, pending_proceeds, intraday_credit_used, margin_loan = self._roll_cash_state_to_execution_date(
                    settled_cash=settled_cash,
                    pending_proceeds=pending_proceeds,
                    intraday_credit_used=intraday_credit_used,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    from_date=active_execution_date,
                    to_date=trade_date,
                    trade_dates=calendar_trade_dates,
                    margin_interest_daily_rate=margin_interest_daily_rate,
                )
                active_execution_date = trade_date
                (
                    settled_cash,
                    pending_proceeds,
                    open_positions,
                    intraday_credit_used,
                    margin_loan,
                    forced_liquidation_fills,
                    forced_liquidation_rejections,
                    remaining_liquidity_by_bar,
                ) = self._apply_forced_maintenance_liquidations_for_date(
                    trade_date=trade_date,
                    market_data=market_data,
                    settled_cash=settled_cash,
                    pending_proceeds=pending_proceeds,
                    open_positions=open_positions,
                    intraday_credit_used=intraday_credit_used,
                    intraday_credit_limit=intraday_credit_limit,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    trade_dates=calendar_trade_dates,
                    settlement_lag=settlement_lag,
                    long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                    house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
                    remaining_liquidity_by_bar=remaining_liquidity_by_bar,
                )
                fills.extend(forced_liquidation_fills)
                rejections.extend(forced_liquidation_rejections)
        for order in sorted(executable_orders, key=self._order_sort_key):
            action = control_actions.get(order.order_id)
            if action is None or not self._supports_pending_control(order=order):
                continue
            current_order = self._effective_order_for_control_action(
                order=order,
                action=action,
                modify_actions=modify_actions_by_target.get(order.order_id, ()),
            )
            remaining_quantity = min(
                float(remaining_quantity_by_order.get(order.order_id, current_order.quantity)),
                self._lineage_remaining_quantity(
                    order=current_order,
                    filled_quantity_by_order_id=filled_quantity_by_order_id,
                ),
            )
            if remaining_quantity <= 1e-9:
                continue
            action_order = order_by_id.get(action.action_order_id)
            rejections.append(
                self._build_control_terminal_rejection(
                    order=current_order,
                    action=action,
                    action_order=action_order,
                    remaining_quantity=remaining_quantity,
                )
            )
            if action_order is not None:
                events.append(
                    self._build_control_ack_event(
                        action=action,
                        action_order=action_order,
                        target_order=current_order,
                        remaining_quantity=remaining_quantity,
                    )
                )
            remaining_quantity_by_order[order.order_id] = 0.0
        return ExecutionResult(
            fills=tuple(fills),
            events=tuple(sorted(events, key=self._order_event_sort_key)),
            rejections=tuple(rejections),
        )

    def _resolve_order_attempts(
        self,
        *,
        orders: Sequence[Order],
        market_data,
        selected_interactions: _SelectedOrderInteractions | None = None,
    ) -> tuple[_ResolvedOrderAttempt, ...]:
        resolved: list[_ResolvedOrderAttempt] = []
        if selected_interactions is None:
            selected_interactions = self._select_order_interactions(orders=orders)
        control_actions = selected_interactions.control_actions
        modify_actions_by_target = selected_interactions.modify_actions_by_target
        for order in sorted(orders, key=self._order_sort_key):
            if not self._is_executable_order(
                order=order,
                executable_order_ids=selected_interactions.executable_order_ids,
            ):
                continue
            all_candidate_bars = self._lookup_candidate_bars(
                symbol=order.symbol,
                trade_date=order.trade_date,
                market_data=market_data,
            )
            if not all_candidate_bars:
                resolved.append(
                    _ResolvedOrderAttempt(
                        order=order,
                        next_bar=None,
                        execution_date=None,
                        attempt_index=1,
                        attempt_count=1,
                        candidate_trade_dates=(),
                        is_final_attempt=True,
                    )
                )
                continue
            candidate_bars = all_candidate_bars
            control_action = control_actions.get(order.order_id)
            if control_action is not None and self._supports_pending_control(order=order):
                candidate_bars = tuple(
                    bar
                    for bar in all_candidate_bars
                    if str(bar["trade_date"]) <= str(control_action.trade_date)
                )
                if not candidate_bars:
                    continue
            candidate_trade_dates = tuple(str(bar["trade_date"]) for bar in candidate_bars)
            modify_actions = modify_actions_by_target.get(order.order_id, ())
            if order.order_type is OrderType.LIMIT and order.tif is TimeInForce.GTC:
                for index, next_bar in enumerate(candidate_bars, start=1):
                    effective_order = self._effective_order_for_attempt(
                        order=order,
                        execution_date=str(next_bar["trade_date"]),
                        modify_actions=modify_actions,
                    )
                    resolved.append(
                        _ResolvedOrderAttempt(
                            order=effective_order,
                            next_bar=next_bar,
                            execution_date=str(next_bar["trade_date"]),
                            attempt_index=index,
                            attempt_count=len(candidate_bars),
                            candidate_trade_dates=candidate_trade_dates,
                            is_final_attempt=index == len(candidate_bars),
                        )
                    )
                continue
            next_bar = candidate_bars[0]
            effective_order = self._effective_order_for_attempt(
                order=order,
                execution_date=str(next_bar["trade_date"]),
                modify_actions=modify_actions,
            )
            resolved.append(
                _ResolvedOrderAttempt(
                    order=effective_order,
                    next_bar=next_bar,
                    execution_date=str(next_bar["trade_date"]),
                    attempt_index=1,
                    attempt_count=1,
                    candidate_trade_dates=(str(next_bar["trade_date"]),),
                    is_final_attempt=True,
                )
            )
        return tuple(sorted(resolved, key=self._attempt_sort_key))


    def _lookup_candidate_bars(self, *, symbol: str, trade_date: str, market_data) -> tuple[dict[str, object], ...]:
        frame = market_data.prices.frames.get(symbol)
        if not isinstance(frame, pd.DataFrame):
            raise InvalidEngineRequestError(f"Missing price frame for symbol={symbol!r}.")
        if "trade_date" not in frame.columns:
            raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing 'trade_date'.")

        normalized = frame.copy()
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
        normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

        later = normalized.loc[normalized["trade_date"] > pd.Timestamp(trade_date)]
        if later.empty:
            return ()

        rows: list[dict[str, object]] = []
        for _, row in later.iterrows():
            payload = row.to_dict()
            payload["trade_date"] = pd.Timestamp(payload["trade_date"]).strftime("%Y-%m-%d")
            rows.append(payload)
        return tuple(rows)


    def _build_attempt_order(self, *, order: Order, quantity: float) -> Order:
        if abs(float(order.quantity) - float(quantity)) <= 1e-9:
            return order
        return replace(order, quantity=float(quantity))

    def _build_fill_id(self, *, order: Order, attempt: _ResolvedOrderAttempt) -> str | None:
        if attempt.attempt_count <= 1:
            return None
        return f"{order.order_id}:fill:{attempt.attempt_index}"

    def _build_order_attempt_metadata(
        self,
        *,
        order: Order,
        attempt: _ResolvedOrderAttempt,
        attempt_quantity: float,
    ) -> dict[str, object]:
        queue_sequence = int(order.metadata.get("order_sequence", 0)) if order.metadata else 0
        priority_metadata = self._priority_metadata_from_order(order=order)
        attempted_dates = tuple(attempt.candidate_trade_dates[: attempt.attempt_index])
        metadata: dict[str, object] = {
            "order_type": order.order_type.value,
            "time_in_force": order.tif.value,
            "order_requested_quantity": float(order.quantity),
            "attempt_requested_quantity": float(attempt_quantity),
            "queue_sequence": queue_sequence,
            "priority_trade_date": priority_metadata["priority_trade_date"],
            "priority_sequence": priority_metadata["priority_sequence"],
            "priority_origin_order_id": priority_metadata["priority_origin_order_id"],
            "priority_origin_kind": priority_metadata["priority_origin_kind"],
            "resting_bar_count_before_attempt": max(0, int(attempt.attempt_index) - 1),
            "is_resting_order": bool(int(attempt.attempt_index) > 1),
            "execution_attempt_index": int(attempt.attempt_index),
            "execution_attempt_count": int(attempt.attempt_count),
            "attempted_execution_dates": attempted_dates,
        }
        if order.limit_price is not None:
            metadata["limit_price"] = float(order.limit_price)
        if order.metadata:
            initial_order_requested_quantity = order.metadata.get("initial_order_requested_quantity")
            if initial_order_requested_quantity is not None:
                metadata["initial_order_requested_quantity"] = float(initial_order_requested_quantity)
            lineage_root_order_id = order.metadata.get("lineage_root_order_id")
            if lineage_root_order_id is not None:
                metadata["lineage_root_order_id"] = str(lineage_root_order_id)
            lineage_parent_order_id = order.metadata.get("lineage_parent_order_id")
            if lineage_parent_order_id is not None:
                metadata["lineage_parent_order_id"] = str(lineage_parent_order_id)
            lineage_path = order.metadata.get("lineage_path")
            if lineage_path is not None:
                metadata["lineage_path"] = tuple(str(item) for item in lineage_path)
            lineage_depth = order.metadata.get("lineage_depth")
            if lineage_depth is not None:
                metadata["lineage_depth"] = int(lineage_depth)
            active_modify_action_order_id = order.metadata.get("active_modify_action_order_id")
            if active_modify_action_order_id is not None:
                metadata["active_modify_action_order_id"] = str(active_modify_action_order_id)
            active_modify_trade_date = order.metadata.get("active_modify_trade_date")
            if active_modify_trade_date is not None:
                metadata["active_modify_trade_date"] = str(active_modify_trade_date)
            active_modify_requested_quantity = order.metadata.get("active_modify_requested_quantity")
            if active_modify_requested_quantity is not None:
                metadata["active_modify_requested_quantity"] = float(active_modify_requested_quantity)
            modify_revision_index = order.metadata.get("modify_revision_index")
            if modify_revision_index is not None:
                metadata["modify_revision_index"] = int(modify_revision_index)
            modify_revision_count = order.metadata.get("modify_revision_count")
            if modify_revision_count is not None:
                metadata["modify_revision_count"] = int(modify_revision_count)
            modify_priority_preserved = order.metadata.get("modify_priority_preserved")
            if modify_priority_preserved is not None:
                metadata["modify_priority_preserved"] = bool(modify_priority_preserved)
            modified_limit_price = order.metadata.get("modified_limit_price")
            if modified_limit_price is not None:
                metadata["modified_limit_price"] = float(modified_limit_price)
        if order.replace_target_order_id is not None:
            metadata["replace_target_order_id"] = order.replace_target_order_id
        if order.cancel_target_order_id is not None:
            metadata["cancel_target_order_id"] = order.cancel_target_order_id
        if order.modify_target_order_id is not None:
            metadata["modify_target_order_id"] = order.modify_target_order_id
        return metadata

    def _build_attempt_rejection(
        self,
        *,
        order: Order,
        attempt: _ResolvedOrderAttempt,
        reason_code: str,
        message: str,
        metadata: dict[str, object] | None = None,
    ) -> OrderRejection:
        payload = dict(metadata or {})
        payload.setdefault("execution_attempt_index", int(attempt.attempt_index))
        payload.setdefault("execution_attempt_count", int(attempt.attempt_count))
        payload.setdefault("attempted_execution_dates", tuple(attempt.candidate_trade_dates[: attempt.attempt_index]))
        return build_execution_rejection(
            order=order,
            reason_code=reason_code,
            message=message,
            metadata=payload,
        )

    def _build_gtc_expired_rejection(
        self,
        *,
        order: Order,
        attempt: _ResolvedOrderAttempt,
        message: str,
        last_reason_code: str | None = None,
        metadata: dict[str, object] | None = None,
    ) -> OrderRejection:
        payload = dict(metadata or {})
        payload["time_in_force"] = TimeInForce.GTC.value
        if last_reason_code is not None:
            payload["last_attempt_reason_code"] = last_reason_code
        return self._build_attempt_rejection(
            order=order,
            attempt=attempt,
            reason_code="gtc_expired",
            message=message,
            metadata=payload,
        )

    def _build_fok_rejection(
        self,
        *,
        order: Order,
        message: str,
        max_fillable_quantity: float,
        metadata: dict[str, object] | None = None,
    ) -> OrderRejection:
        payload = dict(metadata or {})
        payload["time_in_force"] = TimeInForce.FOK.value
        payload["max_fillable_quantity"] = float(max_fillable_quantity)
        return build_execution_rejection(
            order=order,
            reason_code="fok_expired",
            message=message,
            metadata=payload,
        )

    def _priority_metadata_from_order(self, *, order: Order) -> dict[str, object]:
        queue_sequence = int(order.metadata.get("order_sequence", 0)) if order.metadata else 0
        if not order.metadata:
            return {
                "priority_trade_date": order.trade_date,
                "priority_sequence": queue_sequence,
                "priority_origin_order_id": order.order_id,
                "priority_origin_kind": "order_submission",
            }
        return {
            "priority_trade_date": str(order.metadata.get("priority_trade_date", order.trade_date)),
            "priority_sequence": int(order.metadata.get("priority_sequence", queue_sequence)),
            "priority_origin_order_id": str(order.metadata.get("priority_origin_order_id", order.order_id)),
            "priority_origin_kind": str(order.metadata.get("priority_origin_kind", "order_submission")),
        }

    def _build_control_terminal_rejection(
        self,
        *,
        order: Order,
        action: _OrderControlAction,
        action_order: Order | None,
        remaining_quantity: float,
    ) -> OrderRejection:
        filled_quantity_total = max(0.0, float(order.quantity - remaining_quantity))
        target_priority_metadata = self._priority_metadata_from_order(order=order)
        metadata: dict[str, object] = {
            "order_type": order.order_type.value,
            "time_in_force": order.tif.value,
            "order_requested_quantity": float(order.quantity),
            "lineage_requested_quantity": float(order.quantity),
            "filled_quantity_total": float(filled_quantity_total),
            "remaining_order_quantity": float(remaining_quantity),
            "lineage_filled_quantity_total": float(filled_quantity_total),
            "lineage_remaining_quantity": float(remaining_quantity),
            "control_action_order_id": action.action_order_id,
            "control_action_trade_date": action.trade_date,
            "control_action_sequence": int(action.sequence),
            "control_action_kind": action.action_kind,
            "queue_sequence": int(order.metadata.get("order_sequence", 0)) if order.metadata else 0,
            "priority_trade_date": target_priority_metadata["priority_trade_date"],
            "priority_sequence": target_priority_metadata["priority_sequence"],
            "priority_origin_order_id": target_priority_metadata["priority_origin_order_id"],
            "priority_origin_kind": target_priority_metadata["priority_origin_kind"],
            "target_priority_trade_date": target_priority_metadata["priority_trade_date"],
            "target_priority_sequence": target_priority_metadata["priority_sequence"],
            "target_priority_origin_order_id": target_priority_metadata["priority_origin_order_id"],
            "target_priority_origin_kind": target_priority_metadata["priority_origin_kind"],
        }
        if order.metadata:
            if order.metadata.get("lineage_root_order_id") is not None:
                metadata["lineage_root_order_id"] = str(order.metadata["lineage_root_order_id"])
            if order.metadata.get("lineage_path") is not None:
                metadata["lineage_path"] = tuple(str(item) for item in order.metadata["lineage_path"])
        if action.replacement_order_id is not None:
            metadata["replacement_order_id"] = action.replacement_order_id
        if action_order is not None:
            control_priority_metadata = self._priority_metadata_from_order(order=action_order)
            metadata["control_priority_trade_date"] = control_priority_metadata["priority_trade_date"]
            metadata["control_priority_sequence"] = control_priority_metadata["priority_sequence"]
            metadata["control_priority_origin_order_id"] = control_priority_metadata["priority_origin_order_id"]
            metadata["control_priority_origin_kind"] = control_priority_metadata["priority_origin_kind"]
            if action.action_kind == "replace":
                metadata["replacement_requested_quantity"] = float(action_order.quantity)
                metadata["replacement_remaining_quantity"] = max(
                    0.0,
                    float(action_order.quantity - filled_quantity_total),
                )
            if action_order.metadata:
                if action_order.metadata.get("lineage_root_order_id") is not None:
                    metadata["control_lineage_root_order_id"] = str(action_order.metadata["lineage_root_order_id"])
                if action_order.metadata.get("lineage_path") is not None:
                    metadata["control_lineage_path"] = tuple(str(item) for item in action_order.metadata["lineage_path"])
        reason_code = "order_replaced" if action.action_kind == "replace" else "order_cancelled"
        message = (
            "Pending GTC order was replaced before later execution bars."
            if action.action_kind == "replace"
            else "Pending GTC order was cancelled before later execution bars."
        )
        return build_execution_rejection(
            order=order,
            reason_code=reason_code,
            message=message,
            metadata=metadata,
        )

    def _build_control_ack_event(
        self,
        *,
        action: _OrderControlAction,
        action_order: Order,
        target_order: Order,
        remaining_quantity: float,
    ) -> OrderEvent:
        event_type = "replace_acknowledged" if action.action_kind == "replace" else "cancel_acknowledged"
        filled_quantity_total = max(0.0, float(target_order.quantity - remaining_quantity))
        target_priority_metadata = self._priority_metadata_from_order(order=target_order)
        control_priority_metadata = self._priority_metadata_from_order(order=action_order)
        metadata: dict[str, object] = {
            "target_order_id": target_order.order_id,
            "target_trade_date": target_order.trade_date,
            "target_requested_quantity": float(target_order.quantity),
            "lineage_requested_quantity": float(target_order.quantity),
            "filled_quantity_total": float(filled_quantity_total),
            "remaining_target_quantity": float(remaining_quantity),
            "lineage_filled_quantity_total": float(filled_quantity_total),
            "lineage_remaining_quantity": float(remaining_quantity),
            "control_action_kind": action.action_kind,
            "control_action_order_id": action.action_order_id,
            "control_action_trade_date": action.trade_date,
            "control_action_sequence": int(action.sequence),
            "control_scope": "pending_gtc",
            "queue_sequence": int(action_order.metadata.get("order_sequence", action.sequence))
            if action_order.metadata
            else int(action.sequence),
            "priority_trade_date": target_priority_metadata["priority_trade_date"],
            "priority_sequence": target_priority_metadata["priority_sequence"],
            "priority_origin_order_id": target_priority_metadata["priority_origin_order_id"],
            "priority_origin_kind": target_priority_metadata["priority_origin_kind"],
            "target_priority_trade_date": target_priority_metadata["priority_trade_date"],
            "target_priority_sequence": target_priority_metadata["priority_sequence"],
            "target_priority_origin_order_id": target_priority_metadata["priority_origin_order_id"],
            "target_priority_origin_kind": target_priority_metadata["priority_origin_kind"],
            "control_priority_trade_date": control_priority_metadata["priority_trade_date"],
            "control_priority_sequence": control_priority_metadata["priority_sequence"],
            "control_priority_origin_order_id": control_priority_metadata["priority_origin_order_id"],
            "control_priority_origin_kind": control_priority_metadata["priority_origin_kind"],
            "lineage_root_order_id": str(action_order.metadata.get("lineage_root_order_id", action_order.order_id))
            if action_order.metadata
            else action_order.order_id,
            "lineage_path": tuple(str(item) for item in action_order.metadata.get("lineage_path", (action_order.order_id,)))
            if action_order.metadata
            else (action_order.order_id,),
            "target_lineage_root_order_id": str(target_order.metadata.get("lineage_root_order_id", target_order.order_id))
            if target_order.metadata
            else target_order.order_id,
            "target_lineage_path": tuple(str(item) for item in target_order.metadata.get("lineage_path", (target_order.order_id,)))
            if target_order.metadata
            else (target_order.order_id,),
        }
        if action.replacement_order_id is not None:
            metadata["replacement_order_id"] = action.replacement_order_id
            metadata["replacement_requested_quantity"] = float(action_order.quantity)
            metadata["replacement_remaining_quantity"] = max(0.0, float(action_order.quantity - filled_quantity_total))
        message = (
            "Replacement request acknowledged for the pending GTC order."
            if action.action_kind == "replace"
            else "Cancel request acknowledged for the pending GTC order."
        )
        return OrderEvent(
            event_id=f"{action_order.order_id}:event:{event_type}",
            order_id=action_order.order_id,
            trade_date=action.trade_date,
            symbol=action_order.symbol,
            side=action_order.side,
            event_type=event_type,
            message=message,
            metadata=metadata,
        )

    def _limit_order_is_marketable(
        self,
        *,
        side: ExecutionSide,
        limit_price: float | None,
        reference_price: float,
    ) -> bool:
        if limit_price is None:
            raise InvalidEngineRequestError("Limit orders must provide limit_price.")
        if side in {ExecutionSide.BUY, ExecutionSide.BUY_TO_COVER}:
            return float(reference_price) <= float(limit_price) + 1e-9
        return float(reference_price) + 1e-9 >= float(limit_price)

    def _limit_expiration_reason_code(self, *, order: Order) -> str:
        if order.tif is TimeInForce.IOC:
            return "ioc_expired"
        if order.tif is TimeInForce.FOK:
            return "fok_expired"
        return "limit_not_reached"

    def _limit_expiration_message(self, *, order: Order) -> str:
        if order.tif is TimeInForce.IOC:
            return "Immediate-or-cancel limit order did not become marketable on the next execution bar."
        if order.tif is TimeInForce.FOK:
            return "Fill-or-kill order could not be fully executed on the next execution bar."
        return "Limit order did not become marketable on the next execution bar."

    def _order_sort_key(self, order: Order) -> tuple[str, int, str]:
        sequence = int(order.metadata.get("order_sequence", 0)) if order.metadata else 0
        return (order.trade_date, sequence, order.order_id)

    def _order_event_sort_key(self, event: OrderEvent) -> tuple[str, str, int, int, str]:
        metadata = event.metadata
        queue_sequence = int(metadata.get("queue_sequence", metadata.get("control_action_sequence", 0))) if metadata else 0
        priority_trade_date = str(metadata.get("priority_trade_date", event.trade_date)) if metadata else event.trade_date
        priority_sequence = int(metadata.get("priority_sequence", queue_sequence)) if metadata else queue_sequence
        return (
            event.trade_date,
            priority_trade_date,
            priority_sequence,
            queue_sequence,
            event.event_id,
        )

    def _attempt_sort_key(self, attempt: _ResolvedOrderAttempt) -> tuple[int, str, str, int, str, int]:
        sequence = int(attempt.order.metadata.get("order_sequence", 0)) if attempt.order.metadata else 0
        execution_date = attempt.execution_date or "9999-12-31"
        no_execution_flag = 1 if attempt.execution_date is None else 0
        return (
            no_execution_flag,
            execution_date,
            attempt.order.trade_date,
            sequence,
            attempt.order.order_id,
            int(attempt.attempt_index),
        )


    def _max_affordable_buy_quantity(self, *, buying_power: float, fill_price: float) -> float:
        per_share_total = fill_price * (1.0 + self.commission_rate)
        if per_share_total <= 0:
            raise InvalidEngineRequestError("per_share_total must be positive.")
        return self._normalize_fill_quantity(buying_power / per_share_total)

    def _normalize_fill_quantity(self, quantity: float) -> float:
        if quantity <= 0:
            return 0.0
        lots = int(float(quantity) // self.lot_size)
        return float(lots * self.lot_size)

    def _zero_fill_rejection(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
        max_liquidity_qty: float,
        max_cash_qty: float,
        max_position_qty: float,
        settled_cash: float,
        pending_proceeds: float,
        intraday_credit_used: float,
        intraday_credit_headroom: float,
        margin_loan: float,
        margin_headroom: float,
        buying_power: float,
        maintenance_requirement: float,
        maintenance_excess: float,
        maintenance_target_excess: float,
        max_maintenance_qty: float,
        house_maintenance_margin_buffer_ratio: float,
    ):
        common_metadata = self._build_order_attempt_metadata(
            order=order,
            attempt=_ResolvedOrderAttempt(
                order=order,
                next_bar=next_bar,
                execution_date=str(next_bar["trade_date"]),
            ),
            attempt_quantity=float(order.quantity),
        )
        common_metadata["next_bar_trade_date"] = str(next_bar["trade_date"])
        if order.side is ExecutionSide.SELL and max_position_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="no_position",
                message="Sell order had no executable long position.",
                metadata=common_metadata,
            )
        if max_liquidity_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_liquidity",
                message="Next bar liquidity could not satisfy the minimum lot.",
                metadata=common_metadata,
            )
        if order.side is ExecutionSide.BUY and max_maintenance_qty <= 0:
            return build_execution_rejection(
                order=order,
                reason_code="insufficient_maintenance_margin",
                message="Order would breach the configured maintenance margin requirement.",
                metadata={
                    **common_metadata,
                    "maintenance_margin_requirement": maintenance_requirement,
                    "maintenance_margin_excess": maintenance_excess,
                    "maintenance_margin_target_excess": maintenance_target_excess,
                    "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
                },
            )
        return build_execution_rejection(
            order=order,
            reason_code="insufficient_cash",
            message="Buying power could not fund the minimum executable lot.",
            metadata={
                **common_metadata,
                "available_cash": settled_cash,
                "settled_cash": settled_cash,
                "pending_proceeds": pending_proceeds,
                "intraday_credit_used": intraday_credit_used,
                "intraday_credit_headroom": intraday_credit_headroom,
                "margin_loan": margin_loan,
                "margin_headroom": margin_headroom,
                "buying_power": buying_power,
                "maintenance_margin_requirement": maintenance_requirement,
                "maintenance_margin_excess": maintenance_excess,
                "maintenance_margin_target_excess": maintenance_target_excess,
                "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
            },
        )

    def _partial_fill_rejection(
        self,
        *,
        order: Order,
        next_bar: dict[str, object],
        filled_quantity: float,
        max_liquidity_qty: float,
        max_cash_qty: float,
        max_position_qty: float,
        max_maintenance_qty: float,
        house_maintenance_margin_buffer_ratio: float,
        maintenance_target_excess: float,
    ):
        if order.side is ExecutionSide.SELL and max_position_qty < float(order.quantity):
            reason_code = "partial_fill_position_limit"
            message = "Sell order exceeded available long position; remainder was rejected."
        elif max_liquidity_qty < float(order.quantity) and max_liquidity_qty <= max_cash_qty:
            reason_code = "partial_fill_volume_cap"
            message = "Order was partially filled due to next bar liquidity cap."
        elif order.side is ExecutionSide.BUY and max_maintenance_qty < float(order.quantity) and max_maintenance_qty <= max_cash_qty:
            reason_code = "partial_fill_maintenance_margin"
            message = "Order was partially filled due to the maintenance margin requirement."
        else:
            reason_code = "partial_fill_cash_limit"
            message = "Order was partially filled because buying power could not fund the full quantity."

        return build_execution_rejection(
            order=order,
            reason_code=reason_code,
            message=message,
            metadata={
                **self._build_order_attempt_metadata(
                    order=order,
                    attempt=_ResolvedOrderAttempt(
                        order=order,
                        next_bar=next_bar,
                        execution_date=str(next_bar["trade_date"]),
                    ),
                    attempt_quantity=float(order.quantity),
                ),
                "next_bar_trade_date": str(next_bar["trade_date"]),
                "filled_quantity": float(filled_quantity),
                "unfilled_quantity": float(order.quantity - filled_quantity),
                "maintenance_margin_target_excess": maintenance_target_excess,
                "house_maintenance_margin_buffer_ratio": house_maintenance_margin_buffer_ratio,
            },
        )



__all__ = ["LongOnlyNextOpenExecutionPolicy"]


def _resolve_calendar_trade_dates(*, market_data) -> tuple[str, ...]:
    if not market_data.calendar.trade_dates:
        return ()
    dates = pd.to_datetime(list(market_data.calendar.trade_dates), errors="raise")
    ordered = sorted(pd.Timestamp(value).strftime("%Y-%m-%d") for value in dates)
    return tuple(ordered)
