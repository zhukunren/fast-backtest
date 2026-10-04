"""Trading-calendar exact target row maps."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

import numpy as np
import pandas as pd

from ..exceptions import ContractError
from ..row_space import RowSpace


@dataclass(frozen=True, slots=True)
class TradingCalendar:
    dates: tuple[str, ...]
    identity: str = ""

    def __post_init__(self) -> None:
        parsed = pd.to_datetime(tuple(self.dates), errors="raise").normalize()
        normalized = tuple(pd.Timestamp(value).strftime("%Y-%m-%d") for value in sorted(pd.unique(parsed)))
        if not normalized:
            raise ContractError("trading calendar cannot be empty")
        object.__setattr__(self, "dates", normalized)
        if not self.identity:
            object.__setattr__(self, "identity", "calendar:" + ",".join(normalized))

    @classmethod
    def from_values(cls, values: Iterable[object], *, identity: str = "") -> "TradingCalendar":
        return cls(tuple(str(value) for value in values), identity=identity)

    def index_of(self, date: str) -> int:
        try:
            return self.dates.index(str(date))
        except ValueError as exc:
            raise ContractError(f"date is not in trading calendar: {date}") from exc


@dataclass(frozen=True, slots=True)
class HorizonMap:
    horizon: int
    target_row_by_row: np.ndarray
    target_date_by_row: tuple[str | None, ...]

    def __post_init__(self) -> None:
        horizon = int(self.horizon)
        if horizon <= 0:
            raise ContractError("horizon must be positive")
        target = np.array(self.target_row_by_row, dtype=np.int64, copy=True)
        target.setflags(write=False)
        if len(target) != len(self.target_date_by_row):
            raise ContractError("target row/date map lengths must match")
        object.__setattr__(self, "horizon", horizon)
        object.__setattr__(self, "target_row_by_row", target)
        object.__setattr__(self, "target_date_by_row", tuple(self.target_date_by_row))

    @classmethod
    def build(cls, row_space: RowSpace, calendar: TradingCalendar, horizon: int) -> "HorizonMap":
        missing_dates = sorted(set(row_space.trade_dates) - set(calendar.dates))
        if missing_dates:
            raise ContractError(f"trading calendar does not contain panel dates: {missing_dates[:3]}")
        calendar_rows = (
            row_space
            if row_space.calendar_dates == calendar.dates
            else replace(row_space, calendar_dates=calendar.dates, target_rows_by_horizon={})
        )
        target = calendar_rows.with_horizons((int(horizon),)).target_rows_by_horizon[int(horizon)]
        date_by_row: list[str | None] = [None] * row_space.n_rows
        for row, target_row in enumerate(target):
            if int(target_row) >= 0:
                date_by_row[row] = row_space.trade_dates[int(row_space.date_id_by_row[int(target_row)])]
        return cls(int(horizon), target, tuple(date_by_row))


__all__ = ["HorizonMap", "TradingCalendar"]
