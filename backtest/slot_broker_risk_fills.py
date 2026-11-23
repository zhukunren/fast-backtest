"""Build synthetic risk fills for independently funded portfolio slots."""

from __future__ import annotations

import math
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any, cast

import pandas as pd

from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError

from .broker.shadow_costs import apply_shadow_strategy_fills as _apply_strategy_fills
from .broker.shadow_costs import build_shadow_strategy_fills_frame as _strategy_fills_frame
from .broker.shadow_costs import build_shadow_strategy_rejections_frame as _strategy_rejections_frame
from .constraints import RiskQuotePolicy
from .ledger_contracts import validate_risk_event_links
from .netvalue.slot_rebalance import CashReentryPoint, finish_cash_steps, run_rebalanced_slots
from .risk_execution import desired_risk_quantities, strategy_buy_rejection
from .risk_fill_metadata import append_risk_event as _append_risk_event
from .risk_lot_rules import normalize_risk_sell_qty as _normalize_risk_sell_qty
from .slot_broker_risk_accounting import record_daily_accounting as _record_daily_accounting
from .slot_broker_risk_execution import affordable_risk_buy_qty as _affordable_risk_buy_qty
from .slot_broker_risk_execution import build_risk_fill_row as _build_risk_fill_row
from .slot_broker_risk_primitives import RiskDayContext as _RiskDayContext
from .slot_broker_risk_primitives import SlotShadowState as _SlotShadowState
from .slot_broker_risk_primitives import build_risk_day_context as _build_risk_day_context
from .slot_broker_risk_primitives import build_slot_snapshot_by_date as _build_slot_snapshot_by_date
from .slot_broker_risk_primitives import constrained_risk_qty as _constrained_risk_qty
from .slot_broker_risk_primitives import normalize_strategy_slot_fills as _normalize_strategy_slot_fills
from .slot_broker_risk_primitives import overlay_snapshot_execution_quote as _overlay_snapshot_execution_quote
from .slot_broker_risk_primitives import trade_price as _trade_price
from .slot_broker_risk_primitives import valuation_price as _valuation_price

_USE_RISK_COST_CONFIG = object()
_RISK_FILL_COLUMNS = (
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
    "before_ratio",
    "after_ratio",
    "risk_reason",
    "risk_state",
    "dd_state",
)


@dataclass(frozen=True, slots=True)
class SlotBrokerRiskFillResult:
    fills_df: pd.DataFrame
    strategy_fills_df: pd.DataFrame
    strategy_rejections_df: pd.DataFrame
    daily_accounting_by_slot: dict[str, pd.DataFrame]
    risk_events_df: pd.DataFrame


def _append_risk_fill(state: _SlotShadowState, fill: dict[str, object]) -> None:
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


def _replay_strategy_fills(
    state: _SlotShadowState,
    fills: list[dict[str, object]],
    *,
    slot_id: str,
    day: _RiskDayContext,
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
        buy_guard=_strategy_buy_guard(state, day),
        rejections=rejected_rows,
    )
    for row in applied_rows:
        row["slot_id"] = str(row.get("slot_id", slot_id) or slot_id)
    for row in rejected_rows:
        row["slot_id"] = str(row.get("slot_id", slot_id) or slot_id)
    state.strategy_rejections.extend(cast(list[dict[str, object]], rejected_rows))
    return applied_rows


def _desired_quantities(
    state: _SlotShadowState, day: _RiskDayContext, *, lot_size: int, cost_cfg: Any
) -> dict[str, int]:
    return desired_risk_quantities(
        state,
        day,
        lot_size=lot_size,
        valuation_price=_valuation_price,
        trade_price=_trade_price,
        project_sell=lambda code, qty, price: _build_risk_fill_row(
            day, state, stock_code=code, side="sell", qty=qty, raw_price=price, cost_cfg=cost_cfg
        ),
        failure_message=lambda: (
            f"{day.slot_id} {day.trade_date.strftime('%Y-%m-%d')}: 风控目标无法同时满足非负现金与仓位上限。"
        ),
    )


