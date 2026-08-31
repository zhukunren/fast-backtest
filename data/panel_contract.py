"""Typed contracts for canonical price-panel requests and validation.

The runtime reader owns Parquet dispatch and timing.  This module owns the
invariants that make a panel safe to hand to the panel-native execution path:
canonical stock/date keys, schema aliases, numeric OHLCV columns, incomplete
row policy, and fail-closed manifest checks.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from collections.abc import Iterable
from typing import Any, Optional, cast

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError
from core.invariants import PANEL_SORTED_ATTR
from .incomplete_ohlcv import (
    DEFAULT_INCOMPLETE_OHLCV_POLICY,
    apply_incomplete_ohlcv_policy,
    attach_incomplete_ohlcv_diagnostic,
)
from .local_source import _coerce_trade_date_series
from .mysql_support import _quote_sql_identifier
from .trade_calendar import _parse_date_yyyymmdd_or_iso


BASE_PANEL_COLUMNS = (
    "trade_date",
    "stock_code",
    "open",
    "high",
    "low",
    "close",
    "volume",
)
PARQUET_FILTERED_ATTR = "_codex_parquet_filter_applied"


@dataclass(frozen=True)
class PanelPreloadResult:
    """Materialized panel plus optional stock-major projections."""

    panel: pd.DataFrame
    frames_by_stock: dict[str, pd.DataFrame]
    stage_timings_sec: dict[str, float] | None = None


@dataclass(frozen=True)
class PanelContract:
    """Own the canonical panel frame and manifest invariants.

    Methods are intentionally side-effect free except for normalizing a frame
    supplied by the caller.  The facade binds these methods as its historical
    private entry points so existing readers and fixture tests retain the same
    observable API while the validation policy has one owner.
    """

    source_name: str = "data.market_panel"
    base_columns: tuple[str, ...] = BASE_PANEL_COLUMNS

    @staticmethod
    def clean_stock_codes(stock_codes: Iterable[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for raw in stock_codes:
            code = str(raw or "").strip().upper()
            if not code or code in seen:
                continue
            seen.add(code)
            out.append(code)
        return out

    def normalize_requested_columns(self, columns: Iterable[str] | None) -> list[str]:
        requested = list(self.base_columns)
        if columns is not None:
            requested.extend(str(col).strip() for col in columns if str(col).strip())

        out: list[str] = []
        seen: set[str] = set()
        for col in requested:
            name = str(col).strip()
            if name.lower() == "ts_code":
                name = "stock_code"
            key = name.casefold()
            if not name or key in seen:
                continue
            _quote_sql_identifier(name, kind="column")
            seen.add(key)
            out.append(name)
        return out

    @staticmethod
    def stock_date_keys_are_sorted_unique(df: pd.DataFrame) -> bool:
        """Check stock-major keys without pandas hash/sort overhead."""
        if len(df) < 2:
            return True
        try:
            codes = df["stock_code"].to_numpy(copy=False)
            dates = df["trade_date"].to_numpy(dtype="datetime64[ns]", copy=False)
            same_stock = codes[1:] == codes[:-1]
            if bool(np.any(same_stock & (dates[1:] <= dates[:-1]))):
                return False
            # Canonical symbols are upper-case strings, so lexical order is the
            # same as the documented case-folded order.
            if bool(np.any(codes[1:] < codes[:-1])):
                return False
        except (TypeError, ValueError):
            return False
        return True

    def normalize_frame(
        self,
        df: pd.DataFrame,
        *,
        copy_frame: bool = True,
        incomplete_ohlcv_policy: str = DEFAULT_INCOMPLETE_OHLCV_POLICY,
    ) -> pd.DataFrame:
        if df.empty:
            return df
        # Readers pass newly materialized frames owned by this module and can
        # opt out of a second full-column copy. Direct callers stay detached.
        out = df.copy() if copy_frame else df
        if "stock_code" not in out.columns and "ts_code" in out.columns:
            out["stock_code"] = out["ts_code"]
        required = {"trade_date", "stock_code"}
        missing = sorted(required - set(out.columns), key=str.casefold)
        if missing:
            raise DataValidationError(f"panel 行情缺少列: {missing}")

        stock_codes = out["stock_code"]
        # Canonical Parquet panels already contain upper-case symbols. Validate
        # distinct values first to avoid two string kernels per row on the hot
        # path; fixtures and legacy inputs use the full normalization path.
        canonical_codes = True
        for value in pd.unique(stock_codes):
            normalized = str(value).strip().upper()
            if not isinstance(value, str) or value != normalized:
                canonical_codes = False
                break
        if not canonical_codes:
            values = stock_codes.to_numpy(copy=False)
            out["stock_code"] = np.asarray(
                [str(value).strip().upper() for value in values],
                dtype=object,
            )
        elif not pd.api.types.is_object_dtype(stock_codes.dtype):
            # Preserve the historical object-backed public frame shape while
            # avoiding per-row string normalization work.
            out["stock_code"] = stock_codes.to_numpy(dtype=object, copy=False)

        try:
            out["trade_date"] = _coerce_trade_date_series(out["trade_date"])
        except (TypeError, ValueError) as exc:
            raise DataValidationError(f"panel 行情 trade_date 无法解析: {exc}") from exc
        if out["trade_date"].isna().any():
            bad = out.loc[out["trade_date"].isna()].head(5).to_dict(orient="records")
            raise DataValidationError(f"panel 行情 trade_date 存在 NaT: {bad}")

        keys_are_sorted = self.stock_date_keys_are_sorted_unique(out)
        if not keys_are_sorted:
            duplicate_mask = out.duplicated(["stock_code", "trade_date"], keep=False)
            if bool(duplicate_mask.any()):
                duplicates = (
                    out.loc[duplicate_mask, ["stock_code", "trade_date"]]
                    .drop_duplicates()
                    .head(5)
                    .to_dict(orient="records")
                )
                raise DataValidationError(
                    f"panel 行情存在重复主键 (stock_code, trade_date): {duplicates}"
                )

        if "volume" not in out.columns and "vol" in out.columns:
            out["volume"] = out["vol"]
        numeric_cols = [
            col
            for col in ("open", "high", "low", "close", "volume", "vol", "amount")
            if col in out.columns
            and not pd.api.types.is_numeric_dtype(out[col].dtype)
        ]
        for col in numeric_cols:
            out[col] = pd.to_numeric(out[col], errors="coerce")
        out, diagnostic = apply_incomplete_ohlcv_policy(
            out,
            policy=incomplete_ohlcv_policy,
            source=self.source_name,
        )
        if out.empty:
            out.attrs[PANEL_SORTED_ATTR] = True
            empty = out.reset_index(drop=True)
            empty.attrs[PANEL_SORTED_ATTR] = True
            return attach_incomplete_ohlcv_diagnostic(empty, diagnostic)

        if not keys_are_sorted:
            out.sort_values(["stock_code", "trade_date"], kind="mergesort", inplace=True)
        out = out.reset_index(drop=True)
        out.attrs[PANEL_SORTED_ATTR] = True
        return attach_incomplete_ohlcv_diagnostic(out, diagnostic)

    @staticmethod
    def manifest_path(panel_path: Path) -> Path:
        if panel_path.suffix.lower() == ".parquet":
            return panel_path.with_suffix(".manifest.json")
        return panel_path.with_name(f"{panel_path.name}.manifest.json")

    def load_manifest(self, panel_path: Path) -> dict[str, object] | None:
        manifest_path = self.manifest_path(panel_path)
        if not manifest_path.exists():
            return None
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise DataValidationError(
                f"Parquet panel manifest 无法读取: {manifest_path}; {exc}"
            ) from exc
        if not isinstance(payload, dict):
            raise DataValidationError(f"Parquet panel manifest 格式无效: {manifest_path}")
        return payload

    def validate_manifest(
        self,
        panel_path: Path,
        *,
        start_date: Optional[str],
        end_date: Optional[str],
        required_columns: list[str],
    ) -> None:
        # end_date remains part of the public contract. The manifest's
        # inclusive max date may precede an offset window's requested end.
        del end_date
        manifest = self.load_manifest(panel_path)
        if manifest is None:
            raise DataValidationError(
                f"Parquet panel 缺少 manifest: {self.manifest_path(panel_path)}"
            )
        duplicate_keys = int(cast(Any, manifest.get("duplicate_keys") or 0))
        if duplicate_keys:
            raise DataValidationError(f"Parquet panel manifest 显示存在重复主键: {duplicate_keys}")
        rows = int(cast(Any, manifest.get("rows") or 0))
        stocks = int(cast(Any, manifest.get("stocks") or 0))
        if rows <= 0 or stocks <= 0:
            raise DataValidationError(
                f"Parquet panel manifest 行数/股票数无效: rows={rows} stocks={stocks}"
            )
        raw_columns = manifest.get("columns")
        if raw_columns is None:
            raw_columns = []
        if not isinstance(raw_columns, (list, tuple, set)):
            raise DataValidationError(
                f"Parquet panel manifest columns 格式无效: {self.manifest_path(panel_path)}"
            )
        columns = {str(col).strip().casefold() for col in raw_columns}
        missing = [col for col in required_columns if col.casefold() not in columns]
        if missing:
            raise DataValidationError(f"Parquet panel manifest 缺少请求列: {missing}")

        min_ts = _parse_date_yyyymmdd_or_iso(manifest.get("min_trade_date"))
        max_ts = _parse_date_yyyymmdd_or_iso(manifest.get("max_trade_date"))
        start_ts = _parse_date_yyyymmdd_or_iso(start_date)
        if start_ts is not None and min_ts is not None and min_ts > start_ts:
            raise DataValidationError(
                f"Parquet panel manifest 起始日期不足: min_trade_date={min_ts.date()} start_date={start_ts.date()}"
            )
        if start_ts is not None and max_ts is not None and max_ts < start_ts:
            raise DataValidationError(
                f"Parquet panel manifest 已过期: max_trade_date={max_ts.date()} start_date={start_ts.date()}"
            )

    @staticmethod
    def filter_frame(
        panel: pd.DataFrame,
        *,
        stock_codes: list[str],
        start_date: Optional[str],
        end_date: Optional[str],
    ) -> pd.DataFrame:
        if panel.empty:
            return panel
        out = panel
        if stock_codes:
            out = out[out["stock_code"].isin(set(stock_codes))]
        start_ts = _parse_date_yyyymmdd_or_iso(start_date)
        end_ts = _parse_date_yyyymmdd_or_iso(end_date)
        if start_ts is not None:
            out = out[out["trade_date"].ge(start_ts)]
        if end_ts is not None:
            out = out[out["trade_date"].le(end_ts)]
        return out


PANEL_CONTRACT = PanelContract()

# Facade-compatible bindings. They point at the owner methods directly, so
# callers can continue to patch/read the historical symbols without a second
# implementation or a forwarding wrapper.
_clean_stock_codes = PANEL_CONTRACT.clean_stock_codes
_normalize_requested_columns = PANEL_CONTRACT.normalize_requested_columns
_stock_date_keys_are_sorted_unique = PANEL_CONTRACT.stock_date_keys_are_sorted_unique
_normalize_panel_frame = PANEL_CONTRACT.normalize_frame
_panel_manifest_path = PANEL_CONTRACT.manifest_path
_load_panel_manifest = PANEL_CONTRACT.load_manifest
_validate_panel_manifest = PANEL_CONTRACT.validate_manifest
_filter_panel_frame = PANEL_CONTRACT.filter_frame


__all__ = [
    "BASE_PANEL_COLUMNS",
    "PARQUET_FILTERED_ATTR",
    "PANEL_CONTRACT",
    "PANEL_SORTED_ATTR",
    "PanelContract",
    "PanelPreloadResult",
]
