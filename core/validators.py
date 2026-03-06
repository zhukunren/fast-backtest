from __future__ import annotations

from typing import Iterable, Any
import math

import pandas as pd

from core.exceptions import DataValidationError

from core.constants import (
    DIRECTION_BUY,
    DIRECTION_SELL,
    DIRECTION_NONE,
    VALID_DIRECTIONS,
)


def normalize_direction(value: Any, *, strict: bool = False) -> str:
    """
    统一 direction 取值：
    - None/NaN/NaT => ""
    - 其他 => lower/strip 后仅允许 buy/sell/""
    """
    if value is None:
        return DIRECTION_NONE

    try:
        if pd.isna(value):
            return DIRECTION_NONE
    except Exception:
        pass

    try:
        if isinstance(value, float) and math.isnan(value):
            return DIRECTION_NONE
    except Exception:
        pass

    s = str(value).strip().lower()
    if s in VALID_DIRECTIONS:
        return s
    if strict:
        raise DataValidationError(f"direction invalid: {value!r}")
    return DIRECTION_NONE


def normalize_direction_series(series: pd.Series) -> pd.Series:
    """批量标准化 direction 列为小写字符串（不做严格校验）。"""
    return series.fillna("").astype(str).str.strip().str.lower()


def is_buy_signal(value: Any) -> bool:
    return normalize_direction(value) == DIRECTION_BUY


def is_sell_signal(value: Any) -> bool:
    return normalize_direction(value) == DIRECTION_SELL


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


def has_nans(df: pd.DataFrame, cols: Iterable[str] | None = None) -> bool:
    """统一 NaN 检测（可选指定列）。"""
    if df is None or df.empty:
        return False
    if cols:
        return df.loc[:, list(cols)].isna().any().any()
    return df.isna().any().any()
