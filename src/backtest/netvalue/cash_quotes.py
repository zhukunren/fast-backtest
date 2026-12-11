"""Lazy quote lookup for cash-accounted slot positions."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from backtest.panel_native import QuoteStore
from core.constants import COL_UNIVERSE_ELIGIBLE, FLOAT_TOLERANCE
from core.numerics.array_ops import group_offsets

from .quote_utils import advance_mark_price, build_last_valid_mark_prices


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


@dataclass(frozen=True, slots=True)
class SlotQuote:
    """An execution or valuation quote with its actual security and date."""

    stock_code: str | None
    trade_date: str
    quote: CashQuote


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


class SlotQuoteHistory:
    """End-of-day valuation and report columns for one independently simulated account."""

    def __init__(
        self,
        planned: dict[str, np.ndarray | None],
        *,
        previous_close: np.ndarray,
        up_limit: np.ndarray,
        down_limit: np.ndarray,
        collect_arrays: bool,
        report_quotes: bool,
    ) -> None:
        self._planned = {name: values for name, values in planned.items() if values is not None}
        self._report_quotes = report_quotes
        self._owner = None
        self.last_mark = np.nan
        self.marks = np.empty(len(previous_close), dtype="float64") if collect_arrays else None
        self.held_rows: dict[int, SlotQuote] = {}
        self.previous_close = np.empty_like(previous_close) if report_quotes else previous_close
        self.up_limit = np.empty_like(up_limit) if report_quotes else up_limit
        self.down_limit = np.empty_like(down_limit) if report_quotes else down_limit

    def record(self, idx: int, closing: SlotQuote, *, retained: bool) -> None:
        codes = self._planned.get("stock_code")
        owner = codes[idx] if not retained and codes is not None else closing.stock_code
        if owner != self._owner:
            self.last_mark = np.nan
            self._owner = owner
        quote = closing.quote
        self.last_mark = advance_mark_price(self.last_mark, quote.open, quote.close)
        if self.marks is not None:
            self.marks[idx] = self.last_mark
        if self._report_quotes:
            if retained:
                self.held_rows[idx] = closing
            self.previous_close[idx] = quote.previous_close
            self.up_limit[idx] = quote.up_limit
            self.down_limit[idx] = quote.down_limit

    def quote_columns(self) -> dict[str, np.ndarray]:
        if not self._report_quotes:
            return {}
        if not self.held_rows:
            return self._planned
        indices = np.fromiter(self.held_rows, dtype=np.intp, count=len(self.held_rows))
        result = {}
        for name, source in self._planned.items():
            if name == "stock_code":
                replacements = [row.stock_code for row in self.held_rows.values()]
            else:
                replacements = [getattr(row.quote, name) for row in self.held_rows.values()]
            # A held security's daily name can exceed the width of a string array from the plan.
            dtype = (
                np.result_type(source.dtype, np.asarray(replacements).dtype)
                if source.dtype.kind in "SU"
                else source.dtype
            )
            values = source.astype(dtype, copy=True)
            values[indices] = replacements
            result[name] = values
        return result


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


@lru_cache(maxsize=4096)
def _quote_day_ns(trade_date: str) -> np.datetime64:
    # All slots walking the same calendar can reuse the normalized day key.
    return np.datetime64(pd.Timestamp(trade_date).normalize(), "ns")


class _IndexedCashQuoteResolver:
    def __init__(self, quote_store: QuoteStore, *, require_pre_close: bool):
        self.quote_store = quote_store
        self.require_pre_close = require_pre_close
        self.cache: dict[str, _PriceFrameIndex | None] = {}

    def _load(self, code: str) -> _PriceFrameIndex | None:
        if code in self.cache:
            return self.cache[code]
        try:
            indexed = _index_quote_store(code, self.quote_store, require_pre_close=self.require_pre_close)
        except KeyError:
            indexed = None
        self.cache[code] = indexed
        return indexed

    def __call__(self, code: str, trade_date: str) -> CashQuote | None:
        index = self._load(code)
        if index is None:
            return None
        target = _quote_day_ns(trade_date)
        position = int(np.searchsorted(index.dates, target, side="left"))
        exact = position < len(index.dates) and index.dates[position] == target
        mark_position = position if exact else position - 1
        if mark_position < 0:
            return None
        return _exact_quote(index, mark_position) if exact else _stale_quote(index, mark_position)

    def scheduled_columns(
        self,
        codes: np.ndarray,
        dates: np.ndarray,
        previous: np.ndarray,
        upper: np.ndarray,
        lower: np.ndarray,
        *,
        require_pre_close: bool,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Fetch the execution references needed by the pre-planned slot rows."""
        previous = previous.copy()
        upper = upper.copy()
        lower = lower.copy()
        ids, labels = pd.factorize(codes)
        order = np.argsort(ids, kind="stable")
        ordered_ids = ids[order]
        boundaries = group_offsets(ordered_ids)
        for start, stop in zip(boundaries[:-1], boundaries[1:], strict=True):
            stock_id = int(ordered_ids[start])
            if stock_id < 0:
                continue
            code = labels[stock_id]
            if not code or code.casefold() == "nan":
                continue
            index = self._load(code)
            if index is None or not len(index.dates):
                continue
            rows = order[start:stop]
            rows = rows[~np.isnat(dates[rows])]
            wanted = dates[rows]
            insertion = np.searchsorted(index.dates, wanted, side="left")
            exact = (insertion < len(index.dates)) & (
                index.dates[np.minimum(insertion, len(index.dates) - 1)] == wanted
            )
            positions = insertion - (~exact)
            available = positions >= 0
            rows, positions, exact = rows[available], positions[available], exact[available]
            references = np.where(exact, index.previous_close[positions], index.mark_close[positions])
            valid = np.isfinite(references) & (references > FLOAT_TOLERANCE)
            previous[rows[valid]] = references[valid]
            if require_pre_close:
                previous[rows[~valid]] = np.nan
            upper[rows] = np.where(exact, index.up_limit[positions], np.nan)
            lower[rows] = np.where(exact, index.down_limit[positions], np.nan)
        return previous, upper, lower


def build_cash_quote_resolver(
    quote_store: QuoteStore | None, *, require_pre_close: bool = False
) -> CashQuoteResolver | None:
    return (
        _IndexedCashQuoteResolver(quote_store, require_pre_close=require_pre_close) if quote_store is not None else None
    )


__all__ = ["CashQuote", "CashQuoteResolver", "SlotQuote", "build_cash_quote_resolver", "SlotQuoteHistory"]
