"""Valuation helpers for the minimal V2 accounting engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import pandas as pd
from pandas.api.types import is_datetime64_any_dtype

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.positions import PositionLot


@dataclass(frozen=True, slots=True)
class ClosePriceValuation:
    """Value open long lots using the latest close on or before a trade date."""

    close_col: str = "close"
    _frame_cache: dict[tuple[int, int, str], tuple[pd.DatetimeIndex, pd.Series]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )

    def close_price(self, *, symbol: str, trade_date: str, market_data) -> float:
        frame = market_data.prices.frames.get(symbol)
        if not isinstance(frame, pd.DataFrame):
            raise InvalidEngineRequestError(f"Missing price frame for symbol={symbol!r}.")
        if "trade_date" not in frame.columns:
            raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing 'trade_date'.")
        if self.close_col not in frame.columns:
            raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing {self.close_col!r}.")

        dates, closes = self._normalized_close_series(frame)
        position = int(dates.searchsorted(pd.Timestamp(trade_date), side="right")) - 1
        if position < 0:
            raise InvalidEngineRequestError(
                f"Price frame for symbol={symbol!r} has no close available on/before {trade_date!r}."
            )

        try:
            price = float(closes.iloc[position])
        except (TypeError, ValueError) as exc:
            raise InvalidEngineRequestError(f"Close price for symbol={symbol!r} must be numeric.") from exc
        if pd.isna(price) or price < 0:
            raise InvalidEngineRequestError(f"Close price for symbol={symbol!r} must be non-negative.")
        return price

    def _normalized_close_series(self, frame: pd.DataFrame) -> tuple[pd.DatetimeIndex, pd.Series]:
        cache_key = (id(frame), len(frame), self.close_col)
        cached = self._frame_cache.get(cache_key)
        if cached is not None:
            return cached

        dates = frame["trade_date"]
        if not is_datetime64_any_dtype(dates):
            dates = pd.to_datetime(dates, errors="raise")
        close_values = frame[self.close_col]
        if not dates.is_monotonic_increasing:
            normalized = pd.DataFrame({"trade_date": dates, self.close_col: close_values})
            normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
            out = (pd.DatetimeIndex(normalized["trade_date"]), normalized[self.close_col])
        else:
            out = (pd.DatetimeIndex(dates), close_values.reset_index(drop=True))
        self._frame_cache[cache_key] = out
        return out

    def clear_cache(self) -> None:
        self._frame_cache.clear()

    def market_value(self, *, positions: Iterable[PositionLot], trade_date: str, market_data) -> float:
        total = 0.0
        for lot in positions:
            total += float(lot.quantity) * self.close_price(
                symbol=lot.symbol,
                trade_date=trade_date,
                market_data=market_data,
            )
        return float(total)


__all__ = ["ClosePriceValuation"]
