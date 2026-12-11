"""Stock-major panel indexes and sealed input storage."""

from __future__ import annotations

import hashlib
import mmap
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from sys import getsizeof
from types import MappingProxyType
from typing import cast

import numpy as np
import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE, COL_UNIVERSE_ELIGIBLE, SIGNAL_COLS_ALL
from core.exceptions import DataValidationError
from core.frames.invariants import PANEL_SORTED_ATTR
from core.numerics.array_ops import group_index, group_offsets
from core.panel.contracts import QuoteStore

_KEY_COLUMNS = frozenset({COL_STOCK_CODE, COL_TRADE_DATE})
_OHLCV_COLUMNS = frozenset({"open", "high", "low", "close", "volume", "vol"})
_FRAMEWORK_COLUMNS = frozenset((*SIGNAL_COLS_ALL, COL_UNIVERSE_ELIGIBLE))
_INDEX_ARRAY_FIELDS = (
    "stock_id_by_row",
    "stock_offsets",
    "trade_dates",
    "date_id_by_row",
    "rows_by_date",
    "date_offsets",
    "next_row_by_row",
)


def _readonly(array: np.ndarray) -> np.ndarray:
    # Keep NumPy memmap identity for mapped hot snapshots.  ``np.asarray``
    # preserves the storage but strips the subclass, which would hide the
    # lifetime/lease boundary from diagnostics and make a mapped column look
    # like an eagerly materialized ndarray.
    out = array if isinstance(array, np.memmap) else np.asarray(array)
    if out.ndim != 1:
        raise DataValidationError("panel arrays must be one-dimensional")
    if not out.flags.c_contiguous:
        out = np.ascontiguousarray(out)
    out.setflags(write=False)
    return out


def _has_readonly_storage(array: np.ndarray) -> bool:
    """A read-only view is borrowable only when its backing arrays are sealed."""
    current = array
    while isinstance(current, np.ndarray):
        if current.flags.writeable:
            return False
        if isinstance(current, np.memmap) and current.mode != "r":
            return False
        parent = current.base
        if parent is None or isinstance(current, np.memmap):
            return True
        if not isinstance(parent, np.ndarray):
            return isinstance(parent, bytes) or (
                isinstance(parent, memoryview) and parent.readonly and isinstance(parent.obj, bytes)
            )
        current = parent
    return False


def has_mapped_storage(values: np.ndarray) -> bool:
    """Recognize views backed by a mapping that can be closed independently."""
    backing: object = values
    while isinstance(backing, (np.ndarray, memoryview)):
        if isinstance(backing, np.memmap):
            return True
        backing = backing.base if isinstance(backing, np.ndarray) else backing.obj
    return isinstance(backing, mmap.mmap)


def _readonly_input(values: np.ndarray) -> np.ndarray:
    """Detach caller-owned writable storage once; borrow sealed internal arrays."""
    array = values if isinstance(values, np.ndarray) else np.asarray(values)
    if not _has_readonly_storage(array):
        array = np.array(array, copy=True, order="C")
    return _readonly(array)


def array_identity_hash(values: np.ndarray) -> str:
    """Hash array representation without materializing per-row Python objects."""
    array = np.asarray(values)
    if array.dtype.hasobject:
        raise DataValidationError("array identity requires a non-object dtype")
    contiguous = np.ascontiguousarray(array)
    digest = hashlib.sha256()
    digest.update(str((contiguous.dtype.str, contiguous.shape)).encode("ascii"))
    digest.update(memoryview(contiguous.view(np.uint8)).cast("B"))
    return digest.hexdigest()


