from __future__ import annotations

import pandas as pd


def normalize_trade_date(df: pd.DataFrame, col: str = "trade_date") -> pd.DataFrame:
    """
    统一规范化 trade_date 列为日期（去除时间），并断言无 NaT / 重复。
    """
    if col not in df.columns:
        return df
    out = df.copy()
    out[col] = pd.to_datetime(out[col], errors="raise")
    out[col] = out[col].dt.normalize()
    if out[col].isna().any():
        bad = out.loc[out[col].isna(), [col]].head(5).to_dict(orient="records")
        raise ValueError(f"{col} 规范化后存在 NaT：{bad}")
    if out[col].duplicated().any():
        dup = out.loc[out[col].duplicated(), col].unique()[:5]
        raise ValueError(f"{col} 存在重复：{dup}")
    return out


def assert_sorted_unique_index(df: pd.DataFrame, name: str = "trade_date") -> None:
    """
    断言索引已按升序排序且无重复。
    """
    if not df.index.is_monotonic_increasing:
        raise AssertionError(f"{name} 索引未排序：{df.index[:3]} ... {df.index[-3:]}")
    if df.index.has_duplicates:
        dup = df.index[df.index.duplicated()].unique()[:5]
        raise AssertionError(f"{name} 索引存在重复：{dup}")
