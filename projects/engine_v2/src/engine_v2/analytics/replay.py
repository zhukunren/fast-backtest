"""Execution replay helpers for Engine V2 analytics."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from engine_v2.domain.events import OrderEvent
from engine_v2.domain.fills import Fill
from engine_v2.domain.rejections import OrderRejection


def build_execution_replay(
    *,
    fills: Sequence[Fill],
    events: Sequence[OrderEvent],
    rejections: Sequence[OrderRejection],
) -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    for fill in fills:
        metadata = dict(fill.metadata)
        rows.append(
            {
                "record_type": "fill",
                "record_id": fill.fill_id,
                "order_id": fill.order_id,
                "stage": "execution",
                "trade_date": fill.trade_date,
                "symbol": fill.symbol,
                "side": fill.side.value,
                "event_code": "fill",
                "message": "",
                "quantity": float(fill.quantity),
                "price": float(fill.price),
                **_replay_projection(metadata=metadata),
                "metadata": metadata,
                "_sort_key": _replay_sort_key(
                    trade_date=fill.trade_date,
                    metadata=metadata,
                    record_type="fill",
                    record_id=fill.fill_id,
                ),
            }
        )
    for event in events:
        metadata = dict(event.metadata)
        rows.append(
            {
                "record_type": "order_event",
                "record_id": event.event_id,
                "order_id": event.order_id,
                "stage": "execution",
                "trade_date": event.trade_date,
                "symbol": event.symbol,
                "side": event.side.value,
                "event_code": event.event_type,
                "message": event.message,
                "quantity": None,
                "price": None,
                **_replay_projection(metadata=metadata),
                "metadata": metadata,
                "_sort_key": _replay_sort_key(
                    trade_date=event.trade_date,
                    metadata=metadata,
                    record_type="order_event",
                    record_id=event.event_id,
                ),
            }
        )
    for rejection in rejections:
        metadata = dict(rejection.metadata)
        rows.append(
            {
                "record_type": "rejection",
                "record_id": rejection.rejection_id,
                "order_id": rejection.order_id,
                "stage": rejection.stage,
                "trade_date": rejection.trade_date,
                "symbol": rejection.symbol,
                "side": rejection.side.value,
                "event_code": rejection.reason_code,
                "message": rejection.message,
                "quantity": float(rejection.requested_quantity),
                "price": None,
                **_replay_projection(metadata=metadata),
                "metadata": metadata,
                "_sort_key": _replay_sort_key(
                    trade_date=rejection.trade_date,
                    metadata=metadata,
                    record_type="rejection",
                    record_id=rejection.rejection_id,
                ),
            }
        )
    ordered = sorted(rows, key=lambda row: row["_sort_key"])
    for row in ordered:
        row.pop("_sort_key", None)
    return tuple(ordered)


def _replay_projection(*, metadata: dict[str, Any]) -> dict[str, Any]:
    return {
        "lineage_root_order_id": metadata.get("lineage_root_order_id"),
        "priority_trade_date": metadata.get("priority_trade_date"),
        "priority_sequence": metadata.get("priority_sequence", metadata.get("queue_sequence")),
        "priority_origin_order_id": metadata.get("priority_origin_order_id"),
        "priority_origin_kind": metadata.get("priority_origin_kind"),
        "target_priority_trade_date": metadata.get("target_priority_trade_date"),
        "target_priority_sequence": metadata.get("target_priority_sequence"),
        "target_priority_origin_order_id": metadata.get("target_priority_origin_order_id"),
        "target_priority_origin_kind": metadata.get("target_priority_origin_kind"),
        "control_priority_trade_date": metadata.get("control_priority_trade_date"),
        "control_priority_sequence": metadata.get("control_priority_sequence"),
        "control_priority_origin_order_id": metadata.get("control_priority_origin_order_id"),
        "control_priority_origin_kind": metadata.get("control_priority_origin_kind"),
        "queue_sequence": metadata.get("queue_sequence"),
        "control_action_sequence": metadata.get("control_action_sequence"),
        "control_action_order_id": metadata.get("control_action_order_id"),
        "control_action_trade_date": metadata.get("control_action_trade_date"),
        "execution_attempt_index": metadata.get("execution_attempt_index"),
        "execution_attempt_count": metadata.get("execution_attempt_count"),
        "control_action_kind": metadata.get("control_action_kind"),
        "active_modify_action_order_id": metadata.get("active_modify_action_order_id"),
        "modify_revision_index": metadata.get("modify_revision_index"),
        "modify_revision_count": metadata.get("modify_revision_count"),
        "lineage_requested_quantity": metadata.get("lineage_requested_quantity"),
        "lineage_filled_quantity_before": metadata.get("lineage_filled_quantity_before"),
        "lineage_remaining_quantity_before": metadata.get("lineage_remaining_quantity_before"),
        "lineage_filled_quantity_after": metadata.get("lineage_filled_quantity_after"),
        "lineage_remaining_quantity_after": metadata.get("lineage_remaining_quantity_after"),
        "lineage_filled_quantity_total": metadata.get("lineage_filled_quantity_total"),
        "lineage_remaining_quantity": metadata.get("lineage_remaining_quantity"),
        "replacement_requested_quantity": metadata.get("replacement_requested_quantity"),
        "replacement_remaining_quantity": metadata.get("replacement_remaining_quantity"),
        "system_generated": bool(metadata.get("system_generated", False)),
        "forced_closeout": bool(metadata.get("forced_closeout", False)),
        "closeout_reason": metadata.get("closeout_reason"),
        "closeout_trigger_kind": metadata.get("closeout_trigger_kind"),
        "closeout_target_shortfall_before": metadata.get("closeout_target_shortfall_before"),
        "closeout_candidate_rank": metadata.get("closeout_candidate_rank"),
        "closeout_candidate_count": metadata.get("closeout_candidate_count"),
    }


def _replay_sort_key(
    *,
    trade_date: str,
    metadata: dict[str, Any],
    record_type: str,
    record_id: str,
) -> tuple[str, str, int, int, int, int, str]:
    type_order = {
        "order_event": 0,
        "fill": 1,
        "rejection": 2,
    }
    return (
        trade_date,
        str(metadata.get("priority_trade_date", trade_date)),
        int(metadata.get("priority_sequence", metadata.get("queue_sequence", 0))),
        int(metadata.get("queue_sequence", metadata.get("control_action_sequence", 0))),
        int(metadata.get("execution_attempt_index", 1)),
        type_order.get(record_type, 9),
        record_id,
    )


__all__ = ["build_execution_replay"]
