"""Canonical strategy-facing signal and price-frame guardrails."""

from __future__ import annotations

import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.contracts.signal_intent import coerce_signal_bool_array, finalize_signals
from core.frames.utils import normalize_columns, parse_trade_date, validate_no_duplicate_dates

from .validation import validate_sort_spec_columns

_NUMERIC_COLS = ("open", "high", "low", "close", "volume")


def preprocess_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize and validate one single-stock daily price frame."""
    out = df
    cols = out.columns
    cols_str = cols.astype(str)
    cols_lower = cols_str.str.lower()
    if not cols_lower.equals(cols_str) or "ts_code" in cols or ("vol" in cols and "volume" not in cols):
        out = normalize_columns(out.copy())

    if COL_TRADE_DATE in out.columns and pd.api.types.is_datetime64_any_dtype(out[COL_TRADE_DATE]):
        trade_dates = out[COL_TRADE_DATE]
        if trade_dates.isna().any():
            bad = out.loc[trade_dates.isna()].head(5).to_dict(orient="records")
            raise ValueError(f"{COL_TRADE_DATE} has invalid dates: {bad}")
    else:
        if out is df:
            out = out.copy()
        out = parse_trade_date(out)
        trade_dates = out[COL_TRADE_DATE]

    if not trade_dates.is_monotonic_increasing:
        out = out.sort_values(by=COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    elif not isinstance(out.index, pd.RangeIndex):
        out = out.reset_index(drop=True)

    validate_no_duplicate_dates(out)

    missing = [column for column in (*_NUMERIC_COLS, COL_STOCK_CODE) if column not in out.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")

    for column in _NUMERIC_COLS:
        series = out[column]
        if not pd.api.types.is_numeric_dtype(series):
            if out is df:
                out = out.copy()
            out[column] = pd.to_numeric(series, errors="raise")
            series = out[column]
        if series.isna().any():
            bad = out.loc[series.isna(), [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
            raise ValueError(f"{column} contains NaN: {bad}")

    code_series = out[COL_STOCK_CODE]
    if code_series.isna().any():
        bad = out.loc[code_series.isna(), [COL_TRADE_DATE, COL_STOCK_CODE]].head(5)
        raise ValueError(f"stock_code contains empty values: {bad.to_dict(orient='records')}")
    empty_codes = code_series.astype(str).str.strip().eq("")
    if empty_codes.any():
        bad = out.loc[empty_codes, [COL_TRADE_DATE, COL_STOCK_CODE]].head(5)
        raise ValueError(f"stock_code contains empty values: {bad.to_dict(orient='records')}")

    return out


def apply_guardrails(
    df: pd.DataFrame, buy_cond: pd.Series, sell_cond: pd.Series, sort_spec
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """
    公共信号校验
    - 严格校验并返回标准 RAW 信号掩码
    - 校验 sort_spec 所需列存在，且买入候选值为非布尔的有限实数

    涨跌停、停牌、无量和 next-bar 可成交性由回测引擎统一处理。
    """
    buy_raw = pd.Series(
        coerce_signal_bool_array(buy_cond, column_name="buy_cond", expected_index=df.index),
        index=df.index,
        dtype=bool,
        copy=False,
    )
    sell_raw = pd.Series(
        coerce_signal_bool_array(sell_cond, column_name="sell_cond", expected_index=df.index),
        index=df.index,
        dtype=bool,
        copy=False,
    )
    validate_sort_spec_columns(df, sort_spec, candidate_mask=buy_raw)
    return buy_raw, sell_raw, df


__all__ = [
    "apply_guardrails",
    "coerce_signal_bool_array",
    "finalize_signals",
    "preprocess_ohlcv",
    "validate_sort_spec_columns",
]
