"""Small typed contracts shared by portfolio execution owners.

The runtime still projects these values to the established schema-v2
DataFrames.  These contracts make the event/snapshot boundary explicit so a
caller cannot accidentally use a daily mark as an order or fill.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable, Literal, Mapping

from core.exceptions import DataValidationError

Side = Literal["buy", "sell"]
OrderStatus = Literal["new", "filled", "rejected", "skipped"]
RiskEventType = Literal["state_transition", "reduce", "recover", "reject"]

SLOT_FILL_COLUMNS = (
    "order_id",
    "slot_id",
    "trade_date",
    "stock_code",
    "stock_name",
    "side",
    "qty",
    "price",
    "commission",
    "stamp_tax",
    "slippage_cost",
    "total_cost",
    "cash_delta",
    "cash_before",
    "cash_after",
    "shares_before",
    "shares_after",
    "exec_price_type",
    "source",
    "note",
)


def _record_value(record: object, name: str, default: Any = None) -> Any:
    if isinstance(record, Mapping):
        return record.get(name, default)
    return getattr(record, name, default)


@dataclass(frozen=True, slots=True)
class OrderIntent:
    """An order request before or after constraint evaluation."""

    order_id: str
    trade_date: str
    stock_code: str
    side: Side
    requested_qty: int
    price: float | None
    status: OrderStatus = "new"
    filled_qty: int = 0
    remaining_qty: int | None = None
    reason: str = ""
    source: str = "strategy"
    exec_price_type: str = ""
    note: str = ""

    def __post_init__(self) -> None:
        side = str(self.side).strip().lower()
        status = str(self.status).strip().lower()
        try:
            requested = int(self.requested_qty)
            filled = int(self.filled_qty)
        except (TypeError, ValueError, OverflowError) as exc:
            raise DataValidationError("order quantities must be integers") from exc
        if side not in {"buy", "sell"}:
            raise DataValidationError(f"unsupported order side: {self.side!r}")
        if status not in {"new", "filled", "rejected", "skipped"}:
            raise DataValidationError(f"unsupported order status: {self.status!r}")
        if requested < 0 or filled < 0 or filled > requested:
            raise DataValidationError(f"invalid order quantities: requested={requested}, filled={filled}")
        if status == "filled" and filled <= 0:
            raise DataValidationError("a filled order must have a positive filled_qty")
        remaining = requested - filled if self.remaining_qty is None else int(self.remaining_qty)
        if remaining < 0 or filled + remaining != requested:
            raise DataValidationError(
                f"invalid order remaining quantity: requested={requested}, filled={filled}, remaining={remaining}"
            )
        object.__setattr__(self, "side", side)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "requested_qty", requested)
        object.__setattr__(self, "filled_qty", filled)
        object.__setattr__(self, "remaining_qty", remaining)

    @property
    def qty(self) -> int:
        """Compatibility alias used by the legacy order artifact."""
        return int(self.requested_qty)

    def to_record(self) -> dict[str, object]:
        return {
            "order_id": str(self.order_id),
            "trade_date": str(self.trade_date),
            "stock_code": str(self.stock_code),
            "side": self.side,
            "qty": int(self.requested_qty),
            "requested_qty": int(self.requested_qty),
            "filled_qty": int(self.filled_qty),
            "remaining_qty": int(self.remaining_qty or 0),
            "price": float(self.price) if self.price is not None else math.nan,
            "status": self.status,
            "reason": str(self.reason or ""),
            "source": str(self.source or ""),
            "exec_price_type": str(self.exec_price_type or ""),
            "note": str(self.note or ""),
        }


@dataclass(frozen=True, slots=True)
class RejectEvent:
    """A constraint or accounting rejection with no financial mutation."""

    order_id: str
    trade_date: str
    stock_code: str
    side: Side
    requested_qty: int
    reason: str
    price: float | None = None
    source: str = "strategy"
    exec_price_type: str = ""
    note: str = ""

    def to_order_intent(self) -> OrderIntent:
        return OrderIntent(
            order_id=self.order_id,
            trade_date=self.trade_date,
            stock_code=self.stock_code,
            side=self.side,
            requested_qty=self.requested_qty,
            price=self.price,
            status="rejected",
            filled_qty=0,
            reason=self.reason,
            source=self.source,
            exec_price_type=self.exec_price_type,
            note=self.note,
        )


@dataclass(frozen=True, slots=True)
class FillEvent:
    """One accepted fill and its already-accounted cash mutation."""

    order_id: str
    trade_date: str
    stock_code: str
    side: Side
    qty: int
    price: float
    commission: float
    stamp_tax: float
    slippage_cost: float
    total_cost: float
    cash_delta: float
    cash_before: float | None = None
    cash_after: float | None = None
    requested_qty: int | None = None
    source: str = "strategy"
    exec_price_type: str = ""
    note: str = ""

    def __post_init__(self) -> None:
        side = str(self.side).strip().lower()
        try:
            qty = int(self.qty)
        except (TypeError, ValueError, OverflowError) as exc:
            raise DataValidationError("fill qty must be an integer") from exc
        if side not in {"buy", "sell"} or qty <= 0:
            raise DataValidationError("fill side must be buy/sell and qty must be positive")
        numeric = {
            "price": self.price,
            "commission": self.commission,
            "stamp_tax": self.stamp_tax,
            "slippage_cost": self.slippage_cost,
            "total_cost": self.total_cost,
            "cash_delta": self.cash_delta,
        }
        for name, value in numeric.items():
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise DataValidationError(f"fill {name} must be numeric") from exc
            if not math.isfinite(number) or (name != "cash_delta" and number < 0):
                raise DataValidationError(f"fill {name} must be finite and non-negative")
        if float(self.price) <= 0:
            raise DataValidationError("fill price must be positive")
        requested = qty if self.requested_qty is None else int(self.requested_qty)
        if requested < qty:
            raise DataValidationError(f"fill qty cannot exceed requested qty: {qty}>{requested}")
        if self.cash_before is not None and self.cash_after is not None:
            if not math.isclose(
                float(self.cash_after), float(self.cash_before) + float(self.cash_delta), rel_tol=0.0, abs_tol=1e-8
            ):
                raise DataValidationError("fill cash_before + cash_delta != cash_after")
        object.__setattr__(self, "side", side)
        object.__setattr__(self, "qty", qty)
        object.__setattr__(self, "requested_qty", requested)

    @property
    def filled_qty(self) -> int:
        return int(self.qty)

    @property
    def remaining_qty(self) -> int:
        return max(int(self.requested_qty or 0) - int(self.qty), 0)

    def to_record(self) -> dict[str, object]:
        return {
            "order_id": str(self.order_id),
            "trade_date": str(self.trade_date),
            "stock_code": str(self.stock_code),
            "side": self.side,
            "qty": int(self.qty),
            "price": float(self.price),
            "commission": float(self.commission),
            "stamp_tax": float(self.stamp_tax),
            "slippage_cost": float(self.slippage_cost),
            "total_cost": float(self.total_cost),
            "cash_delta": float(self.cash_delta),
            "cash_before": self.cash_before,
            "cash_after": self.cash_after,
            "requested_qty": int(self.requested_qty or self.qty),
            "filled_qty": int(self.qty),
            "remaining_qty": int(self.remaining_qty),
            "source": str(self.source or ""),
            "exec_price_type": str(self.exec_price_type or ""),
            "note": str(self.note or ""),
        }


@dataclass(frozen=True, slots=True)
class DailySnapshot:
    """One post-event valuation row for one trade date."""

    trade_date: object
    cash: float
    position_value: float
    equity: float
    net_value: float | None = None
    utilization_rate: float | None = None
    positions: tuple[Mapping[str, object], ...] = ()
    cash_receivable: float = 0.0

    def __post_init__(self) -> None:
        values = {
            "cash": self.cash,
            "position_value": self.position_value,
            "equity": self.equity,
            "cash_receivable": self.cash_receivable,
        }
        for name, value in values.items():
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise DataValidationError(f"snapshot {name} must be numeric") from exc
            if not math.isfinite(number):
                raise DataValidationError(f"snapshot {name} must be finite")
        if min(float(self.cash), float(self.position_value), float(self.cash_receivable)) < -1e-8:
            raise DataValidationError("snapshot cash and position_value must be non-negative")
        if not math.isclose(
            float(self.equity),
            float(self.cash) + float(self.position_value) + float(self.cash_receivable),
            rel_tol=0.0,
            abs_tol=1e-7,
        ):
            raise DataValidationError("snapshot equity != cash + position_value + cash_receivable")
        if self.net_value is not None and not math.isfinite(float(self.net_value)):
            raise DataValidationError("snapshot net_value must be finite")
        if self.utilization_rate is not None and not math.isfinite(float(self.utilization_rate)):
            raise DataValidationError("snapshot utilization_rate must be finite")
        for position in self.positions:
            try:
                qty = int(position.get("qty", 0))
            except (AttributeError, TypeError, ValueError, OverflowError) as exc:
                raise DataValidationError("snapshot position qty must be an integer") from exc
            if qty < 0:
                raise DataValidationError("snapshot position qty must be non-negative")

    def to_record(self) -> dict[str, object]:
        return {
            "trade_date": self.trade_date,
            "cash": float(self.cash),
            "position_value": float(self.position_value),
            **({"cash_receivable": self.cash_receivable} if self.cash_receivable else {}),
            "equity": float(self.equity),
            "net_value": self.net_value,
            "utilization_rate": self.utilization_rate,
        }


@dataclass(frozen=True, slots=True)
class RiskEvent:
    """Explicit risk state transition or risk execution outcome."""

    event_id: str
    trade_date: object
    event_type: RiskEventType
    risk_state: str = "NORMAL"
    dd_state: str = "NORMAL"
    before_ratio: float | None = None
    after_ratio: float | None = None
    stock_code: str = ""
    order_id: str = ""
    requested_qty: int = 0
    filled_qty: int = 0
    reason: str = ""
    phase: str = "close"
    source: str = "risk"
    note: str = ""

    def __post_init__(self) -> None:
        event_type = str(self.event_type).strip().lower()
        if event_type not in {"state_transition", "reduce", "recover", "reject"}:
            raise DataValidationError(f"unsupported risk event type: {self.event_type!r}")
        try:
            requested_qty = int(self.requested_qty)
            filled_qty = int(self.filled_qty)
        except (TypeError, ValueError, OverflowError) as exc:
            raise DataValidationError("risk event quantities must be integers") from exc
        if requested_qty < 0 or filled_qty < 0 or filled_qty > requested_qty:
            raise DataValidationError("risk event quantities must be non-negative and additive")
        for name, value in (("before_ratio", self.before_ratio), ("after_ratio", self.after_ratio)):
            if value is None:
                continue
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise DataValidationError(f"risk event {name} must be numeric") from exc
            if not math.isfinite(number) or number < 0:
                raise DataValidationError(f"risk event {name} must be finite and non-negative")
        object.__setattr__(self, "event_type", event_type)
        object.__setattr__(self, "requested_qty", requested_qty)
        object.__setattr__(self, "filled_qty", filled_qty)

    @property
    def remaining_qty(self) -> int:
        return max(int(self.requested_qty) - int(self.filled_qty), 0)

    def to_record(self) -> dict[str, object]:
        return {
            "event_id": str(self.event_id),
            "trade_date": self.trade_date,
            "event_type": self.event_type,
            "risk_state": str(self.risk_state or ""),
            "dd_state": str(self.dd_state or ""),
            "before_ratio": self.before_ratio,
            "after_ratio": self.after_ratio,
            "stock_code": str(self.stock_code or ""),
            "order_id": str(self.order_id or ""),
            "requested_qty": int(self.requested_qty),
            "filled_qty": int(self.filled_qty),
            "remaining_qty": int(self.remaining_qty),
            "reason": str(self.reason or ""),
            "phase": str(self.phase or ""),
            "source": str(self.source or "risk"),
            "note": str(self.note or ""),
        }


def _index_orders(orders: Iterable[object]) -> dict[str, object]:
    order_by_id: dict[str, object] = {}
    for order in orders:
        order_id = str(_record_value(order, "order_id", ""))
        if not order_id or order_id in order_by_id:
            raise DataValidationError(f"duplicate or empty order_id: {order_id!r}")
        order_by_id[order_id] = order
    return order_by_id


def _collect_fill_links(
    fills: Iterable[object], *, order_by_id: Mapping[str, object]
) -> tuple[dict[str, int], dict[str, int]]:
    filled_by_order: dict[str, int] = {}
    quantities: dict[str, int] = {}
    for fill in fills:
        order_id = str(_record_value(fill, "order_id", ""))
        order = order_by_id.get(order_id)
        if order is None:
            raise DataValidationError(f"fill references unknown order_id: {order_id!r}")
        status = str(_record_value(order, "status", "")).strip().lower()
        if status != "filled":
            raise DataValidationError(f"fill references non-filled order: {order_id!r}")
        qty = int(_record_value(fill, "qty", 0) or 0)
        if qty <= 0:
            raise DataValidationError("fill qty must be positive")
        side = str(_record_value(fill, "side", "")).strip().lower()
        code = str(_record_value(fill, "stock_code", "")).strip()
        if side not in {"buy", "sell"} or not code:
            raise DataValidationError("fill side and stock_code are required")
        filled_by_order[order_id] = filled_by_order.get(order_id, 0) + qty
        quantities[code] = quantities.get(code, 0) + (qty if side == "buy" else -qty)
    return filled_by_order, quantities


def _validate_fill_totals(*, order_by_id: Mapping[str, object], filled_by_order: Mapping[str, int]) -> None:
    for order_id, filled_qty in filled_by_order.items():
        declared = _record_value(order_by_id[order_id], "filled_qty", None)
        if declared is not None and filled_qty > int(declared):
            raise DataValidationError(f"fills exceed order filled_qty for {order_id!r}: {filled_qty}>{declared}")
    for order_id, order in order_by_id.items():
        status = str(_record_value(order, "status", "")).strip().lower()
        if status != "filled":
            continue
        declared = _record_value(order, "filled_qty", None)
        expected = int(_record_value(order, "qty", 0) if declared is None else declared)
        actual = filled_by_order.get(order_id, 0)
        if actual != expected:
            raise DataValidationError(
                f"filled order does not have matching fills for {order_id!r}: {actual}!={expected}"
            )


def _validate_position_quantities(quantities: Mapping[str, int]) -> None:
    negative = sorted((code, qty) for code, qty in quantities.items() if qty < 0)
    if negative:
        raise DataValidationError(f"negative position quantity: {negative[:5]}")


def _validate_snapshots(snapshots: Iterable[object]) -> None:
    for snapshot in snapshots:
        if isinstance(snapshot, DailySnapshot):
            snapshot.__post_init__()
            continue
        cash = _record_value(snapshot, "cash", None)
        position_value = _record_value(snapshot, "position_value", None)
        equity = _record_value(snapshot, "equity", None)
        if cash is None or position_value is None or equity is None:
            raise DataValidationError("daily snapshot is missing accounting fields")
        DailySnapshot(
            trade_date=_record_value(snapshot, "trade_date", ""),
            cash=float(cash),
            position_value=float(position_value),
            cash_receivable=float(_record_value(snapshot, "cash_receivable", 0.0)),
            equity=float(equity),
        )


def validate_ledger_invariants(
    orders: Iterable[object],
    fills: Iterable[object],
    snapshots: Iterable[object] = (),
    *,
    corporate_actions: Iterable[Mapping] = (),
) -> None:
    """Validate order/fill links, non-negative holdings, and snapshots."""
    order_by_id = _index_orders(orders)
    filled_by_order, quantities = _collect_fill_links(fills, order_by_id=order_by_id)
    _validate_fill_totals(order_by_id=order_by_id, filled_by_order=filled_by_order)
    for action in corporate_actions:
        if action["phase"] == "ex":
            code = str(action["stock_code"])
            quantities[code] = quantities.get(code, 0) + int(action["bonus_qty"])
    _validate_position_quantities(quantities)
    _validate_snapshots(snapshots)


def validate_risk_event_links(events: Iterable[object], risk_fills: Iterable[object]) -> None:
    """Require every risk fill to have exactly one execution event."""

    event_list = list(events)
    fill_list = list(risk_fills)
    events_by_order: dict[str, list[object]] = {}
    for event in event_list:
        order_id = str(_record_value(event, "order_id", "")).strip()
        event_type = str(_record_value(event, "event_type", "")).strip().lower()
        if not order_id or event_type not in {"reduce", "recover"}:
            continue
        events_by_order.setdefault(order_id, []).append(event)
    for fill in fill_list:
        order_id = str(_record_value(fill, "order_id", "")).strip()
        linked = events_by_order.get(order_id, [])
        if len(linked) != 1:
            raise DataValidationError(f"risk fill must have one reduce/recover event: {order_id!r}")


__all__ = [
    "DailySnapshot",
    "FillEvent",
    "OrderIntent",
    "OrderStatus",
    "RejectEvent",
    "RiskEvent",
    "RiskEventType",
    "Side",
    "validate_ledger_invariants",
    "validate_risk_event_links",
]