def _strategy_buy_guard(state: _SlotShadowState, day: _RiskDayContext) -> Any:
    cap = max(float(day.effective_ratio), 0.0)
    if not state.has_prior_risk_reduction or cap >= 1.0 - 1e-12:
        return None

    def _guard(fill: dict[str, Any], qty: int, cash_delta: float) -> str | None:
        return strategy_buy_rejection(
            quantities=state.quantities,
            cash=state.cash,
            cap=cap,
            fill=fill,
            qty=qty,
            cash_delta=cash_delta,
            valuation_price=lambda code: _valuation_price(state, day, code),
        )

    return _guard


def _apply_risk_delta(
    day: _RiskDayContext,
    state: _SlotShadowState,
    *,
    stock_code: str,
    target_qty: int,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    quote_policy: RiskQuotePolicy,
) -> None:
    current_qty = int(state.quantities.get(stock_code, 0) or 0)
    delta = target_qty - current_qty
    if delta == 0:
        return
    side = "sell" if delta < 0 else "buy"
    rejection = quote_policy.rejection(day.raw_positions.get(stock_code, {}), stock_code=stock_code, side=side)
    if rejection is not None:
        _append_risk_event(
            state.risk_events,
            day,
            event_prefix=state.event_prefix,
            event_type="reject",
            stock_code=stock_code,
            requested_qty=abs(delta),
            reason=rejection,
        )
        return
    price_value = pd.to_numeric(
        day.raw_positions.get(stock_code, {}).get(
            "trade_price", day.raw_positions.get(stock_code, {}).get("close", 0.0)
        ),
        errors="coerce",
    )
    price = float(price_value) if pd.notna(price_value) else 0.0
    if not math.isfinite(price) or price <= 0:
        _append_risk_event(
            state.risk_events,
            day,
            event_prefix=state.event_prefix,
            event_type="reject",
            stock_code=stock_code,
            requested_qty=abs(delta),
            reason="missing_price",
        )
        return
    if delta < 0:
        qty = _normalize_risk_sell_qty(stock_code, -delta, position_qty=current_qty, lot_size=lot_size)
        qty = _constrained_risk_qty(
            day,
            stock_code=stock_code,
            side=side,
            qty=qty,
            position_qty=current_qty,
            lot_size=lot_size,
            trade_constraints=quote_policy.trade_constraints,
        )
    else:
        qty = _affordable_risk_buy_qty(
            day,
            state,
            stock_code=stock_code,
            qty=delta,
            price=price,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
        )
        qty = _constrained_risk_qty(
            day,
            stock_code=stock_code,
            side=side,
            qty=qty,
            position_qty=None,
            lot_size=lot_size,
            trade_constraints=quote_policy.trade_constraints,
        )
    if qty <= 0:
        _append_risk_event(
            state.risk_events,
            day,
            event_prefix=state.event_prefix,
            event_type="reject",
            stock_code=stock_code,
            requested_qty=abs(delta),
            reason="qty<=0",
        )
        return
    risk_row = _build_risk_fill_row(
        day, state, stock_code=stock_code, side=side, qty=qty, raw_price=price, cost_cfg=cost_cfg
    )
    if risk_row is not None:
        _append_risk_fill(state, risk_row)
        if side == "sell":
            state.has_prior_risk_reduction = True
        _append_risk_event(
            state.risk_events,
            day,
            event_prefix=state.event_prefix,
            event_type="reduce" if side == "sell" else "recover",
            stock_code=stock_code,
            order_id=str(risk_row.get("order_id") or ""),
            requested_qty=abs(delta),
            filled_qty=int(qty),
            reason=(str(day.risk_reason or "risk reduction") if side == "sell" else "risk recovery"),
            note=str(risk_row.get("note") or ""),
        )
    else:
        _append_risk_event(
            state.risk_events,
            day,
            event_prefix=state.event_prefix,
            event_type="reject",
            stock_code=stock_code,
            requested_qty=abs(delta),
            reason="invalid_fill",
        )


