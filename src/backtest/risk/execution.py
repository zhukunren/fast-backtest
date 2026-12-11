"""Target sizing and order execution shared by portfolio and slot risk ledgers."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import pandas as pd

from backtest.constraints import volume_limited_qty
from backtest.costs import calculate_execution_cost, is_cost_enabled, max_affordable_execution
from backtest.ledger_contracts import Side
from backtest.risk.fill_metadata import append_risk_event, new_risk_row
from backtest.risk.lot_rules import feasible_risk_target_quantity as _feasible_target_quantity
from backtest.risk.lot_rules import normalize_risk_sell_qty as _normalize_risk_sell_qty
from core.exceptions import DataValidationError
from trading.lot_rules import buy_qty_step, normalize_buy_qty

if TYPE_CHECKING:
    from backtest.broker.engine_primitives import T1Settlement

_ValuationPrice = Callable[[Any, Any, str], float]
_TradePrice = Callable[[Any, str], float]
_ExecutionQuote = Callable[[str, Side], tuple[float, str | None]]
_BuyGuard = Callable[[dict[str, Any], int, float], str | None]


class _RiskLedger(Protocol):
    cash: float
    next_order_idx: int
    rows: list[dict[str, Any]]
    risk_events: list[dict[str, Any]]

    @property
    def qty(self) -> dict[str, int]: ...


@dataclass(frozen=True, slots=True)
class RiskOrderRules:
    lot_size: int
    allow_partial_fill: bool
    cost_cfg: Any
    trade_constraints: object | None
    report_unfilled: bool = False
    enforce_t1: bool = False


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
    receivable: float = 0.0,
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
    equity = float(cash + cash_delta + position_value + receivable)
    if not math.isfinite(equity) or equity <= 0 or position_value > cap * equity + 1e-9:
        return "risk_position_cap"
    return None


def strategy_buy_guard(
    ledger: _RiskLedger, day: Any, *, has_prior_risk_reduction: bool, valuation_price: _ValuationPrice
) -> _BuyGuard | None:
    cap = max(float(day.effective_ratio), 0.0)
    if not has_prior_risk_reduction or cap >= 1.0 - 1e-12:
        return None

    def guard(fill: dict[str, Any], qty: int, cash_delta: float) -> str | None:
        return strategy_buy_rejection(
            quantities=ledger.qty,
            cash=ledger.cash,
            cap=cap,
            fill=fill,
            qty=qty,
            cash_delta=cash_delta,
            valuation_price=lambda code: valuation_price(ledger, day, code),
            receivable=_cash_receivable(ledger),
        )

    return guard


def _cash_receivable(ledger) -> float:
    account = getattr(ledger, "action_account", None)
    return float(account.receivable) if account else 0.0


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
    execution = calculate_execution_cost(price, side="buy", qty=qty, cfg=cost_cfg)
    if execution is None:
        return False
    cash = float(ledger.cash + execution.cash_delta)
    position_value = sum(
        int(current_qty) * valuation_price(ledger, day, current_code)
        for current_code, current_qty in ledger.qty.items()
    ) + qty * valuation_price(ledger, day, code)
    equity = cash + position_value + _cash_receivable(ledger)
    if cash < -1e-9 or equity <= 0:
        return False
    tolerance = buy_qty_step(code, lot_size=lot_size) * valuation_price(ledger, day, code) / equity
    return position_value / equity <= max(float(day.effective_ratio), 0.0) + tolerance + 1e-12


def append_risk_fill(ledger: _RiskLedger, fill: dict[str, Any]) -> None:
    """Commit a validated shadow fill to the holdings, cash and order sequence."""
    code = str(fill.get("stock_code", "")).strip()
    qty = int(fill.get("qty", 0) or 0)
    side = str(fill.get("side", "")).strip().lower()
    if not code or qty <= 0 or side not in {"buy", "sell"}:
        return
    current_qty = int(ledger.qty.get(code, 0) or 0)
    remaining_qty = current_qty + qty if side == "buy" else current_qty - qty
    if remaining_qty < 0:
        raise DataValidationError("风控成交卖出数量超过影子账本持仓。")
    cash_after = float(fill["cash_after"])
    if remaining_qty:
        ledger.qty[code] = remaining_qty
    else:
        ledger.qty.pop(code, None)
    ledger.cash = cash_after
    ledger.rows.append(fill)
    ledger.next_order_idx += 1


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
    cost_cfg: Any,
) -> tuple[float, float, float]:
    cash = float(ledger.cash)
    position_value = 0.0
    for code, current_qty in sorted(ledger.qty.items(), key=lambda item: item[0].casefold()):
        target_qty = min(int(desired.get(code, 0) or 0), int(current_qty))
        sell_qty = int(current_qty) - target_qty
        valuation = valuation_price(ledger, day, code)
        if sell_qty > 0:
            execution = calculate_execution_cost(trade_price(day, code), side="sell", qty=sell_qty, cfg=cost_cfg)
            if execution is None:
                return math.nan, math.nan, math.nan
            cash += execution.cash_delta
        position_value += target_qty * valuation
    return cash, position_value, cash + position_value + _cash_receivable(ledger)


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
    cost_cfg: Any,
    failure_message: Callable[[], str],
) -> dict[str, int]:
    adjusted = dict(desired)
    max_iterations = sum(max(int(qty), 0) for qty in ledger.qty.values()) + 1
    for _ in range(max_iterations):
        cash, position_value, equity = project_post_sell_account(
            ledger, day, adjusted, valuation_price=valuation_price, trade_price=trade_price, cost_cfg=cost_cfg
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
    cost_cfg: Any,
    failure_message: Callable[[], str],
) -> dict[str, int]:
    current_position_value = sum(
        int(qty) * valuation_price(ledger, day, code)
        for code, qty in sorted(ledger.qty.items(), key=lambda item: item[0].casefold())
    )
    equity = float(ledger.cash + current_position_value + _cash_receivable(ledger))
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
        cost_cfg=cost_cfg,
        failure_message=failure_message,
    )


def affordable_risk_buy_qty(
    ledger: _RiskLedger,
    day: Any,
    *,
    code: str,
    qty: int,
    price: float,
    rules: RiskOrderRules,
    valuation_price: _ValuationPrice,
) -> int:
    return affordable_risk_quantity(
        cash=ledger.cash,
        code=code,
        qty=qty,
        price=price,
        lot_size=rules.lot_size,
        allow_partial_fill=rules.allow_partial_fill,
        cost_cfg=rules.cost_cfg,
        accepts_quantity=lambda qty: risk_buy_preserves_constraints(
            ledger,
            day,
            code=code,
            qty=qty,
            price=price,
            lot_size=rules.lot_size,
            cost_cfg=rules.cost_cfg,
            valuation_price=valuation_price,
        ),
    )


def _prepare_risk_order(
    ledger: _RiskLedger,
    day: Any,
    *,
    code: str,
    side: Side,
    requested_qty: int,
    current_qty: int,
    rules: RiskOrderRules,
    execution_quote: _ExecutionQuote,
    valuation_price: _ValuationPrice,
    event_prefix: str,
    unsettled_qty: int,
) -> tuple[dict[str, Any] | None, str | None]:
    price, rejection = execution_quote(code, side)
    if rejection is not None:
        return None, rejection
    sellable = None
    if side == "sell":
        account = getattr(ledger, "action_account", None)
        sellable = max(0, current_qty - (account.locked.get(code, 0) if account else 0) - unsettled_qty)
        qty = _normalize_risk_sell_qty(code, requested_qty, position_qty=sellable, lot_size=rules.lot_size)
        if qty <= 0 and unsettled_qty:
            return None, "t_plus_one"
    else:
        qty = affordable_risk_buy_qty(
            ledger, day, code=code, qty=requested_qty, price=price, rules=rules, valuation_price=valuation_price
        )
    if qty <= 0:
        return None, "qty<=0" if rules.report_unfilled else None
    qty = constrained_risk_qty(
        day,
        stock_code=code,
        side=side,
        qty=qty,
        position_qty=sellable,
        lot_size=rules.lot_size,
        trade_constraints=rules.trade_constraints,
        events=ledger.risk_events,
        event_prefix=event_prefix,
    )
    if qty == 0:
        return None, None
    row = new_risk_row(ledger, day, code=code, side=side, qty=qty, price=price, cost_cfg=rules.cost_cfg)
    return row, "invalid_fill" if row is None and rules.report_unfilled else None


def reconcile_risk_positions(
    ledger: _RiskLedger,
    day: Any,
    desired: Mapping[str, int],
    *,
    rules: RiskOrderRules,
    execution_quote: _ExecutionQuote,
    valuation_price: _ValuationPrice,
    event_prefix: str = "",
    settlement: T1Settlement | None = None,
) -> set[str]:
    """Reconcile in stable symbol order, applying sells before sizing buys."""
    reduced: set[str] = set()
    codes = sorted(set(ledger.qty) | set(desired), key=str.casefold)
    sides: tuple[Side, Side] = ("sell", "buy")
    for side in sides:
        for code in codes:
            current_qty = int(ledger.qty.get(code, 0) or 0)
            target_qty = int(desired.get(code, 0) or 0)
            requested = current_qty - target_qty if side == "sell" else target_qty - current_qty
            if requested <= 0:
                continue
            row, rejection = _prepare_risk_order(
                ledger,
                day,
                code=code,
                side=side,
                requested_qty=requested,
                current_qty=current_qty,
                rules=rules,
                execution_quote=execution_quote,
                valuation_price=valuation_price,
                event_prefix=event_prefix,
                unsettled_qty=settlement.unsettled_qty(code) if settlement is not None else 0,
            )
            if rejection is not None:
                append_risk_event(
                    ledger.risk_events,
                    day,
                    event_type="reject",
                    event_prefix=event_prefix,
                    stock_code=code,
                    requested_qty=requested,
                    reason=rejection,
                )
            if row is None:
                continue
            append_risk_fill(ledger, row)
            if side == "sell":
                reduced.add(code)
            elif settlement is not None:
                settlement.record_buy(code, int(row["qty"]))
            append_risk_event(
                ledger.risk_events,
                day,
                event_type="reduce" if side == "sell" else "recover",
                event_prefix=event_prefix,
                stock_code=code,
                order_id=str(row.get("order_id") or ""),
                requested_qty=requested,
                filled_qty=int(row["qty"]),
                reason=str(day.risk_reason or "risk reduction") if side == "sell" else "risk recovery",
                note=str(row.get("note") or ""),
            )
    return reduced
