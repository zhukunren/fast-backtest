"""Shared numerical execution for serial and date-partitioned cross-sections."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError
from core.numerics.array_ops import group_offsets, rank_values
from quant_runtime.cross_section.kernels import least_squares_coefficients
from strategies.cross_section_contract import CrossSectionSpec
from strategies.cross_section_policy import category_valid, cross_section_sample_mask


def _group_keys(date_ids: np.ndarray, columns: Mapping[str, np.ndarray]) -> pd.DataFrame:
    return pd.DataFrame({"__date_id": date_ids, **columns})


def neutralize_groups(
    values: np.ndarray,
    date_ids: np.ndarray,
    group_columns: Mapping[str, np.ndarray],
    exposure_columns: Mapping[str, np.ndarray],
    weights: np.ndarray | None,
    spec: CrossSectionSpec,
    *,
    categorical_columns: Mapping[str, np.ndarray] | None = None,
    groups: Mapping | None = None,
) -> np.ndarray:
    """Fit each complete date/group, retaining the established OLS defaults."""
    output = np.full(len(values), np.nan, dtype=np.float64)
    if groups is None:
        key_frame = _group_keys(date_ids, group_columns)
        groups = key_frame.groupby(["__date_id", *spec.group_by], sort=False, dropna=False).indices
    categories = categorical_columns or {}
    for positions in groups.values():
        pos = np.asarray(positions, dtype=np.int64)
        y = values[pos]
        x = (
            np.column_stack([exposure_columns[name][pos] for name in spec.exposure_cols])
            if spec.exposure_cols
            else np.empty((len(pos), 0), dtype=float)
        )
        valid = np.isfinite(y) & np.isfinite(x).all(axis=1)
        if weights is not None:
            valid &= np.isfinite(weights[pos]) & (weights[pos] > 0)
        for name in spec.categorical_exposure_cols:
            valid &= category_valid(categories[name][pos])
        x_valid = x[valid]
        coding = []
        for index, name in enumerate(spec.categorical_exposure_cols):
            labels = categories[name][pos][valid]
            levels = sorted(
                set(labels.tolist()), key=lambda value: (type(value).__name__, str(value).casefold(), str(value))
            )
            start = 1 if spec.fit_intercept or index > 0 else 0
            coding.append((labels, levels[start:]))
        columns = x_valid.shape[1] + sum(len(levels) for _, levels in coding) + int(spec.fit_intercept)
        minimum = columns + 1 if spec.min_samples is None else max(spec.min_samples, columns)
        if int(valid.sum()) < minimum:
            continue
        encoded = [(labels == level).astype(float) for labels, levels in coding for level in levels]
        if encoded:
            x_valid = np.column_stack((x_valid, *encoded))
        design = np.column_stack((np.ones(int(valid.sum()), dtype=float), x_valid)) if spec.fit_intercept else x_valid
        if spec.rank_deficiency != "allow" and np.linalg.matrix_rank(design) < design.shape[1]:
            if spec.rank_deficiency == "error":
                raise DataValidationError(f"neutralize {spec.output_col!r}: rank-deficient exposure design")
            continue
        coefficients = least_squares_coefficients(design, y[valid], None if weights is None else weights[pos][valid])
        output[pos[valid]] = y[valid] - design @ coefficients
    return output


def _clip_group_quantiles(source: pd.Series, groups, lower: float, upper: float) -> pd.Series:
    """Compute both linear bounds from one sample per group."""
    lows = np.full(len(source), np.nan)
    highs = np.full(len(source), np.nan)
    for rows in groups:
        low, high = source.iloc[rows].quantile([lower, upper]).to_numpy()
        lows[rows], highs[rows] = low, high
    return source.clip(lower=lows, upper=highs)


def _normalize_groups(source: pd.Series, grouped, groupers, date_ids: np.ndarray, spec: CrossSectionSpec) -> pd.Series:
    if spec.method != "zscore":
        source = _clip_group_quantiles(source, grouped.indices.values(), spec.lower_quantile, spec.upper_quantile)
        if spec.method == "winsorize":
            return source
        grouped = source.groupby(groupers, sort=False, dropna=False)
    if spec.method == "zscore" and not spec.group_by and source.dtype == np.dtype(np.float64):
        # Keep Series.std's per-date reduction order.
        by_date = grouped.agg(lambda group: group.std(ddof=spec.ddof))
        std = pd.Series(by_date.reindex(date_ids).to_numpy(), index=source.index, copy=False)
    else:
        std = grouped.transform(lambda group: group.std(ddof=spec.ddof))
    return ((source - grouped.transform("mean")) / std.where(std.ne(0))).replace([np.inf, -np.inf], np.nan)


def _date_group_rows(row_space, panel):
    if hasattr(row_space, "rows_by_date"):
        indices, offsets = row_space.rows_by_date, row_space.date_offsets
    else:
        dates = panel.date_id_by_row
        if np.any(dates[1:] < dates[:-1]):
            raise DataValidationError("date partition must contain contiguous complete dates")
        indices = np.arange(panel.row_count, dtype=np.int64)
        offsets = group_offsets(dates)
    return (indices[start:stop] for start, stop in zip(offsets[:-1], offsets[1:], strict=True))


def calculate_cross_section(
    spec: CrossSectionSpec, columns: Mapping[str, np.ndarray], row_space
) -> dict[str, np.ndarray]:
    from quant_runtime.features.kernels import ArrayPanelView

    panel = ArrayPanelView(columns, row_space)
    numeric_names = (spec.source_col, *spec.exposure_cols)
    valid = cross_section_sample_mask(
        panel,
        columns=numeric_names if spec.method == "neutralize" else (spec.source_col,),
        sample=spec.sample,
        group_by=spec.group_by,
        categorical_columns=spec.categorical_exposure_cols,
        positive_columns=(spec.weight_col,) if spec.weight_col else (),
    )
    population = (
        cross_section_sample_mask(panel, sample=spec.sample, group_by=spec.group_by)
        if spec.denominator == "population"
        else valid
    )
    values = columns[spec.source_col]
    numeric = (
        None if values.dtype == np.dtype(np.float64) else pd.to_numeric(pd.Series(values, copy=False), errors="coerce")
    )
    group_columns = {name: columns[name] for name in spec.group_by}
    group_keys = ["__date_id", *spec.group_by]
    if spec.method == "rank":
        if spec.group_by:
            keys = _group_keys(panel.date_id_by_row, group_columns)
            groups = keys.groupby(group_keys, sort=False, dropna=False).indices.values()
        else:
            groups = _date_group_rows(row_space, panel)
        ranked_values = values if numeric is None else numeric.to_numpy(dtype=float, na_value=np.nan)
        return _rank_groups(ranked_values, valid, population, groups, spec)
    keys = _group_keys(panel.date_id_by_row, group_columns)
    groupers = [keys[name] for name in group_keys]
    source = (pd.Series(values, copy=False) if numeric is None else numeric).where(valid)
    grouped = source.groupby(groupers, sort=False, dropna=False)
    count = grouped.transform("count") if spec.min_samples or spec.denominator == "population" else None
    if spec.method in {"winsorize", "winsorized_zscore", "zscore"}:
        transformed = _normalize_groups(source, grouped, groupers, panel.date_id_by_row, spec)
    elif spec.method == "neutralize":
        return {
            spec.output_col: neutralize_groups(
                source.to_numpy(dtype=float, na_value=np.nan),
                panel.date_id_by_row,
                group_columns,
                {
                    name: pd.to_numeric(pd.Series(columns[name]), errors="coerce").to_numpy(
                        dtype=float, na_value=np.nan
                    )
                    for name in spec.exposure_cols
                },
                pd.to_numeric(pd.Series(columns[spec.weight_col]), errors="coerce").to_numpy(
                    dtype=float, na_value=np.nan
                )
                if spec.weight_col
                else None,
                spec,
                categorical_columns={name: columns[name] for name in spec.categorical_exposure_cols},
                groups=keys.groupby(group_keys, sort=False, dropna=False).indices,
            )
        }
    elif spec.method in {"mean", "sum", "median", "count", "min", "max", "std"}:
        if spec.weight_col:
            weights = pd.to_numeric(pd.Series(columns[spec.weight_col]), errors="coerce").where(valid)
            weighted = (source * weights).groupby(groupers, sort=False, dropna=False).transform("sum")
            if spec.method == "sum":
                transformed = weighted
            else:
                total = weights.groupby(groupers, sort=False, dropna=False).transform("sum")
                transformed = weighted / total.where(total > 0)
        elif spec.method == "mean" and spec.denominator == "population":
            total = pd.Series(population, dtype=int).groupby(groupers, sort=False, dropna=False).transform("sum")
            transformed = grouped.transform("sum") / total.where(total > 0)
            transformed = transformed.where(count > 0)
        elif spec.method == "std":
            transformed = grouped.transform("std", ddof=spec.ddof)
        else:
            transformed = grouped.transform(spec.method)
    else:
        raise DataValidationError(f"unsupported cross-section operation: {spec.method}")
    if spec.min_samples:
        transformed = transformed.where(count >= spec.min_samples)
    if spec.sample.group_missing != "keep":
        for name in spec.group_by:
            transformed = transformed.where(category_valid(columns[name]))
    return {spec.output_col: transformed.to_numpy(dtype=float, copy=False)}


def _rank_groups(values, valid, population, groups, spec):
    result = {name: np.full(len(values), np.nan, dtype=float) for name in spec.output_names}
    for rows in groups:
        valid_rows = rows[valid[rows]]
        count = len(valid_rows)
        if count == 0 or (spec.min_samples is not None and count < spec.min_samples):
            continue
        if spec.count_col:
            result[spec.count_col][valid_rows] = count
        if spec.output_col or spec.pct_col:
            order, ranks = rank_values(values[valid_rows], ascending=spec.ascending, method=spec.rank_method)
            ranked_rows = valid_rows[order]
            if spec.output_col:
                result[spec.output_col][ranked_rows] = ranks
            if spec.pct_col:
                denominator = count if spec.denominator == "valid" else int(np.count_nonzero(population[rows]))
                result[spec.pct_col][ranked_rows] = ranks / denominator if denominator else np.nan
    return result