def _reconcile_risk_day(
    day: _RiskDayContext,
    state: _SlotShadowState,
    *,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    quote_policy: RiskQuotePolicy,
) -> None:
    desired = _desired_quantities(state, day, lot_size=lot_size, cost_cfg=cost_cfg)
    stock_codes = sorted(set(state.quantities) | set(desired), key=str.casefold)
    for stock_code in stock_codes:
        target_qty = int(desired.get(stock_code, 0) or 0)
        if target_qty < int(state.quantities.get(stock_code, 0) or 0):
            _apply_risk_delta(
                day,
                state,
                stock_code=stock_code,
                target_qty=target_qty,
                lot_size=lot_size,
                allow_partial_fill=allow_partial_fill,
                cost_cfg=cost_cfg,
                quote_policy=quote_policy,
            )
    for stock_code in stock_codes:
        target_qty = int(desired.get(stock_code, 0) or 0)
        if target_qty > int(state.quantities.get(stock_code, 0) or 0):
            _apply_risk_delta(
                day,
                state,
                stock_code=stock_code,
                target_qty=target_qty,
                lot_size=lot_size,
                allow_partial_fill=allow_partial_fill,
                cost_cfg=cost_cfg,
                quote_policy=quote_policy,
            )


def _iter_slot_risk_rows(
    *,
    slot_id: str,
    raw_df: pd.DataFrame,
    risk_df: pd.DataFrame,
    strategy_fills_df: pd.DataFrame | None,
    state: _SlotShadowState,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    strategy_cost_cfg: Any,
    quote_policy: RiskQuotePolicy,
    quote_resolver: Any,
    synchronize: bool = False,
    order_state: _SlotShadowState | None = None,
) -> Generator[CashReentryPoint, None, None]:
    fills_by_date = _normalize_strategy_slot_fills(strategy_fills_df)
    snapshots_by_date = _build_slot_snapshot_by_date(
        raw_df, require_pre_close=bool(getattr(quote_policy.trade_constraints, "require_pre_close", False))
    )
    _overlay_snapshot_execution_quote(snapshots_by_date, quote_resolver=quote_resolver)
    work = risk_df.copy()
    work[COL_TRADE_DATE] = pd.to_datetime(work[COL_TRADE_DATE], errors="coerce").dt.normalize()
    if work[COL_TRADE_DATE].isna().any():
        raise DataValidationError(f"{slot_id}: risk processed trade_date 存在 NaT。")
    work = work.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    raw_util_col = "utilization_rate_raw" if "utilization_rate_raw" in work.columns else "utilization_rate"
    previous_risk_state = "NORMAL"
    previous_dd_state = "NORMAL"
    previous_date = None
    had_position = False
    entry_dates = set()
    if synchronize and "reentry_requested" in raw_df:
        entry_dates = set(pd.to_datetime(raw_df.loc[raw_df["reentry_requested"], COL_TRADE_DATE]).dt.normalize())
    for _, row in work.iterrows():
        trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
        point = None
        if synchronize and trade_date != previous_date:
            point = CashReentryPoint(
                str(trade_date.date()),
                state.cash,
                not any(state.quantities.values()),
                trade_date in entry_dates
                or any(fill.get("side") == "buy" for fill in fills_by_date.get(trade_date, [])),
                had_position=had_position,
            )
            yield point
            state.cash = point.cash
            previous_date = trade_date
            had_position = False
        if order_state is not None:
            state.next_order_idx = order_state.next_order_idx
        day = _build_risk_day_context(
            slot_id=slot_id, row=row, raw_positions=snapshots_by_date.get(trade_date, {}), raw_util_col=raw_util_col
        )
        if day.risk_state != previous_risk_state or day.dd_state != previous_dd_state:
            _append_risk_event(
                state.risk_events,
                day,
                event_prefix=state.event_prefix,
                event_type="state_transition",
                reason=str(day.risk_reason or "risk state transition"),
                note=str(day.note or ""),
            )
        previous_risk_state = day.risk_state
        previous_dd_state = day.dd_state
        rejected_start = len(state.strategy_rejections)
        strategy_rows = _replay_strategy_fills(
            state,
            fills_by_date.get(trade_date, []),
            slot_id=slot_id,
            day=day,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            strategy_cost_cfg=strategy_cost_cfg,
        )
        for rejected in state.strategy_rejections[rejected_start:]:
            _append_risk_event(
                state.risk_events,
                day,
                event_prefix=state.event_prefix,
                event_type="reject",
                stock_code=str(rejected.get("stock_code") or ""),
                order_id=str(rejected.get("order_id") or ""),
                requested_qty=int(rejected.get("requested_qty", rejected.get("qty", 0)) or 0),
                reason=str(rejected.get("reason") or "risk_rejected"),
                note="strategy order rejected by risk overlay",
            )
        state.strategy_rows.extend(strategy_rows)
        had_position = (
            had_position or any(state.quantities.values()) or any(fill.get("side") == "buy" for fill in strategy_rows)
        )
        emitted_start = len(state.rows)
        _reconcile_risk_day(
            day,
            state,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
            quote_policy=quote_policy,
        )
        _record_daily_accounting(
            day,
            state,
            emitted_rows=state.rows[emitted_start:],
            strategy_rows=strategy_rows,
            cash_transfer=point.transfer if point is not None else (0.0 if synchronize else None),
            cash_rebalanced=point.rebalanced if point is not None else False,
        )
        if order_state is not None:
            order_state.next_order_idx = state.next_order_idx


