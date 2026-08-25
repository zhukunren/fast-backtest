"""Risk target planning and strategy-fill replay for slot accounts."""
from __future__ import annotations

import math
from typing import Any, cast

import pandas as pd

from core.exceptions import DataValidationError
from trading.lot_rules import buy_qty_step
from .broker.shadow_costs import apply_shadow_strategy_fills as _apply_strategy_fills
from .risk_lot_rules import feasible_risk_target_quantity as _feasible_target_quantity
from .risk_lot_rules import normalize_risk_sell_qty as _normalize_risk_sell_qty
from .slot_broker_risk_execution import build_risk_fill_row
from .slot_broker_risk_primitives import (
    RiskDayContext,
    SlotShadowState,
    trade_price,
    valuation_price,
)


def append_risk_fill(state: SlotShadowState, fill: dict[str, object]) -> None:
    code = str(fill.get("stock_code", "")).strip()
    qty = int(cast(Any, fill.get("qty", 0)) or 0)
    if not code or qty <= 0:
        return
    side = str(fill.get("side", "")).strip().lower()
    current_qty = int(state.quantities.get(code, 0) or 0)
    if side == "buy":
        state.quantities[code] = current_qty + qty
    elif side == "sell":
        if qty > current_qty:
            raise DataValidationError("slot 风控成交卖出数量超过影子账本持仓。")
        remaining_qty = current_qty - qty
        if remaining_qty > 0:
            state.quantities[code] = remaining_qty
        else:
            state.quantities.pop(code, None)
    else:
        return
    state.cash = float(cast(Any, fill["cash_after"]))
    state.rows.append(fill)
    state.next_order_idx += 1


def replay_strategy_fills(
    state: SlotShadowState,
    fills: list[dict[str, object]],
    *,
    slot_id: str,
    day: RiskDayContext,
    lot_size: int,
    allow_partial_fill: bool,
    strategy_cost_cfg: Any,
) -> list[dict[str, object]]:
    rejected_rows: list[dict[str, Any]] = []
    applied_rows = _apply_strategy_fills(
        state,
        cast(list[dict[str, Any]], fills),
        cost_cfg=strategy_cost_cfg,
        lot_size=lot_size,
        allow_partial_fill=allow_partial_fill,
        buy_guard=strategy_buy_guard(state, day),
        rejections=rejected_rows,
    )
    for row in applied_rows:
        row["slot_id"] = str(row.get("slot_id", slot_id) or slot_id)
    for row in rejected_rows:
        row["slot_id"] = str(row.get("slot_id", slot_id) or slot_id)
    state.strategy_rejections.extend(cast(list[dict[str, object]], rejected_rows))
    return applied_rows


def project_post_sell_account(
    state: SlotShadowState,
    day: RiskDayContext,
    desired: dict[str, int],
    *,
    cost_cfg: Any,
) -> tuple[float, float, float]:
    cash = float(state.cash)
    position_value = 0.0
    for stock_code, current_qty in sorted(state.quantities.items(), key=lambda item: item[0].casefold()):
        target_qty = min(int(desired.get(stock_code, 0) or 0), int(current_qty))
        sell_qty = int(current_qty) - target_qty
        valuation = valuation_price(state, day, stock_code)
        if sell_qty > 0:
            price = trade_price(day, stock_code)
            if price <= 0:
                return math.nan, math.nan, math.nan
            projected = build_risk_fill_row(
                day,
                state,
                stock_code=stock_code,
                side="sell",
                qty=sell_qty,
                raw_price=price,
                cost_cfg=cost_cfg,
            )
            if projected is None:
                return math.nan, math.nan, math.nan
            cash += float(cast(Any, projected["cash_delta"]))
        position_value += target_qty * valuation
    return cash, position_value, cash + position_value


def position_ratio_tolerance(
    state: SlotShadowState,
    day: RiskDayContext,
    quantities: dict[str, int],
    *,
    lot_size: int,
    equity: float,
) -> float:
    if equity <= 0:
        return 0.0
    step_values = [
        buy_qty_step(stock_code, lot_size=lot_size) * valuation_price(state, day, stock_code)
        for stock_code, qty in quantities.items()
        if int(qty) > 0 and valuation_price(state, day, stock_code) > 0
    ]
    return min(step_values) / equity if step_values else 0.0