def frame_memory_bytes(frame: pd.DataFrame, *, stock_index: PanelIndex | None = None) -> int:
    """Measure the input at its boundary; execution carries the byte count only."""
    total = int(frame.index.memory_usage(deep=True))
    for name, column in frame.items():
        if column.dtype == np.dtype(object):
            values = column.to_numpy(copy=False)
            if (
                name == COL_STOCK_CODE
                and stock_index is not None
                and stock_index.row_count == len(column)
                and frame.attrs.get(PANEL_SORTED_ATTR, False)
            ):
                # Canonical reader strings are repeated by complete stock
                # run. Charge every reference's payload as the deep estimate
                # does, even if the runtime happens to share Python strings.
                total += values.nbytes + sum(
                    int(length) * getsizeof(code)
                    for length, code in zip(np.diff(stock_index.stock_offsets), stock_index.stock_codes, strict=True)
                )
                continue
            if not values.flags.writeable:
                column = pd.Series(values.copy(), dtype=values.dtype, copy=False)
        total += int(column.memory_usage(index=False, deep=True))
    return total


def _readonly_int(values: np.ndarray, *, dtype: np.dtype) -> np.ndarray:
    if isinstance(values, np.memmap) and values.dtype == dtype:
        return _readonly(values)
    return _readonly(np.asarray(values, dtype=dtype))


def _prepare_mapped_index_arrays(
    stock_id_by_row: np.ndarray,
    stock_offsets: np.ndarray,
    trade_dates: np.ndarray,
    date_id_by_row: np.ndarray,
    rows_by_date: np.ndarray,
    date_offsets: np.ndarray,
    next_row_by_row: np.ndarray,
) -> tuple[np.ndarray, ...]:
    stock_ids = _readonly_input(np.asanyarray(stock_id_by_row, dtype=np.int32))
    offsets = _readonly_input(np.asanyarray(stock_offsets, dtype=np.int64))
    dates = (
        _readonly_input(trade_dates)
        if isinstance(trade_dates, np.memmap) and trade_dates.dtype == np.dtype("datetime64[ns]")
        else _readonly_input(np.asarray(trade_dates, dtype="datetime64[ns]"))
    )
    date_ids = _readonly_input(np.asanyarray(date_id_by_row, dtype=np.int32))
    date_rows = _readonly_input(np.asanyarray(rows_by_date, dtype=np.int64))
    date_offsets_array = _readonly_input(np.asanyarray(date_offsets, dtype=np.int64))
    next_rows = _readonly_input(np.asanyarray(next_row_by_row, dtype=np.int64))
    return stock_ids, offsets, dates, date_ids, date_rows, date_offsets_array, next_rows