def build_slot_broker_risk_fill_result(
    *,
    raw_processed_dfs: dict[str, pd.DataFrame] | None,
    risk_processed_dfs: dict[str, pd.DataFrame] | None,
    strategy_fills_dfs: dict[str, pd.DataFrame] | None,
    initial_slot_capital: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    strategy_cost_cfg: Any = _USE_RISK_COST_CONFIG,
    starting_order_index: int = 1,
    trade_constraints: Any = None,
    require_buy_eligibility: bool = False,
    quote_resolver: Any = None,
    rebalance_on_reentry: bool = False,
) -> SlotBrokerRiskFillResult:
    if not isinstance(raw_processed_dfs, dict) or not isinstance(risk_processed_dfs, dict):
        return SlotBrokerRiskFillResult(
            fills_df=pd.DataFrame(),
            strategy_fills_df=pd.DataFrame(),
            strategy_rejections_df=pd.DataFrame(),
            daily_accounting_by_slot={},
            risk_events_df=pd.DataFrame(),
        )
    strategy_fills = strategy_fills_dfs if isinstance(strategy_fills_dfs, dict) else {}
    resolved_strategy_cost_cfg = cost_cfg if strategy_cost_cfg is _USE_RISK_COST_CONFIG else strategy_cost_cfg
    state = _SlotShadowState(
        cash=float(initial_slot_capital),
        initial_capital=float(initial_slot_capital),
        next_order_idx=int(starting_order_index),
    )
    daily_accounting_by_slot: dict[str, pd.DataFrame] = {}
    quote_policy = RiskQuotePolicy(trade_constraints, require_buy_eligibility=require_buy_eligibility)
    slot_states: dict[str, _SlotShadowState] = {}
    streams = {}
    for slot_id, raw_df in sorted(raw_processed_dfs.items(), key=lambda item: str(item[0]).casefold()):
        if not isinstance(raw_df, pd.DataFrame) or raw_df.empty:
            continue
        risk_df = risk_processed_dfs.get(slot_id)
        if not isinstance(risk_df, pd.DataFrame) or risk_df.empty or "effective_position_ratio" not in risk_df.columns:
            continue
        slot_state = _SlotShadowState(
            cash=float(initial_slot_capital),
            initial_capital=float(initial_slot_capital),
            next_order_idx=state.next_order_idx,
            event_prefix=str(slot_id),
        )
        slot_states[str(slot_id)] = slot_state
        steps = _iter_slot_risk_rows(
            slot_id=str(slot_id),
            raw_df=raw_df,
            risk_df=risk_df,
            strategy_fills_df=strategy_fills.get(slot_id),
            state=slot_state,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
            strategy_cost_cfg=resolved_strategy_cost_cfg,
            quote_policy=quote_policy,
            quote_resolver=quote_resolver,
            synchronize=rebalance_on_reentry,
            order_state=state if rebalance_on_reentry else None,
        )
        if rebalance_on_reentry:
            streams[str(slot_id)] = steps
        else:
            finish_cash_steps(steps)
            state.next_order_idx = slot_state.next_order_idx
    if rebalance_on_reentry:
        if len(streams) != len(raw_processed_dfs):
            raise DataValidationError("rebalance_on_reentry requires a risk ledger for every configured slot.")
        run_rebalanced_slots(streams)
    for slot_id, slot_state in slot_states.items():
        state.rows.extend(slot_state.rows)
        state.strategy_rows.extend(slot_state.strategy_rows)
        state.strategy_rejections.extend(slot_state.strategy_rejections)
        state.risk_events.extend(slot_state.risk_events)
        daily_accounting_by_slot[str(slot_id)] = (
            pd.DataFrame(slot_state.daily_rows) if slot_state.daily_rows else pd.DataFrame()
        )
    risk_events_df = pd.DataFrame(state.risk_events) if state.risk_events else pd.DataFrame()
    validate_risk_event_links(risk_events_df.to_dict(orient="records"), state.rows)
    return SlotBrokerRiskFillResult(
        fills_df=pd.DataFrame(state.rows, columns=_RISK_FILL_COLUMNS),
        strategy_fills_df=_strategy_fills_frame(cast(list[dict[str, Any]], state.strategy_rows)),
        strategy_rejections_df=_strategy_rejections_frame(cast(list[dict[str, Any]], state.strategy_rejections)),
        daily_accounting_by_slot=daily_accounting_by_slot,
        risk_events_df=risk_events_df,
    )


