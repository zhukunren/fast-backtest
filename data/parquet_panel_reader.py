"""Low-level Parquet panel decoding helpers.

The hot snapshot store uses this module for cold loads.  It intentionally has
no dependency on :mod:`data.market_panel`, whose public facade may dispatch
back to the hot store.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from core.exceptions import DataValidationError
from .incomplete_ohlcv import (
    DEFAULT_INCOMPLETE_OHLCV_POLICY,
    configured_incomplete_ohlcv_policy,
    normalize_incomplete_ohlcv_policy,
)
from .panel_contract import PARQUET_FILTERED_ATTR as _PARQUET_FILTERED_ATTR
from .trade_calendar import _parse_date_yyyymmdd_or_iso


def panel_incomplete_ohlcv_policy_from_env(
    default: str = DEFAULT_INCOMPLETE_OHLCV_POLICY,
    cfg=None,
) -> str:
    panel = getattr(cfg, "panel", None) if cfg is not None else None
    if panel is not None and hasattr(panel, "incomplete_ohlcv_policy"):
        return configured_incomplete_ohlcv_policy(cfg)
    raw = str(os.environ.get("PRICE_PANEL_INCOMPLETE_OHLCV_POLICY") or default).strip()
    try:
        return normalize_incomplete_ohlcv_policy(raw)
    except ValueError as exc:
        raise DataValidationError(str(exc)) from exc


def _read_parquet_with_pyarrow_dataset(
    *,
    panel_path: Path,
    columns: list[str],
    stock_codes: list[str],
    start_date: Optional[str],
    end_date: Optional[str],
) -> pd.DataFrame:
    import pyarrow as pa
    import pyarrow.dataset as ds

    dataset = ds.dataset(str(panel_path), format="parquet", partitioning="hive")
    schema_names = set(dataset.schema.names)
    requested = _resolve_pyarrow_requested_columns(columns, schema_names=schema_names)
    filter_expr, filter_complete = _build_pyarrow_dataset_filter(
        dataset=dataset,
        schema_names=schema_names,
        stock_codes=stock_codes,
        start_date=start_date,
        end_date=end_date,
        pa=pa,
        ds=ds,
    )

    table = dataset.to_table(columns=requested, filter=filter_expr)
    if table.num_rows == 0:
        return pd.DataFrame(columns=columns)
    frame = table.to_pandas()
    # The dataset scanner already applied the complete stock/date predicate.
    # Keep a private marker so the caller does not scan and allocate the same
    # million-row boolean masks a second time.
    if filter_complete:
        frame.attrs[_PARQUET_FILTERED_ATTR] = True
    return frame


def _resolve_pyarrow_requested_columns(columns: list[str], *, schema_names: set[str]) -> list[str]:
    requested = [col for col in columns if col in schema_names]
    if len(requested) == len(columns):
        return requested
    if "volume" not in columns or "vol" not in schema_names:
        missing = sorted(set(columns) - schema_names, key=str.casefold)
        raise DataValidationError(f"Parquet panel 缺少请求列: {missing}")
    return ["vol" if col == "volume" and col not in schema_names else col for col in columns]


def _build_pyarrow_dataset_filter(
    *,
    dataset: Any,
    schema_names: set[str],
    stock_codes: list[str],
    start_date: Optional[str],
    end_date: Optional[str],
    pa: Any,
    ds: Any,
) -> tuple[Any, bool]:
    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    filters = _pyarrow_year_filters(schema_names, start_ts=start_ts, end_ts=end_ts, ds=ds)
    date_filters = _pyarrow_trade_date_filters(
        dataset,
        schema_names=schema_names,
        start_ts=start_ts,
        end_ts=end_ts,
        pa=pa,
        ds=ds,
    )
    filters.extend(date_filters)
    if "stock_code" in schema_names and stock_codes:
        filters.append(ds.field("stock_code").isin(_stock_code_filter_values(stock_codes)))
    requested_date_filters = int(start_ts is not None) + int(end_ts is not None)
    filter_complete = (
        (not stock_codes or "stock_code" in schema_names)
        and len(date_filters) == requested_date_filters
    )
    return _combine_pyarrow_filters(filters), filter_complete


def _pyarrow_year_filters(
    schema_names: set[str],
    *,
    start_ts: pd.Timestamp | None,
    end_ts: pd.Timestamp | None,
    ds: Any,
) -> list[Any]:
    filters: list[Any] = []
    if "year" in schema_names and (start_ts is not None or end_ts is not None):
        if start_ts is not None:
            filters.append(ds.field("year") >= int(start_ts.year))
        if end_ts is not None:
            filters.append(ds.field("year") <= int(end_ts.year))
    return filters


def _pyarrow_trade_date_filters(
    dataset: Any,
    *,
    schema_names: set[str],
    start_ts: pd.Timestamp | None,
    end_ts: pd.Timestamp | None,
    pa: Any,
    ds: Any,
) -> list[Any]:
    if "trade_date" not in schema_names or (start_ts is None and end_ts is None):
        return []

    trade_date_type = dataset.schema.field("trade_date").type
    if pa.types.is_timestamp(trade_date_type):
        start_value = start_ts.to_pydatetime() if start_ts is not None else None
        end_value = end_ts.to_pydatetime() if end_ts is not None else None
    elif pa.types.is_date(trade_date_type):
        start_value = start_ts.date() if start_ts is not None else None
        end_value = end_ts.date() if end_ts is not None else None
    elif pa.types.is_string(trade_date_type):
        start_value = start_ts.strftime("%Y%m%d") if start_ts is not None else None
        end_value = end_ts.strftime("%Y%m%d") if end_ts is not None else None
        return _pyarrow_range_filters("trade_date", start_value, end_value, ds=ds)
    else:
        return []
    return _pyarrow_range_filters(
        "trade_date",
        start_value,
        end_value,
        ds=ds,
        pa=pa,
        value_type=trade_date_type,
    )


def _pyarrow_range_filters(
    field_name: str,
    start_value: Any,
    end_value: Any,
    *,
    ds: Any,
    pa: Any = None,
    value_type: Any = None,
) -> list[Any]:
    def _scalar(value: Any) -> Any:
        return pa.scalar(value, type=value_type) if pa is not None else value

    filters: list[Any] = []
    if start_value is not None:
        filters.append(ds.field(field_name) >= _scalar(start_value))
    if end_value is not None:
        filters.append(ds.field(field_name) <= _scalar(end_value))
    return filters


def _stock_code_filter_values(stock_codes: list[str]) -> list[str]:
    return sorted(
        {
            variant
            for code in stock_codes
            for variant in (str(code), str(code).upper(), str(code).lower())
        },
        key=str.casefold,
    )


def _combine_pyarrow_filters(filters: list[Any]) -> Any:
    filter_expr = None
    for expr in filters:
        filter_expr = expr if filter_expr is None else filter_expr & expr
    return filter_expr


def _read_parquet_with_pandas(
    *,
    panel_path: Path,
    columns: list[str],
) -> pd.DataFrame:
    try:
        return pd.read_parquet(panel_path, columns=columns)
    except ValueError as exc:
        if "volume" not in columns:
            raise DataValidationError(f"Parquet panel 缺少请求列或无法读取: {panel_path}; {exc}") from exc
        fallback_columns = ["vol" if col == "volume" else col for col in columns]
        try:
            return pd.read_parquet(panel_path, columns=fallback_columns)
        except Exception as fallback_exc:
            raise DataValidationError(
                f"Parquet panel 缺少请求列或无法读取: {panel_path}; {fallback_exc}"
            ) from fallback_exc


__all__ = [
    "panel_incomplete_ohlcv_policy_from_env",
]
