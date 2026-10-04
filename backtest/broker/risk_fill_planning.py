"""Target planning for the broker risk shadow ledger."""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from core.exceptions import DataValidationError
from trading.lot_rules import buy_qty_step

from ..risk_lot_rules import feasible_risk_target_quantity as _feasible_target_quantity
from ..risk_lot_rules import normalize_risk_sell_qty as _normalize_risk_sell_qty
from .risk_fill_execution import build_risk_fill_row
from .risk_fill_primitives import RiskDay, RiskLedger, trade_price, valuation_price


def project_post_sell_account(
    ledger: RiskLedger, day: RiskDay, desired: dict[str, int], *, cost_cfg: Any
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
            projected = build_risk_fill_row(
                ledger=ledger, day=day, code=code, side="sell", qty=sell_qty, price=price, cost_cfg=cost_cfg
            )
            if projected is None:
                return math.nan, math.nan, math.nan
            cash += float(projected["cash_delta"])
        position_value += target_qty * valuation
    return cash, position_value, cash + position_value


def position_ratio_tolerance(
    ledger: RiskLedger, day: RiskDay, quantities: dict[str, int], *, lot_size: int, equity: float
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
    ledger: RiskLedger, day: RiskDay, desired: dict[str, int], *, lot_size: int, cost_cfg: Any
) -> dict[str, int]:
    adjusted = dict(desired)
    max_iterations = sum(max(int(qty), 0) for qty in ledger.qty.values()) + 1
    for _ in range(max_iterations):
        cash, position_value, equity = project_post_sell_account(ledger, day, adjusted, cost_cfg=cost_cfg)
        if not all(math.isfinite(value) for value in (cash, position_value, equity)):
            return adjusted
        tolerance = position_ratio_tolerance(ledger, day, adjusted, lot_size=lot_size, equity=equity)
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
    raise DataValidationError(f"broker {day.trade_date_text}: 风控目标无法同时满足非负现金与仓位上限。")


def desired_quantities(ledger: RiskLedger, day: RiskDay, *, lot_size: int, cost_cfg: Any) -> dict[str, int]:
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
    if raw_total_value <= 0 or target_position_value <= 0:
        return adjust_targets_for_sell_costs(ledger, day, desired, lot_size=lot_size, cost_cfg=cost_cfg)
    for code, item in sorted(day.raw_positions.items(), key=lambda item: item[0].casefold()):
        qty = int(item["qty"])
        price = valuation_price(ledger, day, code)
        allocated_value = target_position_value * raw_values[code] / raw_total_value
        qty_by_value = int((allocated_value + 1e-9) / price) if price > 0 else 0
        target_qty = _feasible_target_quantity(
            code, current_qty=int(ledger.qty.get(code, 0) or 0), target_limit=min(qty, qty_by_value), lot_size=lot_size
        )
        target_qty = min(target_qty, qty)
        if target_qty > 0:
            desired[code] = target_qty
    return adjust_targets_for_sell_costs(ledger, day, desired, lot_size=lot_size, cost_cfg=cost_cfg)


def strategy_buy_guard(ledger: RiskLedger, day: RiskDay) -> Any:
    cap = max(float(day.effective_ratio), 0.0)
    if not ledger.risk_reduced_codes or cap >= 1.0 - 1e-12:
        return None

    def _guard(fill: dict[str, Any], qty: int, cash_delta: float) -> str | None:
        code = str(fill.get("stock_code", "")).strip()
        quantities = dict(ledger.qty)
        quantities[code] = int(quantities.get(code, 0) or 0) + int(qty)
        position_value = 0.0
        for held_code, held_qty in quantities.items():
            if int(held_qty) <= 0:
                continue
            price = valuation_price(ledger, day, held_code)
            if held_code == code and (not math.isfinite(price) or price <= 0):
                price = float(pd.to_numeric(fill.get("price"), errors="coerce"))
            if not math.isfinite(price) or price <= 0:
                return "missing_valuation_price"
            position_value += int(held_qty) * price
        equity = float(ledger.cash + cash_delta + position_value)
        if not math.isfinite(equity) or equity <= 0 or position_value > cap * equity + 1e-9:
            return "risk_position_cap"
        return None

    return _guard


__all__ = [
    "adjust_targets_for_sell_costs",
    "desired_quantities",
    "position_ratio_tolerance",
    "project_post_sell_account",
    "strategy_buy_guard",
]
