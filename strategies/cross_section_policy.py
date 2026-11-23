"""Explicit sample semantics shared by declared and custom cross-sections."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError


@dataclass(frozen=True, slots=True)
class CrossSectionSampleSpec:
    population: str = "eligible"
    mask_col: str = ""
    missing: str = "drop"
    finite_only: bool = True
    group_missing: str = "drop"

    def __post_init__(self) -> None:
        if self.population not in {"eligible", "panel"}:
            raise ValueError("cross-section population must be eligible or panel")
        if self.missing not in {"drop", "error"}:
            raise ValueError("cross-section missing must be drop or error")
        if self.group_missing not in {"keep", "drop", "error"}:
            raise ValueError("cross-section group_missing must be keep, drop or error")
        if not isinstance(self.finite_only, bool) or not isinstance(self.mask_col, str):
            raise ValueError("cross-section finite_only must be bool and mask_col must be string")

    @classmethod
    def from_value(cls, value: object = None) -> CrossSectionSampleSpec:
        if isinstance(value, cls):
            return value
        if value is None:
            return cls()
        if not isinstance(value, Mapping):
            raise ValueError("cross-section sample must be a mapping")
        unknown = set(value) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"unknown cross-section sample fields: {sorted(unknown, key=str.casefold)}")
        return cls(**dict(value))

    def to_dict(self) -> dict:
        return asdict(self)


def cross_section_groups(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    values = value.split(",") if isinstance(value, str) else value
    if not isinstance(values, (list, tuple)) or any(not isinstance(name, str) or not name.strip() for name in values):
        raise ValueError("cross-section group_by must contain column names")
    result = tuple(dict.fromkeys(name.strip() for name in values))
    if set(result) & {"trade_date", "stock_code"}:
        raise ValueError("cross-section group_by must not contain implicit date or stock keys")
    return result


def category_valid(values: np.ndarray) -> np.ndarray:
    series = pd.Series(values, copy=False)
    valid = series.notna().to_numpy()
    if pd.api.types.is_numeric_dtype(series):
        valid &= np.isfinite(series.to_numpy(dtype=float, na_value=np.nan))
    else:
        valid &= series.astype(str).str.strip().ne("").to_numpy()
    return valid


def cross_section_sample_mask(
    panel,
    *,
    columns: Sequence[str] = (),
    sample: CrossSectionSampleSpec | Mapping | None = None,
    group_by: Sequence[str] = (),
    categorical_columns: Sequence[str] = (),
    positive_columns: Sequence[str] = (),
) -> np.ndarray:
    """Return a read-only mask; callers keep all original rows in their outputs."""
    policy = CrossSectionSampleSpec.from_value(sample)
    mask = np.ones(panel.row_count, dtype=bool)
    if policy.population == "eligible" and panel.universe_eligible is not None:
        mask &= np.asarray(panel.universe_eligible, dtype=bool)
    if policy.mask_col:
        selected = np.asarray(panel.column(policy.mask_col))
        if selected.dtype != np.dtype(bool) or selected.shape != mask.shape:
            raise DataValidationError("cross-section mask_col must contain aligned non-null booleans")
        mask &= selected
    for name in group_by:
        valid = category_valid(panel.column(name))
        if policy.group_missing == "error" and np.any(mask & ~valid):
            raise DataValidationError(f"missing cross-section group: {name}")
        if policy.group_missing == "drop":
            mask &= valid
    valid = np.ones(panel.row_count, dtype=bool)
    for name in columns:
        values = np.asarray(panel.column(name))
        if values.dtype != np.dtype(np.float64):
            values = pd.to_numeric(pd.Series(values, copy=False), errors="coerce").to_numpy(
                dtype=float, na_value=np.nan
            )
        valid &= np.isfinite(values) if policy.finite_only else ~np.isnan(values)
    for name in categorical_columns:
        valid &= category_valid(panel.column(name))
    for name in positive_columns:
        values = pd.to_numeric(pd.Series(panel.column(name), copy=False), errors="coerce").to_numpy(
            dtype=float, na_value=np.nan
        )
        valid &= np.isfinite(values) & (values > 0)
    if policy.missing == "error" and np.any(mask & ~valid):
        raise DataValidationError("missing or invalid values inside the declared cross-section sample")
    mask &= valid
    mask.setflags(write=False)
    return mask


def validate_rank_policy(method: str, denominator: str) -> None:
    if method not in {"ordinal", "average", "min", "max", "dense"}:
        raise ValueError("rank_method must be ordinal, average, min, max or dense")
    if denominator not in {"valid", "population"}:
        raise ValueError("pct_denominator must be valid or population")
