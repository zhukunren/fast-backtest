"""Lazy quote lookup for cash-accounted slot positions."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from backtest.panel_native import QuoteStore
from core.constants import COL_UNIVERSE_ELIGIBLE

from .cash_execution import build_last_valid_mark_prices

if TYPE_CHECKING:
    from .cash_execution import _CashExecutionContext


@dataclass(frozen=True, slots=True)
class CashQuote:
    open: float
    high: float
    low: float
    close: float
    previous_close: float
    volume: float
    stock_name: str
    tradable: bool
    up_limit: float = np.nan
    down_limit: float = np.nan
    buy_eligible: bool | None = None


CashQuoteResolver = Callable[[str, str], CashQuote | None]
ScheduledCashQuote = tuple[object, object, object, object, object, object, object, object, object, object]


@dataclass(frozen=True, slots=True)
class _PriceFrameIndex:
    dates: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    mark_close: np.ndarray
    previous_close: np.ndarray
    up_limit: np.ndarray
    down_limit: np.ndarray
    volume: np.ndarray | None
    stock_names: np.ndarray | None
    universe_eligible: np.ndarray


def _exact_quote(index: _PriceFrameIndex, position: int) -> CashQuote:
    volume = float(index.volume[position]) if index.volume is not None else np.nan
    return CashQuote(
        open=float(index.open[position]),
        high=float(index.high[position]),
        low=float(index.low[position]),
        close=float(index.close[position]),
        previous_close=float(index.previous_close[position]),
        volume=volume,
        stock_name=str(index.stock_names[position]) if index.stock_names is not None else "",
        tradable=True,
        buy_eligible=bool(index.universe_eligible[position]),
        up_limit=float(index.up_limit[position]),
        down_limit=float(index.down_limit[position]),
    )


def _stale_quote(index: _PriceFrameIndex, position: int) -> CashQuote:
    last_close = float(index.mark_close[position])
    return CashQuote(
        open=last_close,
        high=last_close,
        low=last_close,
        close=last_close,
        previous_close=last_close,
        volume=0.0,
        stock_name=str(index.stock_names[position]) if index.stock_names is not None else "",
        tradable=False,
        buy_eligible=False,
    )


def replace_with_held_quote(
    ctx: _CashExecutionContext, *, idx: int, active_stock_code: str, held_quote: CashQuote
) -> ScheduledCashQuote:
    scheduled_quote: ScheduledCashQuote = (
        ctx.open_arr[idx],
        ctx.high_arr[idx],
        ctx.low_arr[idx],
        ctx.close_arr[idx],
        ctx.vol_arr[idx] if ctx.vol_arr is not None else None,
        ctx.prev_close_arr[idx],
        ctx.stock_code_arr[idx] if ctx.stock_code_arr is not None else None,
        ctx.stock_name_arr[idx] if ctx.stock_name_arr is not None else None,
        ctx.up_limit_arr[idx],
        ctx.down_limit_arr[idx],
    )
    ctx.open_arr[idx] = held_quote.open
    ctx.high_arr[idx] = held_quote.high
    ctx.low_arr[idx] = held_quote.low
    ctx.close_arr[idx] = held_quote.close
    ctx.prev_close_arr[idx] = held_quote.previous_close
    ctx.up_limit_arr[idx] = held_quote.up_limit
    ctx.down_limit_arr[idx] = held_quote.down_limit
    if ctx.vol_arr is not None:
        ctx.vol_arr[idx] = held_quote.volume
    if ctx.stock_code_arr is not None:
        ctx.stock_code_arr[idx] = active_stock_code
    if ctx.stock_name_arr is not None:
        ctx.stock_name_arr[idx] = held_quote.stock_name
    return scheduled_quote


def restore_scheduled_quote(ctx: _CashExecutionContext, *, idx: int, scheduled_quote: ScheduledCashQuote) -> None:
    (
        ctx.open_arr[idx],
        ctx.high_arr[idx],
        ctx.low_arr[idx],
        ctx.close_arr[idx],
        scheduled_volume,
        ctx.prev_close_arr[idx],
        scheduled_stock_code,
        scheduled_stock_name,
        ctx.up_limit_arr[idx],
        ctx.down_limit_arr[idx],
    ) = scheduled_quote
    if ctx.vol_arr is not None and scheduled_volume is not None:
        ctx.vol_arr[idx] = scheduled_volume
    if ctx.stock_code_arr is not None:
        ctx.stock_code_arr[idx] = scheduled_stock_code
    if ctx.stock_name_arr is not None:
        ctx.stock_name_arr[idx] = scheduled_stock_name


def _index_quote_store(code: str, quotes: QuoteStore, *, require_pre_close: bool = False) -> _PriceFrameIndex:
    stock_slice = quotes.stock_slice(code)
    dates = quotes.index.trade_dates[stock_slice]
    opens = np.asarray(quotes.column("open")[stock_slice], dtype=np.float64)
    closes = np.asarray(quotes.column("close")[stock_slice], dtype=np.float64)
    previous_closes = np.full(len(closes), np.nan, dtype=np.float64)
    if len(closes):
        previous_closes[0] = np.nan
    if len(closes) > 1 and not require_pre_close:
        previous_closes[1:] = closes[:-1]
    if "pre_close" in quotes.columns:
        supplied = np.asarray(quotes.column("pre_close")[stock_slice], dtype=np.float64)
        previous_closes = np.where(np.isfinite(supplied) & (supplied > 0), supplied, previous_closes)
    names = quotes.columns.get("stock_name")
    eligibility = quotes.columns.get(COL_UNIVERSE_ELIGIBLE)
    return _PriceFrameIndex(
        dates=dates,
        open=opens,
        high=np.asarray(quotes.column("high")[stock_slice], dtype=np.float64),
        low=np.asarray(quotes.column("low")[stock_slice], dtype=np.float64),
        close=closes,
        mark_close=build_last_valid_mark_prices(opens, closes),
        previous_close=previous_closes,
        up_limit=(
            np.asarray(quotes.column("up_limit")[stock_slice], dtype=np.float64)
            if "up_limit" in quotes.columns
            else np.full(len(closes), np.nan)
        ),
        down_limit=(
            np.asarray(quotes.column("down_limit")[stock_slice], dtype=np.float64)
            if "down_limit" in quotes.columns
            else np.full(len(closes), np.nan)
        ),
        volume=(
            np.asarray(quotes.column("volume")[stock_slice], dtype=np.float64) if "volume" in quotes.columns else None
        ),
        stock_names=names[stock_slice] if names is not None else None,
        # An unrestricted market supplies True without allocating a per-day array.
        universe_eligible=eligibility[stock_slice] if eligibility is not None else np.broadcast_to(True, dates.shape),
    )


def build_cash_quote_resolver(
    quote_store: QuoteStore | None, *, require_pre_close: bool = False
) -> CashQuoteResolver | None:
    if quote_store is None:
        return None

    cache: dict[str, _PriceFrameIndex | None] = {}

    def load(code: str) -> _PriceFrameIndex | None:
        if code in cache:
            return cache[code]
        try:
            indexed = _index_quote_store(code, quote_store, require_pre_close=require_pre_close)
        except KeyError:
            indexed = None
        cache[code] = indexed
        return indexed

    def resolve(code: str, trade_date: str) -> CashQuote | None:
        index = load(code)
        if index is None:
            return None
        target = np.datetime64(pd.Timestamp(trade_date).normalize(), "ns")
        position = int(np.searchsorted(index.dates, target, side="left"))
        exact = position < len(index.dates) and index.dates[position] == target
        mark_position = position if exact else position - 1
        if mark_position < 0:
            return None
        return _exact_quote(index, mark_position) if exact else _stale_quote(index, mark_position)

    return resolve


__all__ = [
    "CashQuote",
    "CashQuoteResolver",
    "ScheduledCashQuote",
    "build_cash_quote_resolver",
    "replace_with_held_quote",
    "restore_scheduled_quote",
]
