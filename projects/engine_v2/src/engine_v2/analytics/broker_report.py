"""Normalized broker-style execution report helpers for Engine V2 analytics."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from engine_v2.domain.events import OrderEvent
from engine_v2.domain.fills import Fill
from engine_v2.domain.rejections import OrderRejection


def build_broker_report(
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
                "status": "filled",
                "stage": "execution",
                "trade_date": fill.trade_date,
                "order_id": fill.order_id,
                "symbol": fill.symbol,
                "side": fill.side.value,
                "event_code": "fill",
                "message": "",
                "requested_quantity": _coerce_float(metadata.get("requested_quantity"), default=float(fill.quantity)),
                "filled_quantity": float(fill.quantity),
                "remaining_quantity": _coerce_float(metadata.get("unfilled_quantity"), default=0.0),
                "price": float(fill.price),
                "reference_price": _coerce_float(metadata.get("reference_open")),
                "reference_price_source": metadata.get("reference_price_source"),
                "limit_price": _coerce_float(metadata.get("limit_price")),
                "gross_amount": float(fill.gross_amount),
                "fees": float(fill.fees),
                "taxes": float(fill.taxes),
                "slippage": float(fill.slippage),
                "total_cost": float(fill.fees + fill.taxes + fill.slippage),
                **_common_projection(metadata=metadata),
                "metadata": metadata,
                "_sort_key": _report_sort_key(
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
                "status": "acknowledged" if event.event_type.endswith("_acknowledged") else "event",
                "stage": "execution",
                "trade_date": event.trade_date,
                "order_id": event.order_id,
                "symbol": event.symbol,
                "side": event.side.value,
                "event_code": event.event_type,
                "message": event.message,
                "requested_quantity": _coerce_float(
                    metadata.get("new_requested_quantity"),
                    default=_coerce_float(
                        metadata.get("target_requested_quantity"),
                        default=_coerce_float(metadata.get("order_requested_quantity")),
                    ),
                ),
                "filled_quantity": _coerce_float(
                    metadata.get("filled_quantity_total"),
                    default=_coerce_float(metadata.get("filled_quantity")),
                ),
                "remaining_quantity": _coerce_float(
                    metadata.get("remaining_target_quantity"),
                    default=_coerce_float(metadata.get("remaining_order_quantity")),
                ),
                "price": None,
                "reference_price": _coerce_float(metadata.get("reference_open")),
                "reference_price_source": metadata.get("reference_price_source"),
                "limit_price": _coerce_float(
                    metadata.get("new_limit_price"),
                    default=_coerce_float(metadata.get("limit_price")),
                ),
                "gross_amount": None,
                "fees": None,
                "taxes": None,
                "slippage": None,
                "total_cost": None,
                **_common_projection(metadata=metadata),
                "metadata": metadata,
                "_sort_key": _report_sort_key(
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
                "status": "rejected",
                "stage": rejection.stage,
                "trade_date": rejection.trade_date,
                "order_id": rejection.order_id,
                "symbol": rejection.symbol,
                "side": rejection.side.value,
                "event_code": rejection.reason_code,
                "message": rejection.message,
                "requested_quantity": float(rejection.requested_quantity),
                "filled_quantity": _coerce_float(
                    metadata.get("filled_quantity_total"),
                    default=_coerce_float(metadata.get("filled_quantity")),
                ),
                "remaining_quantity": _coerce_float(
                    metadata.get("remaining_closeout_quantity"),
                    default=_coerce_float(
                        metadata.get("remaining_order_quantity"),
                        default=_coerce_float(metadata.get("unfilled_quantity")),
                    ),
                ),
                "price": None,
                "reference_price": _coerce_float(metadata.get("reference_open")),
                "reference_price_source": metadata.get("reference_price_source"),
                "limit_price": _coerce_float(metadata.get("limit_price")),
                "gross_amount": None,
                "fees": None,
                "taxes": None,
                "slippage": None,
                "total_cost": None,
                **_common_projection(metadata=metadata),
                "metadata": metadata,
                "_sort_key": _report_sort_key(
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


def _common_projection(*, metadata: dict[str, Any]) -> dict[str, Any]:
    return {
        "order_type": metadata.get("order_type"),
        "time_in_force": metadata.get("time_in_force"),
        "attempted_execution_dates": metadata.get("attempted_execution_dates"),
        "queue_sequence": metadata.get("queue_sequence"),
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
        "lineage_parent_order_id": metadata.get("lineage_parent_order_id"),
        "control_action_kind": metadata.get("control_action_kind"),
        "control_action_order_id": metadata.get("control_action_order_id"),
        "control_action_sequence": metadata.get("control_action_sequence"),
        "control_action_trade_date": metadata.get("control_action_trade_date"),
        "lineage_root_order_id": metadata.get("lineage_root_order_id"),
        "lineage_path": metadata.get("lineage_path"),
        "target_order_id": metadata.get("target_order_id"),
        "target_lineage_root_order_id": metadata.get("target_lineage_root_order_id"),
        "target_lineage_path": metadata.get("target_lineage_path"),
        "control_lineage_root_order_id": metadata.get("control_lineage_root_order_id"),
        "control_lineage_path": metadata.get("control_lineage_path"),
        "execution_attempt_index": metadata.get("execution_attempt_index"),
        "execution_attempt_count": metadata.get("execution_attempt_count"),
        "active_modify_action_order_id": metadata.get("active_modify_action_order_id"),
        "modify_revision_index": metadata.get("modify_revision_index"),
        "modify_revision_count": metadata.get("modify_revision_count"),
        "filled_quantity_total": metadata.get("filled_quantity_total"),
        "order_requested_quantity": metadata.get("order_requested_quantity"),
        "target_requested_quantity": metadata.get("target_requested_quantity"),
        "lineage_requested_quantity": metadata.get("lineage_requested_quantity"),
        "lineage_filled_quantity_before": metadata.get("lineage_filled_quantity_before"),
        "lineage_remaining_quantity_before": metadata.get("lineage_remaining_quantity_before"),
        "lineage_filled_quantity_after": metadata.get("lineage_filled_quantity_after"),
        "lineage_remaining_quantity_after": metadata.get("lineage_remaining_quantity_after"),
        "lineage_filled_quantity_total": metadata.get("lineage_filled_quantity_total"),
        "lineage_remaining_quantity": metadata.get("lineage_remaining_quantity"),
        "remaining_order_quantity": metadata.get("remaining_order_quantity"),
        "remaining_target_quantity": metadata.get("remaining_target_quantity"),
        "replacement_requested_quantity": metadata.get("replacement_requested_quantity"),
        "replacement_remaining_quantity": metadata.get("replacement_remaining_quantity"),
        "system_generated": bool(metadata.get("system_generated", False)),
        "forced_closeout": bool(metadata.get("forced_closeout", False)),
        "closeout_reason": metadata.get("closeout_reason"),
        "closeout_trigger_kind": metadata.get("closeout_trigger_kind"),
        "closeout_candidate_rank": metadata.get("closeout_candidate_rank"),
        "closeout_candidate_count": metadata.get("closeout_candidate_count"),
        "closeout_target_shortfall_before": metadata.get("closeout_target_shortfall_before"),
        "bar_liquidity_before": metadata.get("bar_liquidity_before"),
        "bar_liquidity_after": metadata.get("bar_liquidity_after"),
        "closeout_target_quantity_before": metadata.get("closeout_target_quantity_before"),
        "closeout_executable_quantity_before": metadata.get("closeout_executable_quantity_before"),
        "closeout_liquidity_gap_before": metadata.get("closeout_liquidity_gap_before"),
        "closeout_cash_gap_before": metadata.get("closeout_cash_gap_before"),
        "liquidity_pool": metadata.get("liquidity_pool"),
        "depth_levels_consumed": metadata.get("depth_levels_consumed"),
        "depth_level_count_consumed": metadata.get("depth_level_count_consumed"),
    }


def _coerce_float(value: Any, *, default: float | None = None) -> float | None:
    if value is None:
        return default
    return float(value)


def _report_sort_key(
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


__all__ = ["build_broker_report"]