@dataclass(frozen=True, slots=True)
class PanelIndex:
    row_count: int
    stock_codes: tuple[str, ...]
    stock_id_by_row: np.ndarray
    stock_offsets: np.ndarray
    trade_dates: np.ndarray
    date_id_by_row: np.ndarray
    rows_by_date: np.ndarray
    date_offsets: np.ndarray
    next_row_by_row: np.ndarray
    _memo: dict[str, object] = field(default_factory=dict, init=False, repr=False, compare=False)

    def mapped_arrays(self) -> dict[str, np.ndarray]:
        """Array copies needed by a row space that may outlive this mapping."""
        arrays = {name: getattr(self, name) for name in _INDEX_ARRAY_FIELDS}
        return {name: array for name, array in arrays.items() if has_mapped_storage(array)}

    @classmethod
    def build(
        cls,
        stock_code_by_row: np.ndarray,
        trade_dates: np.ndarray,
        *,
        assume_normalized: bool = False,
        id_dtype: np.dtype = np.dtype(np.int32),
    ) -> PanelIndex:
        codes = np.asarray(stock_code_by_row)
        dates = _readonly_input(np.asarray(trade_dates, dtype="datetime64[ns]"))
        id_dtype = np.dtype(id_dtype)
        if id_dtype not in {np.dtype(np.int32), np.dtype(np.int64)}:
            raise DataValidationError("panel row ids must use int32 or int64")
        if codes.ndim != 1 or dates.ndim != 1 or len(codes) != len(dates):
            raise DataValidationError("panel keys must be one-dimensional arrays with equal length")
        row_count = len(codes)
        if row_count == 0:
            empty_i32 = _readonly_int(np.empty(0), dtype=id_dtype)
            empty_i64 = _readonly_int(np.empty(0), dtype=np.dtype(np.int64))
            offsets = _readonly_int(np.array([0]), dtype=np.dtype(np.int64))
            return cls(
                row_count=0,
                stock_codes=(),
                stock_id_by_row=empty_i32,
                stock_offsets=offsets,
                trade_dates=_readonly(dates),
                date_id_by_row=_readonly_int(np.empty(0), dtype=id_dtype),
                rows_by_date=empty_i64,
                date_offsets=_readonly_int(np.array([0]), dtype=np.dtype(np.int64)),
                next_row_by_row=_readonly_int(np.empty(0), dtype=np.dtype(np.int64)),
            )
        if np.isnat(dates).any():
            raise DataValidationError("panel trade_dates contains NaT")

        if assume_normalized and codes.dtype.kind in {"O", "U", "S"}:
            # ``read_price_panel`` seals frames only after its normalization,
            # duplicate-key, and stable-order checks.  Reusing that canonical
            # string array avoids millions of strip/upper calls during sealing.
            code_text = codes
        else:
            code_text = np.asarray([str(value).strip().upper() for value in codes], dtype=object)
        # Avoid materializing a Python list for a whole-market blank check.
        # ``code_text`` is already a one-dimensional NumPy array here.
        if bool(np.any(code_text == "")):
            raise DataValidationError("panel stock_code contains blank values")
        stock_offsets = group_offsets(code_text)
        stock_codes = tuple(str(code_text[offset]) for offset in stock_offsets[:-1])
        if list(stock_codes) != sorted(stock_codes, key=str.casefold):
            raise DataValidationError("panel rows must use normalized stock-major order")
        # The panel is stock-major, so both ownership and next-row links can be
        # built in one contiguous operation.  The previous per-stock Python loop
        # repeated slice setup and small allocations thousands of times on large
        # panels.
        stock_lengths = np.diff(stock_offsets)
        stock_id_by_row: np.ndarray = np.repeat(np.arange(len(stock_codes), dtype=id_dtype), stock_lengths)
        next_row_by_row: np.ndarray = np.arange(1, row_count + 1, dtype=np.int64)
        next_row_by_row[-1] = -1
        last_rows = stock_offsets[1:] - 1
        next_row_by_row[last_rows] = -1

        # In stock-major order, a non-increasing date can only be invalid when
        # the adjacent rows belong to the same stock.  This preserves the old
        # duplicate-vs-descending diagnostics without iterating every group.
        if row_count > 1:
            same_stock = code_text[1:] == code_text[:-1]
            invalid_edges = same_stock & (dates[1:] <= dates[:-1])
            if bool(invalid_edges.any()):
                bad_row = int(np.flatnonzero(invalid_edges)[0]) + 1
                stock_id = int(stock_id_by_row[bad_row])
                if dates[bad_row] == dates[bad_row - 1]:
                    raise DataValidationError(
                        f"panel has duplicate stock_code+trade_date rows: stock_code={stock_codes[stock_id]}"
                    )
                raise DataValidationError(
                    f"panel dates must be strictly increasing within stock {stock_codes[stock_id]}"
                )

        unique_dates = np.unique(dates)
        date_id_by_row = np.searchsorted(unique_dates, dates).astype(id_dtype, copy=False)
        rows_by_date, date_offsets = group_index(date_id_by_row)

        return cls(
            row_count=row_count,
            stock_codes=stock_codes,
            stock_id_by_row=_readonly(stock_id_by_row),
            stock_offsets=_readonly_int(stock_offsets, dtype=np.dtype(np.int64)),
            trade_dates=_readonly(dates),
            date_id_by_row=_readonly(date_id_by_row),
            rows_by_date=_readonly_int(rows_by_date, dtype=np.dtype(np.int64)),
            date_offsets=_readonly_int(date_offsets, dtype=np.dtype(np.int64)),
            next_row_by_row=_readonly_int(next_row_by_row, dtype=np.dtype(np.int64)),
        )

    @classmethod
    def from_arrays(
        cls,
        *,
        stock_codes: Iterable[str],
        stock_id_by_row: np.ndarray,
        stock_offsets: np.ndarray,
        trade_dates: np.ndarray,
        date_id_by_row: np.ndarray,
        rows_by_date: np.ndarray,
        date_offsets: np.ndarray,
        next_row_by_row: np.ndarray,
    ) -> "PanelIndex":
        """Restore a previously validated stock-major index without rebuilding it.

        Hot snapshots store every positional index explicitly.  Reconstructing
        the index through :meth:`build` would scan the keys and recreate the
        date permutation on every request, which defeats the mapped snapshot
        contract.  This loader performs structural checks once at the trust
        boundary and then keeps the mapped arrays read-only.
        """

        from core.panel.storage_validation import (
            validate_mapped_date_layout,
            validate_mapped_next_rows,
            validate_mapped_stock_layout,
        )

        codes = tuple(str(code).strip().upper() for code in stock_codes)
        if any(not code for code in codes):
            raise DataValidationError("panel stock_codes contains blank values")
        if list(codes) != sorted(codes, key=str.casefold):
            raise DataValidationError("panel stock_codes must be sorted")

        (stock_ids, offsets, dates, date_ids, date_rows, date_offsets_array, next_rows) = _prepare_mapped_index_arrays(
            stock_id_by_row, stock_offsets, trade_dates, date_id_by_row, rows_by_date, date_offsets, next_row_by_row
        )
        row_count = len(dates)
        validate_mapped_stock_layout(codes, stock_ids, offsets, row_count)
        validate_mapped_date_layout(dates, date_ids, date_rows, date_offsets_array, row_count)
        validate_mapped_next_rows(stock_ids, next_rows, row_count)
        if np.isnat(dates).any():
            raise DataValidationError("mapped panel trade_dates contains NaT")
        if row_count > 1 and np.any((stock_ids[1:] == stock_ids[:-1]) & (dates[1:] <= dates[:-1])):
            raise DataValidationError("mapped panel stock/date keys must be unique and increasing")

        return cls(
            row_count=row_count,
            stock_codes=codes,
            stock_id_by_row=stock_ids,
            stock_offsets=offsets,
            trade_dates=dates,
            date_id_by_row=date_ids,
            rows_by_date=date_rows,
            date_offsets=date_offsets_array,
            next_row_by_row=next_rows,
        )

    @property
    def unique_trade_dates(self) -> np.ndarray:
        if "unique_trade_dates" not in self._memo:
            rows = self.rows_by_date[self.date_offsets[:-1]]
            self._memo.setdefault("unique_trade_dates", _readonly(self.trade_dates[rows]))
        return cast(np.ndarray, self._memo["unique_trade_dates"])

    @property
    def identity_hash(self) -> str:
        """Identity of the full positional layout, including missing-bar placement."""
        if "identity_hash" not in self._memo:
            from core.research_identity import stable_hash

            identity = stable_hash(
                {
                    "schema_version": 2,
                    "stock_codes": self.stock_codes,
                    "arrays": {
                        name: array_identity_hash(getattr(self, name))
                        for name in (
                            "stock_id_by_row",
                            "stock_offsets",
                            "trade_dates",
                            "date_id_by_row",
                            "rows_by_date",
                            "date_offsets",
                            "next_row_by_row",
                        )
                    },
                }
            )
            self._memo.setdefault("identity_hash", identity)
        return cast(str, self._memo["identity_hash"])

    def stock_slice(self, stock_id: int) -> slice:
        if stock_id < 0 or stock_id >= len(self.stock_codes):
            raise IndexError(f"stock_id out of range: {stock_id}")
        return slice(int(self.stock_offsets[stock_id]), int(self.stock_offsets[stock_id + 1]))

    def date_rows(self, date_id: int) -> np.ndarray:
        if date_id < 0 or date_id >= len(self.date_offsets) - 1:
            raise IndexError(f"date_id out of range: {date_id}")
        start = int(self.date_offsets[date_id])
        stop = int(self.date_offsets[date_id + 1])
        return self.rows_by_date[start:stop]


