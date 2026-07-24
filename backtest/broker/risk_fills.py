"""Rebuild synthetic broker fills produced by portfolio-level risk scaling."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from core.constants import COL_TRADE_DATE
from trading.lot_rules import normalize_sell_qty

from ..costs import apply_slippage, cost_from_config, get_tc, is_cost_enabled
from .engine import _max_affordable_buy_qty


def _resolve_risk_reason(
    *,
    before_ratio: float,
    after_ratio: float,
    risk_state: str,
    dd_state: str,
) -> str:
    risk_state = str(risk_state or "").strip().upper()
    dd_state = str(dd_state or "").strip().upper()
    if after_ratio > before_ratio + 1e-12:
        return "风控恢复"
    if risk_state and risk_state != "NORMAL" and dd_state and dd_state != "NORMAL":
        return "净值/回撤风控触发"
    if dd_state and dd_state != "NORMAL":
        return "回撤风控触发"
    if risk_state and risk_state != "NORMAL":
        return "净值风控触发"
    return "风控调仓"


def _build_risk_fill_row(
    *,
    trade_date: str,
    stock_code: str,
    side: str,
    qty: int,
    raw_price: float,
    cost_cfg: Any,
    note: str,
    before_ratio: float,
    after_ratio: float,
    risk_reason: str,
    risk_state: str,
    dd_state: str,
    order_idx: int,
) -> dict[str, Any] | None:
    if qty <= 0 or raw_price <= 0:
        return None
    slippage_bps = (
        float(getattr(get_tc(cost_cfg), "slippage_bps", 0.0) or 0.0)
        if is_cost_enabled(cost_cfg)
        else 0.0
    )
    exec_price = float(apply_slippage(raw_price, side, slippage_bps))
    notional = float(qty) * exec_price
    if side == "buy":
        slippage_cost = max(exec_price - float(raw_price), 0.0) * qty
    else:
        slippage_cost = max(float(raw_price) - exec_price, 0.0) * qty
    breakdown = cost_from_config(cost_cfg, side=side, notional=notional, slippage_cost=0.0)
    total_cost = float(breakdown.total)
    cash_delta = -(notional + total_cost) if side == "buy" else (notional - total_cost)
    return {
        "order_id": f"risk_{order_idx}",
        "trade_date": trade_date,
        "stock_code": stock_code,
        "side": side,
        "qty": int(qty),
        "price": exec_price,
        "commission": float(breakdown.commission),
        "stamp_tax": float(breakdown.stamp_tax),
        "slippage_cost": float(slippage_cost),
        "total_cost": total_cost,
        "cash_delta": float(cash_delta),
        "note": note,
        "source": "risk",
        "before_ratio": float(before_ratio),
        "after_ratio": float(after_ratio),
        "risk_reason": str(risk_reason or ""),
        "risk_state": str(risk_state or ""),
        "dd_state": str(dd_state or ""),
    }


def _normalize_strategy_fills(fills_df: pd.DataFrame) -> pd.DataFrame:
    normalized = fills_df.copy() if isinstance(fills_df, pd.DataFrame) else pd.DataFrame()
    if normalized.empty:
        return normalized
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="coerce").dt.normalize()
    normalized["stock_code"] = normalized["stock_code"].astype(str).str.strip()
    normalized["side"] = normalized["side"].astype(str).str.strip().str.lower()
    normalized["qty"] = pd.to_numeric(normalized["qty"], errors="coerce").fillna(0).astype(int)
    normalized["cash_delta"] = pd.to_numeric(normalized.get("cash_delta"), errors="coerce")
    normalized["_seq"] = pd.Series(range(len(normalized)), index=normalized.index, dtype="int64")
    if "order_id" in normalized.columns:
        order_num = normalized["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
    else:
        order_num = pd.Series(index=normalized.index, dtype="object")
    normalized["_order_num"] = pd.to_numeric(order_num, errors="coerce")
    if "source" in normalized.columns:
        source = normalized["source"].astype(str).str.strip().str.lower()
        normalized = normalized.loc[~source.eq("risk")].copy()
    return normalized.sort_values(
        ["trade_date", "_order_num", "_seq"],
        kind="mergesort",
    ).reset_index(drop=True)


def _group_fills_by_date(fills_df: pd.DataFrame) -> dict[pd.Timestamp, list[dict[str, Any]]]:
    grouped: dict[pd.Timestamp, list[dict[str, Any]]] = defaultdict(list)
    for _, row in fills_df.iterrows():
        trade_date = row.get("trade_date")
        if pd.isna(trade_date):
            continue
        grouped[pd.Timestamp(trade_date).normalize()].append(row.to_dict())
    return grouped


def _positions_by_date(
    snapshots: list[dict[str, Any]],
) -> dict[pd.Timestamp, dict[str, dict[str, Any]]]:
    by_date: dict[pd.Timestamp, dict[str, dict[str, Any]]] = {}
    for snapshot in snapshots:
        trade_date = pd.to_datetime(snapshot.get("trade_date"), errors="coerce")
        if pd.isna(trade_date):
            continue
        positions: dict[str, dict[str, Any]] = {}
        for item in snapshot.get("positions", []) or []:
            code = str(item.get("stock_code", "")).strip()
            qty = int(item.get("qty", 0) or 0)
            price = item.get("close")
            if code and qty > 0 and price is not None:
                positions[code] = {"qty": qty, "close": float(price)}
        by_date[pd.Timestamp(trade_date).normalize()] = positions
    return by_date


@dataclass(slots=True)
class _RiskLedger:
    cash: float
    qty: dict[str, int] = field(default_factory=dict)
    rows: list[dict[str, Any]] = field(default_factory=list)
    next_order_idx: int = 1

    def append(self, row: dict[str, Any]) -> None:
        self.rows.append(row)
        self.next_order_idx += 1
        self.cash += float(row["cash_delta"])


@dataclass(frozen=True, slots=True)
class _RiskDay:
    trade_date: pd.Timestamp
    trade_date_text: str
    raw_positions: dict[str, dict[str, Any]]
    raw_ratio: float
    effective_ratio: float
    risk_state: str
    dd_state: str
    risk_reason: str
    note: str


def _apply_strategy_fills(ledger: _RiskLedger, fills: list[dict[str, Any]]) -> None:
    for fill in fills:
        code = str(fill.get("stock_code", "")).strip()
        qty = int(fill.get("qty", 0) or 0)
        if not code or qty <= 0:
            continue
        side = str(fill.get("side", "")).strip().lower()
        cash_delta = float(fill.get("cash_delta")) if pd.notna(fill.get("cash_delta")) else 0.0
        current_qty = int(ledger.qty.get(code, 0) or 0)
        if side == "buy":
            ledger.qty[code] = current_qty + qty
            ledger.cash += cash_delta
            continue
        if side != "sell":
            continue
        sell_qty = min(current_qty, qty)
        if sell_qty <= 0:
            continue
        remaining_qty = current_qty - sell_qty
        if remaining_qty > 0:
            ledger.qty[code] = remaining_qty
        else:
            ledger.qty.pop(code, None)
        ledger.cash += cash_delta * (sell_qty / qty)


def _float_value(value: Any, *, default: float = 0.0) -> float:
    converted = pd.to_numeric(value, errors="coerce")
    return float(converted) if pd.notna(converted) else float(default)


def _build_risk_day(
    row: pd.Series,
    *,
    raw_positions: dict[str, dict[str, Any]],
    raw_util_col: str,
) -> _RiskDay:
    trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
    raw_ratio = _float_value(row.get(raw_util_col))
    effective_ratio = _float_value(row.get("effective_position_ratio"), default=raw_ratio)
    risk_state = str(row.get("risk_state", "") or "").strip()
    dd_state = str(row.get("dd_state", "") or "").strip()
    reason = _resolve_risk_reason(
        before_ratio=raw_ratio,
        after_ratio=effective_ratio,
        risk_state=risk_state,
        dd_state=dd_state,
    )
    ratio_note = (
        f"风控调仓 组合仓位 {raw_ratio:.4f} -> {effective_ratio:.4f}"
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
    note = f"{reason}；{ratio_note}；{state_note}" if state_note else f"{reason}；{ratio_note}"
    return _RiskDay(
        trade_date=trade_date,
        trade_date_text=trade_date.strftime("%Y-%m-%d"),
        raw_positions=raw_positions,
        raw_ratio=raw_ratio,
        effective_ratio=effective_ratio,
        risk_state=risk_state,
        dd_state=dd_state,
        risk_reason=reason,
        note=note,
    )


def _desired_quantities(day: _RiskDay, *, lot_size: int) -> dict[str, int]:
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


def _new_risk_row(
    ledger: _RiskLedger,
    day: _RiskDay,
    *,
    code: str,
    side: str,
    qty: int,
    price: float,
    cost_cfg: Any,
) -> dict[str, Any] | None:
    return _build_risk_fill_row(
        trade_date=day.trade_date_text,
        stock_code=code,
        side=side,
        qty=qty,
        raw_price=price,
        cost_cfg=cost_cfg,
        note=day.note,
        before_ratio=day.raw_ratio,
        after_ratio=day.effective_ratio,
        risk_reason=day.risk_reason,
        risk_state=day.risk_state,
        dd_state=day.dd_state,
        order_idx=ledger.next_order_idx,
    )


def _apply_risk_sell(
    ledger: _RiskLedger,
    day: _RiskDay,
    *,
    code: str,
    current_qty: int,
    target_qty: int,
    price: float,
    cost_cfg: Any,
) -> None:
    sell_qty = min(current_qty - target_qty, current_qty)
    row = _new_risk_row(
        ledger,
        day,
        code=code,
        side="sell",
        qty=sell_qty,
        price=price,
        cost_cfg=cost_cfg,
    )
    if row is None:
        return
    remaining_qty = current_qty - sell_qty
    if remaining_qty > 0:
        ledger.qty[code] = remaining_qty
    else:
        ledger.qty.pop(code, None)
    ledger.append(row)


def _affordable_risk_buy_qty(
    ledger: _RiskLedger,
    *,
    code: str,
    qty: int,
    price: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    day: _RiskDay,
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
            cash=ledger.cash,
            qty_limit=qty,
            lot_size=lot_size,
            exec_price=exec_price,
            cost_cfg=cost_cfg,
            stock_code=code,
        )
        return affordable_qty
    probe = _new_risk_row(
        ledger,
        day,
        code=code,
        side="buy",
        qty=qty,
        price=price,
        cost_cfg=cost_cfg,
    )
    if probe is None or float(probe["cash_delta"]) * -1 > ledger.cash + 1e-9:
        return 0
    return qty


def _apply_risk_buy(
    ledger: _RiskLedger,
    day: _RiskDay,
    *,
    code: str,
    current_qty: int,
    target_qty: int,
    price: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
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
    if qty <= 0:
        return
    row = _new_risk_row(
        ledger,
        day,
        code=code,
        side="buy",
        qty=qty,
        price=price,
        cost_cfg=cost_cfg,
    )
    if row is None:
        return
    ledger.qty[code] = current_qty + qty
    ledger.append(row)


def _reconcile_risk_positions(
    ledger: _RiskLedger,
    day: _RiskDay,
    *,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
) -> None:
    desired = _desired_quantities(day, lot_size=lot_size)
    for code in sorted(set(ledger.qty) | set(desired), key=str.casefold):
        current_qty = int(ledger.qty.get(code, 0) or 0)
        target_qty = int(desired.get(code, 0) or 0)
        price = float(day.raw_positions.get(code, {}).get("close", 0.0) or 0.0)
        if target_qty < current_qty:
            _apply_risk_sell(
                ledger,
                day,
                code=code,
                current_qty=current_qty,
                target_qty=target_qty,
                price=price,
                cost_cfg=cost_cfg,
            )
        elif target_qty > current_qty:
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
            )


def build_synthetic_risk_fills_df(
    *,
    df_out: pd.DataFrame,
    fills_df: pd.DataFrame,
    daily_position_snapshots: list[dict[str, Any]],
    initial_cash: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
) -> pd.DataFrame:
    if not daily_position_snapshots or "effective_position_ratio" not in df_out.columns:
        return pd.DataFrame()
    fills_by_date = _group_fills_by_date(_normalize_strategy_fills(fills_df))
    snapshots_by_date = _positions_by_date(daily_position_snapshots)
    ledger = _RiskLedger(cash=float(initial_cash))
    work = df_out.copy()
    work[COL_TRADE_DATE] = pd.to_datetime(work[COL_TRADE_DATE], errors="coerce").dt.normalize()
    raw_util_col = "utilization_rate_raw" if "utilization_rate_raw" in work.columns else "utilization_rate"
    for _, row in work.iterrows():
        trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
        _apply_strategy_fills(ledger, fills_by_date.get(trade_date, []))
        day = _build_risk_day(
            row,
            raw_positions=snapshots_by_date.get(trade_date, {}),
            raw_util_col=raw_util_col,
        )
        _reconcile_risk_positions(
            ledger,
            day,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
        )
    return pd.DataFrame(ledger.rows) if ledger.rows else pd.DataFrame()


__all__ = ["build_synthetic_risk_fills_df"]
