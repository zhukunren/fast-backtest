"""Array contracts exchanged by panel-native strategy and selection stages."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError


def _freeze_mapping(values: Mapping[str, np.ndarray]) -> Mapping[str, np.ndarray]:
    return MappingProxyType({str(name): value for name, value in values.items()})


def _freeze_array(values: np.ndarray, *, dtype: np.dtype | None = None) -> np.ndarray:
    array = np.asarray(values, dtype=dtype)
    if array.ndim != 1:
        raise ValueError(f"panel-native arrays must be one-dimensional; got {array.shape}")
    if not array.flags.c_contiguous:
        array = np.ascontiguousarray(array)
    array.setflags(write=False)
    return array


@dataclass(frozen=True, slots=True)
class FeatureBatch:
    """Derived feature columns aligned one-for-one with panel rows."""

    columns: Mapping[str, np.ndarray]

    def __post_init__(self) -> None:
        object.__setattr__(self, "columns", _freeze_mapping(self.columns))


@dataclass(frozen=True, slots=True)
class SignalBatch:
    """Raw strategy signals plus optional aligned signal-stage columns."""

    buy_raw: np.ndarray
    sell_raw: np.ndarray
    columns: Mapping[str, np.ndarray]

    def __post_init__(self) -> None:
        object.__setattr__(self, "buy_raw", _freeze_array(self.buy_raw))
        object.__setattr__(self, "sell_raw", _freeze_array(self.sell_raw))
        object.__setattr__(self, "columns", _freeze_mapping(self.columns))


@dataclass(frozen=True, slots=True)
class DecisionBatch:
    """Typed raw decision output owned by a DecisionProgram."""

    buy_raw: np.ndarray
    sell_raw: np.ndarray
    columns: Mapping[str, np.ndarray]

    def __post_init__(self) -> None:
        object.__setattr__(self, "buy_raw", _freeze_array(self.buy_raw, dtype=np.dtype(bool)))
        object.__setattr__(self, "sell_raw", _freeze_array(self.sell_raw, dtype=np.dtype(bool)))
        object.__setattr__(self, "columns", _freeze_mapping(self.columns))


@dataclass(frozen=True, slots=True)
class SelectionBatch:
    """Row-position output of signal finalization, precheck, and TopN."""

    buy_rows: np.ndarray
    tradable_rows: np.ndarray
    candidate_rows: np.ndarray
    selected_rows: np.ndarray
    final_buy: np.ndarray
    final_sell: np.ndarray
    diagnostics: Mapping[str, object]

    def __post_init__(self) -> None:
        object.__setattr__(self, "buy_rows", _freeze_array(self.buy_rows, dtype=np.dtype(np.int64)))
        object.__setattr__(
            self,
            "tradable_rows",
            _freeze_array(self.tradable_rows, dtype=np.dtype(np.int64)),
        )
        object.__setattr__(
            self,
            "candidate_rows",
            _freeze_array(self.candidate_rows, dtype=np.dtype(np.int64)),
        )
        object.__setattr__(
            self,
            "selected_rows",
            _freeze_array(self.selected_rows, dtype=np.dtype(np.int64)),
        )
        object.__setattr__(self, "final_buy", _freeze_array(self.final_buy, dtype=np.dtype(bool)))
        object.__setattr__(self, "final_sell", _freeze_array(self.final_sell, dtype=np.dtype(bool)))
        object.__setattr__(
            self,
            "diagnostics",
            MappingProxyType(dict(self.diagnostics)),
        )


class PanelView:
    """Read-only positional view over a sealed panel and derived columns."""

    __slots__ = ("_panel", "_store", "_rows", "_row_slice")

    def __init__(
        self,
        panel: Any,
        store: Any,
        rows: Iterable[int] | np.ndarray | None = None,
    ) -> None:
        self._panel = panel
        self._store = store
        if rows is None:
            self._rows = None
            self._row_slice = None
            return
        positions = np.asarray(rows, dtype=np.int64)
        if positions.ndim != 1:
            raise DataValidationError("panel view rows must be one-dimensional")
        if len(positions) and (
            positions.min() < 0 or positions.max() >= panel.row_count
        ):
            raise DataValidationError("panel view rows are out of bounds")
        positions = np.ascontiguousarray(positions)
        positions.setflags(write=False)
        self._rows = positions
        contiguous = len(positions) <= 1 or bool(np.all(np.diff(positions) == 1))
        self._row_slice = (
            slice(int(positions[0]), int(positions[-1]) + 1)
            if contiguous and len(positions)
            else None
        )

    @property
    def row_positions(self) -> np.ndarray:
        """Return full-panel positions represented by this view."""
        if self._rows is None:
            positions = np.arange(self._panel.row_count, dtype=np.int64)
            positions.setflags(write=False)
            return positions
        return self._rows

    def _select(self, values: np.ndarray) -> np.ndarray:
        if self._rows is None:
            return values
        if len(self._rows) == 0:
            return values[:0]
        if self._row_slice is not None:
            return values[self._row_slice]
        return values[self._rows]

    def subset(self, rows: Iterable[int] | np.ndarray) -> "PanelView":
        """Create a positional view without changing the parent panel identity."""
        positions = np.asarray(rows, dtype=np.int64)
        if self._rows is not None:
            positions = self._rows[positions]
        return PanelView(self._panel, self._store, positions)

    @property
    def row_count(self) -> int:
        return self._panel.row_count if self._rows is None else len(self._rows)

    @property
    def stock_id_by_row(self) -> np.ndarray:
        return self._select(self._panel.index.stock_id_by_row)

    @property
    def date_id_by_row(self) -> np.ndarray:
        return self._select(self._panel.index.date_id_by_row)

    @property
    def column_names(self) -> tuple[str, ...]:
        return tuple(self._panel.columns) + self._store.names

    def column(self, name: str) -> np.ndarray:
        return self._select(self._store.column(name))

    def series(self, name: str) -> pd.Series:
        return pd.Series(self.column(name), copy=False, name=name)

    def stock_slice(self, stock_id: int) -> slice:
        if self._rows is None:
            return self._panel.index.stock_slice(stock_id)
        positions = np.flatnonzero(self.stock_id_by_row == int(stock_id))
        if not len(positions):
            raise IndexError(f"stock_id out of range: {stock_id}")
        expected = np.arange(positions[0], positions[-1] + 1, dtype=np.int64)
        if not np.array_equal(positions, expected):
            raise DataValidationError(
                "subset PanelView stock_slice requires contiguous stock rows"
            )
        return slice(int(positions[0]), int(positions[-1]) + 1)

    def date_rows(self, date_id: int) -> np.ndarray:
        if self._rows is None:
            return self._panel.index.date_rows(date_id)
        positions = np.flatnonzero(self.date_id_by_row == int(date_id)).astype(
            np.int64,
            copy=False,
        )
        if not len(positions):
            raise IndexError(f"date_id out of range: {date_id}")
        return positions


__all__ = ["DecisionBatch", "FeatureBatch", "PanelView", "SelectionBatch", "SignalBatch"]
