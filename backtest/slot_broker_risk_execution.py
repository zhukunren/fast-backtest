"""Risk fill pricing and account-affordability calculations."""
from __future__ import annotations

from typing import Any, cast

from trading.lot_rules import buy_qty_step
from .risk_execution import affordable_risk_quantity, new_risk_row
from .slot_broker_risk_primitives import (
    RiskDayContext,
    SlotShadowState,
    trade_price,
    valuation_price,
)


def build_risk_fill_row(
    day: RiskDayContext,
    state: SlotShadowState,
    *,
    stock_code: str,
    side: str,
    qty: int,
    raw_price: float,
    cost_cfg: Any,
) -> dict[str, object] | None:
    row = new_risk_row(
        state, day, code=stock_code, side=side, qty=qty, price=raw_price, cost_cfg=cost_cfg,
    )
    if row is not None:
        row.update(
            slot_id=day.slot_id,
            stock_name=day.raw_positions.get(stock_code, {}).get("stock_name", ""),
            exec_price_type="close",
        )
    return row


def buy_preserves_account_constraints(
    day: RiskDayContext,
    state: SlotShadowState,
    *,
    stock_code: str,
    qty: int,
    lot_size: int,
    cost_cfg: Any,
) -> bool:
    projected = build_risk_fill_row(
        day,
        state,
        stock_code=stock_code,
        side="buy",
        qty=qty,
        raw_price=trade_price(day, stock_code),
        cost_cfg=cost_cfg,
    )
    if projected is None:
        return False
    cash = float(state.cash + float(cast(Any, projected["cash_delta"])))
    position_value = sum(
        int(current_qty) * valuation_price(state, day, current_code)
        for current_code, current_qty in state.quantities.items()
    ) + qty * valuation_price(state, day, stock_code)
    equity = cash + position_value
    if cash < -1e-9 or equity <= 0:
        return False
    tolerance = buy_qty_step(stock_code, lot_size=lot_size) * valuation_price(state, day, stock_code) / equity
    return position_value / equity <= max(float(day.effective_ratio), 0.0) + tolerance + 1e-12


def affordable_risk_buy_qty(
    day: RiskDayContext,
    state: SlotShadowState,
    *,
    stock_code: str,
    qty: int,
    price: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
) -> int:
    return affordable_risk_quantity(
        cash=float(state.cash), code=stock_code, qty=qty, price=price, lot_size=lot_size,
        allow_partial_fill=allow_partial_fill, cost_cfg=cost_cfg,
        accepts_quantity=lambda candidate: buy_preserves_account_constraints(
            day, state, stock_code=stock_code, qty=candidate, lot_size=lot_size, cost_cfg=cost_cfg,
        ),
    )


__all__ = ["affordable_risk_buy_qty", "build_risk_fill_row", "buy_preserves_account_constraints"]
