"""Build synthetic risk fills for independently funded portfolio slots."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, cast

import pandas as pd

from core.constants import COL_TRADE_DATE
from core.invariants import ensure_trade_date_normalized
from trading.lot_rules import normalize_sell_qty

from .broker.engine import _max_affordable_buy_qty
from .costs import apply_slippage, cost_from_config, get_tc, is_cost_enabled


@dataclass(frozen=True, slots=True)
class _RiskDayContext:
    slot_id: str
    trade_date: pd.Timestamp
    raw_positions: dict[str, dict[str, float | int]]
    raw_ratio: float
    effective_ratio: float
    risk_state: str
    dd_state: str
    risk_reason: str
    note: str

    @property
    def trade_date_text(self) -> str:
        return self.trade_date.strftime("%Y-%m-%d")


@dataclass(slots=True)
class _SlotShadowState:
    cash: float
    next_order_idx: int
    quantities: dict[str, int] = field(default_factory=dict)
    rows: list[dict[str, object]] = field(default_factory=list)


def _resolve_risk_reason(
    *,
    before_ratio: float,
    after_ratio: float,
    risk_state: str,
    dd_state: str,
) -> str:
    normalized_risk_state = str(risk_state or "").strip().upper()
    normalized_dd_state = str(dd_state or "").strip().upper()
    if after_ratio > before_ratio + 1e-12:
        return "风控恢复"
    if (
        normalized_risk_state
        and normalized_risk_state != "NORMAL"
        and normalized_dd_state
        and normalized_dd_state != "NORMAL"
    ):
        return "净值/回撤风控触发"
    if normalized_dd_state and normalized_dd_state != "NORMAL":
        return "回撤风控触发"
    if normalized_risk_state and normalized_risk_state != "NORMAL":
        return "净值风控触发"
    return "风控调仓"


def _build_risk_note(
    *,
    raw_ratio: float,
    effective_ratio: float,
    risk_state: str,
    dd_state: str,
) -> tuple[str, str]:
    risk_reason = _resolve_risk_reason(
        before_ratio=raw_ratio,
        after_ratio=effective_ratio,
        risk_state=risk_state,
        dd_state=dd_state,
    )
    ratio_note = (
        f"风控调仓 槽位仓位 {raw_ratio:.4f} -> {effective_ratio:.4f}"
        if raw_ratio > 1e-12 or effective_ratio > 1e-12
        else "风控调仓"
    )
    state_note = "；".join(
        part
        for part in (
            f"净值风控 {risk_state}" if risk_state else "",
            f"回撤风控 {dd_state}" if dd_state else "",
        )
        if part
    )
    note = f"{risk_reason}；{ratio_note}；{state_note}" if state_note else f"{risk_reason}；{ratio_note}"
    return risk_reason, note


def _build_risk_day_context(
    *,
    slot_id: str,
    row: pd.Series,
    raw_positions: dict[str, dict[str, float | int]],
    raw_util_col: str,
) -> _RiskDayContext:
    trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
    raw_value = row.get(raw_util_col)
    raw_ratio = float(pd.to_numeric(raw_value, errors="coerce")) if pd.notna(raw_value) else 0.0
    effective_value = row.get("effective_position_ratio")
    effective_ratio = (
        float(pd.to_numeric(effective_value, errors="coerce"))
        if pd.notna(effective_value)
        else raw_ratio
    )
    risk_state = str(row.get("risk_state", "") or "").strip()
    dd_state = str(row.get("dd_state", "") or "").strip()
    risk_reason, note = _build_risk_note(
        raw_ratio=raw_ratio,
        effective_ratio=effective_ratio,
        risk_state=risk_state,
        dd_state=dd_state,
    )
    return _RiskDayContext(
        slot_id=str(slot_id),
        trade_date=trade_date,
        raw_positions=raw_positions,
        raw_ratio=raw_ratio,
        effective_ratio=effective_ratio,
        risk_state=risk_state,
        dd_state=dd_state,
        risk_reason=risk_reason,
        note=note,
    )


def _normalize_strategy_slot_fills(
    df: pd.DataFrame | None,
) -> dict[pd.Timestamp, list[dict[str, object]]]:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return {}
    normalized = df.copy()
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="coerce").dt.normalize()
    normalized["stock_code"] = normalized["stock_code"].astype(str).str.strip()
    normalized["side"] = normalized["side"].astype(str).str.strip().str.lower()
    normalized["qty"] = pd.to_numeric(normalized["qty"], errors="coerce").fillna(0).astype(int)
    cash_delta_series = normalized.get("cash_delta")
    normalized["cash_delta"] = pd.to_numeric(cash_delta_series, errors="coerce") if cash_delta_series is not None else None
    if "_slot_event_seq" not in normalized.columns:
        normalized["_slot_event_seq"] = pd.Series(
            range(1, len(normalized) + 1),
            index=normalized.index,
            dtype="int64",
        )
    if "source" in normalized.columns:
        source = normalized["source"].astype(str).str.strip().str.lower()
        normalized = normalized.loc[source.ne("risk")]
    normalized = normalized.sort_values(
        ["trade_date", "_slot_event_seq"],
        kind="mergesort",
    ).reset_index(drop=True)
    grouped: dict[pd.Timestamp, list[dict[str, object]]] = defaultdict(list)
    for _, row in normalized.iterrows():
        trade_date = row.get("trade_date")
        if pd.isna(trade_date):
            continue
        grouped[pd.Timestamp(trade_date).normalize()].append(cast(dict[str, object], row.to_dict()))
    return grouped


def _build_slot_snapshot_by_date(
    df: pd.DataFrame,
) -> dict[pd.Timestamp, dict[str, dict[str, float | int]]]:
    """Build last-row-wins end-of-day snapshots for one processed slot."""
    snapshots: dict[pd.Timestamp, dict[str, dict[str, float | int]]] = {}
    work = ensure_trade_date_normalized(df.copy(), col=COL_TRADE_DATE)
    for row in work.itertuples(index=False):
        trade_date = pd.Timestamp(getattr(row, COL_TRADE_DATE)).normalize()
        stock_code = str(getattr(row, "stock_code", "") or "").strip()
        shares = int(pd.to_numeric(getattr(row, "shares", 0), errors="coerce") or 0)
        close = float(pd.to_numeric(getattr(row, "close", 0.0), errors="coerce") or 0.0)
        if not stock_code or shares <= 0 or close <= 0:
            snapshots[trade_date] = {}
            continue
        snapshots[trade_date] = {stock_code: {"qty": shares, "close": close}}
    return snapshots


def _advance_shadow_from_fill(
    state: _SlotShadowState,
    fill: dict[str, object],
    *,
    emitted: bool,
) -> None:
    code = str(fill.get("stock_code", "")).strip()
    qty = int(cast(Any, fill.get("qty", 0)) or 0)
    if not code or qty <= 0:
        return
    side = str(fill.get("side", "")).strip().lower()
    raw_cash_delta = fill.get("cash_delta")
    cash_delta = float(cast(Any, raw_cash_delta)) if pd.notna(cast(Any, raw_cash_delta)) else 0.0
    current_qty = int(state.quantities.get(code, 0) or 0)
    applied_qty = qty
    if side == "buy":
        state.quantities[code] = current_qty + qty
    elif side == "sell":
        applied_qty = min(current_qty, qty)
        if applied_qty <= 0:
            return
        remaining_qty = current_qty - applied_qty
        if remaining_qty > 0:
            state.quantities[code] = remaining_qty
        else:
            state.quantities.pop(code, None)
    else:
        return
    if emitted:
        state.cash = float(cast(Any, fill["cash_after"]))
        state.rows.append(fill)
        state.next_order_idx += 1
    else:
        state.cash += cash_delta * (applied_qty / qty)


def _replay_strategy_fills(
    state: _SlotShadowState,
    fills: list[dict[str, object]],
) -> None:
    for fill in fills:
        _advance_shadow_from_fill(state, fill, emitted=False)


def _desired_quantities(
    day: _RiskDayContext,
    *,
    lot_size: int,
) -> dict[str, int]:
    scale = 0.0
    if day.raw_ratio > 1e-12 and day.effective_ratio > 0:
        scale = min(max(day.effective_ratio / day.raw_ratio, 0.0), 1.0)
    desired: dict[str, int] = {}
    for code, item in day.raw_positions.items():
        qty = int(item["qty"])
        target_qty = normalize_sell_qty(
            code,
            int(qty * scale),
            position_qty=qty,
            lot_size=lot_size,
        )
        target_qty = min(target_qty, qty)
        if target_qty > 0:
            desired[code] = target_qty
    return desired


def _build_risk_fill_row(
    day: _RiskDayContext,
    state: _SlotShadowState,
    *,
    stock_code: str,
    side: str,
    qty: int,
    raw_price: float,
    cost_cfg: Any,
) -> dict[str, object] | None:
    if qty <= 0 or raw_price <= 0:
        return None
    slippage_bps = (
        float(getattr(get_tc(cost_cfg), "slippage_bps", 0.0) or 0.0)
        if is_cost_enabled(cost_cfg)
        else 0.0
    )
    exec_price = float(apply_slippage(raw_price, side, slippage_bps))
    notional = float(qty) * exec_price
    slippage_cost = (
        max(exec_price - float(raw_price), 0.0) * qty
        if side == "buy"
        else max(float(raw_price) - exec_price, 0.0) * qty
    )
    breakdown = cost_from_config(cost_cfg, side=side, notional=notional, slippage_cost=0.0)
    total_cost = float(breakdown.total)
    cash_delta = -(notional + total_cost) if side == "buy" else (notional - total_cost)
    shares_before = int(state.quantities.get(stock_code, 0) or 0)
    shares_after = shares_before + qty if side == "buy" else max(shares_before - qty, 0)
    return {
        "order_id": f"risk_{state.next_order_idx}",
        "slot_id": day.slot_id,
        "trade_date": day.trade_date_text,
        "stock_code": stock_code,
        "stock_name": "",
        "side": side,
        "qty": int(qty),
        "price": exec_price,
        "commission": float(breakdown.commission),
        "stamp_tax": float(breakdown.stamp_tax),
        "slippage_cost": float(slippage_cost),
        "total_cost": total_cost,
        "cash_delta": float(cash_delta),
        "cash_before": float(state.cash),
        "cash_after": float(state.cash + cash_delta),
        "shares_before": shares_before,
        "shares_after": shares_after,
        "exec_price_type": "close",
        "source": "risk",
        "note": str(day.note or ""),
        "before_ratio": float(day.raw_ratio),
        "after_ratio": float(day.effective_ratio),
        "risk_reason": str(day.risk_reason or ""),
        "risk_state": str(day.risk_state or ""),
        "dd_state": str(day.dd_state or ""),
    }


def _affordable_risk_buy_qty(
    day: _RiskDayContext,
    state: _SlotShadowState,
    *,
    stock_code: str,
    qty: int,
    price: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
) -> int:
    if price <= 0:
        return 0
    if allow_partial_fill:
        slippage_bps = (
            float(getattr(get_tc(cost_cfg), "slippage_bps", 0.0) or 0.0)
            if is_cost_enabled(cost_cfg)
            else 0.0
        )
        exec_price = float(apply_slippage(price, "buy", slippage_bps))
        affordable_qty, *_ = _max_affordable_buy_qty(
            cash=float(state.cash),
            qty_limit=qty,
            lot_size=lot_size,
            exec_price=exec_price,
            cost_cfg=cost_cfg,
            stock_code=stock_code,
        )
        return affordable_qty
    probe = _build_risk_fill_row(
        day,
        state,
        stock_code=stock_code,
        side="buy",
        qty=qty,
        raw_price=price,
        cost_cfg=cost_cfg,
    )
    if probe is None or float(cast(Any, probe["cash_delta"])) * -1 > float(state.cash) + 1e-9:
        return 0
    return qty


def _apply_risk_delta(
    day: _RiskDayContext,
    state: _SlotShadowState,
    *,
    stock_code: str,
    target_qty: int,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
) -> None:
    current_qty = int(state.quantities.get(stock_code, 0) or 0)
    delta = target_qty - current_qty
    price = float(day.raw_positions.get(stock_code, {}).get("close", 0.0) or 0.0)
    if delta < 0:
        qty = min(-delta, current_qty)
        side = "sell"
    elif delta > 0:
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
        side = "buy"
    else:
        return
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
        _advance_shadow_from_fill(state, risk_row, emitted=True)


def _reconcile_risk_day(
    day: _RiskDayContext,
    state: _SlotShadowState,
    *,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
) -> None:
    desired = _desired_quantities(day, lot_size=lot_size)
    for stock_code in sorted(set(state.quantities) | set(desired), key=str.casefold):
        _apply_risk_delta(
            day,
            state,
            stock_code=stock_code,
            target_qty=int(desired.get(stock_code, 0) or 0),
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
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
) -> None:
    fills_by_date = _normalize_strategy_slot_fills(strategy_fills_df)
    snapshots_by_date = _build_slot_snapshot_by_date(raw_df)
    work = risk_df.copy()
    work[COL_TRADE_DATE] = pd.to_datetime(work[COL_TRADE_DATE], errors="coerce").dt.normalize()
    raw_util_col = "utilization_rate_raw" if "utilization_rate_raw" in work.columns else "utilization_rate"
    for _, row in work.iterrows():
        trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
        _replay_strategy_fills(state, fills_by_date.get(trade_date, []))
        day = _build_risk_day_context(
            slot_id=slot_id,
            row=row,
            raw_positions=snapshots_by_date.get(trade_date, {}),
            raw_util_col=raw_util_col,
        )
        _reconcile_risk_day(
            day,
            state,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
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
    starting_order_index: int = 1,
) -> pd.DataFrame:
    if not isinstance(raw_processed_dfs, dict) or not isinstance(risk_processed_dfs, dict):
        return pd.DataFrame()
    strategy_fills = strategy_fills_dfs if isinstance(strategy_fills_dfs, dict) else {}
    state = _SlotShadowState(
        cash=float(initial_slot_capital),
        next_order_idx=int(starting_order_index),
    )
    for slot_id, raw_df in sorted(raw_processed_dfs.items(), key=lambda item: str(item[0]).casefold()):
        if not isinstance(raw_df, pd.DataFrame) or raw_df.empty:
            continue
        risk_df = risk_processed_dfs.get(slot_id)
        if not isinstance(risk_df, pd.DataFrame) or risk_df.empty:
            continue
        if "effective_position_ratio" not in risk_df.columns:
            continue
        slot_state = _SlotShadowState(
            cash=float(initial_slot_capital),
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
        )
        state.rows.extend(slot_state.rows)
        state.next_order_idx = slot_state.next_order_idx
    return pd.DataFrame(state.rows) if state.rows else pd.DataFrame()


__all__ = ["build_slot_broker_risk_fills"]
