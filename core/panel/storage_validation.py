"""Structural checks for mapped panel index arrays."""

from __future__ import annotations

import numpy as np

from core.exceptions import DataValidationError


def validate_mapped_stock_layout(
    codes: tuple[str, ...], stock_ids: np.ndarray, offsets: np.ndarray, row_count: int
) -> None:
    if len(stock_ids) != row_count:
        raise DataValidationError("mapped panel row indexes have inconsistent lengths")
    if len(offsets) != len(codes) + 1 or len(offsets) == 0:
        raise DataValidationError("mapped panel stock_offsets has an invalid length")
    if int(offsets[0]) != 0 or int(offsets[-1]) != row_count:
        raise DataValidationError("mapped panel stock_offsets do not cover all rows")
    if len(codes) and bool(np.any(np.diff(offsets) <= 0)):
        raise DataValidationError("mapped panel stock_offsets are not increasing")
    if len(stock_ids) and (int(stock_ids.min()) < 0 or int(stock_ids.max()) >= len(codes)):
        raise DataValidationError("mapped panel stock_id_by_row is out of bounds")
    boundaries = np.flatnonzero(stock_ids[1:] != stock_ids[:-1]) + 1
    if not np.array_equal(boundaries, offsets[1:-1]) or not np.array_equal(
        stock_ids[offsets[:-1]], np.arange(len(codes), dtype=np.int32)
    ):
        raise DataValidationError("mapped panel stock_id_by_row is not stock-major")


def validate_mapped_date_layout(
    dates: np.ndarray, date_ids: np.ndarray, date_rows: np.ndarray, date_offsets: np.ndarray, row_count: int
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
    if len(date_ids) and (int(date_ids.min()) < 0 or int(date_ids.max()) >= len(date_offsets) - 1):
        raise DataValidationError("mapped panel date_id_by_row is out of bounds")
    if not len(date_rows):
        return
    if int(date_rows.min()) < 0 or int(date_rows.max()) >= row_count:
        raise DataValidationError("mapped panel rows_by_date is not a row permutation")
    present = np.zeros(row_count, dtype=bool)
    present[date_rows] = True
    if not present.all():
        raise DataValidationError("mapped panel rows_by_date is not a row permutation")
    date_order = dates[date_rows]
    if bool(np.any(date_order[1:] < date_order[:-1])):
        raise DataValidationError("mapped panel date rows are not date ordered")
    changes = date_order[1:] != date_order[:-1]
    if not np.array_equal(np.flatnonzero(changes) + 1, date_offsets[1:-1]):
        raise DataValidationError("mapped panel date_offsets do not match date groups")
    ordered_ids = date_ids[date_rows]
    if ordered_ids[0] != 0 or not np.array_equal(np.diff(ordered_ids), changes):
        raise DataValidationError("mapped panel date_id_by_row is inconsistent")


def validate_mapped_next_rows(stock_ids: np.ndarray, next_rows: np.ndarray, row_count: int) -> None:
    if len(next_rows) != row_count:
        raise DataValidationError("mapped panel row indexes have inconsistent lengths")
    expected_next = np.arange(1, row_count + 1, dtype=np.int64)
    if row_count:
        expected_next[:-1][stock_ids[1:] != stock_ids[:-1]] = -1
        expected_next[-1] = -1
    if not np.array_equal(next_rows, expected_next):
        raise DataValidationError("mapped panel next-row index is invalid")


__all__ = ["validate_mapped_date_layout", "validate_mapped_next_rows", "validate_mapped_stock_layout"]