def build_slot_broker_risk_fills(
    *,
    raw_processed_dfs: dict[str, pd.DataFrame] | None,
    risk_processed_dfs: dict[str, pd.DataFrame] | None,
    strategy_fills_dfs: dict[str, pd.DataFrame] | None,
    initial_slot_capital: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    strategy_cost_cfg: Any = _USE_RISK_COST_CONFIG,
    starting_order_index: int = 1,
    trade_constraints: Any = None,
    require_buy_eligibility: bool = False,
    quote_resolver: Any = None,
) -> pd.DataFrame:
    return build_slot_broker_risk_fill_result(
        raw_processed_dfs=raw_processed_dfs,
        risk_processed_dfs=risk_processed_dfs,
        strategy_fills_dfs=strategy_fills_dfs,
        initial_slot_capital=initial_slot_capital,
        lot_size=lot_size,
        allow_partial_fill=allow_partial_fill,
        cost_cfg=cost_cfg,
        strategy_cost_cfg=strategy_cost_cfg,
        starting_order_index=starting_order_index,
        trade_constraints=trade_constraints,
        require_buy_eligibility=require_buy_eligibility,
        quote_resolver=quote_resolver,
    ).fills_df


__all__ = ["SlotBrokerRiskFillResult", "build_slot_broker_risk_fill_result", "build_slot_broker_risk_fills"]
