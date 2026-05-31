"""Minimal long-only execution simulator for Phase 5."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Sequence

import pandas as pd
from pandas.api.types import is_datetime64_any_dtype

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import PendingCashBucket
from engine_v2.domain.enums import ExecutionSide, ExecutionTiming, OrderType, TimeInForce
from engine_v2.domain.events import OrderEvent
from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection

from .fees import PercentageFeeModel
from .margin import effective_max_margin_loan
from .protocols import ExecutionResult
from .rejections import build_execution_rejection
from .slippage import BpsSlippageModel
from .taxes import SellOnlyPercentageTaxModel
from .tradability import TradabilityGuard
from .order_control import (
    LongOnlyOrderControlMixin,
    _SelectedOrderInteractions,
)
from .cash_margin_closeout import LongOnlyCashMarginCloseoutMixin
from .orderbook_liquidity import LongOnlyOrderbookLiquidityMixin
from .fill_rejections import LongOnlyFillRejectionMixin
from .attempt_orchestration import ExecutionAttemptOrchestrationMixin
from .attempt_decisions import (
    build_long_only_fill_metadata,
    decide_long_only_attempt_quantity,
)
from .fill_state_transitions import apply_long_only_fill_transition
from .run_end_orchestration import finalize_long_only_run_end
from .terminal_rejections import (
    prepare_next_bar_attempt_context,
    reject_long_only_non_fill_attempt,
    reject_long_only_unfilled_residual,
    reject_missing_next_bar_attempt,
    reject_preflight_attempt,
)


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
    ExecutionAttemptOrchestrationMixin,
    LongOnlyFillRejectionMixin,
    LongOnlyCashMarginCloseoutMixin,
    LongOnlyOrderbookLiquidityMixin,
    LongOnlyOrderControlMixin,
):
    """Fill BUY/SELL orders using side-specific daily timing rules."""

    commission_rate: float = 0.0
    min_commission: float = 0.0
    stamp_duty_rate: float = 0.0
    slippage_bps: float = 0.0
    lot_size: int = 1
    buy_timing: str = "next_open"
    sell_timing: str = "next_open"
    volume_limit_enabled: bool = True
    max_volume_fraction: float = 1.0
    open_col: str = "open"
    signal_close_price_col: str = "close"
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
    _price_frame_cache: dict[tuple[int, int], tuple[pd.DatetimeIndex, pd.DataFrame]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        if self.lot_size <= 0:
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.lot_size must be positive.")
        self.buy_timing = _normalize_side_execution_timing(
            self.buy_timing,
            field_name="LongOnlyNextOpenExecutionPolicy.buy_timing",
            allowed=("next_open",),
        )
        self.sell_timing = _normalize_side_execution_timing(
            self.sell_timing,
            field_name="LongOnlyNextOpenExecutionPolicy.sell_timing",
            allowed=("next_open", "signal_close"),
        )
        if self.max_volume_fraction <= 0:
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.max_volume_fraction must be positive.")
        if self.commission_rate < 0:
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.commission_rate must be non-negative.")
        if self.min_commission < 0:
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.min_commission must be non-negative.")
        if self.stamp_duty_rate < 0:
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.stamp_duty_rate must be non-negative.")
        if not str(self.signal_close_price_col).strip():
            raise InvalidEngineRequestError("LongOnlyNextOpenExecutionPolicy.signal_close_price_col must be non-empty.")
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
        self.fee_model = PercentageFeeModel(rate=self.commission_rate, min_fee=self.min_commission)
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
        self._price_frame_cache.clear()

        simulation_inputs = self._prepare_simulation_inputs(orders=orders)
        fills: list[Fill] = []
        events = list(simulation_inputs.initial_events)
        rejections = list(simulation_inputs.initial_rejections)
        prepared_orders = simulation_inputs.prepared_orders
        selected_interactions = simulation_inputs.selected_interactions
        order_by_id = simulation_inputs.order_by_id
        control_actions = simulation_inputs.control_actions
        modify_actions_by_target = simulation_inputs.modify_actions_by_target
        executable_orders = simulation_inputs.executable_orders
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
        runtime_state = self._initialize_attempt_runtime_state(executable_orders=executable_orders)

        for attempt in self._resolve_order_attempts(
            orders=prepared_orders,
            market_data=market_data,
            selected_interactions=selected_interactions,
        ):
            prepared_attempt = self._prepare_execution_attempt(
                attempt=attempt,
                control_actions=control_actions,
                runtime_state=runtime_state,
            )
            if prepared_attempt is None:
                continue
            original_order = prepared_attempt.original_order
            order = prepared_attempt.order
            control_action = prepared_attempt.control_action
            attempt_metadata = prepared_attempt.attempt_metadata
            if original_order.side not in {ExecutionSide.BUY, ExecutionSide.SELL}:
                raise InvalidEngineRequestError("Phase 5 execution policy only supports BUY/SELL orders.")

            if attempt.execution_date is not None and attempt.execution_date != runtime_state.active_execution_date:
                settled_cash, pending_proceeds, intraday_credit_used, margin_loan = self._roll_cash_state_to_execution_date(
                    settled_cash=settled_cash,
                    pending_proceeds=pending_proceeds,
                    intraday_credit_used=intraday_credit_used,
                    margin_loan=margin_loan,
                    max_margin_loan=max_margin_loan,
                    from_date=runtime_state.active_execution_date,
                    to_date=attempt.execution_date,
                    trade_dates=calendar_trade_dates,
                    margin_interest_daily_rate=margin_interest_daily_rate,
                )
                runtime_state.active_execution_date = attempt.execution_date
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
            if reject_missing_next_bar_attempt(
                policy=self,
                original_order=original_order,
                order=order,
                attempt=attempt,
                attempt_metadata=attempt_metadata,
                runtime_state=runtime_state,
                rejections=rejections,
            ):
                continue
            context = prepare_next_bar_attempt_context(
                policy=self,
                order=order,
                attempt=attempt,
                attempt_metadata=attempt_metadata,
                remaining_liquidity_by_bar=remaining_liquidity_by_bar,
            )
            next_bar = context.next_bar
            liquidity_key = context.liquidity_key
            remaining_liquidity_before = context.remaining_liquidity_before
            if reject_preflight_attempt(
                policy=self,
                original_order=original_order,
                order=order,
                attempt=attempt,
                control_action=control_action,
                attempt_metadata=attempt_metadata,
                runtime_state=runtime_state,
                rejections=rejections,
                context=context,
            ):
                continue

            decision = decide_long_only_attempt_quantity(
                policy=self,
                order=order,
                next_bar=next_bar,
                market_data=market_data,
                remaining_liquidity_before=remaining_liquidity_before,
                settled_cash=settled_cash,
                pending_proceeds=pending_proceeds,
                open_positions=open_positions,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                calendar_trade_dates=calendar_trade_dates,
                settlement_lag=settlement_lag,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            fill_quantity = decision.fill_quantity
            if reject_long_only_non_fill_attempt(
                policy=self,
                original_order=original_order,
                order=order,
                attempt=attempt,
                control_action=control_action,
                attempt_metadata=attempt_metadata,
                runtime_state=runtime_state,
                rejections=rejections,
                next_bar=next_bar,
                decision=decision,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                continue

            priced_execution = self._price_execution_from_depth(
                symbol=order.symbol,
                side=order.side,
                bar=next_bar,
                requested_quantity=fill_quantity,
                remaining_liquidity=remaining_liquidity_before,
                limit_price=order.limit_price if order.order_type is OrderType.LIMIT else None,
            )
            fill_metadata = build_long_only_fill_metadata(
                attempt_metadata=attempt_metadata,
                order=order,
                run_execution_timing=run_spec.execution_timing,
                decision=decision,
                priced_execution=priced_execution,
                remaining_liquidity_before=remaining_liquidity_before,
                liquidity_pool=self._liquidity_pool_name(side=order.side, bar=next_bar),
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            fill_metadata["position_quantity_before"] = float(open_positions.get(order.symbol, 0.0))
            transition = apply_long_only_fill_transition(
                policy=self,
                runtime_state=runtime_state,
                original_order=original_order,
                order=order,
                attempt=attempt,
                next_bar=next_bar,
                market_data=market_data,
                priced_execution=priced_execution,
                fill_quantity=fill_quantity,
                fill_metadata=fill_metadata,
                settled_cash=settled_cash,
                pending_proceeds=pending_proceeds,
                open_positions=open_positions,
                intraday_credit_used=intraday_credit_used,
                intraday_credit_limit=intraday_credit_limit,
                margin_loan=margin_loan,
                max_margin_loan=max_margin_loan,
                calendar_trade_dates=calendar_trade_dates,
                settlement_lag=settlement_lag,
                remaining_liquidity_before=remaining_liquidity_before,
                liquidity_key=liquidity_key,
                remaining_liquidity_by_bar=remaining_liquidity_by_bar,
                long_maintenance_margin_ratio=long_maintenance_margin_ratio,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            )
            settled_cash = transition.settled_cash
            pending_proceeds = transition.pending_proceeds
            open_positions = transition.open_positions
            intraday_credit_used = transition.intraday_credit_used
            margin_loan = transition.margin_loan
            fills.append(transition.fill)
            lineage_filled_quantity_after = transition.lineage_filled_quantity_after
            lineage_remaining_quantity_after = transition.lineage_remaining_quantity_after
            if reject_long_only_unfilled_residual(
                policy=self,
                original_order=original_order,
                order=order,
                attempt=attempt,
                control_action=control_action,
                attempt_metadata=attempt_metadata,
                runtime_state=runtime_state,
                rejections=rejections,
                next_bar=next_bar,
                fill_quantity=fill_quantity,
                decision=decision,
                lineage_filled_quantity_after=lineage_filled_quantity_after,
                lineage_remaining_quantity_after=lineage_remaining_quantity_after,
                house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            ):
                continue
        finalize_long_only_run_end(
            policy=self,
            runtime_state=runtime_state,
            run_trade_dates=run_trade_dates,
            calendar_trade_dates=calendar_trade_dates,
            market_data=market_data,
            settled_cash=settled_cash,
            pending_proceeds=pending_proceeds,
            open_positions=open_positions,
            intraday_credit_used=intraday_credit_used,
            intraday_credit_limit=intraday_credit_limit,
            margin_loan=margin_loan,
            max_margin_loan=max_margin_loan,
            margin_interest_daily_rate=margin_interest_daily_rate,
            settlement_lag=settlement_lag,
            long_maintenance_margin_ratio=long_maintenance_margin_ratio,
            house_maintenance_margin_buffer_ratio=house_maintenance_margin_buffer_ratio,
            remaining_liquidity_by_bar=remaining_liquidity_by_bar,
            fills=fills,
            rejections=rejections,
        )
        self._finalize_pending_control_actions(
            executable_orders=executable_orders,
            control_actions=control_actions,
            modify_actions_by_target=modify_actions_by_target,
            runtime_state=runtime_state,
            order_by_id=order_by_id,
            events=events,
            rejections=rejections,
        )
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
            needs_pending_candidates = order.order_type is OrderType.LIMIT and order.tif is TimeInForce.GTC
            all_candidate_bars = self._lookup_candidate_bars(
                symbol=order.symbol,
                trade_date=order.trade_date,
                side=order.side,
                market_data=market_data,
                max_candidates=None if needs_pending_candidates else 1,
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


    def _lookup_candidate_bars(
        self,
        *,
        symbol: str,
        trade_date: str,
        side: ExecutionSide,
        market_data,
        max_candidates: int | None = None,
    ) -> tuple[dict[str, object], ...]:
        frame = market_data.prices.frames.get(symbol)
        if not isinstance(frame, pd.DataFrame):
            raise InvalidEngineRequestError(f"Missing price frame for symbol={symbol!r}.")
        if "trade_date" not in frame.columns:
            raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing 'trade_date'.")

        dates, normalized = self._normalized_price_frame(frame)
        signal_date = pd.Timestamp(trade_date)
        timing = self._timing_for_side(side=side)
        if timing == "next_open":
            start_position = int(dates.searchsorted(signal_date, side="right"))
            candidate_rows = normalized.iloc[start_position:]
        elif timing == "signal_close":
            start_position = int(dates.searchsorted(signal_date, side="left"))
            end_position = int(dates.searchsorted(signal_date, side="right"))
            candidate_rows = normalized.iloc[start_position:end_position]
        else:
            raise InvalidEngineRequestError(f"Unsupported execution timing {timing!r}.")
        if candidate_rows.empty:
            return ()
        if max_candidates is not None:
            candidate_rows = candidate_rows.iloc[:max(0, int(max_candidates))]

        rows: list[dict[str, object]] = []
        for _, row in candidate_rows.iterrows():
            payload = row.to_dict()
            payload["trade_date"] = pd.Timestamp(payload["trade_date"]).strftime("%Y-%m-%d")
            rows.append(payload)
        return tuple(rows)

    def _normalized_price_frame(self, frame: pd.DataFrame) -> tuple[pd.DatetimeIndex, pd.DataFrame]:
        cache_key = (id(frame), len(frame))
        cached = self._price_frame_cache.get(cache_key)
        if cached is not None:
            return cached

        dates = frame["trade_date"]
        normalized = frame
        if not is_datetime64_any_dtype(dates):
            normalized = frame.copy()
            normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
            dates = normalized["trade_date"]
        if not dates.is_monotonic_increasing:
            normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
            dates = normalized["trade_date"]
        elif normalized.index.has_duplicates or not normalized.index.equals(pd.RangeIndex(len(normalized))):
            normalized = normalized.reset_index(drop=True)
            dates = normalized["trade_date"]
        out = (pd.DatetimeIndex(dates), normalized)
        self._price_frame_cache[cache_key] = out
        return out

    def _timing_for_side(self, *, side: ExecutionSide) -> str:
        if side in {ExecutionSide.BUY, ExecutionSide.BUY_TO_COVER, ExecutionSide.SHORT_SELL}:
            return self.buy_timing
        return self.sell_timing

    def _depth_bases_for_side(self, *, side: ExecutionSide) -> tuple[str | None, str | None, str]:
        price_base, volume_base, pool_side = LongOnlyOrderbookLiquidityMixin._depth_bases_for_side(
            self,
            side=side,
        )
        if self._timing_for_side(side=side) == "signal_close":
            return self.signal_close_price_col, volume_base, pool_side
        return price_base, volume_base, pool_side

    def _has_multi_level_depth(self, *, side: ExecutionSide, bar: dict[str, object]) -> bool:
        if self._timing_for_side(side=side) == "signal_close":
            return False
        return LongOnlyOrderbookLiquidityMixin._has_multi_level_depth(self, side=side, bar=bar)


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
            "order_execution_timing": self._timing_for_side(side=order.side),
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
            for key, value in order.metadata.items():
                if str(key).startswith(("grid_", "pyramid_")):
                    metadata[str(key)] = value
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
        if fill_price <= 0:
            raise InvalidEngineRequestError("per_share_total must be positive.")
        affordable_notional = float(buying_power - self.min_commission)
        if affordable_notional <= 0:
            return 0.0
        per_share_total = fill_price * (1.0 + self.commission_rate)
        if per_share_total <= 0:
            raise InvalidEngineRequestError("per_share_total must be positive.")
        return self._normalize_fill_quantity(affordable_notional / per_share_total)

    def _normalize_fill_quantity(self, quantity: float) -> float:
        if quantity <= 0:
            return 0.0
        lots = int(float(quantity) // self.lot_size)
        return float(lots * self.lot_size)

__all__ = ["LongOnlyNextOpenExecutionPolicy"]


def _resolve_calendar_trade_dates(*, market_data) -> tuple[str, ...]:
    if not market_data.calendar.trade_dates:
        return ()
    dates = pd.to_datetime(list(market_data.calendar.trade_dates), errors="raise")
    ordered = sorted(pd.Timestamp(value).strftime("%Y-%m-%d") for value in dates)
    return tuple(ordered)


def _normalize_side_execution_timing(
    value: object,
    *,
    field_name: str,
    allowed: tuple[str, ...],
) -> str:
    normalized = str(value or "").strip().lower()
    if normalized == "close":
        normalized = "signal_close"
    if normalized not in allowed:
        allowed_text = ", ".join(allowed)
        raise InvalidEngineRequestError(f"{field_name} must be one of: {allowed_text}.")
    return normalized
