"""GTC control-order helpers for Engine V2 execution simulators."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Sequence

from engine_v2.domain.enums import OrderType, TimeInForce
from engine_v2.domain.events import OrderEvent
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection

from .rejections import build_execution_rejection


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


class LongOnlyOrderControlMixin:
    """Shared pending-GTC control-order helpers for next-open policies."""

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
                    metadata["control_lineage_path"] = tuple(
                        str(item) for item in action_order.metadata["lineage_path"]
                    )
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
            "lineage_path": tuple(
                str(item) for item in action_order.metadata.get("lineage_path", (action_order.order_id,))
            )
            if action_order.metadata
            else (action_order.order_id,),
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
        if action.replacement_order_id is not None:
            metadata["replacement_order_id"] = action.replacement_order_id
            metadata["replacement_requested_quantity"] = float(action_order.quantity)
            metadata["replacement_remaining_quantity"] = max(
                0.0,
                float(action_order.quantity - filled_quantity_total),
            )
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

    def _select_order_control_actions(self, *, orders: Sequence[Order]) -> dict[str, _OrderControlAction]:
        return self._select_order_interactions(orders=orders).control_actions

    def _order_control_sort_key(self, *, action: _OrderControlAction) -> tuple[str, int, str]:
        return (
            action.trade_date,
            int(action.sequence),
            action.action_order_id,
        )


__all__ = [
    "LongOnlyOrderControlMixin",
    "_OrderControlAction",
    "_OrderModifyAction",
    "_SelectedOrderInteractions",
]
