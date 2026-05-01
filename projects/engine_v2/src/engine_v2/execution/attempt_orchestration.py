"""Shared simulate-loop orchestration helpers for execution policies."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, Sequence

from engine_v2.domain.events import OrderEvent
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection

from .order_control import _OrderControlAction, _OrderModifyAction, _SelectedOrderInteractions


class _ResolvedOrderAttemptLike(Protocol):
    order: Order
    next_bar: dict[str, object] | None
    execution_date: str | None
    attempt_index: int
    attempt_count: int
    candidate_trade_dates: tuple[str, ...]
    is_final_attempt: bool


@dataclass(frozen=True, slots=True)
class _PreparedSimulationInputs:
    prepared_orders: tuple[Order, ...]
    selected_interactions: _SelectedOrderInteractions
    order_by_id: dict[str, Order]
    control_actions: dict[str, _OrderControlAction]
    modify_actions_by_target: dict[str, tuple[_OrderModifyAction, ...]]
    executable_orders: tuple[Order, ...]
    initial_events: tuple[OrderEvent, ...]
    initial_rejections: tuple[OrderRejection, ...]


@dataclass(slots=True)
class _AttemptRuntimeState:
    active_execution_date: str | None = None
    remaining_quantity_by_order: dict[str, float] = field(default_factory=dict)
    filled_quantity_by_order_id: dict[str, float] = field(default_factory=dict)
    last_modify_action_by_order: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _PreparedExecutionAttempt:
    original_order: Order
    order: Order
    control_action: _OrderControlAction | None
    lineage_filled_quantity_before: float
    remaining_quantity: float
    attempt_metadata: dict[str, object]


class ExecutionAttemptOrchestrationMixin:
    """Shared simulate-loop scaffolding for next-open execution policies."""

    def _prepare_simulation_inputs(self, *, orders: Sequence[Order]) -> _PreparedSimulationInputs:
        prepared_orders = self._prepare_orders_for_execution(orders=orders)
        selected_interactions = self._select_order_interactions(orders=prepared_orders)
        control_actions = selected_interactions.control_actions
        modify_actions_by_target = selected_interactions.modify_actions_by_target
        initial_events = tuple(
            self._build_modify_ack_events(
                orders=prepared_orders,
                modify_actions_by_target=modify_actions_by_target,
            )
        )
        executable_orders = tuple(
            order
            for order in prepared_orders
            if self._is_executable_order(
                order=order,
                executable_order_ids=selected_interactions.executable_order_ids,
            )
        )
        return _PreparedSimulationInputs(
            prepared_orders=prepared_orders,
            selected_interactions=selected_interactions,
            order_by_id={order.order_id: order for order in prepared_orders},
            control_actions=control_actions,
            modify_actions_by_target=modify_actions_by_target,
            executable_orders=executable_orders,
            initial_events=initial_events,
            initial_rejections=selected_interactions.control_rejections,
        )

    def _initialize_attempt_runtime_state(self, *, executable_orders: Sequence[Order]) -> _AttemptRuntimeState:
        return _AttemptRuntimeState(
            remaining_quantity_by_order={order.order_id: float(order.quantity) for order in executable_orders},
            filled_quantity_by_order_id={order.order_id: 0.0 for order in executable_orders},
        )

    def _prepare_execution_attempt(
        self,
        *,
        attempt: _ResolvedOrderAttemptLike,
        control_actions: dict[str, _OrderControlAction],
        runtime_state: _AttemptRuntimeState,
    ) -> _PreparedExecutionAttempt | None:
        original_order = attempt.order
        control_action = control_actions.get(original_order.order_id)
        active_modify_action_order_id = (
            str(original_order.metadata.get("active_modify_action_order_id"))
            if original_order.metadata and original_order.metadata.get("active_modify_action_order_id") is not None
            else None
        )
        if active_modify_action_order_id is not None:
            if runtime_state.last_modify_action_by_order.get(original_order.order_id) != active_modify_action_order_id:
                runtime_state.remaining_quantity_by_order[original_order.order_id] = self._lineage_remaining_quantity(
                    order=original_order,
                    filled_quantity_by_order_id=runtime_state.filled_quantity_by_order_id,
                )
                runtime_state.last_modify_action_by_order[original_order.order_id] = active_modify_action_order_id
        lineage_filled_quantity_before = self._lineage_filled_quantity_total(
            order=original_order,
            filled_quantity_by_order_id=runtime_state.filled_quantity_by_order_id,
        )
        remaining_quantity = min(
            float(runtime_state.remaining_quantity_by_order.get(original_order.order_id, original_order.quantity)),
            max(0.0, float(original_order.quantity - lineage_filled_quantity_before)),
        )
        if remaining_quantity <= 0:
            return None
        attempt_metadata = self._build_order_attempt_metadata(
            order=original_order,
            attempt=attempt,
            attempt_quantity=remaining_quantity,
        )
        attempt_metadata["lineage_requested_quantity"] = float(original_order.quantity)
        attempt_metadata["lineage_filled_quantity_before"] = float(lineage_filled_quantity_before)
        attempt_metadata["lineage_remaining_quantity_before"] = float(remaining_quantity)
        return _PreparedExecutionAttempt(
            original_order=original_order,
            order=self._build_attempt_order(order=original_order, quantity=remaining_quantity),
            control_action=control_action,
            lineage_filled_quantity_before=lineage_filled_quantity_before,
            remaining_quantity=remaining_quantity,
            attempt_metadata=attempt_metadata,
        )

    def _finalize_pending_control_actions(
        self,
        *,
        executable_orders: Sequence[Order],
        control_actions: dict[str, _OrderControlAction],
        modify_actions_by_target: dict[str, tuple[_OrderModifyAction, ...]],
        runtime_state: _AttemptRuntimeState,
        order_by_id: dict[str, Order],
        events: list[OrderEvent],
        rejections: list[OrderRejection],
    ) -> None:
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
                float(runtime_state.remaining_quantity_by_order.get(order.order_id, current_order.quantity)),
                self._lineage_remaining_quantity(
                    order=current_order,
                    filled_quantity_by_order_id=runtime_state.filled_quantity_by_order_id,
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
            runtime_state.remaining_quantity_by_order[order.order_id] = 0.0


__all__ = [
    "ExecutionAttemptOrchestrationMixin",
    "_AttemptRuntimeState",
    "_PreparedExecutionAttempt",
    "_PreparedSimulationInputs",
]
