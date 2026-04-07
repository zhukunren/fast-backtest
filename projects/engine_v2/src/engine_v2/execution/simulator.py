"""Minimal long-only execution simulator for Phase 5."""
from __future__ import annotations

import math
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


@dataclass(frozen=True, slots=True)
class _ResolvedOrderAttempt:
    order: Order
    next_bar: dict[str, object] | None
    execution_date: str | None
    attempt_index: int = 1
    attempt_count: int = 1
    candidate_trade_dates: tuple[str, ...] = ()
    is_final_attempt: bool = True


@dataclass(frozen=True, slots=True)
class _OrderControlAction:
    action_order_id: str
    target_order_id: str
    trade_date: str
    action_kind: str
    sequence: int
    replacement_order_id: str | None = None


@dataclass(frozen=True, slots=True)
class _OrderModifyAction:
    action_order_id: str
    target_order_id: str
    trade_date: str
    sequence: int
    quantity: float
    limit_price: float


@dataclass(frozen=True, slots=True)
class _SelectedOrderInteractions:
    executable_order_ids: frozenset[str]
    control_actions: dict[str, _OrderControlAction]
    modify_actions_by_target: dict[str, tuple[_OrderModifyAction, ...]]
    control_rejections: tuple[OrderRejection, ...] = ()


@dataclass(frozen=True, slots=True)
class _DepthLevel:
    level_index: int
    price: float
    quantity: float
    price_col: str
    volume_col: str | None


@dataclass(frozen=True, slots=True)
class _PricedExecution:
    quantity: float
    reference_price: float
    reference_price_source: str
    average_fill_price: float
    gross_amount: float
    fees: float
    taxes: float
    slippage: float
    consumed_levels: tuple[dict[str, object], ...]


@dataclass(frozen=True, slots=True)
class _ForcedLiquidationCandidate:
    side: ExecutionSide
    symbol: str
    quantity: float
    maintenance_burden: float
    candidate_rank: int
    candidate_count: int


