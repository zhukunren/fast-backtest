from __future__ import annotations

from dataclasses import dataclass
from multiprocessing.shared_memory import SharedMemory
from typing import Iterable, Mapping

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError, PriceDataError
from core.invariants import ensure_trade_date_normalized
from core.caching.price_frame import (
    normalize_price_cache_code,
    normalized_price_cache_codes,
    parse_price_cache_trade_day_np,
)


@dataclass(frozen=True, slots=True)
class SharedPriceBlockSpec:
    shm_name: str
    shape: tuple[int, ...]
    dtype_descr: tuple[tuple[str, str], ...]
    stock_code: str
    stock_name: str | None
    object_columns: tuple[str, ...] = ()
    object_values: tuple[tuple[object, ...], ...] = ()


def _normalize_stock_name(df: pd.DataFrame) -> str | None:
    if "stock_name" not in df.columns or df.empty:
        return None
    series = df["stock_name"]
    if series.isna().all():
        return None
    value = str(series.dropna().iloc[0]).strip()
    return value or None


_SHARED_BASE_COLUMNS = {"trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "name", "direction"}


def _split_shared_extra_columns(df: pd.DataFrame) -> tuple[list[str], list[str]]:
    numeric_cols: list[str] = []
    object_cols: list[str] = []
    seen = set(_SHARED_BASE_COLUMNS)
    seen.update({"volume", "vol"})
    for raw_col in df.columns:
        col = str(raw_col)
        folded = col.casefold()
        if folded in seen:
            continue
        series = df[raw_col]
        coerced = pd.to_numeric(df[raw_col], errors="coerce")
        non_null = series.notna()
        if pd.api.types.is_numeric_dtype(series):
            numeric_cols.append(col)
        elif bool(non_null.any()) and not bool(coerced.loc[non_null].isna().any()):
            numeric_cols.append(col)
        else:
            object_cols.append(col)
        seen.add(folded)
    return numeric_cols, object_cols


def _build_shared_array(
    df: pd.DataFrame,
    *,
    stock_code: str,
) -> tuple[np.ndarray, str | None, tuple[str, ...], tuple[tuple[object, ...], ...]]:
    if "trade_date" not in df.columns:
        raise DataValidationError(f"{stock_code}: 共享缓存缺少 trade_date 列。")
    normalized_df = ensure_trade_date_normalized(df, col="trade_date")
    trade_dates = normalized_df["trade_date"]
    if trade_dates.isna().any():
        bad = df.loc[trade_dates.isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"{stock_code}: trade_date 存在 NaT（示例：{bad}）")
    if not trade_dates.is_monotonic_increasing:
        raise DataValidationError(f"{stock_code}: trade_date 必须升序后才能写入共享缓存。")

    dtype_fields: list[tuple[str, str]] = [
        ("trade_date", "datetime64[ns]"),
        ("open", "float64"),
        ("high", "float64"),
        ("low", "float64"),
        ("close", "float64"),
    ]
    for col in ("volume", "vol"):
        if col in df.columns:
            dtype_fields.append((col, "float64"))
    numeric_extra_cols, object_extra_cols = _split_shared_extra_columns(normalized_df)
    for col in numeric_extra_cols:
        dtype_fields.append((col, "float64"))

    arr = np.empty(len(df), dtype=np.dtype(dtype_fields))
    arr["trade_date"] = trade_dates.to_numpy(dtype="datetime64[ns]", copy=False)
    for col in ("open", "high", "low", "close", "volume", "vol", *numeric_extra_cols):
        if col in arr.dtype.names:
            arr[col] = pd.to_numeric(normalized_df[col], errors="coerce").to_numpy(dtype=np.float64, copy=False)
    object_values = tuple(
        tuple(normalized_df[col].astype(object).where(normalized_df[col].notna(), None).tolist())
        for col in object_extra_cols
    )
    return arr, _normalize_stock_name(normalized_df), tuple(object_extra_cols), object_values


class SharedPriceFrameCache:
    def __init__(
        self,
        *,
        blocks: Mapping[str, SharedPriceBlockSpec],
        owner_handles: Mapping[str, SharedMemory] | None = None,
    ) -> None:
        self._blocks = {normalize_price_cache_code(k): v for k, v in blocks.items()}
        self._owner_handles = dict(owner_handles or {})
        self._attached: dict[str, SharedMemory] = {}
        self._arrays: dict[str, np.ndarray] = {}

    def __getstate__(self) -> dict:
        return {
            "blocks": self._blocks,
        }

    def __setstate__(self, state: dict) -> None:
        self._blocks = {normalize_price_cache_code(k): v for k, v in state["blocks"].items()}
        self._owner_handles = {}
        self._attached = {}
        self._arrays = {}

    def __len__(self) -> int:
        return len(self._blocks)

    def signature(self) -> tuple[tuple[str, str], ...]:
        return tuple(
            (str(code), str(spec.shm_name))
            for code, spec in sorted(self._blocks.items(), key=lambda item: str(item[0]).casefold())
        )

    def available_codes(self) -> set[str]:
        return set(normalized_price_cache_codes(self._blocks))

    def row_count(self, stock_code: str) -> int:
        code = normalize_price_cache_code(stock_code)
        spec = self._blocks.get(code)
        if spec is None or not spec.shape:
            return 0
        return int(spec.shape[0])

    @classmethod
    def from_frames(cls, frames: Mapping[str, pd.DataFrame]) -> SharedPriceFrameCache:
        blocks: dict[str, SharedPriceBlockSpec] = {}
        owner_handles: dict[str, SharedMemory] = {}
        try:
            for raw_code in sorted(frames, key=lambda value: str(value).casefold()):
                code = normalize_price_cache_code(raw_code)
                if not code:
                    continue
                df = frames[raw_code]
                if df is None or df.empty:
                    continue
                arr, stock_name, object_columns, object_values = _build_shared_array(df, stock_code=code)
                shm = SharedMemory(create=True, size=int(arr.nbytes))
                shm_arr = np.ndarray(arr.shape, dtype=arr.dtype, buffer=shm.buf)
                shm_arr[:] = arr
                blocks[code] = SharedPriceBlockSpec(
                    shm_name=shm.name,
                    shape=tuple(int(v) for v in arr.shape),
                    dtype_descr=tuple((str(name), str(arr.dtype.fields[name][0])) for name in arr.dtype.names or ()),
                    stock_code=code,
                    stock_name=stock_name,
                    object_columns=object_columns,
                    object_values=object_values,
                )
                owner_handles[code] = shm
            return cls(blocks=blocks, owner_handles=owner_handles)
        except Exception:
            for shm in owner_handles.values():
                try:
                    shm.close()
                except Exception:
                    pass
                try:
                    shm.unlink()
                except Exception:
                    pass
            raise

    def _attach(self, stock_code: str) -> tuple[SharedMemory, np.ndarray, SharedPriceBlockSpec]:
        code = normalize_price_cache_code(stock_code)
        spec = self._blocks[code]
        shm = self._attached.get(code)
        arr = self._arrays.get(code)
        if shm is not None and arr is not None:
            return shm, arr, spec
        dtype = np.dtype(list(spec.dtype_descr))
        shm = SharedMemory(name=spec.shm_name, create=False)
        arr = np.ndarray(spec.shape, dtype=dtype, buffer=shm.buf)
        self._attached[code] = shm
        self._arrays[code] = arr
        return shm, arr, spec

    def slice_df(self, stock_code: str, start_date: str, end_date: str) -> pd.DataFrame | None:
        code = normalize_price_cache_code(stock_code)
        spec = self._blocks.get(code)
        if spec is None:
            return None
        _shm, arr, spec = self._attach(code)
        start_ts = parse_price_cache_trade_day_np(start_date)
        end_ts = parse_price_cache_trade_day_np(end_date)
        trade_dates = arr["trade_date"]
        left = int(trade_dates.searchsorted(start_ts, side="left"))
        right = int(trade_dates.searchsorted(end_ts, side="right"))
        row_count = right - left
        if row_count <= 0:
            return pd.DataFrame(columns=self.columns_for(code))

        out: dict[str, object] = {
            "trade_date": pd.to_datetime(np.array(trade_dates[left:right], copy=True), errors="raise"),
            "stock_code": np.full(row_count, spec.stock_code, dtype=object),
            "open": np.array(arr["open"][left:right], copy=True),
            "high": np.array(arr["high"][left:right], copy=True),
            "low": np.array(arr["low"][left:right], copy=True),
            "close": np.array(arr["close"][left:right], copy=True),
        }
        if spec.stock_name is not None:
            out["stock_name"] = np.full(row_count, spec.stock_name, dtype=object)
        for col in ("volume", "vol"):
            if col in arr.dtype.names:
                out[col] = np.array(arr[col][left:right], copy=True)
        for col in arr.dtype.names or ():
            if col in out or col in {"trade_date", "open", "high", "low", "close", "volume", "vol"}:
                continue
            out[col] = np.array(arr[col][left:right], copy=True)
        for col, values in zip(spec.object_columns, spec.object_values):
            if col in out:
                continue
            out[col] = list(values[left:right])
        return pd.DataFrame(out)

    def columns_for(self, stock_code: str) -> list[str]:
        code = normalize_price_cache_code(stock_code)
        spec = self._blocks[code]
        dtype = np.dtype(list(spec.dtype_descr))
        cols = ["trade_date", "stock_code", "open", "high", "low", "close"]
        if spec.stock_name is not None:
            cols.append("stock_name")
        for col in ("volume", "vol"):
            if col in dtype.names:
                cols.append(col)
        for col in dtype.names or ():
            if col in cols or col in {"open", "high", "low", "close"}:
                continue
            cols.append(col)
        for col in spec.object_columns:
            if col not in cols:
                cols.append(col)
        return cols

    def close(self) -> None:
        for shm in self._attached.values():
            try:
                shm.close()
            except Exception:
                pass
        self._attached.clear()
        self._arrays.clear()
        for shm in self._owner_handles.values():
            try:
                shm.close()
            except Exception:
                pass
        self._owner_handles.clear()

    def unlink(self) -> None:
        for shm in self._owner_handles.values():
            try:
                shm.unlink()
            except Exception:
                pass

    def cleanup(self) -> None:
        try:
            self.unlink()
        finally:
            self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


__all__ = [
    "SharedPriceBlockSpec",
    "SharedPriceFrameCache",
]