@dataclass(frozen=True, slots=True)
class PricePanel:
    index: PanelIndex
    stock_code_by_row: np.ndarray
    columns: Mapping[str, np.ndarray]
    _row_space_cache: dict[str, object] = field(default_factory=dict, init=False, repr=False, compare=False)

    @classmethod
    def from_frame(cls, frame: pd.DataFrame) -> PricePanel:
        if not isinstance(frame, pd.DataFrame):
            raise DataValidationError("PricePanel requires pandas.DataFrame input")
        missing = sorted(_KEY_COLUMNS - set(frame.columns), key=str.casefold)
        if missing:
            raise DataValidationError(f"PricePanel is missing key columns: {missing}")
        codes = _readonly(np.array(frame[COL_STOCK_CODE].to_numpy(copy=False), copy=True))
        dates = _readonly(np.array(frame[COL_TRADE_DATE].to_numpy(dtype="datetime64[ns]", copy=False), copy=True))
        index = PanelIndex.build(codes, dates, assume_normalized=bool(frame.attrs.get(PANEL_SORTED_ATTR, False)))
        columns: dict[str, np.ndarray] = {COL_STOCK_CODE: codes, COL_TRADE_DATE: index.trade_dates}
        for name in frame.columns:
            column = str(name)
            if column in columns:
                continue
            values = frame[name].to_numpy(copy=False)
            if column == COL_UNIVERSE_ELIGIBLE and values.dtype != np.dtype(bool):
                raise DataValidationError("PIT universe eligibility must use non-null bool dtype")
            if len(values) != index.row_count:
                raise DataValidationError(f"panel column {column!r} has invalid length: {len(values)}")
            columns[column] = _readonly(np.array(values, copy=True))
        return cls(index=index, stock_code_by_row=codes, columns=MappingProxyType(columns))

    @classmethod
    def from_mapped_arrays(
        cls,
        arrays: Mapping[str, np.ndarray],
        *,
        stock_codes: Iterable[str],
        stock_id_by_row: np.ndarray,
        stock_offsets: np.ndarray,
        date_id_by_row: np.ndarray,
        rows_by_date: np.ndarray,
        date_offsets: np.ndarray,
        next_row_by_row: np.ndarray,
    ) -> "PricePanel":
        """Build a read-only panel directly over mapped snapshot arrays."""

        columns = dict(arrays)
        missing = sorted(_KEY_COLUMNS - set(columns), key=str.casefold)
        if missing:
            raise DataValidationError(f"mapped PricePanel is missing key columns: {missing}")
        codes = _readonly_input(columns[COL_STOCK_CODE])
        dates = (
            _readonly_input(columns[COL_TRADE_DATE])
            if isinstance(columns[COL_TRADE_DATE], np.memmap)
            and columns[COL_TRADE_DATE].dtype == np.dtype("datetime64[ns]")
            else _readonly_input(np.asarray(columns[COL_TRADE_DATE], dtype="datetime64[ns]"))
        )
        index = PanelIndex.from_arrays(
            stock_codes=stock_codes,
            stock_id_by_row=stock_id_by_row,
            stock_offsets=stock_offsets,
            trade_dates=dates,
            date_id_by_row=date_id_by_row,
            rows_by_date=rows_by_date,
            date_offsets=date_offsets,
            next_row_by_row=next_row_by_row,
        )
        if len(codes) != index.row_count:
            raise DataValidationError("mapped PricePanel stock_code length is invalid")
        if codes.dtype.kind != "U" and not np.array_equal(codes, np.asarray([str(code) for code in codes])):
            raise DataValidationError("mapped PricePanel stock_code values are invalid")
        if dates is not index.trade_dates and not np.array_equal(dates, index.trade_dates):
            raise DataValidationError("mapped PricePanel trade_date values are invalid")
        expected_codes = np.asarray([str(code) for code in stock_codes], dtype=codes.dtype)
        if len(expected_codes) and not np.array_equal(codes[index.stock_offsets[:-1]], expected_codes):
            raise DataValidationError("mapped PricePanel stock_code values are inconsistent")
        sealed: dict[str, np.ndarray] = {COL_STOCK_CODE: codes, COL_TRADE_DATE: index.trade_dates}
        for name, values in columns.items():
            column = str(name)
            if column in sealed:
                continue
            array = _readonly_input(values)
            if len(array) != index.row_count:
                raise DataValidationError(f"mapped panel column {column!r} has invalid length: {len(array)}")
            if column == COL_UNIVERSE_ELIGIBLE and array.dtype != np.dtype(bool):
                raise DataValidationError("PIT universe eligibility must use non-null bool dtype")
            sealed[column] = array
        return cls(index=index, stock_code_by_row=codes, columns=MappingProxyType(sealed))

    @property
    def row_count(self) -> int:
        return self.index.row_count

    @property
    def protected_columns(self) -> frozenset[str]:
        return frozenset(self.columns) | _KEY_COLUMNS | _OHLCV_COLUMNS | _FRAMEWORK_COLUMNS

    @property
    def universe_eligible(self) -> np.ndarray | None:
        """Historical buy/cross-section membership, not quote availability."""
        return self.columns.get(COL_UNIVERSE_ELIGIBLE)

    def quote_store(self, columns: Mapping[str, np.ndarray] | None = None) -> QuoteStore:
        merged = dict(self.columns)
        if columns:
            merged.update(columns)
        return QuoteStore(index=self.index, stock_code_by_row=self.stock_code_by_row, columns=MappingProxyType(merged))

    def stock_range(self, start_stock_id: int, stop_stock_id: int) -> "PricePanel":
        """Return a zero-copy view containing complete stock histories.

        Rebase the validated parent layout and reconstruct only the date
        permutation for the child coordinates.
        """
        start_id = int(start_stock_id)
        stop_id = int(stop_stock_id)
        stock_count = len(self.index.stock_codes)
        if start_id < 0 or stop_id <= start_id or stop_id > stock_count:
            raise DataValidationError(f"invalid stock range: start={start_id} stop={stop_id} count={stock_count}")
        row_start = int(self.index.stock_offsets[start_id])
        row_stop = int(self.index.stock_offsets[stop_id])
        codes = self.stock_code_by_row[row_start:row_stop]
        dates = self.index.trade_dates[row_start:row_stop]
        rows = slice(row_start, row_stop)
        count = row_stop - row_start
        stock_ids = self.index.stock_id_by_row[rows].astype(np.int32, copy=False)
        stock_offsets = self.index.stock_offsets[start_id : stop_id + 1]
        next_rows = self.index.next_row_by_row[rows]
        if stop_id == start_id + 1:
            date_ids = np.arange(count, dtype=np.int32)
            rows_by_date = np.arange(count, dtype=np.int64)
            date_offsets = np.arange(count + 1, dtype=np.int64)
        else:
            parent_date_ids = self.index.date_id_by_row[rows]
            present = np.zeros(len(self.index.date_offsets) - 1, dtype=bool)
            present[parent_date_ids] = True
            date_ids = (np.cumsum(present, dtype=np.int32) - 1)[parent_date_ids]
            rows_by_date, date_offsets = group_index(date_ids)
        sub_index = PanelIndex(
            row_count=count,
            stock_codes=self.index.stock_codes[start_id:stop_id],
            stock_id_by_row=_readonly(stock_ids - start_id if start_id else stock_ids),
            stock_offsets=_readonly(stock_offsets - row_start if row_start else stock_offsets),
            trade_dates=_readonly(dates),
            date_id_by_row=_readonly(date_ids),
            rows_by_date=_readonly(rows_by_date),
            date_offsets=_readonly(date_offsets),
            next_row_by_row=_readonly(
                np.where(next_rows < 0, next_rows, next_rows - row_start) if row_start else next_rows
            ),
        )
        sub_columns = {name: _readonly(np.asarray(values)[row_start:row_stop]) for name, values in self.columns.items()}
        sub_columns[COL_STOCK_CODE] = _readonly(codes)
        sub_columns[COL_TRADE_DATE] = sub_index.trade_dates
        return PricePanel(index=sub_index, stock_code_by_row=_readonly(codes), columns=MappingProxyType(sub_columns))
