"""Frame normalization helpers for local and Parquet market-data readers."""

from __future__ import annotations

from typing import Optional

import pandas as pd

from core.exceptions import DataValidationError

from .incomplete_ohlcv import (
    DEFAULT_INCOMPLETE_OHLCV_POLICY,
    apply_incomplete_ohlcv_policy,
    attach_incomplete_ohlcv_diagnostic,
)
from .local_source import _clean_local_requested_columns as _clean_requested_columns
from .local_source import _dedupe_local_requested_columns as _dedupe_requested_columns


def _normalize_ths_index_code_column(df: pd.DataFrame) -> pd.DataFrame:
    if "ths_index_code" in df.columns:
        return df
    if "ts_code" in df.columns:
        return df.rename(columns={"ts_code": "ths_index_code"})
    if "stock_code" in df.columns:
        return df.rename(columns={"stock_code": "ths_index_code"})
    return df


def _ensure_trade_date_requested(raw_cols: list[str]) -> list[str]:
    if any(str(c).lower() == "trade_date" for c in raw_cols):
        return raw_cols
    return ["trade_date", *raw_cols]


_DEFAULT_OHLCV_BASE_COLS = ("trade_date", "stock_code", "open", "high", "low", "close")


def _normalize_ohlcv_output_column_name(column: str) -> str:
    folded = str(column).strip().lower()
    if folded in {"ts_code", "stock_code"}:
        return "stock_code"
    if folded in {"vol", "volume"}:
        return "volume"
    return str(column).strip()


def _resolve_ohlcv_base_columns(cfg) -> list[str]:
    base_cols = list(_DEFAULT_OHLCV_BASE_COLS)
    constraints = getattr(cfg, "trade_constraints", None)
    if bool(getattr(constraints, "enable_limit", False)) and bool(getattr(constraints, "require_pre_close", True)):
        base_cols.append("pre_close")
    raw_fields = tuple(getattr(getattr(cfg, "panel", None), "daily_fields", ()) or ())
    for raw_col in _clean_requested_columns(list(raw_fields)):
        col = _normalize_ohlcv_output_column_name(raw_col)
        if col:
            base_cols.append(col)
    return _dedupe_requested_columns(base_cols)


def _normalize_ths_index_requested_columns(columns: Optional[list[str]], *, code_column: str) -> list[str]:
    if columns is None:
        return []

    raw_cols: list[str] = []
    for cs in _clean_requested_columns(columns):
        cl = cs.lower()
        if cl in {"index_code", "ths_index_code", "ts_code", "stock_code"}:
            cs = code_column
        elif cl in {"volume", "vol"}:
            cs = "volume"
        raw_cols.append(cs)

    return _dedupe_requested_columns(_ensure_trade_date_requested(raw_cols))


def _select_ths_index_columns(df: pd.DataFrame, columns: Optional[list[str]]) -> pd.DataFrame:
    if columns is None:
        return df

    wanted = _normalize_ths_index_requested_columns(columns, code_column="ths_index_code")
    missing = [c for c in wanted if c not in df.columns]
    if missing:
        raise DataValidationError(f"行情缺少列: {missing}")

    return df.loc[:, wanted].copy()


def _finalize_daily_frame(df: pd.DataFrame) -> pd.DataFrame:
    if "ts_code" in df.columns:
        df.rename(columns={"ts_code": "stock_code"}, inplace=True)
    return _promote_volume_alias_column(df)


def _finalize_ths_index_daily_frame(df: pd.DataFrame, columns: Optional[list[str]]) -> pd.DataFrame:
    df = _normalize_ths_index_code_column(df)
    df = _promote_volume_alias_column(df)
    return _select_ths_index_columns(df, columns)


def _build_ohlcv_keep_columns(df: pd.DataFrame, base_cols: list[str]) -> list[str]:
    keep_cols = [c for c in base_cols if c in df.columns]
    for name in ("stock_name", "volume", "vol", "pre_close", "up_limit", "down_limit"):
        if name in df.columns and name not in keep_cols:
            keep_cols.append(name)
    return keep_cols


def _require_ohlcv_base_columns(df: pd.DataFrame, base_cols: list[str]) -> None:
    missing = []
    for col in base_cols:
        if col in df.columns:
            continue
        if col == "volume" and "vol" in df.columns:
            continue
        missing.append(col)
    if missing:
        raise DataValidationError(f"行情缺少配置列: {missing}")


def _finalize_ohlcv_frame(
    df: pd.DataFrame, base_cols: list[str], *, incomplete_ohlcv_policy: str = DEFAULT_INCOMPLETE_OHLCV_POLICY
) -> pd.DataFrame:
    df = _promote_volume_alias_column(df)
    _require_ohlcv_base_columns(df, base_cols)
    prior = df.attrs.get("incomplete_ohlcv_diagnostic")
    if isinstance(prior, dict) and prior.get("policy") == incomplete_ohlcv_policy and prior.get("kept_rows") == len(df):
        return df.loc[:, _build_ohlcv_keep_columns(df, base_cols)]
    cleaned, diagnostic = apply_incomplete_ohlcv_policy(
        df, policy=incomplete_ohlcv_policy, source="data.market_data_frames"
    )
    out = cleaned.loc[:, _build_ohlcv_keep_columns(cleaned, base_cols)]
    return attach_incomplete_ohlcv_diagnostic(out, diagnostic)


def _promote_volume_alias_column(df: pd.DataFrame) -> pd.DataFrame:
    if "volume" not in df.columns and "vol" in df.columns:
        df["volume"] = df["vol"]
    return df
