"""Shared state and quote/constraint primitives for slot risk fills."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from backtest.constraints import RiskQuotePolicy
from backtest.risk.execution import constrained_risk_qty
from backtest.risk.fill_metadata import risk_day_labels
from backtest.risk.ledger import group_fills_by_date, normalize_fill_columns, ordered_strategy_fills
from core.constants import COL_TRADE_DATE
from core.frames.invariants import ensure_trade_date_normalized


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
    quantities: dict[str, int] = field(default_factory=dict)
    last_prices: dict[str, float] = field(default_factory=dict)
    rows: list[dict[str, object]] = field(default_factory=list)
    strategy_rows: list[dict[str, object]] = field(default_factory=list)
    strategy_rejections: list[dict[str, object]] = field(default_factory=list)
    daily_rows: list[dict[str, object]] = field(default_factory=list)
    risk_events: list[dict[str, object]] = field(default_factory=list)
    action_account: Any = None

    @property
    def qty(self) -> dict[str, int]:
        return self.quantities


def build_risk_day_context(
    *, slot_id: str, row: pd.Series, raw_positions: dict[str, dict[str, Any]], raw_util_col: str
) -> RiskDayContext:
    trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
    raw_value = row.get(raw_util_col)
    raw_ratio = float(pd.to_numeric(raw_value, errors="coerce")) if pd.notna(raw_value) else 0.0
    effective_value = row.get("effective_position_ratio")
    effective_ratio = float(pd.to_numeric(effective_value, errors="coerce")) if pd.notna(effective_value) else raw_ratio
    risk_state = str(row.get("risk_state", "") or "").strip()
    dd_state = str(row.get("dd_state", "") or "").strip()
    risk_reason, note = risk_day_labels(
        raw_ratio=raw_ratio,
        effective_ratio=effective_ratio,
        risk_state=risk_state,
        dd_state=dd_state,
        position_label="槽位仓位",
    )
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


def normalize_strategy_slot_fills(df: pd.DataFrame | None) -> dict[pd.Timestamp, list[dict[str, object]]]:
    normalized = normalize_fill_columns(df, require_cash_delta=False)
    if normalized.empty:
        return {}
    if "_slot_event_seq" not in normalized.columns:
        normalized["_slot_event_seq"] = pd.Series(range(1, len(normalized) + 1), index=normalized.index, dtype="int64")
    ordered = ordered_strategy_fills(normalized, sequence_columns=("_slot_event_seq",))
    return group_fills_by_date(ordered)


_SLOT_QUOTE_FIELDS = ("open", "high", "low", "volume")
_SLOT_LIMIT_FIELDS = ("up_limit", "down_limit")


def _quote_number(value: Any) -> float | None:
    number = pd.to_numeric(value, errors="coerce")
    return float(number) if pd.notna(number) else None


def _slot_position_quote(
    row: Any,
    shares: int,
    close: float,
    previous_close: float | None,
    *,
    quote_fields: tuple[str, ...],
    limit_fields: tuple[str, ...],
    columns: frozenset[str],
) -> dict[str, Any]:
    valid_close = math.isfinite(close) and close > 0
    item: dict[str, Any] = {"qty": shares, "close": close if valid_close else 0.0}
    item.update((name, _quote_number(getattr(row, name))) for name in quote_fields)
    if "pre_close" in columns or previous_close is not None:
        item["pre_close"] = previous_close
    item.update((name, _quote_number(getattr(row, name))) for name in limit_fields)
    if "stock_name" in columns:
        item["stock_name"] = str(getattr(row, "stock_name", "") or "").strip() or None
    if "mark_price" in columns:
        mark = _quote_number(row.mark_price)
        item["mark_price"] = mark if mark is not None and math.isfinite(mark) and mark > 0 else item["close"]
    volume = item.get("volume")
    declared = getattr(row, "current_quote_valid", None)
    current = bool(declared) if pd.notna(declared) else volume is None or (math.isfinite(volume) and volume > 0)
    if not current or not valid_close:
        item["trade_price"] = 0.0
    return item


def build_slot_snapshot_by_date(
    df: pd.DataFrame, *, require_pre_close: bool = False
) -> dict[pd.Timestamp, dict[str, dict[str, Any]]]:
    """Build valuation snapshots without turning carried marks into quotes."""
    snapshots: dict[pd.Timestamp, dict[str, dict[str, Any]]] = {}
    work = ensure_trade_date_normalized(df.copy(), col=COL_TRADE_DATE)
    work = work.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    columns = frozenset(work.columns)
    quote_fields = tuple(name for name in _SLOT_QUOTE_FIELDS if name in columns)
    limit_fields = tuple(name for name in _SLOT_LIMIT_FIELDS if name in columns)
    last_close_by_code: dict[str, float] = {}
    for row in work.itertuples(index=False):
        trade_date = pd.Timestamp(getattr(row, COL_TRADE_DATE)).normalize()
        code = str(getattr(row, "stock_code", "") or "").strip()
        shares = int(pd.to_numeric(getattr(row, "shares", 0), errors="coerce") or 0)
        close = _quote_number(getattr(row, "close", 0.0))
        close = 0.0 if close is None else close
        previous = _quote_number(getattr(row, "pre_close", None))
        if not require_pre_close and (previous is None or not math.isfinite(previous) or previous <= 0):
            previous = last_close_by_code.get(code)
        # Flat rows also supply the last known close for the next observation of this security.
        if code and math.isfinite(close) and close > 0:
            last_close_by_code[code] = close
        snapshots[trade_date] = (
            {
                code: _slot_position_quote(
                    row, shares, close, previous, quote_fields=quote_fields, limit_fields=limit_fields, columns=columns
                )
            }
            if code and shares > 0
            else {}
        )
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


def risk_trade_rejection(day: RiskDayContext, *, stock_code: str, side: str, trade_constraints: Any) -> str | None:
    return RiskQuotePolicy(trade_constraints).rejection(
        day.raw_positions.get(stock_code, {}), stock_code=stock_code, side=side
    )


def overlay_snapshot_execution_quote(
    raw_positions: dict[pd.Timestamp, dict[str, dict[str, Any]]], *, quote_resolver: Any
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
                    "up_limit": getattr(quote, "up_limit", None),
                    "down_limit": getattr(quote, "down_limit", None),
                    "stock_name": quote.stock_name,
                    "buy_eligible": getattr(quote, "buy_eligible", None),
                    "execution_close": quote.close,
                }
            )
            if not bool(quote.tradable):
                item["trade_price"] = 0.0
            elif math.isfinite(float(quote.close)) and float(quote.close) > 0:
                item["trade_price"] = float(quote.close)
            else:
                item["trade_price"] = 0.0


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
