"""Date-block parallel helpers for framework-owned market features."""
from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import Executor
import math

import numpy as np
import pandas as pd

from core.exceptions import StrategyError
from core.panel_native import PanelView, PricePanel
from strategies.advanced import CrossSectionTransformSpec


def _numeric_array(values: np.ndarray) -> np.ndarray:
    series = pd.to_numeric(pd.Series(values, copy=False), errors="coerce")
    return series.to_numpy(dtype=np.float64, na_value=math.nan, copy=False)


def _date_ranges(panel: PricePanel, workers: int) -> list[tuple[int, int]]:
    date_count = len(panel.index.date_offsets) - 1
    actual = min(max(1, int(workers)), date_count)
    if actual <= 1:
        return [(0, date_count)]
    offsets = np.asarray(panel.index.date_offsets, dtype=np.int64)
    boundaries = [0]
    for part in range(1, actual):
        target = int(panel.row_count) * part / actual
        candidate = int(np.searchsorted(offsets, target, side="left"))
        lower = boundaries[-1] + 1
        upper = date_count - (actual - part)
        boundaries.append(max(lower, min(candidate, upper)))
    boundaries.append(date_count)
    return [
        (int(boundaries[index]), int(boundaries[index + 1]))
        for index in range(actual)
    ]


def _rows_for_date_range(panel: PricePanel, date_start: int, date_stop: int) -> np.ndarray:
    rows = [panel.index.date_rows(date_id) for date_id in range(date_start, date_stop)]
    return (
        np.concatenate(rows).astype(np.int64, copy=False)
        if rows
        else np.empty(0, dtype=np.int64)
    )


def _rank_date_range(
    panel: PricePanel,
    numeric: np.ndarray,
    date_start: int,
    date_stop: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, bool]:
    rows = _rows_for_date_range(panel, date_start, date_stop)
    ranks = np.full(len(rows), np.nan, dtype=np.float64)
    counts = np.full(len(rows), np.nan, dtype=np.float64)
    pct = np.full(len(rows), np.nan, dtype=np.float64)
    all_valid = True
    cursor = 0
    for date_id in range(date_start, date_stop):
        date_rows = panel.index.date_rows(date_id)
        length = len(date_rows)
        local_rows = np.arange(cursor, cursor + length, dtype=np.int64)
        date_values = numeric[date_rows]
        valid = ~np.isnan(date_values)
        if not bool(valid.all()):
            all_valid = False
        valid_local = local_rows[valid]
        if len(valid_local):
            order = np.argsort(numeric[date_rows[valid]], kind="stable")
            ranked_local = valid_local[order]
            count = len(valid_local)
            rank_values = np.arange(1, count + 1, dtype=np.int64)
            ranks[ranked_local] = rank_values
            counts[valid_local] = count
            pct[ranked_local] = rank_values / count
        cursor += length
    return rows, ranks, pct, counts, all_valid


