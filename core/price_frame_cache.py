"""Shared low-level helpers for price-frame cache implementations."""
from __future__ import annotations

from collections.abc import Iterable

import pandas as pd

from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError
from core.schema import PRICE_NORMALIZED_ATTR


def normalize_price_cache_code(value: object) -> str:
    return str(value or "").strip().upper()


def normalized_price_cache_codes(values: Iterable[object]) -> tuple[str, ...]:
    codes = {code for value in values for code in [normalize_price_cache_code(value)] if code}
    return tuple(sorted(codes, key=str.casefold))


def is_price_frame_normalized(df: pd.DataFrame) -> bool:
    return bool(df.attrs.get(PRICE_NORMALIZED_ATTR, False))


def mark_price_frame_normalized(df: pd.DataFrame) -> pd.DataFrame:
    df.attrs[PRICE_NORMALIZED_ATTR] = True
    return df


def parse_price_cache_trade_day(value: object) -> pd.Timestamp:
    return pd.to_datetime(value, format="%Y%m%d", errors="raise").normalize()


def coerce_price_cache_trade_dates(series: pd.Series) -> pd.Series:
    if pd.api.types.is_datetime64_any_dtype(series):
        return series.dt.normalize()
    return pd.to_datetime(series, errors="raise").dt.normalize()


def slice_price_frame_by_date(
    df: pd.DataFrame,
    *,
    stock_code: str,
    start_date: object,
    end_date: object,
) -> pd.DataFrame:
    if COL_TRADE_DATE not in df.columns:
        raise DataValidationError(f"{stock_code}: price_cache 缺少 trade_date 列。")
    start_ts = parse_price_cache_trade_day(start_date)
    end_ts = parse_price_cache_trade_day(end_date)
    trade_dates = coerce_price_cache_trade_dates(df[COL_TRADE_DATE])
    mask = (trade_dates >= start_ts) & (trade_dates <= end_ts)
    return df.loc[mask].reset_index(drop=True)


__all__ = [
    "coerce_price_cache_trade_dates",
    "is_price_frame_normalized",
    "mark_price_frame_normalized",
    "normalize_price_cache_code",
    "normalized_price_cache_codes",
    "parse_price_cache_trade_day",
    "slice_price_frame_by_date",
]
