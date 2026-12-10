from __future__ import annotations

import math
from typing import Any, Sequence

import pandas as pd

from core.constants import COL_TRADE_DATE, VALID_DIRECTIONS
from core.frames.invariants import ensure_trade_date_normalized

# ---------------------------------------------------------------------------
# DataFrame-level normalizers
# ---------------------------------------------------------------------------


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
