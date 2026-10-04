"""Pricing and affordability helpers for broker risk fills."""

from __future__ import annotations

from typing import Any

from trading.lot_rules import buy_qty_step

from ..risk_execution import affordable_risk_quantity, build_risk_fill_row, new_risk_row
from .risk_fill_primitives import RiskDay, RiskLedger, valuation_price


def buy_preserves_account_constraints(
    ledger: RiskLedger, day: RiskDay, *, code: str, qty: int, price: float, lot_size: int, cost_cfg: Any
) -> bool:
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


def affordable_risk_buy_qty(
    ledger: RiskLedger,
    *,
    code: str,
    qty: int,
    price: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    day: RiskDay,
) -> int:
    return affordable_risk_quantity(
        cash=ledger.cash,
        code=code,
        qty=qty,
        price=price,
        lot_size=lot_size,
        allow_partial_fill=allow_partial_fill,
        cost_cfg=cost_cfg,
        accepts_quantity=lambda candidate: buy_preserves_account_constraints(
            ledger, day, code=code, qty=candidate, price=price, lot_size=lot_size, cost_cfg=cost_cfg
        ),
    )


__all__ = ["affordable_risk_buy_qty", "build_risk_fill_row", "buy_preserves_account_constraints", "new_risk_row"]
