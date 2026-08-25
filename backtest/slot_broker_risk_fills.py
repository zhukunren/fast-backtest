"""Build synthetic risk fills for independently funded portfolio slots."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, cast

import pandas as pd

from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError
from .broker.shadow_costs import (
    build_shadow_strategy_fills_frame as _strategy_fills_frame,
    build_shadow_strategy_rejections_frame as _strategy_rejections_frame,
)
from .risk_lot_rules import normalize_risk_sell_qty as _normalize_risk_sell_qty
from .slot_broker_risk_execution import (
    affordable_risk_buy_qty as _affordable_risk_buy_qty,
    build_risk_fill_row as _build_risk_fill_row,
)
from .slot_broker_risk_planning import (
    append_risk_fill as _append_risk_fill,
    desired_quantities as _desired_quantities,
    replay_strategy_fills as _replay_strategy_fills,
)
from .slot_broker_risk_primitives import (
    RiskDayContext as _RiskDayContext,
    SlotShadowState as _SlotShadowState,
    build_risk_day_context as _build_risk_day_context,
    build_slot_snapshot_by_date as _build_slot_snapshot_by_date,
    constrained_risk_qty as _constrained_risk_qty,
    normalize_strategy_slot_fills as _normalize_strategy_slot_fills,
    overlay_snapshot_execution_quote as _overlay_snapshot_execution_quote,
    risk_trade_rejection as _risk_trade_rejection,
)

_USE_RISK_COST_CONFIG = object()


@dataclass(frozen=True, slots=True)
class SlotBrokerRiskFillResult:
    fills_df: pd.DataFrame
    strategy_fills_df: pd.DataFrame
    strategy_rejections_df: pd.DataFrame
    daily_accounting_by_slot: dict[str, pd.DataFrame]


def _apply_risk_delta(
    day: _RiskDayContext,
    state: _SlotShadowState,
    *,
    stock_code: str,
    target_qty: int,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    trade_constraints: Any,
) -> None:
    current_qty = int(state.quantities.get(stock_code, 0) or 0)
    delta = target_qty - current_qty
    if delta == 0:
        return
    side = "sell" if delta < 0 else "buy"
    if _risk_trade_rejection(
        day,
        stock_code=stock_code,
        side=side,
        trade_constraints=trade_constraints,
    ) is not None:
        return
    price_value = pd.to_numeric(
        day.raw_positions.get(stock_code, {}).get(
            "trade_price",
            day.raw_positions.get(stock_code, {}).get("close", 0.0),
        ),
        errors="coerce",
    )
    price = float(price_value) if pd.notna(price_value) else 0.0
    if not math.isfinite(price) or price <= 0:
        return
    if delta < 0:
        qty = _normalize_risk_sell_qty(
            stock_code,
            -delta,
            position_qty=current_qty,
            lot_size=lot_size,
        )
        qty = _constrained_risk_qty(
            day,
            stock_code=stock_code,
            side=side,
            qty=qty,
            position_qty=current_qty,
            lot_size=lot_size,
            trade_constraints=trade_constraints,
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
            trade_constraints=trade_constraints,
        )
    if qty <= 0:
        return
    risk_row = _build_risk_fill_row(
        day,
        state,
        stock_code=stock_code,
        side=side,
        qty=qty,
        raw_price=price,
        cost_cfg=cost_cfg,
    )
    if risk_row is not None:
        _append_risk_fill(state, risk_row)
        if side == "sell":
            state.has_prior_risk_reduction = True


def _reconcile_risk_day(
    day: _RiskDayContext,
    state: _SlotShadowState,
    *,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    trade_constraints: Any,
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
                trade_constraints=trade_constraints,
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
                trade_constraints=trade_constraints,
            )


def _record_daily_accounting(
    day: _RiskDayContext,
    state: _SlotShadowState,
    *,
    emitted_rows: list[dict[str, object]],
    strategy_rows: list[dict[str, object]],
) -> None:
    for stock_code, item in day.raw_positions.items():
        close_value = pd.to_numeric(item.get("mark_price", item.get("close", 0.0)), errors="coerce")
        close = float(close_value) if pd.notna(close_value) else 0.0
        if math.isfinite(close) and close > 0:
            state.last_prices[stock_code] = close
    position_value = sum(
        int(qty) * float(state.last_prices.get(stock_code, 0.0) or 0.0)
        for stock_code, qty in sorted(state.quantities.items(), key=lambda item: item[0].casefold())
    )
    equity = float(state.cash + position_value)
    previous_equity = float(cast(Any, state.daily_rows[-1]["equity"])) if state.daily_rows else float(state.initial_capital)
    commission = sum(float(cast(Any, row.get("commission", 0.0)) or 0.0) for row in emitted_rows)
    stamp_tax = sum(float(cast(Any, row.get("stamp_tax", 0.0)) or 0.0) for row in emitted_rows)
    slippage_cost = sum(float(cast(Any, row.get("slippage_cost", 0.0)) or 0.0) for row in emitted_rows)
    fee_cost = sum(float(cast(Any, row.get("total_cost", 0.0)) or 0.0) for row in emitted_rows)
    risk_buy_count = sum(str(row.get("side", "")).strip().lower() == "buy" for row in emitted_rows)
    risk_sell_count = sum(str(row.get("side", "")).strip().lower() == "sell" for row in emitted_rows)
    strategy_commission = sum(float(cast(Any, row.get("commission", 0.0)) or 0.0) for row in strategy_rows)
    strategy_stamp_tax = sum(float(cast(Any, row.get("stamp_tax", 0.0)) or 0.0) for row in strategy_rows)
    strategy_slippage_cost = sum(float(cast(Any, row.get("slippage_cost", 0.0)) or 0.0) for row in strategy_rows)
    strategy_fee_cost = sum(float(cast(Any, row.get("total_cost", 0.0)) or 0.0) for row in strategy_rows)
    strategy_buy_count = sum(str(row.get("side", "")).strip().lower() == "buy" for row in strategy_rows)
    strategy_sell_count = sum(str(row.get("side", "")).strip().lower() == "sell" for row in strategy_rows)
    state.daily_rows.append(
        {
            "slot_id": day.slot_id,
            COL_TRADE_DATE: day.trade_date,
            "cash": float(state.cash),
            "shares": int(sum(state.quantities.values())),
            "position_value_abs": float(position_value),
            "equity": equity,
            "net_value": equity / state.initial_capital,
            "daily_return": equity / previous_equity - 1.0 if previous_equity else 0.0,
            "utilization_rate": float(position_value / equity) if equity else 0.0,
            "risk_fill_count": len(emitted_rows),
            "risk_buy_count": int(risk_buy_count),
            "risk_sell_count": int(risk_sell_count),
            "risk_commission": float(commission),
            "risk_stamp_tax": float(stamp_tax),
            "risk_slippage_cost": float(slippage_cost),
            "risk_fee_cost": float(fee_cost),
            "risk_total_cost": float(fee_cost + slippage_cost),
            "strategy_commission": float(strategy_commission),
            "strategy_stamp_tax": float(strategy_stamp_tax),
            "strategy_slippage_cost": float(strategy_slippage_cost),
            "strategy_fee_cost": float(strategy_fee_cost),
            "strategy_total_cost": float(strategy_fee_cost + strategy_slippage_cost),
            "strategy_buy_count": int(strategy_buy_count),
            "strategy_sell_count": int(strategy_sell_count),
        }
    )


def _build_slot_risk_rows(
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
    trade_constraints: Any,
    quote_resolver: Any,
) -> None:
    fills_by_date = _normalize_strategy_slot_fills(strategy_fills_df)
    snapshots_by_date = _build_slot_snapshot_by_date(raw_df)
    _overlay_snapshot_execution_quote(snapshots_by_date, quote_resolver=quote_resolver)
    work = risk_df.copy()
    work[COL_TRADE_DATE] = pd.to_datetime(work[COL_TRADE_DATE], errors="coerce").dt.normalize()
    if work[COL_TRADE_DATE].isna().any():
        raise DataValidationError(f"{slot_id}: risk processed trade_date 存在 NaT。")
    work = work.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    raw_util_col = "utilization_rate_raw" if "utilization_rate_raw" in work.columns else "utilization_rate"
    for _, row in work.iterrows():
        trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
        day = _build_risk_day_context(
            slot_id=slot_id,
            row=row,
            raw_positions=snapshots_by_date.get(trade_date, {}),
            raw_util_col=raw_util_col,
        )
        strategy_rows = _replay_strategy_fills(
            state,
            fills_by_date.get(trade_date, []),
            slot_id=slot_id,
            day=day,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            strategy_cost_cfg=strategy_cost_cfg,
        )
        state.strategy_rows.extend(strategy_rows)
        emitted_start = len(state.rows)
        _reconcile_risk_day(
            day,
            state,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
            trade_constraints=trade_constraints,
        )
        _record_daily_accounting(
            day,
            state,
            emitted_rows=state.rows[emitted_start:],
            strategy_rows=strategy_rows,
        )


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
    quote_resolver: Any = None,
) -> SlotBrokerRiskFillResult:
    if not isinstance(raw_processed_dfs, dict) or not isinstance(risk_processed_dfs, dict):
        return SlotBrokerRiskFillResult(
            fills_df=pd.DataFrame(),
            strategy_fills_df=pd.DataFrame(),
            strategy_rejections_df=pd.DataFrame(),
            daily_accounting_by_slot={},
        )
    strategy_fills = strategy_fills_dfs if isinstance(strategy_fills_dfs, dict) else {}
    resolved_strategy_cost_cfg = cost_cfg if strategy_cost_cfg is _USE_RISK_COST_CONFIG else strategy_cost_cfg
    state = _SlotShadowState(
        cash=float(initial_slot_capital),
        initial_capital=float(initial_slot_capital),
        next_order_idx=int(starting_order_index),
    )
    daily_accounting_by_slot: dict[str, pd.DataFrame] = {}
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
        )
        _build_slot_risk_rows(
            slot_id=str(slot_id),
            raw_df=raw_df,
            risk_df=risk_df,
            strategy_fills_df=strategy_fills.get(slot_id),
            state=slot_state,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
            strategy_cost_cfg=resolved_strategy_cost_cfg,
            trade_constraints=trade_constraints,
            quote_resolver=quote_resolver,
        )
        state.rows.extend(slot_state.rows)
        state.strategy_rows.extend(slot_state.strategy_rows)
        state.strategy_rejections.extend(slot_state.strategy_rejections)
        state.next_order_idx = slot_state.next_order_idx
        daily_accounting_by_slot[str(slot_id)] = pd.DataFrame(slot_state.daily_rows) if slot_state.daily_rows else pd.DataFrame()
    return SlotBrokerRiskFillResult(
        fills_df=pd.DataFrame(state.rows) if state.rows else pd.DataFrame(),
        strategy_fills_df=_strategy_fills_frame(cast(list[dict[str, Any]], state.strategy_rows)),
        strategy_rejections_df=_strategy_rejections_frame(cast(list[dict[str, Any]], state.strategy_rejections)),
        daily_accounting_by_slot=daily_accounting_by_slot,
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
        quote_resolver=quote_resolver,
    ).fills_df


__all__ = [
    "SlotBrokerRiskFillResult",
    "build_slot_broker_risk_fill_result",
    "build_slot_broker_risk_fills",
]