def parallel_rank_columns(
    panel: PricePanel,
    values: np.ndarray,
    *,
    executor: Executor,
    workers: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    index = panel.index
    numeric = _numeric_array(values)
    ranges = _date_ranges(panel, workers)
    futures = [
        executor.submit(_rank_date_range, panel, numeric, start, stop)
        for start, stop in ranges
    ]
    results = [future.result() for future in futures]
    ranks_float = np.full(index.row_count, np.nan, dtype=np.float64)
    counts_float = np.full(index.row_count, np.nan, dtype=np.float64)
    pct = np.full(index.row_count, np.nan, dtype=np.float64)
    all_valid = True
    for rows, ranks, chunk_pct, counts, chunk_all_valid in results:
        ranks_float[rows] = ranks
        counts_float[rows] = counts
        pct[rows] = chunk_pct
        all_valid &= bool(chunk_all_valid)
    if all_valid:
        return ranks_float.astype(np.int64), pct, counts_float.astype(np.int64)
    return ranks_float, pct, counts_float


def _aggregate_date_range(
    panel: PricePanel,
    numeric: np.ndarray,
    date_start: int,
    date_stop: int,
    aggregation: str,
) -> tuple[np.ndarray, np.ndarray]:
    rows = _rows_for_date_range(panel, date_start, date_stop)
    dtype = np.int64 if aggregation == "count" else np.float64
    output = np.empty(len(rows), dtype=dtype)
    cursor = 0
    for date_id in range(date_start, date_stop):
        date_rows = panel.index.date_rows(date_id)
        length = len(date_rows)
        values = numeric[date_rows]
        valid = values[~np.isnan(values)]
        if aggregation not in {"mean", "sum", "median", "count", "min", "max", "std"}:
            raise StrategyError(f"unsupported market aggregation: {aggregation!r}")
        if not len(valid):
            value = 0.0 if aggregation == "sum" else 0 if aggregation == "count" else np.nan
        else:
            # Keep the parallel and sequential paths on the same Pandas
            # reduction contract.  In particular, numpy.std can differ by a
            # few ulps from groupby.transform("std"), which is enough to
            # change an exact financial digest at a threshold boundary.
            grouped = pd.Series(valid).groupby(
                np.zeros(len(valid), dtype=np.int8),
                sort=False,
            )
            value = grouped.transform(aggregation).iloc[0]
        output[cursor : cursor + length] = value
        cursor += length
    return rows, output


def parallel_aggregate_column(
    panel: PricePanel,
    values: np.ndarray,
    aggregation: str,
    *,
    executor: Executor,
    workers: int,
) -> np.ndarray:
    numeric = _numeric_array(values)
    ranges = _date_ranges(panel, workers)
    futures = [
        executor.submit(_aggregate_date_range, panel, numeric, start, stop, aggregation)
        for start, stop in ranges
    ]
    results = [future.result() for future in futures]
    output = np.empty(panel.row_count, dtype=results[0][1].dtype)
    for rows, chunk in results:
        output[rows] = chunk
    return output


def _transform_date_range(
    panel: PricePanel,
    values: np.ndarray,
    group_columns: Mapping[str, np.ndarray],
    exposure_columns: Mapping[str, np.ndarray],
    spec: CrossSectionTransformSpec,
    date_start: int,
    date_stop: int,
) -> tuple[np.ndarray, np.ndarray]:
    rows = _rows_for_date_range(panel, date_start, date_stop)
    local_values = pd.Series(np.asarray(values)[rows], dtype=np.float64)
    key_frame = pd.DataFrame(
        {
            "__date_id": panel.index.date_id_by_row[rows],
            **{name: np.asarray(column)[rows] for name, column in group_columns.items()},
        }
    )
    groupers = [key_frame["__date_id"], *[key_frame[name] for name in spec.group_by]]
    grouped = local_values.groupby(groupers, sort=False, dropna=False)
    if spec.method == "rank":
        transformed = grouped.rank(method="average", ascending=spec.ascending, na_option="keep")
    elif spec.method == "pct_rank":
        transformed = grouped.rank(
            method="average",
            ascending=spec.ascending,
            na_option="keep",
            pct=True,
        )
    elif spec.method == "winsorize":
        lower = grouped.transform(lambda item: item.quantile(spec.lower_quantile))
        upper = grouped.transform(lambda item: item.quantile(spec.upper_quantile))
        transformed = local_values.clip(lower=lower, upper=upper)
    elif spec.method in {"zscore", "winsorized_zscore"}:
        source = local_values
        if spec.method == "winsorized_zscore":
            lower = grouped.transform(lambda item: item.quantile(spec.lower_quantile))
            upper = grouped.transform(lambda item: item.quantile(spec.upper_quantile))
            source = local_values.clip(lower=lower, upper=upper)
            grouped = source.groupby(groupers, sort=False, dropna=False)
        mean = grouped.transform("mean")
        std = grouped.transform(lambda item: item.std(ddof=0))
        transformed = ((source - mean) / std.where(std.ne(0))).replace([np.inf, -np.inf], np.nan)
    elif spec.method == "neutralize":
        output = np.full(len(rows), np.nan, dtype=np.float64)
        groups = key_frame.groupby(["__date_id", *spec.group_by], sort=False, dropna=False).indices
        exposures_all = np.column_stack(
            [np.asarray(exposure_columns[name], dtype=np.float64)[rows] for name in spec.exposure_cols]
        )
        for positions in groups.values():
            pos = np.asarray(positions, dtype=np.int64)
            y = local_values.iloc[pos].to_numpy(dtype=np.float64, copy=False)
            x = exposures_all[pos]
            valid = np.isfinite(y) & np.isfinite(x).all(axis=1)
            if int(valid.sum()) <= x.shape[1] + 1:
                continue
            design = np.column_stack((np.ones(int(valid.sum()), dtype=float), x[valid]))
            coefficients, *_ = np.linalg.lstsq(design, y[valid], rcond=None)
            group_output = np.full(len(pos), np.nan, dtype=np.float64)
            group_output[valid] = y[valid] - design @ coefficients
            output[pos] = group_output
        return rows, output
    else:
        raise StrategyError(f"unsupported cross-section method: {spec.method!r}")
    return rows, transformed.to_numpy(dtype=np.float64, copy=False)


def parallel_cross_section_transform(
    panel: PricePanel,
    values: np.ndarray,
    view: PanelView,
    spec: CrossSectionTransformSpec,
    *,
    executor: Executor,
    workers: int,
) -> np.ndarray:
    ranges = _date_ranges(panel, workers)
    group_columns = {name: np.asarray(view.column(name)) for name in spec.group_by}
    exposure_columns = {name: np.asarray(view.column(name)) for name in spec.exposure_cols}
    futures = [
        executor.submit(
            _transform_date_range,
            panel,
            values,
            group_columns,
            exposure_columns,
            spec,
            date_start,
            date_stop,
        )
        for date_start, date_stop in ranges
    ]
    output = np.full(panel.row_count, np.nan, dtype=np.float64)
    for future in futures:
        rows, transformed = future.result()
        output[rows] = transformed
    return output


__all__ = [
    "parallel_aggregate_column",
    "parallel_cross_section_transform",
    "parallel_rank_columns",
]
