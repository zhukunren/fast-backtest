"""Shared state and quote/constraint primitives for slot risk fills."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import math
from typing import Any, cast

import pandas as pd

from core.constants import COL_TRADE_DATE
from core.invariants import ensure_trade_date_normalized
from .constraints import is_limit_locked, is_no_trade_day, max_trade_qty
from .risk_fill_metadata import resolve_risk_reason as _resolve_risk_reason


@dataclass(frozen=True, slots=True)
class RiskDayContext:
    slot_id: str
    trade_date: pd.Timestamp
    raw_positions: dict[str, dict[str, Any]]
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
class SlotShadowState:
    cash: float
    initial_capital: float
    next_order_idx: int
    event_prefix: str = ""
    quantities: dict[str, int] = field(default_factory=dict)
    last_prices: dict[str, float] = field(default_factory=dict)
    rows: list[dict[str, object]] = field(default_factory=list)
    strategy_rows: list[dict[str, object]] = field(default_factory=list)
    strategy_rejections: list[dict[str, object]] = field(default_factory=list)
    daily_rows: list[dict[str, object]] = field(default_factory=list)
    risk_events: list[dict[str, object]] = field(default_factory=list)
    has_prior_risk_reduction: bool = False

    @property
    def qty(self) -> dict[str, int]:
        return self.quantities


def build_risk_day_context(
    *,
    slot_id: str,
    row: pd.Series,
    raw_positions: dict[str, dict[str, Any]],
    raw_util_col: str,
) -> RiskDayContext:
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
    return RiskDayContext(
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


def normalize_strategy_slot_fills(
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
    normalized = normalized.sort_values(["trade_date", "_slot_event_seq"], kind="mergesort").reset_index(drop=True)
    grouped: dict[pd.Timestamp, list[dict[str, object]]] = defaultdict(list)
    for _, row in normalized.iterrows():
        trade_date = row.get("trade_date")
        if pd.isna(trade_date):
            continue
        grouped[pd.Timestamp(trade_date).normalize()].append(cast(dict[str, object], row.to_dict()))
    return grouped


def build_slot_snapshot_by_date(
    df: pd.DataFrame,
) -> dict[pd.Timestamp, dict[str, dict[str, Any]]]:
    """Build valuation snapshots without turning carried marks into quotes."""
    snapshots: dict[pd.Timestamp, dict[str, dict[str, Any]]] = {}
    work = ensure_trade_date_normalized(df.copy(), col=COL_TRADE_DATE)
    work = work.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    has_mark_price = "mark_price" in work.columns
    has_open = "open" in work.columns
    has_high = "high" in work.columns
    has_low = "low" in work.columns
    has_volume = "volume" in work.columns
    has_pre_close = "pre_close" in work.columns
    has_stock_name = "stock_name" in work.columns
    last_close_by_code: dict[str, float] = {}
    for row in work.itertuples(index=False):
        trade_date = pd.Timestamp(getattr(row, COL_TRADE_DATE)).normalize()
        stock_code = str(getattr(row, "stock_code", "") or "").strip()
        shares = int(pd.to_numeric(getattr(row, "shares", 0), errors="coerce") or 0)
        close_value = pd.to_numeric(getattr(row, "close", 0.0), errors="coerce")
        close = float(close_value) if pd.notna(close_value) else 0.0
        open_value = pd.to_numeric(getattr(row, "open", None), errors="coerce") if has_open else None
        high_value = pd.to_numeric(getattr(row, "high", None), errors="coerce") if has_high else None
        low_value = pd.to_numeric(getattr(row, "low", None), errors="coerce") if has_low else None
        volume_value = pd.to_numeric(getattr(row, "volume", None), errors="coerce") if has_volume else None
        pre_close_value = pd.to_numeric(getattr(row, "pre_close", None), errors="coerce") if has_pre_close else None
        open_price = float(open_value) if pd.notna(open_value) else None
        high_price = float(high_value) if pd.notna(high_value) else None
        low_price = float(low_value) if pd.notna(low_value) else None
        volume = float(volume_value) if pd.notna(volume_value) else None
        previous_close = float(pre_close_value) if pd.notna(pre_close_value) else None
        if previous_close is None or not math.isfinite(previous_close) or previous_close <= 0:
            previous_close = last_close_by_code.get(stock_code)
        stock_name = str(getattr(row, "stock_name", "") or "").strip() or None if has_stock_name else None
        if stock_code and math.isfinite(close) and close > 0:
            last_close_by_code[stock_code] = close
        mark_value = pd.to_numeric(getattr(row, "mark_price", None), errors="coerce")
        mark_price = float(mark_value) if pd.notna(mark_value) else 0.0
        if not math.isfinite(mark_price) or mark_price <= 0:
            mark_price = close if math.isfinite(close) and close > 0 else 0.0
        if not stock_code or shares <= 0:
            snapshots[trade_date] = {}
            continue
        item: dict[str, Any] = {"qty": shares, "close": close if math.isfinite(close) and close > 0 else 0.0}
        if has_open:
            item["open"] = open_price
        if has_high:
            item["high"] = high_price
        if has_low:
            item["low"] = low_price
        if has_volume:
            item["volume"] = volume
        if has_pre_close or previous_close is not None:
            item["pre_close"] = previous_close
        if has_stock_name:
            item["stock_name"] = stock_name
        if has_mark_price:
            item["mark_price"] = mark_price
        quote_valid_value = getattr(row, "current_quote_valid", None)
        current_quote_valid = (
            bool(quote_valid_value)
            if quote_valid_value is not None and pd.notna(quote_valid_value)
            else volume is None or (math.isfinite(volume) and volume > 0)
        )
        if not current_quote_valid or not math.isfinite(close) or close <= 0:
            item["trade_price"] = 0.0
        snapshots[trade_date] = {stock_code: item}
    return snapshots


def valuation_price(state: SlotShadowState, day: RiskDayContext, stock_code: str) -> float:
    item = day.raw_positions.get(stock_code, {})
    value = pd.to_numeric(item.get("mark_price", item.get("close", 0.0)), errors="coerce")
    price = float(value) if pd.notna(value) else 0.0
    if not math.isfinite(price) or price <= 0:
        price = float(state.last_prices.get(stock_code, 0.0) or 0.0)
    return price if math.isfinite(price) and price > 0 else 0.0


def trade_price(day: RiskDayContext, stock_code: str) -> float:
    item = day.raw_positions.get(stock_code, {})
    value = pd.to_numeric(item.get("trade_price", item.get("close", 0.0)), errors="coerce")
    price = float(value) if pd.notna(value) else 0.0
    return price if math.isfinite(price) and price > 0 else 0.0


def risk_trade_rejection(
    day: RiskDayContext,
    *,
    stock_code: str,
    side: str,
    trade_constraints: Any,
) -> str | None:
    if trade_constraints is None:
        return None
    item = day.raw_positions.get(stock_code, {})
    if not any(key in item for key in ("open", "high", "low", "volume", "pre_close", "stock_name")):
        return "missing_execution_state"
    if bool(getattr(trade_constraints, "enable_no_trade_day", False)) and is_no_trade_day(
        open_price=item.get("open"),
        high_price=item.get("high"),
        low_price=item.get("low"),
        close_price=item.get("execution_close", item.get("close")),
        volume=item.get("volume"),
    ):
        return "no_trade_day"
    if bool(getattr(trade_constraints, "enable_limit", False)) and is_limit_locked(
        open_price=item.get("open"),
        high_price=item.get("high"),
        low_price=item.get("low"),
        close_price=item.get("execution_close", item.get("close")),
        prev_close=item.get("pre_close"),
        limit_up_pct=float(getattr(trade_constraints, "limit_up_pct", 0.098)),
        limit_down_pct=float(getattr(trade_constraints, "limit_down_pct", 0.098)),
        side=side,
        stock_code=stock_code,
        stock_name=item.get("stock_name"),
    ):
        return "limit_locked"
    return None


def overlay_snapshot_execution_quote(
    raw_positions: dict[pd.Timestamp, dict[str, dict[str, Any]]],
    *,
    quote_resolver: Any,
) -> None:
    if quote_resolver is None:
        return
    for trade_date, positions in raw_positions.items():
        for stock_code, item in positions.items():
            quote = quote_resolver(stock_code, trade_date.strftime("%Y-%m-%d"))
            if quote is None:
                item["trade_price"] = 0.0
                continue
            item.update(
                {
                    "open": quote.open,
                    "high": quote.high,
                    "low": quote.low,
                    "volume": quote.volume,
                    "pre_close": quote.previous_close,
                    "stock_name": quote.stock_name,
                    "execution_close": quote.close,
                }
            )
            if not bool(quote.tradable):
                item["trade_price"] = 0.0
            elif math.isfinite(float(quote.close)) and float(quote.close) > 0:
                item["trade_price"] = float(quote.close)
            else:
                item["trade_price"] = 0.0


def constrained_risk_qty(
    day: RiskDayContext,
    *,
    stock_code: str,
    side: str,
    qty: int,
    position_qty: int | None,
    lot_size: int,
    trade_constraints: Any,
) -> int:
    if qty <= 0 or trade_constraints is None or not bool(getattr(trade_constraints, "enable_volume_limit", False)):
        return max(int(qty), 0)
    volume = day.raw_positions.get(stock_code, {}).get("volume")
    if volume is None:
        return max(int(qty), 0)
    max_qty = max_trade_qty(
        volume=volume,
        participation_rate=float(getattr(trade_constraints, "max_participation_rate", 0.0)),
        lot_size=lot_size,
        stock_code=stock_code,
        side=side,
        position_qty=position_qty,
    )
    return min(max(int(qty), 0), max_qty)


__all__ = [
    "RiskDayContext",
    "SlotShadowState",
    "build_risk_day_context",
    "build_slot_snapshot_by_date",
    "constrained_risk_qty",
    "normalize_strategy_slot_fills",
    "overlay_snapshot_execution_quote",
    "risk_trade_rejection",
    "trade_price",
    "valuation_price",
]
