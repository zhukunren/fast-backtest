"""Valuation helpers for the minimal V2 accounting engine."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import pandas as pd

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.positions import PositionLot


@dataclass(frozen=True, slots=True)
class ClosePriceValuation:
    """Value open long lots using the latest close on or before a trade date."""

    close_col: str = "close"

    def close_price(self, *, symbol: str, trade_date: str, market_data) -> float:
        frame = market_data.prices.frames.get(symbol)
        if not isinstance(frame, pd.DataFrame):
            raise InvalidEngineRequestError(f"Missing price frame for symbol={symbol!r}.")
        if "trade_date" not in frame.columns:
            raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing 'trade_date'.")
        if self.close_col not in frame.columns:
            raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing {self.close_col!r}.")

        normalized = frame.copy()
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
        normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

        matches = normalized.loc[normalized["trade_date"] <= pd.Timestamp(trade_date), self.close_col]
        if matches.empty:
            raise InvalidEngineRequestError(
                f"Price frame for symbol={symbol!r} has no close available on/before {trade_date!r}."
            )

        try:
            price = float(matches.iloc[-1])
        except (TypeError, ValueError) as exc:
            raise InvalidEngineRequestError(f"Close price for symbol={symbol!r} must be numeric.") from exc
        if pd.isna(price) or price < 0:
            raise InvalidEngineRequestError(f"Close price for symbol={symbol!r} must be non-negative.")
        return price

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
