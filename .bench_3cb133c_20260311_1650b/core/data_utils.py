from __future__ import annotations

import pandas as pd

from core.invariants import ensure_trade_date_normalized
from core.constants import COL_TRADE_DATE


def normalize_trade_date(df: pd.DataFrame, col: str = COL_TRADE_DATE) -> pd.DataFrame:
    """
    统一规范化 trade_date 列为日期（去除时间），并断言无 NaT / 重复。
    """
    if col not in df.columns:
        return df
    return ensure_trade_date_normalized(df, col=col, require_unique=True)


def assert_sorted_unique_index(df: pd.DataFrame, name: str = "trade_date") -> None:
    """
    断言索引已按升序排序且无重复。
    """
    if not df.index.is_monotonic_increasing:
        raise AssertionError(f"{name} 索引未排序：{df.index[:3]} ... {df.index[-3:]}")
    if df.index.has_duplicates:
        dup = df.index[df.index.duplicated()].unique()[:5]
        raise AssertionError(f"{name} 索引存在重复：{dup}")