def adjust_targets_for_sell_costs(
    state: SlotShadowState,
    day: RiskDayContext,
    desired: dict[str, int],
    *,
    lot_size: int,
    cost_cfg: Any,
) -> dict[str, int]:
    adjusted = dict(desired)
    max_iterations = sum(max(int(qty), 0) for qty in state.quantities.values()) + 1
    for _ in range(max_iterations):
        cash, position_value, equity = project_post_sell_account(state, day, adjusted, cost_cfg=cost_cfg)
        if not all(math.isfinite(value) for value in (cash, position_value, equity)):
            return adjusted
        tolerance = position_ratio_tolerance(state, day, adjusted, lot_size=lot_size, equity=equity)
        utilization = position_value / equity if equity > 0 else math.inf
        cap = max(float(day.effective_ratio), 0.0)
        if cash >= -1e-9 and utilization <= cap + tolerance + 1e-12:
            return adjusted
        candidates = sorted(
            (
                stock_code
                for stock_code, current_qty in state.quantities.items()
                if min(int(adjusted.get(stock_code, 0) or 0), int(current_qty)) > 0
            ),
            key=lambda stock_code: (
                -min(int(adjusted.get(stock_code, 0) or 0), int(state.quantities.get(stock_code, 0) or 0))
                * valuation_price(state, day, stock_code),
                stock_code.casefold(),
            ),
        )
        if not candidates:
            break
        stock_code = candidates[0]
        current_target = min(int(adjusted.get(stock_code, 0) or 0), int(state.quantities.get(stock_code, 0) or 0))
        position_qty = int(state.quantities.get(stock_code, 0) or 0)
        sell_qty = _normalize_risk_sell_qty(
            stock_code,
            position_qty - current_target + 1,
            position_qty=position_qty,
            lot_size=lot_size,
        )
        next_target = position_qty - sell_qty
        if next_target > 0:
            adjusted[stock_code] = next_target
        else:
            adjusted.pop(stock_code, None)
    raise DataValidationError(f"{day.slot_id} {day.trade_date.strftime('%Y-%m-%d')}: 风控目标无法同时满足非负现金与仓位上限。")


def desired_quantities(
    state: SlotShadowState,
    day: RiskDayContext,
    *,
    lot_size: int,
    cost_cfg: Any,
) -> dict[str, int]:
    current_position_value = sum(
        int(qty) * valuation_price(state, day, stock_code)
        for stock_code, qty in sorted(state.quantities.items(), key=lambda item: item[0].casefold())
    )
    equity = float(state.cash + current_position_value)
    target_position_value = max(equity, 0.0) * max(float(day.effective_ratio), 0.0)
    raw_values = {
        stock_code: int(item["qty"]) * valuation_price(state, day, stock_code)
        for stock_code, item in sorted(day.raw_positions.items(), key=lambda item: item[0].casefold())
    }
    raw_total_value = float(sum(raw_values.values()))
    desired: dict[str, int] = {}
    if raw_total_value <= 0 or target_position_value <= 0:
        return adjust_targets_for_sell_costs(state, day, desired, lot_size=lot_size, cost_cfg=cost_cfg)
    for code, item in sorted(day.raw_positions.items(), key=lambda item: item[0].casefold()):
        qty = int(item["qty"])
        price = valuation_price(state, day, code)
        allocated_value = target_position_value * raw_values[code] / raw_total_value
        qty_by_value = int((allocated_value + 1e-9) / price) if price > 0 else 0
        target_qty = _feasible_target_quantity(
            code,
            current_qty=int(state.quantities.get(code, 0) or 0),
            target_limit=min(qty, qty_by_value),
            lot_size=lot_size,
        )
        target_qty = min(target_qty, qty)
        if target_qty > 0:
            desired[code] = target_qty
    return adjust_targets_for_sell_costs(state, day, desired, lot_size=lot_size, cost_cfg=cost_cfg)


def strategy_buy_guard(state: SlotShadowState, day: RiskDayContext) -> Any:
    cap = max(float(day.effective_ratio), 0.0)
    if not state.has_prior_risk_reduction or cap >= 1.0 - 1e-12:
        return None

    def _guard(fill: dict[str, Any], qty: int, cash_delta: float) -> str | None:
        stock_code = str(fill.get("stock_code", "")).strip()
        quantities = dict(state.quantities)
        quantities[stock_code] = int(quantities.get(stock_code, 0) or 0) + int(qty)
        position_value = 0.0
        for held_code, held_qty in quantities.items():
            if int(held_qty) <= 0:
                continue
            price = valuation_price(state, day, held_code)
            if held_code == stock_code and (not math.isfinite(price) or price <= 0):
                value = pd.to_numeric(fill.get("price"), errors="coerce")
                price = float(value) if pd.notna(value) else 0.0
            if not math.isfinite(price) or price <= 0:
                return "missing_valuation_price"
            position_value += int(held_qty) * price
        equity = float(state.cash + cash_delta + position_value)
        if not math.isfinite(equity) or equity <= 0:
            return "risk_position_cap"
        return "risk_position_cap" if position_value > cap * equity + 1e-9 else None

    return _guard


__all__ = [
    "adjust_targets_for_sell_costs",
    "append_risk_fill",
    "desired_quantities",
    "position_ratio_tolerance",
    "project_post_sell_account",
    "replay_strategy_fills",
    "strategy_buy_guard",
]
