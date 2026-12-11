"""Deterministic replay and publication of broker shadow strategy fills."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import pandas as pd

from core.exceptions import DataValidationError
from trading.lot_rules import normalize_buy_qty, normalize_sell_qty, search_buy_lots

from ..costs import ExecutionCost, Side, calculate_execution_cost, cash_can_settle

if TYPE_CHECKING:
    from .engine_primitives import T1Settlement

_CASH_TOLERANCE = 1e-9
_BuyGuard = Callable[[dict[str, Any], int, float], str | None]


def _float_value(value: Any) -> float:
    converted = pd.to_numeric(value, errors="coerce")
    return float(converted) if pd.notna(converted) else 0.0


def _apply_fill(
    ledger: Any,
    fill: dict[str, Any],
    *,
    side: Side,
    code: str,
    qty: int,
    cash_delta: float,
    shares_before: int,
    partial_execution: ExecutionCost | None = None,
    constraint_reason: str = "",
) -> dict[str, Any]:
    if partial_execution is not None:
        qty = partial_execution.qty
        cash_delta = partial_execution.cash_delta
    cash_before = float(ledger.cash)
    shares_after = shares_before + qty if side == "buy" else shares_before - qty
    if shares_after > 0:
        ledger.qty[code] = shares_after
    else:
        ledger.qty.pop(code, None)
    ledger.cash += cash_delta
    price = _execution_price(fill)
    if price > 0:
        ledger.last_prices[code] = price

    original_qty = max(int(fill.get("qty", 0) or 0), 1)
    applied_ratio = float(qty) / float(original_qty)
    row = {key: value for key, value in fill.items() if key not in {"_seq", "_order_num"}}
    row.update(
        {
            "side": side,
            "qty": qty,
            "requested_qty": original_qty,
            "filled_qty": qty,
            "status": "filled",
            "reason": "" if partial_execution is None else "partial_fill",
            "constraint_reason": constraint_reason,
            "source": str(fill.get("source", "strategy") or "strategy"),
            "commission": (
                _float_value(fill.get("commission")) * applied_ratio
                if partial_execution is None
                else partial_execution.commission
            ),
            "stamp_tax": (
                _float_value(fill.get("stamp_tax")) * applied_ratio
                if partial_execution is None
                else partial_execution.stamp_tax
            ),
            "slippage_cost": _float_value(fill.get("slippage_cost")) * applied_ratio,
            "total_cost": (
                _float_value(fill.get("total_cost")) * applied_ratio
                if partial_execution is None
                else partial_execution.total_cost
            ),
            "cash_delta": float(cash_delta),
            "cash_before": cash_before,
            "cash_after": float(cash_before + cash_delta),
            "shares_before": shares_before,
            "shares_after": shares_after,
        }
    )
    return row


def _rejected_fill_row(
    fill: dict[str, Any], *, side: str, reason: str, cash_before: float, shares_before: int
) -> dict[str, Any]:
    requested_qty = max(int(fill.get("qty", 0) or 0), 0)
    row = {key: value for key, value in fill.items() if key not in {"_seq", "_order_num"}}
    row.update(
        {
            "side": side,
            "qty": int(requested_qty),
            "requested_qty": int(requested_qty),
            "filled_qty": 0,
            "status": "rejected",
            "reason": str(reason or ""),
            "constraint_reason": str(reason or ""),
            "source": str(fill.get("source", "strategy") or "strategy"),
            "cash_delta": 0.0,
            "cash_before": float(cash_before),
            "cash_after": float(cash_before),
            "shares_before": int(shares_before),
            "shares_after": int(shares_before),
        }
    )
    return row


def _execution_price(fill: dict[str, Any]) -> float:
    price = _float_value(fill.get("price"))
    return price if math.isfinite(price) and price > 0 else 0.0


def _buy_rejection(
    fill: dict[str, Any], *, qty: int, cash_delta: float, cash: float, buy_guard: _BuyGuard | None
) -> str:
    if cash + cash_delta < -_CASH_TOLERANCE:
        return "insufficient_cash"
    return str(buy_guard(fill, qty, cash_delta) or "") if buy_guard is not None else ""


def _max_affordable_buy(
    fill: dict[str, Any],
    *,
    code: str,
    requested_qty: int,
    price: float,
    cash: float,
    cost_cfg: Any,
    lot_size: int,
    buy_guard: _BuyGuard | None,
) -> tuple[ExecutionCost | None, str]:
    upper_qty = normalize_buy_qty(code, requested_qty, lot_size=lot_size)
    if upper_qty <= 0:
        return None, "below_lot_size"

    def candidate(qty: int) -> tuple[ExecutionCost | None, str]:
        execution = calculate_execution_cost(price, side="buy", qty=qty, cfg=cost_cfg, execution_price=price)
        if execution is None:
            return None, "invalid_price"
        return execution, _buy_rejection(fill, qty=qty, cash_delta=execution.cash_delta, cash=cash, buy_guard=buy_guard)

    full_execution, full_rejection = candidate(upper_qty)
    if not full_rejection:
        return full_execution, ""

    def evaluate(qty: int) -> ExecutionCost | None:
        execution, rejection = candidate(normalize_buy_qty(code, qty, lot_size=lot_size))
        return None if rejection else execution

    return search_buy_lots(code, upper_qty, lot_size=lot_size, evaluate=evaluate), full_rejection


def _reject_shadow_fill(
    rejected_rows: list[dict[str, Any]], fill: dict[str, Any], *, side: str, reason: str, cash: float, shares: int
) -> None:
    rejected_rows.append(_rejected_fill_row(fill, side=side, reason=reason, cash_before=cash, shares_before=shares))


def _apply_buy_shadow_fill(
    ledger: Any,
    fill: dict[str, Any],
    *,
    code: str,
    qty: int,
    cash_delta: float,
    cost_cfg: Any,
    lot_size: int,
    allow_partial_fill: bool,
    buy_guard: _BuyGuard | None,
    rejected_rows: list[dict[str, Any]],
    applied_rows: list[dict[str, Any]],
) -> None:
    cash_before = float(ledger.cash)
    current_qty = int(ledger.qty.get(code, 0) or 0)
    if cash_delta >= -_CASH_TOLERANCE:
        _reject_shadow_fill(
            rejected_rows, fill, side="buy", reason="invalid_cash_delta", cash=cash_before, shares=current_qty
        )
        return
    full_rejection = _buy_rejection(fill, qty=qty, cash_delta=cash_delta, cash=cash_before, buy_guard=buy_guard)
    partial_execution = None
    constraint_reason = ""
    if full_rejection:
        if not allow_partial_fill:
            _reject_shadow_fill(
                rejected_rows, fill, side="buy", reason=full_rejection, cash=cash_before, shares=current_qty
            )
            return
        price = _execution_price(fill)
        if price <= 0:
            _reject_shadow_fill(
                rejected_rows, fill, side="buy", reason="invalid_price", cash=cash_before, shares=current_qty
            )
            return
        partial_execution, limiting_reason = _max_affordable_buy(
            fill,
            code=code,
            requested_qty=qty,
            price=price,
            cash=cash_before,
            cost_cfg=cost_cfg,
            lot_size=lot_size,
            buy_guard=buy_guard,
        )
        constraint_reason = limiting_reason or full_rejection
        if partial_execution is None:
            _reject_shadow_fill(
                rejected_rows, fill, side="buy", reason=constraint_reason, cash=cash_before, shares=current_qty
            )
            return
    applied_rows.append(
        _apply_fill(
            ledger,
            fill,
            side="buy",
            code=code,
            qty=qty,
            cash_delta=cash_delta,
            shares_before=current_qty,
            partial_execution=partial_execution,
            constraint_reason=constraint_reason,
        )
    )


def _apply_sell_shadow_fill(
    ledger: Any,
    fill: dict[str, Any],
    *,
    code: str,
    qty: int,
    cash_delta: float,
    cost_cfg: Any,
    unsettled_qty: int,
    lot_size: int,
    rejected_rows: list[dict[str, Any]],
    applied_rows: list[dict[str, Any]],
) -> None:
    current_qty = int(ledger.qty.get(code, 0) or 0)
    account = getattr(ledger, "action_account", None)
    locked_qty = (account.locked.get(code, 0) if account else 0) + unsettled_qty
    sell_qty = min(current_qty - locked_qty, qty)
    if locked_qty:
        sell_qty = normalize_sell_qty(code, sell_qty, position_qty=current_qty - locked_qty, lot_size=lot_size)
    constraint_reason = "t_plus_one" if unsettled_qty and sell_qty < qty else "insufficient_position"
    if sell_qty <= 0:
        _reject_shadow_fill(
            rejected_rows, fill, side="sell", reason=constraint_reason, cash=float(ledger.cash), shares=current_qty
        )
        return
    partial_execution = None
    if sell_qty < qty:
        price = _execution_price(fill)
        partial_execution = calculate_execution_cost(
            price, side="sell", qty=sell_qty, cfg=cost_cfg, execution_price=price
        )
        if partial_execution is None:
            _reject_shadow_fill(
                rejected_rows, fill, side="sell", reason="invalid_price", cash=float(ledger.cash), shares=current_qty
            )
            return
    net_cash = partial_execution.cash_delta if partial_execution is not None else cash_delta
    if not cash_can_settle(ledger.cash, net_cash):
        _reject_shadow_fill(
            rejected_rows,
            fill,
            side="sell",
            reason="insufficient_cash_for_fees",
            cash=float(ledger.cash),
            shares=current_qty,
        )
        return
    applied_rows.append(
        _apply_fill(
            ledger,
            fill,
            side="sell",
            code=code,
            qty=sell_qty,
            cash_delta=cash_delta,
            shares_before=current_qty,
            partial_execution=partial_execution,
            constraint_reason=constraint_reason if sell_qty < qty else "",
        )
    )


def apply_shadow_strategy_fills(
    ledger: Any,
    fills: list[dict[str, Any]],
    *,
    cost_cfg: Any,
    lot_size: int = 1,
    allow_partial_fill: bool = True,
    buy_guard: _BuyGuard | None = None,
    rejections: list[dict[str, Any]] | None = None,
    settlement: T1Settlement | None = None,
) -> list[dict[str, Any]]:
    applied_rows: list[dict[str, Any]] = []
    rejected_rows = rejections if rejections is not None else []
    for fill in fills:
        code = str(fill.get("stock_code", "")).strip()
        qty = int(fill.get("qty", 0) or 0)
        if not code or qty <= 0:
            continue
        side = str(fill.get("side", "")).strip().lower()
        try:
            cash_delta = float(fill.get("cash_delta", 0.0))
        except (TypeError, ValueError):
            raise DataValidationError("broker 风控影子账本的策略成交 cash_delta 必须为有限数值。")
        if not math.isfinite(cash_delta):
            raise DataValidationError("broker 风控影子账本的策略成交 cash_delta 必须为有限数值。")
        if side == "buy":
            previous_count = len(applied_rows)
            _apply_buy_shadow_fill(
                ledger,
                fill,
                code=code,
                qty=qty,
                cash_delta=cash_delta,
                cost_cfg=cost_cfg,
                lot_size=lot_size,
                allow_partial_fill=allow_partial_fill,
                buy_guard=buy_guard,
                rejected_rows=rejected_rows,
                applied_rows=applied_rows,
            )
            if settlement is not None and len(applied_rows) > previous_count:
                settlement.record_buy(code, int(applied_rows[-1]["qty"]))
        elif side == "sell":
            _apply_sell_shadow_fill(
                ledger,
                fill,
                code=code,
                qty=qty,
                cash_delta=cash_delta,
                cost_cfg=cost_cfg,
                unsettled_qty=settlement.unsettled_qty(code) if settlement is not None else 0,
                lot_size=lot_size,
                rejected_rows=rejected_rows,
                applied_rows=applied_rows,
            )
    return applied_rows


def build_shadow_strategy_fills_frame(rows: list[dict[str, object]]) -> pd.DataFrame:
    """Publish applied strategy fills in deterministic ledger order."""
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    frame["_publish_seq"] = pd.Series(range(len(frame)), index=frame.index, dtype="int64")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    order_number = (
        frame["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
        if "order_id" in frame.columns
        else pd.Series(index=frame.index, dtype="object")
    )
    frame["_publish_order"] = pd.to_numeric(order_number, errors="coerce")
    frame = frame.sort_values(["trade_date", "_publish_order", "_publish_seq"], kind="mergesort")
    return frame.drop(columns=["_slot_event_seq", "_publish_order", "_publish_seq"], errors="ignore").reset_index(
        drop=True
    )


def build_shadow_strategy_rejections_frame(rows: list[dict[str, object]]) -> pd.DataFrame:
    """Publish rejected shadow strategy orders in the same deterministic order."""
    return build_shadow_strategy_fills_frame(rows)


def starting_risk_order_index(fills_df: pd.DataFrame) -> int:
    """Reserve risk order numbers after every strategy fill number."""
    if fills_df.empty:
        return 1
    values = fills_df["_order_num"] if "_order_num" in fills_df.columns else pd.Series(dtype="float64")
    order_numbers = pd.to_numeric(values, errors="coerce")
    max_order = int(order_numbers.max()) if order_numbers.notna().any() else 0
    return max(max_order, len(fills_df)) + 1


__all__ = [
    "apply_shadow_strategy_fills",
    "build_shadow_strategy_fills_frame",
    "build_shadow_strategy_rejections_frame",
    "starting_risk_order_index",
]
