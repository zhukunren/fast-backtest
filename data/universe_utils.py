"""
Universe and generic time-slice helpers.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Callable

import pandas as pd

from core.exceptions import DataSourceError, DataValidationError

from .catalog_paths import (
    prepared_bundle_guidance,
    resolve_stock_basic_path,
    validate_sidecar_bundle,
)


ConfigLoader = Callable[[], object]


def _promote_local_stock_basic_aliases(data: pd.DataFrame) -> pd.DataFrame:
    columns = list(data.columns)
    folded = {str(column).strip().casefold(): column for column in columns}
    renames: dict[object, str] = {}
    for target, aliases in (
        ("stock_code", ("stock_code", "ts_code")),
        ("stock_name", ("stock_name", "name")),
    ):
        if target in columns:
            continue
        for alias in aliases:
            source = folded.get(alias)
            if source is not None:
                renames[source] = target
                break
    if renames:
        data.rename(columns=renames, inplace=True)
    return data


def _finalize_stock_basic_aliases(data: pd.DataFrame) -> pd.DataFrame:
    data.columns = data.columns.astype(str)
    return _promote_local_stock_basic_aliases(data)


def _normalize_local_stock_basic_frame(data: pd.DataFrame, *, path) -> pd.DataFrame:
    data = data.copy()
    data = _finalize_stock_basic_aliases(data)
    missing = [c for c in ["stock_code", "stock_name"] if c not in data.columns]
    if missing:
        raise DataValidationError(f"本地 stock_basic.csv 缺少列: {missing} file={path}")
    stock_codes = data["stock_code"].astype("string").str.strip().str.upper()
    stock_names = data["stock_name"].astype("string").str.strip()
    keep = stock_codes.notna() & stock_codes.ne("")
    data = data.loc[keep].copy()
    data["stock_code"] = stock_codes.loc[keep].astype(str)
    data["stock_name"] = stock_names.loc[keep].fillna("").astype(str)
    data = data.drop_duplicates(subset=["stock_code"], keep="last")
    return data.sort_values(
        "stock_code",
        key=lambda series: series.str.casefold(),
        kind="mergesort",
    ).reset_index(drop=True)


def _parse_select_time_boundary(value):
    if isinstance(value, (pd.Timestamp, dt.datetime, dt.date)):
        return pd.Timestamp(value)
    s = str(value).strip()
    if re.fullmatch(r"\d{8}", s):
        return pd.to_datetime(s, format="%Y%m%d")
    try:
        ts_val = pd.to_datetime(s, errors="raise")
    except Exception:
        raise DataValidationError(f"无法解析日期: {value!r}") from None
    if pd.isna(ts_val):
        raise DataValidationError(f"无法解析日期: {value!r}")
    return ts_val


def _coerce_select_time_trade_dates(td: pd.Series) -> pd.Series:
    if pd.api.types.is_datetime64_any_dtype(td):
        return pd.to_datetime(td, errors="raise")

    td_str = td.astype(str).str.strip()
    if td_str.str.fullmatch(r"\d{8}").all():
        return pd.to_datetime(td_str, format="%Y%m%d", errors="raise")
    if td_str.str.fullmatch(r"\d{2}/\d{2}/\d{2}").all():
        return pd.to_datetime(td_str, format="%y/%m/%d", errors="raise")
    return pd.to_datetime(td_str, errors="raise")


def _select_time_from_trade_date_column(
    df: pd.DataFrame,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DataFrame:
    df2 = df.copy()
    td_dt = _coerce_select_time_trade_dates(df2["trade_date"])

    if pd.isna(td_dt).any():
        bad = df2.loc[pd.isna(td_dt)].head(5)
        sample = bad.to_dict(orient="records")
        raise DataValidationError(f"trade_date 存在无法解析的日期: {sample}")

    df2["trade_date"] = td_dt
    mask = (df2["trade_date"] >= start) & (df2["trade_date"] <= end)
    return df2.loc[mask]


def _select_time_from_datetime_index(
    df: pd.DataFrame,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DataFrame:
    idx = df.index
    if pd.isna(idx).any():
        raise DataValidationError("索引包含 NaT，无法按时间筛选。")
    return df.loc[(idx >= start) & (idx <= end)]


def _read_local_stock_basic(local_dir) -> pd.DataFrame:
    return _read_stock_basic_path(local_dir / "stock_basic.csv")


def _read_stock_basic_path(path) -> pd.DataFrame:
    if not path.exists():
        raise DataSourceError(
            f"本地 stock_basic.csv 不存在: {path}。{prepared_bundle_guidance()}"
        )
    return _normalize_local_stock_basic_frame(pd.read_csv(path), path=path)


def _resolve_select_time_window(
    start_time,
    end_time,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    start = _parse_select_time_boundary(start_time)
    end = _parse_select_time_boundary(end_time)
    if start > end:
        raise DataValidationError(f"start_time 不能晚于 end_time: start_time={start_time!r} end_time={end_time!r}")
    return start, end


def _select_time_by_frame_structure(
    df: pd.DataFrame,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DataFrame:
    if "trade_date" in df.columns:
        return _select_time_from_trade_date_column(df, start=start, end=end)

    idx = df.index
    if pd.api.types.is_datetime64_any_dtype(idx):
        return _select_time_from_datetime_index(df, start=start, end=end)

    raise DataValidationError("既不存在 'trade_date' 列，且索引不是 DatetimeIndex，无法按时间筛选。")


def get_all_stocks(*, cfg, config_loader: ConfigLoader | None = None) -> pd.DataFrame:
    """
    Read the distributed A-share stock catalog from a local sidecar.
    """
    validate_sidecar_bundle(cfg=cfg, config_loader=config_loader)
    path = resolve_stock_basic_path(cfg=cfg, config_loader=config_loader)
    data = _read_stock_basic_path(path)
    performance = getattr(cfg, "performance", None) if cfg is not None else None
    if bool(getattr(performance, "debug_stock_list", False)):
        print(data)
    return data


def select_time(
    df: pd.DataFrame,
    start_time: str = "20230101",
    end_time: str = "20240910",
) -> pd.DataFrame:
    """
    Filter dataframe rows by [start_time, end_time].
    """
    start, end = _resolve_select_time_window(start_time, end_time)
    return _select_time_by_frame_structure(df, start=start, end=end)


__all__ = [
    "_coerce_select_time_trade_dates",
    "_parse_select_time_boundary",
    "_select_time_from_datetime_index",
    "_select_time_from_trade_date_column",
    "get_all_stocks",
    "_normalize_local_stock_basic_frame",
    "select_time",
]
