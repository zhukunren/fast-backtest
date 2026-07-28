"""Invariant-preserving cross-sectional transforms for daily panels."""
from __future__ import annotations

from collections.abc import Iterable, Mapping

import numpy as np
import pandas as pd

from core.invariants import assert_price_frame_preserved, capture_price_frame_invariants

from .advanced import CrossSectionTransformSpec
from .authoring.fields import is_reserved_field


def _coerce_specs(
    specs: Iterable[CrossSectionTransformSpec | Mapping[str, object]],
) -> tuple[CrossSectionTransformSpec, ...]:
    return tuple(
        CrossSectionTransformSpec.from_value(
            item.to_dict() if isinstance(item, CrossSectionTransformSpec) else item,
            index=index,
        )
        for index, item in enumerate(specs)
    )


def _grouped_series(
    frame: pd.DataFrame,
    values: pd.Series,
    group_columns: tuple[str, ...],
):
    keys = [frame[name] for name in ("trade_date", *group_columns)]
    return values.groupby(keys, sort=False, dropna=False)


def _zscore(
    frame: pd.DataFrame,
    values: pd.Series,
    group_columns: tuple[str, ...],
) -> pd.Series:
    grouped = _grouped_series(frame, values, group_columns)
    mean = grouped.transform("mean")
    std = grouped.transform(lambda item: item.std(ddof=0))
    return ((values - mean) / std.where(std.ne(0))).replace([np.inf, -np.inf], np.nan)


def _winsorize(
    frame: pd.DataFrame,
    values: pd.Series,
    spec: CrossSectionTransformSpec,
) -> pd.Series:
    grouped = _grouped_series(frame, values, spec.group_by)
    lower = grouped.transform(lambda item: item.quantile(spec.lower_quantile))
    upper = grouped.transform(lambda item: item.quantile(spec.upper_quantile))
    return values.clip(lower=lower, upper=upper)


def _neutralize(
    frame: pd.DataFrame,
    values: pd.Series,
    spec: CrossSectionTransformSpec,
) -> pd.Series:
    if not spec.exposure_cols:
        raise ValueError("neutralize requires at least one exposure_col")
    output = np.full(len(frame), np.nan, dtype=float)
    group_names = ["trade_date", *spec.group_by]
    groups = frame.groupby(group_names, sort=False, dropna=False).indices
    for positions in groups.values():
        pos = np.asarray(positions, dtype=int)
        y = values.iloc[pos].to_numpy(dtype=float, copy=False)
        exposures = frame.iloc[pos].loc[:, list(spec.exposure_cols)].apply(
            pd.to_numeric,
            errors="coerce",
        )
        x = exposures.to_numpy(dtype=float, copy=False)
        valid = np.isfinite(y) & np.isfinite(x).all(axis=1)
        if int(valid.sum()) <= x.shape[1] + 1:
            continue
        design = np.column_stack((np.ones(int(valid.sum()), dtype=float), x[valid]))
        coefficients, *_ = np.linalg.lstsq(design, y[valid], rcond=None)
        group_output = np.full(len(pos), np.nan, dtype=float)
        group_output[valid] = y[valid] - design @ coefficients
        output[pos] = group_output
    return pd.Series(output, index=frame.index)


def apply_cross_section_transforms(
    panel: pd.DataFrame,
    specs: Iterable[CrossSectionTransformSpec | Mapping[str, object]],
) -> pd.DataFrame:
    """Apply declared transforms without changing engine-owned panel rows."""
    parsed = _coerce_specs(specs)
    if not parsed:
        return panel
    expected = capture_price_frame_invariants(panel, error_cls=ValueError)
    if panel.duplicated(subset=["trade_date", "stock_code"], keep=False).any():
        raise ValueError("cross-section panel requires unique trade_date+stock_code rows")
    work = panel.copy()
    output_names: set[str] = set()
    for spec in parsed:
        required = {"trade_date", spec.source_col, *spec.group_by, *spec.exposure_cols}
        missing = sorted(required - set(work.columns), key=str.casefold)
        if missing:
            raise ValueError(f"cross-section transform is missing columns: {missing}")
        if spec.output_col in work.columns or spec.output_col in output_names:
            raise ValueError(f"cross-section output column already exists: {spec.output_col}")
        if is_reserved_field(spec.output_col):
            raise ValueError(f"cross-section output column is framework-owned: {spec.output_col}")
        values = pd.to_numeric(work[spec.source_col], errors="coerce")
        if spec.method == "rank":
            transformed = _grouped_series(work, values, spec.group_by).rank(
                method="average",
                ascending=spec.ascending,
                na_option="keep",
            )
        elif spec.method == "pct_rank":
            transformed = _grouped_series(work, values, spec.group_by).rank(
                method="average",
                ascending=spec.ascending,
                na_option="keep",
                pct=True,
            )
        elif spec.method == "winsorize":
            transformed = _winsorize(work, values, spec)
        elif spec.method == "zscore":
            transformed = _zscore(work, values, spec.group_by)
        elif spec.method == "winsorized_zscore":
            transformed = _zscore(work, _winsorize(work, values, spec), spec.group_by)
        elif spec.method == "neutralize":
            transformed = _neutralize(work, values, spec)
        else:
            raise ValueError(f"unsupported cross-section method: {spec.method!r}")
        work[spec.output_col] = transformed.to_numpy(copy=False)
        output_names.add(spec.output_col)
    assert_price_frame_preserved(
        expected,
        work,
        source="apply_cross_section_transforms",
        error_cls=ValueError,
    )
    return work


__all__ = ["apply_cross_section_transforms"]
