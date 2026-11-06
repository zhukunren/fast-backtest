"""Execute portfolio-level risk adjustments on the effective ledger."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import pandas as pd

from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError
from trading.lot_rules import buy_qty_step

from ..ledger_contracts import RiskEvent, validate_risk_event_links
from ..risk_execution import affordable_risk_quantity, build_risk_fill_row, desired_risk_quantities, new_risk_row
from .risk_fill_accounting import record_daily_accounting as _record_daily_accounting
from .risk_fill_primitives import (
    RiskDay,
    RiskLedger,
    build_risk_day,
    constrained_risk_qty,
    group_fills_by_date,
    normalize_strategy_fills,
    positions_by_date,
    risk_execution_price,
    risk_trade_rejection,
    trade_price,
    valuation_price,
)
from .shadow_costs import apply_shadow_strategy_fills as _apply_strategy_fills
from .shadow_costs import build_shadow_strategy_fills_frame as _strategy_fills_frame
from .shadow_costs import build_shadow_strategy_rejections_frame as _strategy_rejections_frame
from .shadow_costs import starting_risk_order_index as _starting_risk_order_index


@dataclass(frozen=True, slots=True)
class RiskExecutionResult:
    fills_df: pd.DataFrame
    strategy_fills_df: pd.DataFrame
    strategy_rejections_df: pd.DataFrame
    daily_accounting_df: pd.DataFrame
    daily_position_snapshots: tuple[dict[str, Any], ...]
    risk_events_df: pd.DataFrame


def _buy_preserves_account_constraints(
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


def _affordable_risk_buy_qty(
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
        accepts_quantity=lambda candidate: _buy_preserves_account_constraints(
            ledger, day, code=code, qty=candidate, price=price, lot_size=lot_size, cost_cfg=cost_cfg
        ),
    )


def _desired_quantities(ledger: RiskLedger, day: RiskDay, *, lot_size: int, cost_cfg: Any) -> dict[str, int]:
    return desired_risk_quantities(
        ledger,
        day,
        lot_size=lot_size,
        valuation_price=valuation_price,
        trade_price=trade_price,
        project_sell=lambda code, qty, price: build_risk_fill_row(
            ledger=ledger, day=day, code=code, side="sell", qty=qty, price=price, cost_cfg=cost_cfg
        ),
        failure_message=lambda: f"broker {day.trade_date_text}: 风控目标无法同时满足非负现金与仓位上限。",
    )


def _strategy_buy_guard(ledger: RiskLedger, day: RiskDay) -> Any:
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


def _append_risk_event(
    ledger: RiskLedger,
    *,
    trade_date: object,
    event_type: str,
    risk_state: str,
    dd_state: str,
    before_ratio: float | None = None,
    after_ratio: float | None = None,
    stock_code: str = "",
    order_id: str = "",
    requested_qty: int = 0,
    filled_qty: int = 0,
    reason: str = "",
    note: str = "",
) -> None:
    event = RiskEvent(
        event_id=f"risk_event_{len(ledger.risk_events) + 1}",
        trade_date=trade_date,
        event_type=event_type,
        risk_state=risk_state,
        dd_state=dd_state,
        before_ratio=before_ratio,
        after_ratio=after_ratio,
        stock_code=stock_code,
        order_id=order_id,
        requested_qty=max(int(requested_qty), 0),
        filled_qty=max(int(filled_qty), 0),
        reason=reason,
        note=note,
    )
    ledger.risk_events.append(event.to_record())


def _apply_risk_sell(
    ledger: RiskLedger,
    day: RiskDay,
    *,
    code: str,
    current_qty: int,
    target_qty: int,
    price: float,
    lot_size: int,
    cost_cfg: Any,
    trade_constraints: Any,
) -> None:
    from ..risk_lot_rules import normalize_risk_sell_qty

    sell_qty = normalize_risk_sell_qty(code, current_qty - target_qty, position_qty=current_qty, lot_size=lot_size)
    sell_qty = constrained_risk_qty(
        day,
        code=code,
        side="sell",
        qty=sell_qty,
        position_qty=current_qty,
        lot_size=lot_size,
        trade_constraints=trade_constraints,
    )
    row = new_risk_row(ledger, day, code=code, side="sell", qty=sell_qty, price=price, cost_cfg=cost_cfg)
    if row is None:
        return
    remaining_qty = current_qty - sell_qty
    if remaining_qty > 0:
        ledger.qty[code] = remaining_qty
    else:
        ledger.qty.pop(code, None)
    ledger.append(row)
    ledger.risk_reduced_codes.add(code)
    _append_risk_event(
        ledger,
        trade_date=day.trade_date,
        event_type="reduce",
        risk_state=day.risk_state,
        dd_state=day.dd_state,
        before_ratio=day.raw_ratio,
        after_ratio=day.effective_ratio,
        stock_code=code,
        order_id=str(row.get("order_id") or ""),
        requested_qty=current_qty - target_qty,
        filled_qty=int(sell_qty),
        reason=str(day.risk_reason or "risk reduction"),
        note=str(row.get("note") or ""),
    )


def _apply_risk_buy(
    ledger: RiskLedger,
    day: RiskDay,
    *,
    code: str,
    current_qty: int,
    target_qty: int,
    price: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    trade_constraints: Any,
) -> None:
    qty = _affordable_risk_buy_qty(
        ledger,
        code=code,
        qty=target_qty - current_qty,
        price=price,
        lot_size=lot_size,
        allow_partial_fill=allow_partial_fill,
        cost_cfg=cost_cfg,
        day=day,
    )
    qty = constrained_risk_qty(
        day, code=code, side="buy", qty=qty, position_qty=None, lot_size=lot_size, trade_constraints=trade_constraints
    )
    if qty <= 0:
        return
    row = new_risk_row(ledger, day, code=code, side="buy", qty=qty, price=price, cost_cfg=cost_cfg)
    if row is None:
        return
    ledger.qty[code] = current_qty + qty
    ledger.append(row)
    _append_risk_event(
        ledger,
        trade_date=day.trade_date,
        event_type="recover",
        risk_state=day.risk_state,
        dd_state=day.dd_state,
        before_ratio=day.raw_ratio,
        after_ratio=day.effective_ratio,
        stock_code=code,
        order_id=str(row.get("order_id") or ""),
        requested_qty=target_qty - current_qty,
        filled_qty=int(qty),
        reason="risk recovery",
        note=str(row.get("note") or ""),
    )


def _reconcile_risk_positions(
    ledger: RiskLedger, day: RiskDay, *, lot_size: int, allow_partial_fill: bool, cost_cfg: Any, trade_constraints: Any
) -> None:
    desired = _desired_quantities(ledger, day, lot_size=lot_size, cost_cfg=cost_cfg)
    codes = sorted(set(ledger.qty) | set(desired), key=str.casefold)
    for code in codes:
        current_qty = int(ledger.qty.get(code, 0) or 0)
        target_qty = int(desired.get(code, 0) or 0)
        if target_qty >= current_qty:
            continue
        price = risk_execution_price(day, code, trade_constraints=trade_constraints)
        if not math.isfinite(price) or price <= 0:
            if trade_constraints is not None:
                _append_risk_event(
                    ledger,
                    trade_date=day.trade_date,
                    event_type="reject",
                    risk_state=day.risk_state,
                    dd_state=day.dd_state,
                    before_ratio=day.raw_ratio,
                    after_ratio=day.effective_ratio,
                    stock_code=code,
                    requested_qty=current_qty - target_qty,
                    reason="missing_price",
                )
                continue
            raise DataValidationError(f"broker {day.trade_date_text}: 风控调仓缺少 {code} 的有效收盘价。")
        rejection = risk_trade_rejection(day, code=code, side="sell", trade_constraints=trade_constraints)
        if rejection is not None:
            _append_risk_event(
                ledger,
                trade_date=day.trade_date,
                event_type="reject",
                risk_state=day.risk_state,
                dd_state=day.dd_state,
                before_ratio=day.raw_ratio,
                after_ratio=day.effective_ratio,
                stock_code=code,
                requested_qty=current_qty - target_qty,
                reason=rejection,
            )
            continue
        _apply_risk_sell(
            ledger,
            day,
            code=code,
            current_qty=current_qty,
            target_qty=target_qty,
            price=price,
            lot_size=lot_size,
            cost_cfg=cost_cfg,
            trade_constraints=trade_constraints,
        )
    for code in codes:
        current_qty = int(ledger.qty.get(code, 0) or 0)
        target_qty = int(desired.get(code, 0) or 0)
        if target_qty <= current_qty:
            continue
        price = risk_execution_price(day, code, trade_constraints=trade_constraints)
        if not math.isfinite(price) or price <= 0:
            if trade_constraints is not None:
                _append_risk_event(
                    ledger,
                    trade_date=day.trade_date,
                    event_type="reject",
                    risk_state=day.risk_state,
                    dd_state=day.dd_state,
                    before_ratio=day.raw_ratio,
                    after_ratio=day.effective_ratio,
                    stock_code=code,
                    requested_qty=target_qty - current_qty,
                    reason="missing_price",
                )
                continue
            raise DataValidationError(f"broker {day.trade_date_text}: 风控调仓缺少 {code} 的有效收盘价。")
        rejection = risk_trade_rejection(day, code=code, side="buy", trade_constraints=trade_constraints)
        if rejection is not None:
            _append_risk_event(
                ledger,
                trade_date=day.trade_date,
                event_type="reject",
                risk_state=day.risk_state,
                dd_state=day.dd_state,
                before_ratio=day.raw_ratio,
                after_ratio=day.effective_ratio,
                stock_code=code,
                requested_qty=target_qty - current_qty,
                reason=rejection,
            )
            continue
        _apply_risk_buy(
            ledger,
            day,
            code=code,
            current_qty=current_qty,
            target_qty=target_qty,
            price=price,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
            trade_constraints=trade_constraints,
        )


def build_risk_execution_result(
    *,
    df_out: pd.DataFrame,
    fills_df: pd.DataFrame,
    daily_position_snapshots: list[dict[str, Any]],
    initial_cash: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    trade_constraints: Any = None,
) -> RiskExecutionResult:
    if not math.isfinite(initial_cash):
        raise DataValidationError("broker 风控影子账本 initial_cash 必须为有限数值。")
    if not daily_position_snapshots or "effective_position_ratio" not in df_out.columns:
        return RiskExecutionResult(
            fills_df=pd.DataFrame(),
            strategy_fills_df=pd.DataFrame(),
            strategy_rejections_df=pd.DataFrame(),
            daily_accounting_df=pd.DataFrame(),
            daily_position_snapshots=(),
            risk_events_df=pd.DataFrame(),
        )
    normalized_fills = normalize_strategy_fills(fills_df)
    fills_by_date = group_fills_by_date(normalized_fills)
    snapshots_by_date = positions_by_date(daily_position_snapshots)
    ledger = RiskLedger(
        cash=float(initial_cash),
        initial_capital=float(initial_cash),
        next_order_idx=_starting_risk_order_index(normalized_fills),
    )
    work = df_out.copy()
    work[COL_TRADE_DATE] = pd.to_datetime(work[COL_TRADE_DATE], errors="coerce").dt.normalize()
    if work[COL_TRADE_DATE].isna().any():
        raise DataValidationError("broker 风控净值 trade_date 存在 NaT。")
    work = work.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    raw_util_col = "utilization_rate_raw" if "utilization_rate_raw" in work.columns else "utilization_rate"
    previous_risk_state = "NORMAL"
    previous_dd_state = "NORMAL"
    for _, row in work.iterrows():
        trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
        day = build_risk_day(row, raw_positions=snapshots_by_date.get(trade_date, {}), raw_util_col=raw_util_col)
        if day.risk_state != previous_risk_state or day.dd_state != previous_dd_state:
            _append_risk_event(
                ledger,
                trade_date=day.trade_date,
                event_type="state_transition",
                risk_state=day.risk_state,
                dd_state=day.dd_state,
                before_ratio=float(row.get(raw_util_col, 0.0) or 0.0),
                after_ratio=float(row.get("effective_position_ratio", 0.0) or 0.0),
                reason=str(day.risk_reason or "risk state transition"),
                note=str(day.note or ""),
            )
        previous_risk_state = day.risk_state
        previous_dd_state = day.dd_state
        rejected_start = len(ledger.strategy_rejections)
        strategy_rows = _apply_strategy_fills(
            ledger,
            fills_by_date.get(trade_date, []),
            cost_cfg=cost_cfg,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            buy_guard=_strategy_buy_guard(ledger, day),
            rejections=ledger.strategy_rejections,
        )
        for rejected in ledger.strategy_rejections[rejected_start:]:
            _append_risk_event(
                ledger,
                trade_date=day.trade_date,
                event_type="reject",
                risk_state=day.risk_state,
                dd_state=day.dd_state,
                before_ratio=day.raw_ratio,
                after_ratio=day.effective_ratio,
                stock_code=str(rejected.get("stock_code") or ""),
                order_id=str(rejected.get("order_id") or ""),
                requested_qty=int(rejected.get("requested_qty", rejected.get("qty", 0)) or 0),
                reason=str(rejected.get("reason") or "risk_rejected"),
                note="strategy order rejected by risk overlay",
            )
        ledger.strategy_rows.extend(strategy_rows)
        emitted_start = len(ledger.rows)
        _reconcile_risk_positions(
            ledger,
            day,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
            trade_constraints=trade_constraints,
        )
        _record_daily_accounting(ledger, day, emitted_rows=ledger.rows[emitted_start:], strategy_rows=strategy_rows)
    risk_events_df = pd.DataFrame(ledger.risk_events) if ledger.risk_events else pd.DataFrame()
    validate_risk_event_links(risk_events_df.to_dict(orient="records"), ledger.rows)
    return RiskExecutionResult(
        fills_df=pd.DataFrame(ledger.rows) if ledger.rows else pd.DataFrame(),
        strategy_fills_df=_strategy_fills_frame(ledger.strategy_rows),
        strategy_rejections_df=_strategy_rejections_frame(ledger.strategy_rejections),
        daily_accounting_df=pd.DataFrame(ledger.daily_rows) if ledger.daily_rows else pd.DataFrame(),
        daily_position_snapshots=tuple(ledger.daily_snapshots),
        risk_events_df=risk_events_df,
    )


def build_synthetic_risk_fill_result(**kwargs) -> RiskExecutionResult:
    """Compatibility alias for historical synthetic-risk replay callers."""
    return build_risk_execution_result(**kwargs)


def build_synthetic_risk_fills_df(**kwargs) -> pd.DataFrame:
    return build_risk_execution_result(**kwargs).fills_df


SyntheticRiskFillResult = RiskExecutionResult


__all__ = [
    "RiskExecutionResult",
    "SyntheticRiskFillResult",
    "build_risk_execution_result",
    "build_synthetic_risk_fill_result",
    "build_synthetic_risk_fills_df",
]
