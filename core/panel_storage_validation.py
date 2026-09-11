"""Structural checks for mapped panel index arrays."""
from __future__ import annotations

import numpy as np

from core.exceptions import DataValidationError


def validate_mapped_stock_layout(
    codes: tuple[str, ...],
    stock_ids: np.ndarray,
    offsets: np.ndarray,
    row_count: int,
) -> None:
    if len(stock_ids) != row_count:
        raise DataValidationError("mapped panel row indexes have inconsistent lengths")
    if len(offsets) != len(codes) + 1 or len(offsets) == 0:
        raise DataValidationError("mapped panel stock_offsets has an invalid length")
    if int(offsets[0]) != 0 or int(offsets[-1]) != row_count:
        raise DataValidationError("mapped panel stock_offsets do not cover all rows")
    if len(codes) and bool(np.any(np.diff(offsets) <= 0)):
        raise DataValidationError("mapped panel stock_offsets are not increasing")
    if len(stock_ids) and (
        int(stock_ids.min()) < 0 or int(stock_ids.max()) >= len(codes)
    ):
        raise DataValidationError("mapped panel stock_id_by_row is out of bounds")
    expected_stock_ids = np.repeat(
        np.arange(len(codes), dtype=np.int32), np.diff(offsets)
    )
    if not np.array_equal(stock_ids, expected_stock_ids):
        raise DataValidationError("mapped panel stock_id_by_row is not stock-major")


def validate_mapped_date_layout(
    dates: np.ndarray,
    date_ids: np.ndarray,
    date_rows: np.ndarray,
    date_offsets: np.ndarray,
    row_count: int,
) -> None:
    if len(date_ids) != row_count:
        raise DataValidationError("mapped panel row indexes have inconsistent lengths")
    if len(date_offsets) == 0 or int(date_offsets[0]) != 0:
        raise DataValidationError("mapped panel date_offsets are invalid")
    expected_date_count = int(date_ids.max()) + 2 if len(date_ids) else 1
    if int(date_offsets[-1]) != row_count or len(date_offsets) != expected_date_count:
        raise DataValidationError("mapped panel date_offsets do not cover all dates")
    if len(date_rows) != row_count:
        raise DataValidationError("mapped panel rows_by_date has an invalid length")
    if len(date_offsets) > 1 and bool(np.any(np.diff(date_offsets) <= 0)):
        raise DataValidationError("mapped panel date_offsets are not increasing")
    if len(date_rows) and not np.array_equal(
        np.sort(date_rows), np.arange(row_count, dtype=np.int64)
    ):
        raise DataValidationError("mapped panel rows_by_date is not a row permutation")
    if len(date_ids) and (
        int(date_ids.min()) < 0 or int(date_ids.max()) >= len(date_offsets) - 1
    ):
        raise DataValidationError("mapped panel date_id_by_row is out of bounds")
    if not len(date_rows):
        return
    date_order = dates[date_rows]
    if bool(np.any(date_order[1:] < date_order[:-1])):
        raise DataValidationError("mapped panel date rows are not date ordered")
    date_starts = np.asarray(
        [date_order[int(date_offsets[i])] for i in range(len(date_offsets) - 1)],
        dtype="datetime64[ns]",
    )
    expected_date_ids = np.searchsorted(date_starts, dates).astype(np.int32, copy=False)
    if not np.array_equal(date_ids, expected_date_ids):
        raise DataValidationError("mapped panel date_id_by_row is inconsistent")


def validate_mapped_next_rows(
    stock_ids: np.ndarray,
    next_rows: np.ndarray,
    row_count: int,
) -> None:
    if len(next_rows) != row_count:
        raise DataValidationError("mapped panel row indexes have inconsistent lengths")
    expected_next = np.full(row_count, -1, dtype=np.int64)
    if row_count > 1:
        candidate = np.arange(1, row_count, dtype=np.int64)
        same_stock = stock_ids[1:] == stock_ids[:-1]
        expected_next[:-1][same_stock] = candidate[same_stock]
    if not np.array_equal(next_rows, expected_next):
        raise DataValidationError("mapped panel next-row index is invalid")


__all__ = [
    "validate_mapped_date_layout",
    "validate_mapped_next_rows",
    "validate_mapped_stock_layout",
]