@dataclass(slots=True)
class LongOnlyNextOpenExecutionPolicy:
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

    def _is_cancel_only_order(self, *, order: Order) -> bool:
        return (
            order.cancel_target_order_id is not None
            and order.replace_target_order_id is None
            and order.modify_target_order_id is None
            and float(order.quantity) <= 0
        )

    def _is_modify_only_order(self, *, order: Order) -> bool:
        return (
            order.modify_target_order_id is not None
            and order.cancel_target_order_id is None
            and order.replace_target_order_id is None
        )

    def _is_control_only_order(self, *, order: Order) -> bool:
        return self._is_cancel_only_order(order=order) or self._is_modify_only_order(order=order)

    def _is_executable_order(self, *, order: Order, executable_order_ids: frozenset[str]) -> bool:
        return not self._is_control_only_order(order=order) and order.order_id in executable_order_ids

    def _supports_pending_control(self, *, order: Order) -> bool:
        return order.order_type is OrderType.LIMIT and order.tif is TimeInForce.GTC

    def _prepare_orders_for_execution(self, *, orders: Sequence[Order]) -> tuple[Order, ...]:
        order_by_id = {order.order_id: order for order in orders}
        lineage_cache: dict[str, tuple[str, ...]] = {}
        active_stack: set[str] = set()

        def lineage_path_for_order(order_id: str) -> tuple[str, ...]:
            cached = lineage_cache.get(order_id)
            if cached is not None:
                return cached
            order = order_by_id.get(order_id)
            if order is None:
                return (order_id,)
            if order_id in active_stack:
                return (order_id,)
            parent_order_id = order.replace_target_order_id
            if parent_order_id is None or parent_order_id not in order_by_id:
                path = (order_id,)
            else:
                active_stack.add(order_id)
                path = lineage_path_for_order(parent_order_id) + (order_id,)
                active_stack.discard(order_id)
            lineage_cache[order_id] = path
            return path

        prepared: list[Order] = []
        for order in orders:
            queue_sequence = int(order.metadata.get("order_sequence", 0)) if order.metadata else 0
            metadata = dict(order.metadata or {})
            metadata["initial_order_requested_quantity"] = float(order.quantity)
            metadata["priority_trade_date"] = order.trade_date
            metadata["priority_sequence"] = queue_sequence
            metadata["priority_origin_order_id"] = order.order_id
            metadata["priority_origin_kind"] = (
                "replacement_submission"
                if order.replace_target_order_id is not None and not self._is_control_only_order(order=order)
                else "order_submission"
            )
            lineage_path = lineage_path_for_order(order.order_id)
            metadata["lineage_root_order_id"] = lineage_path[0]
            metadata["lineage_path"] = lineage_path
            metadata["lineage_depth"] = len(lineage_path) - 1
            if order.replace_target_order_id is not None:
                metadata["lineage_parent_order_id"] = order.replace_target_order_id
                metadata["replace_target_order_id"] = order.replace_target_order_id
            if order.cancel_target_order_id is not None:
                metadata["cancel_target_order_id"] = order.cancel_target_order_id
            if order.modify_target_order_id is not None:
                metadata["modify_target_order_id"] = order.modify_target_order_id
            prepared.append(replace(order, metadata=metadata))
        return tuple(prepared)

    def _control_action_kind(self, *, order: Order) -> str | None:
        if self._is_cancel_only_order(order=order):
            return "cancel"
        if self._is_modify_only_order(order=order):
            return "modify"
        if order.replace_target_order_id is not None:
            return "replace"
        return None

    def _control_target_order_id(self, *, order: Order) -> str | None:
        if order.cancel_target_order_id is not None:
            return order.cancel_target_order_id
        if order.modify_target_order_id is not None:
            return order.modify_target_order_id
        if order.replace_target_order_id is not None:
            return order.replace_target_order_id
        return None

    def _lineage_root_order_id(self, *, order: Order) -> str:
        if order.metadata and order.metadata.get("lineage_root_order_id") is not None:
            return str(order.metadata["lineage_root_order_id"])
        return order.order_id

    def _lineage_path_for_order(self, *, order: Order) -> tuple[str, ...]:
        if order.metadata and order.metadata.get("lineage_path") is not None:
            return tuple(str(item) for item in order.metadata["lineage_path"])
        return (order.order_id,)

    def _lineage_filled_quantity_total(
        self,
        *,
        order: Order,
        filled_quantity_by_order_id: dict[str, float],
    ) -> float:
        return float(
            sum(float(filled_quantity_by_order_id.get(order_id, 0.0)) for order_id in self._lineage_path_for_order(order=order))
        )

    def _lineage_remaining_quantity(
        self,
        *,
        order: Order,
        filled_quantity_by_order_id: dict[str, float],
    ) -> float:
        return max(
            0.0,
            float(order.quantity - self._lineage_filled_quantity_total(order=order, filled_quantity_by_order_id=filled_quantity_by_order_id)),
        )

    def _mark_active_pending_order(
        self,
        *,
        order: Order,
        active_pending_order_ids: set[str],
        active_pending_order_id_by_root: dict[str, str],
    ) -> None:
        active_pending_order_ids.add(order.order_id)
        active_pending_order_id_by_root[self._lineage_root_order_id(order=order)] = order.order_id

    def _clear_active_pending_order(
        self,
        *,
        order: Order,
        active_pending_order_ids: set[str],
        active_pending_order_id_by_root: dict[str, str],
    ) -> None:
        active_pending_order_ids.discard(order.order_id)
        lineage_root_order_id = self._lineage_root_order_id(order=order)
        if active_pending_order_id_by_root.get(lineage_root_order_id) == order.order_id:
            active_pending_order_id_by_root.pop(lineage_root_order_id, None)

    def _control_target_is_compatible(self, *, order: Order, target_order: Order) -> bool:
        return target_order.symbol == order.symbol and target_order.side is order.side

    def _is_stale_lineage_target(
        self,
        *,
        target_order: Order,
        active_pending_order_id_by_root: dict[str, str],
    ) -> bool:
        active_order_id = active_pending_order_id_by_root.get(self._lineage_root_order_id(order=target_order))
        return active_order_id is not None and active_order_id != target_order.order_id

    def _build_invalid_control_rejection(
        self,
        *,
        order: Order,
        action_kind: str,
        target_order_id: str,
        reason_code: str,
        target_lookup_status: str,
        target_order: Order | None,
    ) -> OrderRejection:
        action_label = {
            "cancel": "Cancel",
            "replace": "Replace",
            "modify": "Modify",
        }[action_kind]
        if reason_code == "incompatible_control_target":
            message = f"{action_label} request targeted a pending GTC order with incompatible symbol/side."
        elif target_lookup_status == "missing_target":
            message = f"{action_label} request referenced a target order that does not exist."
        elif target_lookup_status == "unsupported_target":
            message = f"{action_label} request targeted an order that does not support pending GTC control."
        elif target_lookup_status == "future_target":
            message = f"{action_label} request targeted an order that was not yet active at the action timestamp."
        else:
            message = f"{action_label} request targeted an inactive pending GTC order."
        queue_sequence = int(order.metadata.get("order_sequence", 0)) if order.metadata else 0
        priority_metadata = self._priority_metadata_from_order(order=order)
        metadata: dict[str, object] = {
            "control_action_kind": action_kind,
            "control_scope": "pending_gtc",
            "control_action_order_id": order.order_id,
            "control_action_trade_date": order.trade_date,
            "control_action_sequence": queue_sequence,
            "queue_sequence": queue_sequence,
            "target_order_id": target_order_id,
            "target_lookup_status": target_lookup_status,
            "priority_trade_date": priority_metadata["priority_trade_date"],
            "priority_sequence": priority_metadata["priority_sequence"],
            "priority_origin_order_id": priority_metadata["priority_origin_order_id"],
            "priority_origin_kind": priority_metadata["priority_origin_kind"],
        }
        if order.metadata:
            if order.metadata.get("lineage_root_order_id") is not None:
                metadata["lineage_root_order_id"] = str(order.metadata["lineage_root_order_id"])
            if order.metadata.get("lineage_path") is not None:
                metadata["lineage_path"] = tuple(str(item) for item in order.metadata["lineage_path"])
        if order.replace_target_order_id is not None:
            metadata["replace_target_order_id"] = order.replace_target_order_id
        if order.cancel_target_order_id is not None:
            metadata["cancel_target_order_id"] = order.cancel_target_order_id
        if order.modify_target_order_id is not None:
            metadata["modify_target_order_id"] = order.modify_target_order_id
        if target_order is not None:
            target_priority_metadata = self._priority_metadata_from_order(order=target_order)
            metadata["target_trade_date"] = target_order.trade_date
            metadata["target_symbol"] = target_order.symbol
            metadata["target_side"] = target_order.side.value
            metadata["target_order_type"] = target_order.order_type.value
            metadata["target_time_in_force"] = target_order.tif.value
            metadata["target_priority_trade_date"] = target_priority_metadata["priority_trade_date"]
            metadata["target_priority_sequence"] = target_priority_metadata["priority_sequence"]
            metadata["target_priority_origin_order_id"] = target_priority_metadata["priority_origin_order_id"]
            metadata["target_priority_origin_kind"] = target_priority_metadata["priority_origin_kind"]
            if target_order.metadata:
                if target_order.metadata.get("lineage_root_order_id") is not None:
                    metadata["target_lineage_root_order_id"] = str(target_order.metadata["lineage_root_order_id"])
                if target_order.metadata.get("lineage_path") is not None:
                    metadata["target_lineage_path"] = tuple(str(item) for item in target_order.metadata["lineage_path"])
        return build_execution_rejection(
            order=order,
            reason_code=reason_code,
            message=message,
            metadata=metadata,
        )

    def _select_order_interactions(self, *, orders: Sequence[Order]) -> _SelectedOrderInteractions:
        executable_orders = {
            order.order_id: order
            for order in orders
            if not self._is_control_only_order(order=order)
        }
        active_pending_order_ids: set[str] = set()
        active_pending_order_id_by_root: dict[str, str] = {}
        selected_executable_order_ids: set[str] = set()
        control_actions: dict[str, _OrderControlAction] = {}
        selected_modify_actions: dict[str, list[_OrderModifyAction]] = {}
        control_rejections: list[OrderRejection] = []
        for order in sorted(orders, key=self._order_sort_key):
            action_kind = self._control_action_kind(order=order)
            if action_kind is None:
                selected_executable_order_ids.add(order.order_id)
                if self._supports_pending_control(order=order):
                    self._mark_active_pending_order(
                        order=order,
                        active_pending_order_ids=active_pending_order_ids,
                        active_pending_order_id_by_root=active_pending_order_id_by_root,
                    )
                continue

            if action_kind == "replace":
                selected_executable_order_ids.add(order.order_id)

            target_order_id = self._control_target_order_id(order=order)
            if target_order_id is None:
                if action_kind == "replace":
                    selected_executable_order_ids.discard(order.order_id)
                continue
            target_order = executable_orders.get(target_order_id)
            if target_order is None:
                control_rejections.append(
                    self._build_invalid_control_rejection(
                        order=order,
                        action_kind=action_kind,
                        target_order_id=target_order_id,
                        reason_code="invalid_control_target",
                        target_lookup_status="missing_target",
                        target_order=None,
                    )
                )
                selected_executable_order_ids.discard(order.order_id)
                continue
            if not self._supports_pending_control(order=target_order):
                control_rejections.append(
                    self._build_invalid_control_rejection(
                        order=order,
                        action_kind=action_kind,
                        target_order_id=target_order_id,
                        reason_code="invalid_control_target",
                        target_lookup_status="unsupported_target",
                        target_order=target_order,
                    )
                )
                selected_executable_order_ids.discard(order.order_id)
                continue
            if self._order_sort_key(target_order) > self._order_sort_key(order):
                control_rejections.append(
                    self._build_invalid_control_rejection(
                        order=order,
                        action_kind=action_kind,
                        target_order_id=target_order_id,
                        reason_code="invalid_control_target",
                        target_lookup_status="future_target",
                        target_order=target_order,
                    )
                )
                selected_executable_order_ids.discard(order.order_id)
                continue
            if not self._control_target_is_compatible(order=order, target_order=target_order):
                control_rejections.append(
                    self._build_invalid_control_rejection(
                        order=order,
                        action_kind=action_kind,
                        target_order_id=target_order_id,
                        reason_code="incompatible_control_target",
                        target_lookup_status="incompatible_target",
                        target_order=target_order,
                    )
                )
                selected_executable_order_ids.discard(order.order_id)
                continue
            if target_order_id not in active_pending_order_ids:
                if self._is_stale_lineage_target(
                    target_order=target_order,
                    active_pending_order_id_by_root=active_pending_order_id_by_root,
                ):
                    selected_executable_order_ids.discard(order.order_id)
                    continue
                control_rejections.append(
                    self._build_invalid_control_rejection(
                        order=order,
                        action_kind=action_kind,
                        target_order_id=target_order_id,
                        reason_code="invalid_control_target",
                        target_lookup_status="inactive_target",
                        target_order=target_order,
                    )
                )
                selected_executable_order_ids.discard(order.order_id)
                continue
            if action_kind == "modify":
                selected_modify_actions.setdefault(target_order_id, []).append(
                    _OrderModifyAction(
                        action_order_id=order.order_id,
                        target_order_id=target_order_id,
                        trade_date=order.trade_date,
                        sequence=int(order.metadata.get("order_sequence", 0)) if order.metadata else 0,
                        quantity=float(order.quantity),
                        limit_price=float(order.limit_price or 0.0),
                    )
                )
                continue
            control_actions[target_order_id] = _OrderControlAction(
                action_order_id=order.order_id,
                target_order_id=target_order_id,
                trade_date=order.trade_date,
                action_kind=action_kind,
                sequence=int(order.metadata.get("order_sequence", 0)) if order.metadata else 0,
                replacement_order_id=order.order_id if action_kind == "replace" else None,
            )
            self._clear_active_pending_order(
                order=target_order,
                active_pending_order_ids=active_pending_order_ids,
                active_pending_order_id_by_root=active_pending_order_id_by_root,
            )
            if action_kind == "replace" and self._supports_pending_control(order=order):
                self._mark_active_pending_order(
                    order=order,
                    active_pending_order_ids=active_pending_order_ids,
                    active_pending_order_id_by_root=active_pending_order_id_by_root,
                )

        modify_actions_by_target = {
            target_order_id: tuple(sorted(actions, key=self._order_modify_sort_key))
            for target_order_id, actions in selected_modify_actions.items()
        }
        return _SelectedOrderInteractions(
            executable_order_ids=frozenset(selected_executable_order_ids),
            control_actions=control_actions,
            modify_actions_by_target=modify_actions_by_target,
            control_rejections=tuple(control_rejections),
        )

    def _select_order_modify_actions(self, *, orders: Sequence[Order]) -> dict[str, tuple[_OrderModifyAction, ...]]:
        return self._select_order_interactions(orders=orders).modify_actions_by_target

    def _order_modify_sort_key(self, action: _OrderModifyAction) -> tuple[str, int, str]:
        return (
            action.trade_date,
            int(action.sequence),
            action.action_order_id,
        )

    def _effective_order_for_attempt(
        self,
        *,
        order: Order,
        execution_date: str,
        modify_actions: Sequence[_OrderModifyAction],
    ) -> Order:
        return self._effective_order_for_modify_cutoff(
            order=order,
            modify_actions=modify_actions,
            cutoff_trade_date=execution_date,
        )

    def _effective_order_for_control_action(
        self,
        *,
        order: Order,
        action: _OrderControlAction,
        modify_actions: Sequence[_OrderModifyAction],
    ) -> Order:
        return self._effective_order_for_modify_cutoff(
            order=order,
            modify_actions=modify_actions,
            cutoff_trade_date=action.trade_date,
            cutoff_sequence=int(action.sequence),
            cutoff_order_id=action.action_order_id,
        )

    def _effective_order_for_modify_cutoff(
        self,
        *,
        order: Order,
        modify_actions: Sequence[_OrderModifyAction],
        cutoff_trade_date: str,
        cutoff_sequence: int | None = None,
        cutoff_order_id: str = "",
    ) -> Order:
        active_action: _OrderModifyAction | None = None
        active_index = 0
        for index, action in enumerate(modify_actions, start=1):
            action_sort_key = self._order_modify_sort_key(action)
            if action.trade_date < cutoff_trade_date:
                active_action = action
                active_index = index
                continue
            if cutoff_sequence is not None and action_sort_key < (
                cutoff_trade_date,
                int(cutoff_sequence),
                cutoff_order_id,
            ):
                active_action = action
                active_index = index
                continue
            break
        if active_action is None:
            return order
        return self._apply_modify_action_to_order(
            order=order,
            action=active_action,
            action_index=active_index,
            action_count=len(modify_actions),
        )

    def _apply_modify_action_to_order(
        self,
        *,
        order: Order,
        action: _OrderModifyAction,
        action_index: int,
        action_count: int,
    ) -> Order:
        metadata = dict(order.metadata or {})
        metadata["active_modify_action_order_id"] = action.action_order_id
        metadata["active_modify_trade_date"] = action.trade_date
        metadata["active_modify_requested_quantity"] = float(action.quantity)
        metadata["modify_revision_index"] = int(action_index)
        metadata["modify_revision_count"] = int(action_count)
        metadata["modify_priority_preserved"] = True
        metadata["modified_limit_price"] = float(action.limit_price)
        return replace(
            order,
            quantity=float(action.quantity),
            limit_price=float(action.limit_price),
            metadata=metadata,
        )

    def _build_modify_ack_events(
        self,
        *,
        orders: Sequence[Order],
        modify_actions_by_target: dict[str, tuple[_OrderModifyAction, ...]] | None = None,
    ) -> tuple[OrderEvent, ...]:
        order_by_id = {order.order_id: order for order in orders}
        if modify_actions_by_target is None:
            modify_actions_by_target = self._select_order_modify_actions(orders=orders)
        events: list[OrderEvent] = []
        for target_order_id in sorted(modify_actions_by_target, key=str.casefold):
            target_order = order_by_id[target_order_id]
            target_priority_metadata = self._priority_metadata_from_order(order=target_order)
            previous_quantity = float(target_order.quantity)
            previous_limit_price = target_order.limit_price
            actions = modify_actions_by_target[target_order_id]
            for revision_index, action in enumerate(actions, start=1):
                action_order = order_by_id[action.action_order_id]
                metadata: dict[str, object] = {
                    "target_order_id": target_order_id,
                    "target_trade_date": target_order.trade_date,
                    "previous_requested_quantity": float(previous_quantity),
                    "new_requested_quantity": float(action.quantity),
                    "queue_sequence": int(action.sequence),
                    "control_action_order_id": action.action_order_id,
                    "control_action_trade_date": action.trade_date,
                    "control_action_sequence": int(action.sequence),
                    "control_action_kind": "modify",
                    "control_scope": "pending_gtc",
                    "priority_trade_date": target_priority_metadata["priority_trade_date"],
                    "priority_sequence": target_priority_metadata["priority_sequence"],
                    "priority_origin_order_id": target_priority_metadata["priority_origin_order_id"],
                    "priority_origin_kind": target_priority_metadata["priority_origin_kind"],
                    "target_priority_trade_date": target_priority_metadata["priority_trade_date"],
                    "target_priority_sequence": target_priority_metadata["priority_sequence"],
                    "target_priority_origin_order_id": target_priority_metadata["priority_origin_order_id"],
                    "target_priority_origin_kind": target_priority_metadata["priority_origin_kind"],
                    "modify_revision_index": int(revision_index),
                    "modify_revision_count": int(len(actions)),
                    "modify_priority_preserved": True,
                    "lineage_root_order_id": str(target_order.metadata.get("lineage_root_order_id", target_order.order_id))
                    if target_order.metadata
                    else target_order.order_id,
                    "lineage_path": tuple(str(item) for item in target_order.metadata.get("lineage_path", (target_order.order_id,)))
                    if target_order.metadata
                    else (target_order.order_id,),
                    "target_lineage_root_order_id": str(
                        target_order.metadata.get("lineage_root_order_id", target_order.order_id)
                    )
                    if target_order.metadata
                    else target_order.order_id,
                    "target_lineage_path": tuple(
                        str(item) for item in target_order.metadata.get("lineage_path", (target_order.order_id,))
                    )
                    if target_order.metadata
                    else (target_order.order_id,),
                }
                metadata["modify_quantity_delta"] = float(action.quantity - previous_quantity)
                if previous_limit_price is not None:
                    metadata["previous_limit_price"] = float(previous_limit_price)
                    metadata["modify_limit_price_delta"] = float(action.limit_price - float(previous_limit_price))
                metadata["new_limit_price"] = float(action.limit_price)
                events.append(
                    OrderEvent(
                        event_id=f"{action.action_order_id}:event:modify_acknowledged",
                        order_id=action.action_order_id,
                        trade_date=action.trade_date,
                        symbol=action_order.symbol,
                        side=action_order.side,
                        event_type="modify_acknowledged",
                        message="Modify request acknowledged for the pending GTC order.",
                        metadata=metadata,
                    )
                )
                previous_quantity = float(action.quantity)
                previous_limit_price = float(action.limit_price)
        return tuple(events)

    def _select_order_control_actions(self, *, orders: Sequence[Order]) -> dict[str, _OrderControlAction]:
        return self._select_order_interactions(orders=orders).control_actions

    def _order_control_sort_key(self, *, action: _OrderControlAction) -> tuple[str, int, str]:
        return (
            action.trade_date,
            int(action.sequence),
            action.action_order_id,
        )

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

    def _depth_bases_for_side(self, *, side: ExecutionSide) -> tuple[str | None, str | None, str]:
        if side in {ExecutionSide.BUY, ExecutionSide.BUY_TO_COVER}:
            return self.buy_price_col, self.buy_volume_col, "ask"
        return self.sell_price_col, self.sell_volume_col, "bid"

    def _price_column_for_side(
        self,
        *,
        side: ExecutionSide,
        bar: dict[str, object],
        remaining_liquidity: float | None = None,
    ) -> str:
        levels = self._remaining_depth_levels(side=side, bar=bar, remaining_liquidity=remaining_liquidity)
        for level in levels:
            if level.quantity > 1e-9:
                return level.price_col
        if levels:
            return levels[0].price_col
        price_base, _, _ = self._depth_bases_for_side(side=side)
        if price_base is not None and price_base in bar and bar.get(price_base) is not None:
            return price_base
        return self.open_col

    def _coerce_reference_price(self, *, symbol: str, side: ExecutionSide, bar: dict[str, object]) -> float:
        price_col = self._price_column_for_side(side=side, bar=bar, remaining_liquidity=None)
        if price_col not in bar:
            raise InvalidEngineRequestError(
                f"Price frame for symbol={symbol!r} missing {price_col!r} required for next_open execution."
            )
        return self._coerce_price_from_column(symbol=symbol, column=price_col, bar=bar)

    def _coerce_price_from_column(self, *, symbol: str, column: str, bar: dict[str, object]) -> float:
        try:
            price = float(bar[column])
        except (TypeError, ValueError) as exc:
            raise InvalidEngineRequestError(
                f"Reference price {column!r} for symbol={symbol!r} must be numeric."
            ) from exc
        if pd.isna(price) or price <= 0:
            raise InvalidEngineRequestError(f"Reference price {column!r} for symbol={symbol!r} must be positive.")
        return price

    def _coerce_liquidity_from_column(self, *, column: str, bar: dict[str, object]) -> float:
        try:
            quantity = float(bar[column]) * float(self.max_volume_fraction)
        except (TypeError, ValueError) as exc:
            raise InvalidEngineRequestError(
                f"Execution bar liquidity column {column!r} must be numeric when present."
            ) from exc
        if pd.isna(quantity) or quantity < 0:
            raise InvalidEngineRequestError(
                f"Execution bar liquidity column {column!r} must be non-negative when present."
            )
        return float(quantity)

    def _has_multi_level_depth(self, *, side: ExecutionSide, bar: dict[str, object]) -> bool:
        price_base, volume_base, _ = self._depth_bases_for_side(side=side)
        if price_base is None or volume_base is None:
            return False
        return f"{price_base}_1" in bar or f"{volume_base}_1" in bar

    def _single_level_liquidity_column_for_side(self, *, side: ExecutionSide, bar: dict[str, object]) -> str | None:
        _, preferred, _ = self._depth_bases_for_side(side=side)
        if preferred is not None and preferred in bar and bar.get(preferred) is not None:
            return preferred
        volume_col = self.tradability_guard.volume_col
        if volume_col is not None and volume_col in bar and bar.get(volume_col) is not None:
            return volume_col
        return None

    def _depth_levels_for_side(
        self,
        *,
        symbol: str,
        side: ExecutionSide,
        bar: dict[str, object],
    ) -> tuple[_DepthLevel, ...]:
        price_base, volume_base, _ = self._depth_bases_for_side(side=side)
        levels: list[_DepthLevel] = []
        if self._has_multi_level_depth(side=side, bar=bar):
            if price_base is None or volume_base is None:
                raise InvalidEngineRequestError("Multi-level depth requires side-specific price and volume columns.")
            level_index = 1
            while True:
                price_column = f"{price_base}_{level_index}"
                volume_column = f"{volume_base}_{level_index}"
                if price_column not in bar and volume_column not in bar:
                    break
                if price_column not in bar or volume_column not in bar:
                    raise InvalidEngineRequestError(
                        f"Depth columns for symbol={symbol!r} must provide both {price_column!r} and {volume_column!r}."
                    )
                levels.append(
                    _DepthLevel(
                        level_index=level_index,
                        price=self._coerce_price_from_column(symbol=symbol, column=price_column, bar=bar),
                        quantity=self._coerce_liquidity_from_column(column=volume_column, bar=bar),
                        price_col=price_column,
                        volume_col=volume_column,
                    )
                )
                level_index += 1
        if levels:
            return self._effective_depth_levels(levels=tuple(levels))

        if price_base is not None and price_base in bar and bar.get(price_base) is not None:
            price_column = price_base
        else:
            price_column = self.open_col
        liquidity_column = self._single_level_liquidity_column_for_side(side=side, bar=bar)
        if liquidity_column is None:
            return (
                _DepthLevel(
                    level_index=1,
                    price=self._coerce_price_from_column(symbol=symbol, column=price_column, bar=bar),
                    quantity=float("inf"),
                    price_col=price_column,
                    volume_col=None,
                ),
            )
        return self._effective_depth_levels(
            levels=(
                _DepthLevel(
                    level_index=1,
                    price=self._coerce_price_from_column(symbol=symbol, column=price_column, bar=bar),
                    quantity=self._coerce_liquidity_from_column(column=liquidity_column, bar=bar),
                    price_col=price_column,
                    volume_col=liquidity_column,
                ),
            ),
        )

    def _effective_depth_levels(self, *, levels: tuple[_DepthLevel, ...]) -> tuple[_DepthLevel, ...]:
        if not levels:
            return ()
        if any(level.quantity == float("inf") for level in levels):
            return levels
        executable_total = self._normalize_fill_quantity(sum(float(level.quantity) for level in levels))
        remaining = float(executable_total)
        trimmed: list[_DepthLevel] = []
        for level in levels:
            level_quantity = min(float(level.quantity), remaining)
            trimmed.append(
                _DepthLevel(
                    level_index=level.level_index,
                    price=level.price,
                    quantity=float(level_quantity),
                    price_col=level.price_col,
                    volume_col=level.volume_col,
                )
            )
            remaining = max(0.0, float(remaining - level_quantity))
        return tuple(trimmed)

    def _remaining_depth_levels(
        self,
        *,
        side: ExecutionSide,
        bar: dict[str, object],
        remaining_liquidity: float | None,
        symbol: str | None = None,
    ) -> tuple[_DepthLevel, ...]:
        symbol_name = symbol or str(bar.get("symbol") or "unknown")
        base_levels = self._depth_levels_for_side(symbol=symbol_name, side=side, bar=bar)
        if not base_levels or remaining_liquidity is None or remaining_liquidity == float("inf"):
            return base_levels
        if any(level.quantity == float("inf") for level in base_levels):
            return base_levels
        base_total = sum(float(level.quantity) for level in base_levels)
        effective_remaining = max(0.0, min(float(base_total), float(remaining_liquidity)))
        consumed = max(0.0, float(base_total - effective_remaining))
        remaining_levels: list[_DepthLevel] = []
        for level in base_levels:
            level_quantity = float(level.quantity)
            consumed_here = min(level_quantity, consumed)
            remaining_levels.append(
                _DepthLevel(
                    level_index=level.level_index,
                    price=level.price,
                    quantity=float(level_quantity - consumed_here),
                    price_col=level.price_col,
                    volume_col=level.volume_col,
                )
            )
            consumed = max(0.0, float(consumed - consumed_here))
        return tuple(remaining_levels)

    def _current_reference_price(
        self,
        *,
        symbol: str,
        side: ExecutionSide,
        bar: dict[str, object],
        remaining_liquidity: float | None,
    ) -> tuple[float, str]:
        levels = self._remaining_depth_levels(
            side=side,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            symbol=symbol,
        )
        for level in levels:
            if level.quantity > 1e-9:
                return float(level.price), level.price_col
        if levels:
            return float(levels[0].price), levels[0].price_col
        price_col = self._price_column_for_side(side=side, bar=bar, remaining_liquidity=remaining_liquidity)
        return self._coerce_price_from_column(symbol=symbol, column=price_col, bar=bar), price_col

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

    def _liquidity_column_for_side(self, *, side: ExecutionSide, bar: dict[str, object]) -> str | None:
        levels = self._remaining_depth_levels(side=side, bar=bar, remaining_liquidity=None)
        if len(levels) > 1:
            return None
        if levels and levels[0].volume_col is not None:
            return levels[0].volume_col
        return self._single_level_liquidity_column_for_side(side=side, bar=bar)

    def _liquidity_pool_name(self, *, side: ExecutionSide, bar: dict[str, object]) -> str:
        if self._has_multi_level_depth(side=side, bar=bar):
            _, _, pool_side = self._depth_bases_for_side(side=side)
            return f"{pool_side}_depth"
        liquidity_column = self._liquidity_column_for_side(side=side, bar=bar)
        return liquidity_column if liquidity_column is not None else "unbounded"

    def _liquidity_key(
        self,
        *,
        symbol: str,
        trade_date: str,
        side: ExecutionSide,
        bar: dict[str, object],
    ) -> tuple[str, str, str]:
        return (symbol, trade_date, self._liquidity_pool_name(side=side, bar=bar))

    def _max_liquidity_quantity(
        self,
        *,
        side: ExecutionSide,
        bar: dict[str, object],
        requested_quantity: float,
        remaining_liquidity: float | None = None,
        limit_price: float | None = None,
    ) -> float:
        capacity = self._executable_liquidity_quantity(
            side=side,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            limit_price=limit_price,
        )
        return min(float(requested_quantity), float(capacity))

    def _bar_liquidity_capacity(self, *, side: ExecutionSide, bar: dict[str, object]) -> float:
        levels = self._remaining_depth_levels(side=side, bar=bar, remaining_liquidity=float("inf"))
        if not levels:
            return float("inf")
        if any(level.quantity == float("inf") for level in levels):
            return float("inf")
        return float(sum(float(level.quantity) for level in levels))

    def _executable_liquidity_quantity(
        self,
        *,
        side: ExecutionSide,
        bar: dict[str, object],
        remaining_liquidity: float | None,
        limit_price: float | None,
    ) -> float:
        levels = self._remaining_depth_levels(side=side, bar=bar, remaining_liquidity=remaining_liquidity)
        total = 0.0
        for level in levels:
            if level.quantity <= 1e-9:
                continue
            if limit_price is not None and not self._limit_order_is_marketable(
                side=side,
                limit_price=limit_price,
                reference_price=level.price,
            ):
                break
            total += float(level.quantity)
        return self._normalize_fill_quantity(total)

    def _price_execution_from_depth(
        self,
        *,
        symbol: str,
        side: ExecutionSide,
        bar: dict[str, object],
        requested_quantity: float,
        remaining_liquidity: float | None,
        limit_price: float | None = None,
        enforce_lot_size: bool = True,
    ) -> _PricedExecution:
        levels = self._remaining_depth_levels(
            side=side,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            symbol=symbol,
        )
        reference_price, reference_source = self._current_reference_price(
            symbol=symbol,
            side=side,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
        )
        remaining_quantity = float(requested_quantity)
        filled_quantity = 0.0
        gross_amount = 0.0
        slippage_total = 0.0
        consumed_levels: list[dict[str, object]] = []
        for level in levels:
            if remaining_quantity <= 1e-9:
                break
            if level.quantity <= 1e-9:
                continue
            if limit_price is not None and not self._limit_order_is_marketable(
                side=side,
                limit_price=limit_price,
                reference_price=level.price,
            ):
                break
            take_quantity = min(float(level.quantity), remaining_quantity)
            executed_price, per_share_slippage = self.slippage_model.apply(
                side=side,
                reference_price=level.price,
                quantity=1.0,
            )
            gross_amount += float(take_quantity * executed_price)
            slippage_total += float(take_quantity * per_share_slippage)
            filled_quantity += float(take_quantity)
            consumed_levels.append(
                {
                    "level_index": int(level.level_index),
                    "price_source": level.price_col,
                    "volume_source": level.volume_col,
                    "reference_price": float(level.price),
                    "executed_price": float(executed_price),
                    "quantity": float(take_quantity),
                    "level_liquidity_before": None if level.quantity == float("inf") else float(level.quantity),
                    "level_liquidity_after": (
                        None
                        if level.quantity == float("inf")
                        else float(max(0.0, float(level.quantity - take_quantity)))
                    ),
                }
            )
            remaining_quantity = max(0.0, float(remaining_quantity - take_quantity))
        executed_quantity = (
            self._normalize_fill_quantity(filled_quantity)
            if enforce_lot_size
            else float(filled_quantity)
        )
        if executed_quantity + 1e-9 < float(requested_quantity):
            raise InvalidEngineRequestError("Depth execution could not satisfy the requested quantity.")
        if executed_quantity <= 0:
            raise InvalidEngineRequestError("Depth execution produced zero quantity.")
        average_fill_price = float(gross_amount / float(filled_quantity))
        return _PricedExecution(
            quantity=float(executed_quantity),
            reference_price=float(reference_price),
            reference_price_source=reference_source,
            average_fill_price=average_fill_price,
            gross_amount=float(gross_amount),
            fees=self.fee_model.estimate(notional=float(gross_amount)),
            taxes=self.tax_model.estimate(side=side, notional=float(gross_amount)),
            slippage=float(slippage_total),
            consumed_levels=tuple(consumed_levels),
        )

    def _max_affordable_quantity_from_depth(
        self,
        *,
        side: ExecutionSide,
        symbol: str,
        bar: dict[str, object],
        remaining_liquidity: float | None,
        buying_power: float,
        limit_price: float | None = None,
    ) -> float:
        if buying_power == float("inf"):
            return self._max_liquidity_quantity(
                side=side,
                bar=bar,
                requested_quantity=float("inf"),
                remaining_liquidity=remaining_liquidity,
                limit_price=limit_price,
            )
        levels = self._remaining_depth_levels(
            side=side,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            symbol=symbol,
        )
        remaining_power = float(max(0.0, buying_power))
        total_quantity = 0.0
        for level in levels:
            if remaining_power <= 1e-9:
                break
            if level.quantity <= 1e-9:
                continue
            if limit_price is not None and not self._limit_order_is_marketable(
                side=side,
                limit_price=limit_price,
                reference_price=level.price,
            ):
                break
            executed_price, _ = self.slippage_model.apply(
                side=side,
                reference_price=level.price,
                quantity=1.0,
            )
            per_share_total = float(
                executed_price
                + self.fee_model.estimate(notional=float(executed_price))
                + self.tax_model.estimate(side=side, notional=float(executed_price))
            )
            if per_share_total <= 0:
                raise InvalidEngineRequestError("per_share_total must be positive.")
            affordable_here = min(float(level.quantity), float(remaining_power / per_share_total))
            total_quantity += float(affordable_here)
            remaining_power = max(0.0, float(remaining_power - affordable_here * per_share_total))
        return self._normalize_fill_quantity(total_quantity)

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

    def _consume_bar_liquidity(self, *, remaining_liquidity: float, consumed_quantity: float) -> float:
        if remaining_liquidity == float("inf"):
            return remaining_liquidity
        return max(0.0, float(remaining_liquidity - consumed_quantity))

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


__all__ = ["LongOnlyNextOpenExecutionPolicy"]


def _resolve_calendar_trade_dates(*, market_data) -> tuple[str, ...]:
    if not market_data.calendar.trade_dates:
        return ()
    dates = pd.to_datetime(list(market_data.calendar.trade_dates), errors="raise")
    ordered = sorted(pd.Timestamp(value).strftime("%Y-%m-%d") for value in dates)
    return tuple(ordered)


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
