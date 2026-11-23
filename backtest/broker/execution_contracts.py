"""Shared typed state and quote primitives for broker order owners."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, NotRequired, Protocol, TypedDict

import numpy as np
import pandas as pd

from backtest.panel_native import QuoteStore
from core.constants import COL_UNIVERSE_ELIGIBLE

from .engine import SimpleBroker, _finite_positive_price
from .plan import EntryRetryIntent, TradePlan


class PriceMeta(TypedDict):
    """Per-symbol, position-aligned quote arrays used by broker owners."""

    dates: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    pre_close: np.ndarray | None
    up_limit: np.ndarray | None
    down_limit: np.ndarray | None
    volume: np.ndarray | None
    stock_name: np.ndarray | None
    universe_eligible: NotRequired[np.ndarray]


class PriceRow(TypedDict):
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    volume: float | None
    stock_name: str | None
    up_limit: float | None
    down_limit: float | None


@dataclass(frozen=True, slots=True)
class EntryPreparation:
    """Resolved entry bar and the reason it cannot be submitted, if any."""

    row: PriceRow | None
    price: float | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class QuantityPreparation:
    """Lot- and participation-aware quantity decision for one entry."""

    qty: int
    reason: str | None


class BrokerExecutionState(Protocol):
    """Minimum mutable state consumed by the broker order owners."""

    cfg: Any
    risk_cfg: Any
    broker: SimpleBroker
    price_meta: dict[str, PriceMeta]
    constraints: Any
    lot_size: int
    max_positions: int
    max_gross_exposure: float
    max_single_position_pct: float
    score_col: str | None
    score_values: np.ndarray | None
    allow_intraday: bool
    last_trade_date: pd.Timestamp
    logger: Any
    entries_by_date: dict[pd.Timestamp, list[TradePlan]]
    retry_entries_by_date: dict[pd.Timestamp, list[EntryRetryIntent]]
    exits_by_date: dict[pd.Timestamp, list[TradePlan]]
    intraday_exits_by_date: dict[pd.Timestamp, list[TradePlan]]
    pending_exits: dict[str, str]
    filled_entry_cycles: set[int]
    daily_rows: list[dict[str, Any]]
    daily_position_snapshots: list[dict[str, Any]]


def build_price_meta(quotes: QuoteStore, code: str) -> PriceMeta:
    """Materialize one symbol's quote arrays without changing panel ordering."""

    stock_slice = quotes.stock_slice(code)
    dates = quotes.index.trade_dates[stock_slice]
    meta: PriceMeta = {
        "dates": dates,
        "open": np.asarray(quotes.column("open")[stock_slice], dtype=np.float64),
        "high": np.asarray(quotes.column("high")[stock_slice], dtype=np.float64),
        "low": np.asarray(quotes.column("low")[stock_slice], dtype=np.float64),
        "close": np.asarray(quotes.column("close")[stock_slice], dtype=np.float64),
        "pre_close": None,
        "up_limit": None,
        "down_limit": None,
        "volume": None,
        "stock_name": None,
    }
    if "pre_close" in quotes.columns:
        meta["pre_close"] = np.asarray(quotes.column("pre_close")[stock_slice], dtype=np.float64)
    for field in ("up_limit", "down_limit"):
        if field in quotes.columns:
            meta[field] = np.asarray(quotes.column(field)[stock_slice], dtype=np.float64)
    if "volume" in quotes.columns:
        meta["volume"] = np.asarray(quotes.column("volume")[stock_slice], dtype=np.float64)
    if "stock_name" in quotes.columns:
        meta["stock_name"] = quotes.column("stock_name")[stock_slice]
    if COL_UNIVERSE_ELIGIBLE in quotes.columns:
        meta["universe_eligible"] = quotes.column(COL_UNIVERSE_ELIGIBLE)[stock_slice]
    return meta


