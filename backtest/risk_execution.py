"""Cost and balance projection shared by portfolio and slot risk ledgers."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import Any

import pandas as pd

from core.exceptions import DataValidationError
from trading.lot_rules import buy_qty_step, normalize_buy_qty

from .constraints import volume_limited_qty
from .costs import calculate_execution_cost, is_cost_enabled, max_affordable_execution
from .risk_fill_metadata import append_risk_event
from .risk_lot_rules import feasible_risk_target_quantity as _feasible_target_quantity
from .risk_lot_rules import normalize_risk_sell_qty as _normalize_risk_sell_qty

_ValuationPrice = Callable[[Any, Any, str], float]
_TradePrice = Callable[[Any, str], float]
_SellProjection = Callable[[str, int, float], Mapping[str, Any] | None]


def constrained_risk_qty(
    day: Any,
    *,
    stock_code: str,
    side: str,
    qty: int,
    position_qty: int | None,
    lot_size: int,
    trade_constraints: object | None,
    events: list[dict[str, Any]] | None = None,
    event_prefix: str = "",
) -> int:
    filled_qty = volume_limited_qty(
        qty,
        volume=day.raw_positions.get(stock_code, {}).get("volume"),
        constraints=trade_constraints,
        stock_code=stock_code,
        side=side,
        lot_size=lot_size,
        position_qty=position_qty,
    )
    if filled_qty == 0 and qty > 0 and events is not None:
        append_risk_event(
            events,
            day,
            event_type="reject",
            event_prefix=event_prefix,
            stock_code=stock_code,
            requested_qty=qty,
            reason="volume_limit",
        )
    return filled_qty


def strategy_buy_rejection(
    *,
    quantities: Mapping[str, int],
    cash: float,
    cap: float,
    fill: Mapping[str, Any],
    qty: int,
    cash_delta: float,
    valuation_price: Callable[[str], float],
) -> str | None:
    """Project a buy against the current ledger without changing its holdings."""
    code = str(fill.get("stock_code", "")).strip()
    projected = dict(quantities)
    projected[code] = int(projected.get(code, 0) or 0) + int(qty)
    position_value = 0.0
    for held_code, held_qty in projected.items():
        if int(held_qty) <= 0:
            continue
        price = valuation_price(held_code)
        if held_code == code and (not math.isfinite(price) or price <= 0):
            price = float(pd.to_numeric(fill.get("price"), errors="coerce"))
        if not math.isfinite(price) or price <= 0:
            return "missing_valuation_price"
        position_value += int(held_qty) * price
    equity = float(cash + cash_delta + position_value)
    if not math.isfinite(equity) or equity <= 0 or position_value > cap * equity + 1e-9:
        return "risk_position_cap"
    return None


def risk_buy_preserves_constraints(
    ledger: Any,
    day: Any,
    *,
    code: str,
    qty: int,
    price: float,
    lot_size: int,
    cost_cfg: Any,
    valuation_price: _ValuationPrice,
) -> bool:
    """Check a risk-restoration buy, allowing one lot of rounding tolerance."""
    row = new_risk_row(ledger, day, code=code, side="buy", qty=qty, price=price, cost_cfg=cost_cfg)
    if row is None:
        return False
    cash = float(ledger.cash + float(row["cash_delta"]))
    position_value = sum(
        int(current_qty) * valuation_price(ledger, day, current_code)
        for current_code, current_qty in ledger.qty.items()
    ) + qty * valuation_price(ledger, day, code)
    equity = cash + position_value
    if cash < -1e-9 or equity <= 0:
        return False
    tolerance = buy_qty_step(code, lot_size=lot_size) * valuation_price(ledger, day, code) / equity
    return position_value / equity <= max(float(day.effective_ratio), 0.0) + tolerance + 1e-12


def build_risk_fill_row(
    *, ledger: Any, day: Any, code: str, side: str, qty: int, price: float, cost_cfg: Any
) -> dict[str, Any] | None:
    if qty <= 0 or not math.isfinite(price) or price <= 0:
        return None
    execution = calculate_execution_cost(
        price, side=side, qty=qty, cfg=cost_cfg, cost_enabled=is_cost_enabled(cost_cfg)
    )
    if execution is None:
        return None
    return {
        "order_id": f"risk_{ledger.next_order_idx}",
        "trade_date": day.trade_date_text,
        "stock_code": code,
        "side": side,
        "qty": int(qty),
        "price": float(execution.execution_price),
        "commission": float(execution.commission),
        "stamp_tax": float(execution.stamp_tax),
        "slippage_cost": float(execution.slippage_cost),
        "total_cost": float(execution.total_cost),
        "cash_delta": float(execution.cash_delta),
        "note": day.note,
        "source": "risk",
        "before_ratio": float(day.raw_ratio),
        "after_ratio": float(day.effective_ratio),
        "risk_reason": str(day.risk_reason or ""),
        "risk_state": str(day.risk_state or ""),
        "dd_state": str(day.dd_state or ""),
    }


def new_risk_row(
    ledger: Any, day: Any, *, code: str, side: str, qty: int, price: float, cost_cfg: Any
) -> dict[str, Any] | None:
    row = build_risk_fill_row(ledger=ledger, day=day, code=code, side=side, qty=qty, price=price, cost_cfg=cost_cfg)
    if row is None:
        return None
    if side == "buy" and any(
        str(previous.get("stock_code", "")).strip() == code and str(previous.get("side", "")).strip().lower() == "sell"
        for previous in ledger.rows
    ):
        _, separator, suffix = str(row.get("note", "") or "").partition("；")
        row["risk_reason"] = "风控恢复"
        row["note"] = f"风控恢复{separator}{suffix}" if separator else "风控恢复"
    shares_before = int(ledger.qty.get(code, 0) or 0)
    row.update(
        {
            "cash_before": float(ledger.cash),
            "cash_after": float(ledger.cash + float(row["cash_delta"])),
            "shares_before": shares_before,
            "shares_after": shares_before + qty if side == "buy" else max(shares_before - qty, 0),
        }
    )
    return row


def affordable_risk_quantity(
    *,
    cash: float,
    code: str,
    qty: int,
    price: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    accepts_quantity: Callable[[int], bool],
) -> int:
    if not math.isfinite(price) or price <= 0:
        return 0
    normalized_qty = normalize_buy_qty(code, qty, lot_size=lot_size)
    if normalized_qty <= 0 or (not allow_partial_fill and normalized_qty != qty):
        return 0
    qty = normalized_qty
    if allow_partial_fill:
        probe = calculate_execution_cost(price, side="buy", qty=1, cfg=cost_cfg, cost_enabled=is_cost_enabled(cost_cfg))
        if probe is None:
            return 0
        execution = max_affordable_execution(
            cash=cash,
            qty_limit=qty,
            lot_size=lot_size,
            raw_price=probe.execution_price,
            execution_price=probe.execution_price,
            cfg=cost_cfg,
            stock_code=code,
            cost_enabled=is_cost_enabled(cost_cfg),
        )
        qty = int(execution.qty) if execution is not None else 0
        while qty > 0:
            if accepts_quantity(qty):
                return qty
            qty = normalize_buy_qty(code, qty - 1, lot_size=lot_size)
        return 0
    return qty if accepts_quantity(qty) else 0


def project_post_sell_account(
    ledger: Any,
    day: Any,
    desired: dict[str, int],
    *,
    valuation_price: _ValuationPrice,
    trade_price: _TradePrice,
    project_sell: _SellProjection,
) -> tuple[float, float, float]:
    cash = float(ledger.cash)
    position_value = 0.0
    for code, current_qty in sorted(ledger.qty.items(), key=lambda item: item[0].casefold()):
        target_qty = min(int(desired.get(code, 0) or 0), int(current_qty))
        sell_qty = int(current_qty) - target_qty
        valuation = valuation_price(ledger, day, code)
        if sell_qty > 0:
            price = trade_price(day, code)
            if price <= 0:
                return math.nan, math.nan, math.nan
            projected = project_sell(code, sell_qty, price)
            if projected is None:
                return math.nan, math.nan, math.nan
            cash += float(projected["cash_delta"])
        position_value += target_qty * valuation
    return cash, position_value, cash + position_value


def position_ratio_tolerance(
    ledger: Any, day: Any, quantities: dict[str, int], *, lot_size: int, equity: float, valuation_price: _ValuationPrice
) -> float:
    if equity <= 0:
        return 0.0
    values = [
        buy_qty_step(code, lot_size=lot_size) * valuation_price(ledger, day, code)
        for code, qty in quantities.items()
        if int(qty) > 0 and valuation_price(ledger, day, code) > 0
    ]
    return min(values) / equity if values else 0.0


def adjust_targets_for_sell_costs(
    ledger: Any,
    day: Any,
    desired: dict[str, int],
    *,
    lot_size: int,
    valuation_price: _ValuationPrice,
    trade_price: _TradePrice,
    project_sell: _SellProjection,
    failure_message: Callable[[], str],
) -> dict[str, int]:
    adjusted = dict(desired)
    max_iterations = sum(max(int(qty), 0) for qty in ledger.qty.values()) + 1
    for _ in range(max_iterations):
        cash, position_value, equity = project_post_sell_account(
            ledger, day, adjusted, valuation_price=valuation_price, trade_price=trade_price, project_sell=project_sell
        )
        if not all(math.isfinite(value) for value in (cash, position_value, equity)):
            return adjusted
        tolerance = position_ratio_tolerance(
            ledger, day, adjusted, lot_size=lot_size, equity=equity, valuation_price=valuation_price
        )
        utilization = position_value / equity if equity > 0 else math.inf
        cap = max(float(day.effective_ratio), 0.0)
        if cash >= -1e-9 and utilization <= cap + tolerance + 1e-12:
            return adjusted
        candidates = sorted(
            (
                code
                for code, current_qty in ledger.qty.items()
                if min(int(adjusted.get(code, 0) or 0), int(current_qty)) > 0
            ),
            key=lambda code: (
                -min(int(adjusted.get(code, 0) or 0), int(ledger.qty.get(code, 0) or 0))
                * valuation_price(ledger, day, code),
                code.casefold(),
            ),
        )
        if not candidates:
            break
        code = candidates[0]
        current_target = min(int(adjusted.get(code, 0) or 0), int(ledger.qty.get(code, 0) or 0))
        position_qty = int(ledger.qty.get(code, 0) or 0)
        sell_qty = _normalize_risk_sell_qty(
            code, position_qty - current_target + 1, position_qty=position_qty, lot_size=lot_size
        )
        next_target = position_qty - sell_qty
        if next_target > 0:
            adjusted[code] = next_target
        else:
            adjusted.pop(code, None)
    raise DataValidationError(failure_message())


def desired_risk_quantities(
    ledger: Any,
    day: Any,
    *,
    lot_size: int,
    valuation_price: _ValuationPrice,
    trade_price: _TradePrice,
    project_sell: _SellProjection,
    failure_message: Callable[[], str],
) -> dict[str, int]:
    current_position_value = sum(
        int(qty) * valuation_price(ledger, day, code)
        for code, qty in sorted(ledger.qty.items(), key=lambda item: item[0].casefold())
    )
    equity = float(ledger.cash + current_position_value)
    target_position_value = max(equity, 0.0) * max(float(day.effective_ratio), 0.0)
    raw_values = {
        code: int(item["qty"]) * valuation_price(ledger, day, code)
        for code, item in sorted(day.raw_positions.items(), key=lambda item: item[0].casefold())
    }
    raw_total_value = float(sum(raw_values.values()))
    desired: dict[str, int] = {}
    if not (raw_total_value <= 0 or target_position_value <= 0):
        for code, item in sorted(day.raw_positions.items(), key=lambda item: item[0].casefold()):
            qty = int(item["qty"])
            price = valuation_price(ledger, day, code)
            allocated_value = target_position_value * raw_values[code] / raw_total_value
            qty_by_value = int((allocated_value + 1e-9) / price) if price > 0 else 0
            target_qty = _feasible_target_quantity(
                code,
                current_qty=int(ledger.qty.get(code, 0) or 0),
                target_limit=min(qty, qty_by_value),
                lot_size=lot_size,
            )
            target_qty = min(target_qty, qty)
            if target_qty > 0:
                desired[code] = target_qty
    return adjust_targets_for_sell_costs(
        ledger,
        day,
        desired,
        lot_size=lot_size,
        valuation_price=valuation_price,
        trade_price=trade_price,
        project_sell=project_sell,
        failure_message=failure_message,
    )
