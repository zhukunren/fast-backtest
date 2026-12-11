"""Numeric and execution-price primitives for the broker engine."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Literal, cast

from ..costs import apply_slippage

if TYPE_CHECKING:
    from _typeshed import ConvertibleToFloat


@dataclass(slots=True)
class T1Settlement:
    """Hold filled buys out of sellable inventory until the next session."""

    _day: str = ""
    _bought: dict[str, int] = field(default_factory=dict)

    def advance(self, trade_date: str) -> None:
        if self._day and trade_date == self._day:
            return
        day = date.fromisoformat(trade_date).isoformat()
        if day < self._day:
            raise ValueError("broker settlement dates must be non-decreasing")
        if day != self._day:
            self._bought.clear()
            self._day = day

    def record_buy(self, stock_code: str, qty: int) -> None:
        self._bought[stock_code] = self.unsettled_qty(stock_code) + qty

    def unsettled_qty(self, stock_code: str) -> int:
        return self._bought.get(stock_code, 0)


def finite_positive_price(value: object) -> float | None:
    try:
        price = float(cast("ConvertibleToFloat", value))
    except (TypeError, ValueError, OverflowError):
        return None
    return price if math.isfinite(price) and price > 0 else None


def finite_nonnegative(value: float | int | str | None) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def execution_price(price: float, *, side: Literal["buy", "sell"], slippage_bps: float | int | str | None) -> float:
    valid_price = finite_positive_price(price)
    valid_slippage = finite_nonnegative(slippage_bps)
    if valid_price is None or valid_slippage is None:
        return 0.0
    try:
        adjusted = apply_slippage(valid_price, side, valid_slippage)
    except (ArithmeticError, TypeError, ValueError):
        return 0.0
    return finite_positive_price(adjusted) or 0.0


def finite_sum(*values: float) -> float | None:
    try:
        total = float(math.fsum(values))
    except (OverflowError, ValueError):
        return None
    return total if math.isfinite(total) else None


__all__ = ["T1Settlement", "execution_price", "finite_nonnegative", "finite_positive_price", "finite_sum"]