def find_date_idx(meta: PriceMeta, date_np: np.datetime64) -> int:
    dates = meta["dates"]
    idx = int(np.searchsorted(dates, date_np, side="left"))
    if idx >= len(dates) or dates[idx] != date_np:
        return -1
    return idx


def safe_value(arr: np.ndarray | None, idx: int) -> float | None:
    if arr is None or idx < 0 or idx >= len(arr):
        return None
    try:
        value = float(arr[idx])
    except Exception:
        return None
    return value if np.isfinite(value) else None


def safe_price(arr: np.ndarray | None, idx: int) -> float | None:
    return _finite_positive_price(safe_value(arr, idx))


def get_exec_price(meta: PriceMeta, idx: int, price_type: str) -> float | None:
    values = meta["open"] if str(price_type).strip().lower() == "open" else meta["close"]
    return safe_price(values, idx)


def get_raw_exec_price(meta: PriceMeta, idx: int, price_type: str) -> float | None:
    values = meta["open"] if str(price_type).strip().lower() == "open" else meta["close"]
    return safe_value(values, idx)


def get_prev_close(meta: PriceMeta, idx: int, *, constraints: object = None) -> float | None:
    supplied = safe_price(meta.get("pre_close"), idx)
    if supplied is not None:
        return supplied
    if bool(getattr(constraints, "require_pre_close", False)):
        return None
    if idx <= 0:
        return None
    return safe_price(meta["close"], idx - 1)


def get_price_row(meta: PriceMeta, idx: int) -> PriceRow | None:
    if idx < 0:
        return None
    stock_names = meta.get("stock_name")
    stock_name = None
    if stock_names is not None and idx < len(stock_names):
        stock_name = str(stock_names[idx]).strip() or None
    return {
        "open": safe_price(meta["open"], idx),
        "high": safe_price(meta["high"], idx),
        "low": safe_price(meta["low"], idx),
        "close": safe_price(meta["close"], idx),
        "volume": safe_value(meta.get("volume"), idx),
        "up_limit": safe_price(meta.get("up_limit"), idx),
        "down_limit": safe_price(meta.get("down_limit"), idx),
        "stock_name": stock_name,
    }


def build_price_map_for_codes(
    price_meta: Mapping[str, PriceMeta],
    *,
    codes: Iterable[str],
    date_np: np.datetime64,
    field: Literal["open", "close"],
) -> dict[str, float]:
    out_map: dict[str, float] = {}
    for code in codes:
        meta = price_meta.get(code)
        if meta is None:
            continue
        idx = find_date_idx(meta, date_np)
        if idx < 0:
            continue
        value = safe_price(meta[field], idx)
        if value is not None:
            out_map[code] = value
    return out_map


def execution_phase(price_type: str) -> str:
    return "open" if str(price_type).strip().lower() == "open" else "close"


def plans_for_phase(
    plans: Sequence[TradePlan | EntryRetryIntent], *, price_attr: str, phase: str
) -> list[TradePlan | EntryRetryIntent]:
    return [plan for plan in plans if execution_phase(str(getattr(plan, price_attr))) == phase]


def record_skipped_execution(
    state: BrokerExecutionState,
    *,
    date: pd.Timestamp,
    stock_code: str,
    side: Literal["buy", "sell"],
    qty: int,
    price: float | None,
    reason: str,
) -> None:
    state.broker.record_skipped_order(
        trade_date=str(date.date()), stock_code=stock_code, side=side, qty=qty, price=price, reason=reason
    )


__all__ = [
    "BrokerExecutionState",
    "EntryPreparation",
    "PriceMeta",
    "PriceRow",
    "QuantityPreparation",
    "build_price_map_for_codes",
    "build_price_meta",
    "execution_phase",
    "find_date_idx",
    "get_exec_price",
    "get_prev_close",
    "get_price_row",
    "get_raw_exec_price",
    "plans_for_phase",
    "record_skipped_execution",
    "safe_price",
    "safe_value",
]
