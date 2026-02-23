from __future__ import annotations

from typing import Iterable, Sequence

import pandas as pd

from core.invariants import ensure_trade_date_normalized
from core.constants import COL_TRADE_DATE, COL_STOCK_CODE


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


def dedup_by_trade_date(
    df: pd.DataFrame,
    *,
    date_col: str = COL_TRADE_DATE,
    keep: str = "last",
    sort_cols: Sequence[str] | None = None,
    sort_asc: Sequence[bool] | None = None,
    presorted: bool = False,
    assume_normalized: bool = False,
) -> pd.DataFrame:
    """按 trade_date 去重（默认保留最后一条）。"""
    if presorted:
        out = df if assume_normalized else ensure_trade_date_normalized(df, col=date_col)
    else:
        out = normalize_and_sort_df(df, date_col=date_col, sort_cols=sort_cols, sort_asc=sort_asc)
    out = out.drop_duplicates(subset=[date_col], keep=keep)
    return out.reset_index(drop=True)


def dedup_by_date_code(
    df: pd.DataFrame,
    *,
    date_col: str = COL_TRADE_DATE,
    code_col: str = COL_STOCK_CODE,
    keep: str = "first",
    sort_cols: Sequence[str] | None = None,
    sort_asc: Sequence[bool] | None = None,
    presorted: bool = False,
    assume_normalized: bool = False,
) -> pd.DataFrame:
    """按 trade_date + stock_code 去重（默认保留第一条）。"""
    if sort_cols is None:
        sort_cols = [date_col, code_col]
        sort_asc = [True, True]
    if presorted:
        out = df if assume_normalized else ensure_trade_date_normalized(df, col=date_col)
    else:
        out = normalize_and_sort_df(df, date_col=date_col, sort_cols=sort_cols, sort_asc=sort_asc)
    out = out.drop_duplicates(subset=[date_col, code_col], keep=keep)
    return out.reset_index(drop=True)
