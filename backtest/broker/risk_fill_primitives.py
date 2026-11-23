"""State, snapshot, and execution-constraint primitives for broker risk fills."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, cast

import pandas as pd

from core.constants import COL_TRADE_DATE

from ..constraints import check_execution_quote, max_trade_qty
from ..risk_fill_metadata import resolve_risk_reason as _resolve_risk_reason


def normalize_strategy_fills(fills_df: pd.DataFrame) -> pd.DataFrame:
    normalized = fills_df.copy() if isinstance(fills_df, pd.DataFrame) else pd.DataFrame()
    if normalized.empty:
        return normalized
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="coerce").dt.normalize()
    normalized["stock_code"] = normalized["stock_code"].astype(str).str.strip()
    normalized["side"] = normalized["side"].astype(str).str.strip().str.lower()
    normalized["qty"] = pd.to_numeric(normalized["qty"], errors="coerce").fillna(0).astype(int)
    normalized["cash_delta"] = pd.to_numeric(normalized["cash_delta"], errors="coerce")
    normalized["_seq"] = pd.Series(range(len(normalized)), index=normalized.index, dtype="int64")
    order_num = (
        normalized["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
        if "order_id" in normalized.columns
        else pd.Series(index=normalized.index, dtype="object")
    )
    normalized["_order_num"] = pd.to_numeric(order_num, errors="coerce")
    if "source" in normalized.columns:
        source = normalized["source"].astype(str).str.strip().str.lower()
        normalized = normalized.loc[~source.eq("risk")].copy()
    return normalized.sort_values(["trade_date", "_order_num", "_seq"], kind="mergesort").reset_index(drop=True)


def group_fills_by_date(fills_df: pd.DataFrame) -> dict[pd.Timestamp, list[dict[str, Any]]]:
    grouped: dict[pd.Timestamp, list[dict[str, Any]]] = defaultdict(list)
    for _, row in fills_df.iterrows():
        trade_date = row.get("trade_date")
        if pd.notna(trade_date):
            grouped[pd.Timestamp(trade_date).normalize()].append(cast(dict[str, Any], row.to_dict()))
    return grouped


def positions_by_date(snapshots: list[dict[str, Any]]) -> dict[pd.Timestamp, dict[str, dict[str, Any]]]:
    by_date: dict[pd.Timestamp, dict[str, dict[str, Any]]] = {}
    for snapshot in snapshots:
        trade_date = pd.to_datetime(cast(Any, snapshot.get("trade_date")), errors="coerce")
        if pd.isna(trade_date):
            continue
        positions: dict[str, dict[str, Any]] = {}
        for item in snapshot.get("positions", []) or []:
            code = str(item.get("stock_code", "")).strip()
            qty = int(item.get("qty", 0) or 0)
            price_value = pd.to_numeric(item.get("close"), errors="coerce")
            price = float(price_value) if pd.notna(price_value) else 0.0
            if not code or qty <= 0:
                continue
            current_quote_valid = item.get("current_quote_valid")
            if current_quote_valid is None:
                current_quote_valid = math.isfinite(price) and price > 0
            position: dict[str, Any] = {
                "qty": qty,
                "close": price if math.isfinite(price) and price > 0 else 0.0,
                "trade_price": price if bool(current_quote_valid) else 0.0,
            }
            for key in (
                "open",
                "high",
                "low",
                "volume",
                "pre_close",
                "up_limit",
                "down_limit",
                "stock_name",
                "buy_eligible",
                "execution_close",
            ):
                if key in item:
                    position[key] = item[key]
            if "execution_close" in position:
                execution_close = (
                    float(pd.to_numeric(position["execution_close"], errors="coerce"))
                    if pd.notna(pd.to_numeric(position["execution_close"], errors="coerce"))
                    else 0.0
                )
                position["trade_price"] = (
                    execution_close
                    if bool(current_quote_valid) and math.isfinite(execution_close) and execution_close > 0
                    else 0.0
                )
            positions[code] = position
        by_date[pd.Timestamp(trade_date).normalize()] = positions
    return by_date


@dataclass(slots=True)
class RiskLedger:
    cash: float
    initial_capital: float = 0.0
    qty: dict[str, int] = field(default_factory=dict)
    last_prices: dict[str, float] = field(default_factory=dict)
    rows: list[dict[str, Any]] = field(default_factory=list)
    strategy_rows: list[dict[str, Any]] = field(default_factory=list)
    strategy_rejections: list[dict[str, Any]] = field(default_factory=list)
    daily_rows: list[dict[str, Any]] = field(default_factory=list)
    daily_snapshots: list[dict[str, Any]] = field(default_factory=list)
    risk_events: list[dict[str, Any]] = field(default_factory=list)
    next_order_idx: int = 1
    risk_reduced_codes: set[str] = field(default_factory=set)

    def append(self, row: dict[str, Any]) -> None:
        self.rows.append(row)
        self.next_order_idx += 1
        self.cash += float(row["cash_delta"])


@dataclass(frozen=True, slots=True)
class RiskDay:
    trade_date: pd.Timestamp
    trade_date_text: str
    raw_positions: dict[str, dict[str, Any]]
    raw_ratio: float
    effective_ratio: float
    risk_state: str
    dd_state: str
    risk_reason: str
    note: str


def float_value(value: Any, *, default: float = 0.0) -> float:
    converted = pd.to_numeric(value, errors="coerce")
    return float(converted) if pd.notna(converted) else float(default)


def build_risk_day(row: pd.Series, *, raw_positions: dict[str, dict[str, Any]], raw_util_col: str) -> RiskDay:
    trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
    raw_ratio = float_value(row.get(raw_util_col))
    effective_ratio = float_value(row.get("effective_position_ratio"), default=raw_ratio)
    risk_state = str(row.get("risk_state", "") or "").strip()
    dd_state = str(row.get("dd_state", "") or "").strip()
    reason = _resolve_risk_reason(
        before_ratio=raw_ratio, after_ratio=effective_ratio, risk_state=risk_state, dd_state=dd_state
    )
    ratio_note = (
        f"风控调仓 组合仓位 {raw_ratio:.4f} -> {effective_ratio:.4f}"
        if raw_ratio > 1e-12 or effective_ratio > 1e-12
        else "风控调仓"
    )
    state_note = "；".join(
        part
        for part in (f"净值风控 {risk_state}" if risk_state else "", f"回撤风控 {dd_state}" if dd_state else "")
        if part
    )
    note = f"{reason}；{ratio_note}；{state_note}" if state_note else f"{reason}；{ratio_note}"
    return RiskDay(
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


def valuation_price(ledger: RiskLedger, day: RiskDay, code: str) -> float:
    price = float_value(day.raw_positions.get(code, {}).get("close", 0.0))
    if not math.isfinite(price) or price <= 0:
        price = float_value(ledger.last_prices.get(code, 0.0))
    return price if math.isfinite(price) and price > 0 else 0.0


def trade_price(day: RiskDay, code: str) -> float:
    price = float_value(
        day.raw_positions.get(code, {}).get("trade_price", day.raw_positions.get(code, {}).get("close", 0.0))
    )
    return price if math.isfinite(price) and price > 0 else 0.0


def risk_execution_price(day: RiskDay, code: str, *, trade_constraints: Any) -> float:
    item = day.raw_positions.get(code, {})
    if trade_constraints is not None and has_execution_state(item):
        price = float_value(item.get("execution_close", item.get("close", 0.0)))
        return price if math.isfinite(price) and price > 0 else 0.0
    return trade_price(day, code)


def has_execution_state(item: dict[str, Any]) -> bool:
    return any(key in item for key in ("open", "high", "low", "volume", "pre_close", "stock_name"))


def risk_trade_rejection(day: RiskDay, *, code: str, side: str, trade_constraints: Any) -> str | None:
    if trade_constraints is None:
        return None
    item = day.raw_positions.get(code, {})
    if not has_execution_state(item):
        return "missing_execution_state"
    allowed, reason = check_execution_quote(
        price=item.get("execution_close", item.get("close")),
        volume=item.get("volume"),
        prev_close=item.get("pre_close"),
        constraints=trade_constraints,
        side=side,
        stock_code=code,
        stock_name=item.get("stock_name"),
        buy_eligible=item.get("buy_eligible", True),
        up_limit=item.get("up_limit"),
        down_limit=item.get("down_limit"),
    )
    return None if allowed else reason


def constrained_risk_qty(
    day: RiskDay, *, code: str, side: str, qty: int, position_qty: int | None, lot_size: int, trade_constraints: Any
) -> int:
    if qty <= 0 or trade_constraints is None or not bool(getattr(trade_constraints, "enable_volume_limit", False)):
        return max(int(qty), 0)
    volume = day.raw_positions.get(code, {}).get("volume")
    if volume is None:
        return max(int(qty), 0)
    return min(
        max(int(qty), 0),
        max_trade_qty(
            volume=volume,
            participation_rate=float(getattr(trade_constraints, "max_participation_rate", 0.0)),
            lot_size=lot_size,
            stock_code=code,
            side=side,
            position_qty=position_qty,
        ),
    )


__all__ = [
    "RiskDay",
    "RiskLedger",
    "build_risk_day",
    "constrained_risk_qty",
    "float_value",
    "group_fills_by_date",
    "has_execution_state",
    "normalize_strategy_fills",
    "positions_by_date",
    "risk_execution_price",
    "risk_trade_rejection",
    "trade_price",
    "valuation_price",
]
