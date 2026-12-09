"""Shared phase quotes, actual-account valuation and daily snapshots."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, cast

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError

from .broker.engine_primitives import finite_positive_price
from .ledger_contracts import DailySnapshot
from .panel_native import QuoteStore

if TYPE_CHECKING:
    from .broker.engine import SimpleBroker


@dataclass(frozen=True, slots=True)
class AccountMark:
    equity: float
    prices: Mapping[str, float]
    stale_codes: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "prices", MappingProxyType(dict(self.prices)))
        object.__setattr__(self, "stale_codes", tuple(self.stale_codes))


def account_trade_date(day: object) -> pd.Timestamp:
    value = pd.Timestamp(cast(Any, day))
    if pd.isna(value) or value.tz is not None or value != value.normalize():
        raise DataValidationError("account snapshot requires a timezone-naive trading date")
    return value


def mark_account_prices(
    broker: SimpleBroker, prices: Mapping[str, float], day: object, *, strict: bool = False, log_missing: bool = False
) -> AccountMark:
    """Commit phase marks using the caller's explicit missing-valuation policy."""
    timestamp = account_trade_date(day)
    if strict and (not math.isfinite(broker.cash) or broker.cash < 0):
        raise DataValidationError("broker cash must be finite and non-negative")
    resolved: dict[str, float] = {}
    stale: list[str] = []
    for code in sorted(broker.positions, key=str.casefold):
        position = broker.positions[code]
        if strict:
            if position.qty < 0 or not math.isfinite(position.qty) or int(position.qty) != position.qty:
                raise DataValidationError(f"broker position quantity must be a non-negative integer: {code}")
            if position.qty == 0:
                continue
            if position.last_date is not None and pd.Timestamp(position.last_date) > timestamp:
                raise DataValidationError(f"broker position contains a future account mark: {code}")
        price = finite_positive_price(prices.get(code))
        if price is None:
            price = finite_positive_price(position.last_price)
            if price is None:
                if strict:
                    raise DataValidationError(f"non-zero position has no valid current or historical mark: {code}")
                continue
            stale.append(code)
        resolved[code] = price
    try:
        equity = broker.mark_to_market(
            resolved if strict else dict(prices), trade_date=timestamp.date().isoformat(), log_missing=log_missing
        )
    except (OverflowError, ValueError) as exc:
        if strict:
            raise DataValidationError("broker equity must be finite and non-negative") from exc
        raise
    if strict and (not math.isfinite(equity) or equity < 0):
        raise DataValidationError("broker equity must be finite and non-negative")
    return AccountMark(equity=float(equity), prices=resolved, stale_codes=tuple(stale))


def mark_account(broker: SimpleBroker, quotes: QuoteStore, day: object, *, column: str) -> AccountMark:
    """Strict target-account mark from the current phase, with explicit stale prices."""
    timestamp = account_trade_date(day)
    if column not in {"open", "close"}:
        raise DataValidationError("target-weight valuation phase must use open or close")
    if column not in quotes.columns:
        raise DataValidationError(f"valuation requires quote column {column!r}")
    prices = price_map_for_date(quotes, codes=tuple(broker.positions), date=timestamp, column=column)
    return mark_account_prices(broker, prices, timestamp, strict=True)


def snapshot_account(
    broker: SimpleBroker,
    mark: AccountMark,
    day: object,
    *,
    initial_capital: float | None = None,
    clamp_position_value: bool = False,
) -> DailySnapshot:
    """Seal the shared cash/position/equity identity after that day's executions."""
    position_value = mark.equity - broker.cash - broker.cash_receivable
    if clamp_position_value:
        position_value = max(position_value, 0.0)
    return DailySnapshot(
        trade_date=account_trade_date(day),
        equity=float(mark.equity),
        cash=float(broker.cash),
        cash_receivable=broker.cash_receivable,
        position_value=float(position_value),
        utilization_rate=position_value / mark.equity if mark.equity else 0.0,
        net_value=mark.equity / initial_capital if initial_capital is not None else None,
    )


def price_map_for_date(
    quotes: QuoteStore, *, codes: tuple[str, ...], date: pd.Timestamp, column: str
) -> dict[str, float]:
    if column not in quotes.columns:
        return {}
    values = quotes.column(column)
    out: dict[str, float] = {}
    for code in codes:
        try:
            row = quotes.position(code, date)
        except KeyError:
            continue
        if row < 0:
            continue
        try:
            price = float(values[row])
        except (TypeError, ValueError, OverflowError):
            continue
        if np.isfinite(price) and price > 0:
            out[code] = price
    return out


def _quote_value(quotes: QuoteStore, column: str, row: int) -> float | None:
    if column not in quotes.columns:
        return None
    try:
        value = float(quotes.column(column)[row])
    except (TypeError, ValueError, OverflowError):
        return None
    return value if np.isfinite(value) else None


def _positive_quote_value(quotes: QuoteStore, column: str, row: int) -> float | None:
    value = _quote_value(quotes, column, row)
    return value if value is not None and value > 0 else None


def quote_bar_for_date(quotes: QuoteStore, *, code: str, date: pd.Timestamp, constraints: object = None) -> dict | None:
    return quote_bar_at_row(quotes, code=code, row=quotes.position(code, date), constraints=constraints)


def positive_prices_at_rows(quotes: QuoteStore, rows: Iterable[tuple[str, int]], *, column: str) -> dict[str, float]:
    if column not in quotes.columns:
        return {}
    values = quotes.column(column)
    prices: dict[str, float] = {}
    for code, row in rows:
        if (price := finite_positive_price(values[row])) is not None:
            prices[code] = price
    return prices


def quote_bar_at_row(quotes: QuoteStore, *, code: str, row: int, constraints: object = None) -> dict | None:
    if row < 0:
        return None
    previous_close = _positive_quote_value(quotes, "pre_close", row)
    if (
        previous_close is None
        and not bool(getattr(constraints, "require_pre_close", False))
        and row > int(quotes.stock_slice(code).start or 0)
    ):
        previous_close = _positive_quote_value(quotes, "close", row - 1)
    stock_name = None
    if "stock_name" in quotes.columns:
        raw_name = quotes.column("stock_name")[row]
        stock_name = str(raw_name).strip() if raw_name is not None else None
    return {
        "open": _quote_value(quotes, "open", row),
        "high": _quote_value(quotes, "high", row),
        "low": _quote_value(quotes, "low", row),
        "close": _quote_value(quotes, "close", row),
        "volume": _quote_value(quotes, "volume", row),
        "previous_close": previous_close,
        "up_limit": _positive_quote_value(quotes, "up_limit", row),
        "down_limit": _positive_quote_value(quotes, "down_limit", row),
        "stock_name": stock_name,
    }
