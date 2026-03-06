"""
Local CSV data source helpers.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

import pandas as pd

from core.exceptions import DataSourceError, DataValidationError, PriceDataError

from .trade_calendar import _parse_date_yyyymmdd_or_iso


def _get_local_data_dir() -> Path | None:
    """
    Resolve local sample/data directory from environment.
    """
    env_val = os.environ.get("LOCAL_DATA_DIR") or os.environ.get("SAMPLE_DATA_DIR")
    if env_val:
        return Path(env_val).resolve()
    return None


def _resolve_local_price_path(local_dir: Path, symbol_code: str) -> Path | None:
    candidates = [
        local_dir / "prices" / f"{symbol_code}.csv",
        local_dir / f"{symbol_code}.csv",
        local_dir / "prices" / f"{symbol_code.replace('.', '_')}.csv",
        local_dir / f"{symbol_code.replace('.', '_')}.csv",
    ]
    for path in candidates:
        if path.exists():
            return path
    return None


def _read_local_daily(
    local_dir: Path,
    symbol_code: str,
    *,
    start_date: Optional[str],
    end_date: Optional[str],
    columns: Optional[list[str]],
) -> pd.DataFrame:
    path = _resolve_local_price_path(local_dir, symbol_code)
    if path is None:
        raise FileNotFoundError(f"本地行情文件不存在: {symbol_code} dir={local_dir}")

    df = pd.read_csv(path)
    if df.empty:
        raise DataSourceError(f"本地行情文件为空: {path}")

    df.columns = df.columns.astype(str)
    if "trade_date" not in df.columns:
        raise DataValidationError(f"本地行情文件缺少 trade_date 列: {path}")

    td_raw = df["trade_date"].astype(str).str.strip()
    if td_raw.str.fullmatch(r"\d{8}").all():
        trade_dates = pd.to_datetime(td_raw, format="%Y%m%d", errors="raise")
    else:
        trade_dates = pd.to_datetime(td_raw, errors="raise")
    if trade_dates.isna().any():
        bad = df.loc[trade_dates.isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"本地行情 trade_date 存在 NaT: {bad}")
    df["trade_date"] = trade_dates

    if "stock_code" not in df.columns:
        if "ts_code" in df.columns:
            df["stock_code"] = df["ts_code"]
        else:
            df["stock_code"] = symbol_code

    start_ts = _parse_date_yyyymmdd_or_iso(start_date)
    end_ts = _parse_date_yyyymmdd_or_iso(end_date)
    if start_ts is not None:
        df = df.loc[df["trade_date"] >= start_ts]
    if end_ts is not None:
        df = df.loc[df["trade_date"] <= end_ts]

    if columns is not None:
        raw_cols: list[str] = []
        for c in columns:
            if c is None:
                continue
            cs = str(c).strip()
            if not cs:
                continue
            if cs.lower() == "ts_code":
                cs = "stock_code"
            raw_cols.append(cs)

        if not any(str(c).lower() == "trade_date" for c in raw_cols):
            raw_cols.insert(0, "trade_date")

        seen = set()
        wanted: list[str] = []
        for c in raw_cols:
            cl = str(c).lower()
            if cl in seen:
                continue
            seen.add(cl)
            wanted.append(c)

        missing = [c for c in wanted if c not in df.columns]
        if missing:
            raise DataValidationError(f"本地行情缺少列: {missing} file={path}")
        df = df.loc[:, wanted].copy()

    df.sort_values(by="trade_date", kind="mergesort", inplace=True)
    if not df["trade_date"].is_monotonic_increasing:
        raise AssertionError(f"本地行情 trade_date 未升序排序: {path}")
    df.reset_index(drop=True, inplace=True)

    if "vol" in df.columns and "volume" not in df.columns:
        df["volume"] = df["vol"]

    return df


def _coerce_trade_date_series(td: pd.Series) -> pd.Series:
    """
    Fast trade_date parsing:
    - datetime64 series: keep as-is
    - first try YYYYMMDD, then generic parse fallback
    """
    if pd.api.types.is_datetime64_any_dtype(td):
        return td
    try:
        return pd.to_datetime(td, format="%Y%m%d", errors="raise")
    except Exception:
        return pd.to_datetime(td, errors="raise")


__all__ = [
    "_coerce_trade_date_series",
    "_get_local_data_dir",
    "_read_local_daily",
]
