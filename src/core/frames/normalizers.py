from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
import pandas as pd

from core.constants import COL_TRADE_DATE, VALID_DIRECTIONS
from core.exceptions import DataValidationError
from core.frames.invariants import ensure_trade_date_normalized

# ---------------------------------------------------------------------------
# DataFrame-level normalizers
# ---------------------------------------------------------------------------


def parse_local_calendar_dates(values: pd.Series) -> pd.Series:
    """Read compact dates and normalize aware timestamps in the A-share calendar."""
    if isinstance(values.dtype, pd.DatetimeTZDtype):
        return values.dt.tz_convert("Asia/Shanghai").dt.tz_localize(None).dt.normalize()
    if pd.api.types.is_datetime64_any_dtype(values.dtype):
        return values.dt.normalize()

    # CSV inference can turn YYYYMMDD into a float when the column has blank rows.
    text = values.astype("string").str.strip().str.replace(r"^(\d{8})\.0+$", r"\1", regex=True)

    def local_date(value: str):
        if value.isdecimal() and len(value) != 8:
            return pd.NaT
        try:
            stamp = pd.Timestamp(value)
            if pd.isna(stamp):
                return pd.NaT
            if stamp.tzinfo is not None:
                stamp = stamp.tz_convert("Asia/Shanghai").tz_localize(None)
            return stamp.normalize().as_unit("ns")
        except (TypeError, ValueError, OverflowError):
            return pd.NaT

    by_value = {value: local_date(value) for value in text.dropna().unique()}
    return pd.to_datetime(text.map(by_value), errors="coerce")


def adjust_price_columns(out: pd.DataFrame, factors: np.ndarray) -> None:
    """Apply already-validated, row-aligned factors to the available quote columns."""
    for name in ("open", "high", "low", "close", "pre_close", "change", "up_limit", "down_limit"):
        if name not in out.columns:
            continue
        values = pd.to_numeric(out[name], errors="coerce").to_numpy(dtype=np.float64, na_value=np.nan)
        with np.errstate(over="ignore", invalid="ignore"):
            adjusted = values * factors
        if bool(np.any(np.isfinite(values) & (~np.isfinite(adjusted) | ((values > 0) & (adjusted <= 0))))):
            raise DataValidationError(f"复权行情 {name} 乘以 adj_factor 后溢出或下溢")
        out[name] = adjusted


def normalize_and_sort_df(
    df: pd.DataFrame,
    *,
    date_col: str = COL_TRADE_DATE,
    sort_cols: Sequence[str] | None = None,
    sort_asc: Sequence[bool] | None = None,
) -> pd.DataFrame:
    """统一规范化 + 稳定排序。"""
    out = ensure_trade_date_normalized(df.copy(), col=date_col)
    if sort_cols is None:
        sort_cols = [date_col]
    if sort_asc is None:
        sort_asc = [True] * len(sort_cols)
    out = out.sort_values(list(sort_cols), ascending=list(sort_asc), kind="mergesort")
    return out.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Value-level normalizers & predicates  (originally core/validators.py)
# ---------------------------------------------------------------------------


def normalize_direction_series(series: pd.Series) -> pd.Series:
    """批量标准化 direction 列为小写字符串（不做严格校验）。"""
    if series.dtype == object and not series.hasnans and set(series.unique()).issubset(VALID_DIRECTIONS):
        return series
    return series.fillna("").astype(str).str.strip().str.lower()


def is_empty_value(value: Any) -> bool:
    """统一空值判定：None / NaN / 空字符串。"""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    try:
        if pd.isna(value):
            return True
    except Exception:
        pass
    try:
        if isinstance(value, float) and math.isnan(value):
            return True
    except Exception:
        pass
    return False
