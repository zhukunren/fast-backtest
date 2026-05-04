from __future__ import annotations

import importlib
import json
from collections.abc import Callable as AbcCallable
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional, Set, Tuple

import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.reset_registry import register_reset_callback
from core.timing_flags import coerce_timing_flag_series as _coerce_timing_flag_series

class IndexTimingCache:
    """Own cached index timing frames for one runtime scope."""

    def __init__(self) -> None:
        self._cache: dict[tuple[object, str, str, str, int], pd.DataFrame] = {}

    def get_or_build(
        self,
        build_time_ok: AbcCallable[[str], pd.DataFrame],
        stock_code: str,
    ) -> pd.DataFrame:
        cache_key = _build_timing_cache_key(build_time_ok, stock_code)
        cached = self._cache.get(cache_key)
        if cached is None:
            cached = _normalize_timing_frame(build_time_ok(stock_code))
            self._cache[cache_key] = cached
        return _normalize_timing_frame(cached.copy())

    def clear(self) -> None:
        self._cache.clear()

    def size(self) -> int:
        return len(self._cache)


_INDEX_TIMING_CACHE_STATE = IndexTimingCache()


def create_index_timing_cache() -> IndexTimingCache:
    """Create an isolated index-timing cache for tests or explicit embedding."""
    return IndexTimingCache()


def _normalize_timing_frame(index_df: pd.DataFrame) -> pd.DataFrame:
    if index_df is None or index_df.empty:
        raise ValueError("index data empty for timing filter")
    if COL_TRADE_DATE not in index_df.columns or "time_ok" not in index_df.columns:
        raise ValueError(f"index data missing columns: {index_df.columns.tolist()}")

    normalized = index_df.loc[:, [COL_TRADE_DATE, "time_ok"]].copy()
    normalized[COL_TRADE_DATE] = pd.to_datetime(normalized[COL_TRADE_DATE], errors="raise").dt.normalize()
    normalized = normalized.sort_values(COL_TRADE_DATE, kind="mergesort")
    normalized["time_ok"] = _coerce_timing_flag_series(normalized["time_ok"], column_name="time_ok").to_numpy(
        dtype=bool
    )
    normalized = normalized.drop_duplicates(subset=[COL_TRADE_DATE], keep="last").reset_index(drop=True)
    return normalized


def _load_get_config():
    config_module = importlib.import_module("config")
    get_config = getattr(config_module, "get_config", None)
    if not callable(get_config):
        raise RuntimeError("config.get_config 不可用。")
    return get_config


def _load_read_thsindex_daily_from_mysql():
    data_loader_module = importlib.import_module("data.data_loader")
    reader = getattr(data_loader_module, "read_thsindex_daily_from_mysql", None)
    if not callable(reader):
        raise RuntimeError("data.data_loader.read_thsindex_daily_from_mysql 不可用。")
    return reader


def _load_read_daily_from_mysql():
    data_module = importlib.import_module("data")
    reader = getattr(data_module, "read_daily_from_mysql", None)
    if not callable(reader):
        raise RuntimeError("data.read_daily_from_mysql 不可用。")
    return reader


def clear_timing_cache(*, cache: IndexTimingCache | None = None) -> None:
    """Clear per-process timing cache between runs."""
    cache_state = _INDEX_TIMING_CACHE_STATE if cache is None else cache
    cache_state.clear()


def get_timing_cache_size(*, cache: IndexTimingCache | None = None) -> int:
    cache_state = _INDEX_TIMING_CACHE_STATE if cache is None else cache
    return cache_state.size()


register_reset_callback(
    "core.market_timing.clear_timing_cache",
    clear_timing_cache,
    default=True,
)


def align_timing_signal(timing_ok: pd.Series, df: pd.DataFrame) -> pd.Series:
    """Align a timing signal series to the target DataFrame index."""
    if not isinstance(timing_ok, pd.Series):
        timing_ok = pd.Series(timing_ok, index=df.index)

    if not timing_ok.index.equals(df.index):
        if isinstance(timing_ok.index, pd.DatetimeIndex) and COL_TRADE_DATE in df.columns:
            timing_ok = timing_ok[~timing_ok.index.duplicated(keep="last")]
            timing_ok = pd.Series(df[COL_TRADE_DATE].map(timing_ok), index=df.index)
        elif len(timing_ok) == len(df):
            timing_ok = timing_ok.reset_index(drop=True)
            timing_ok.index = df.index
        else:
            raise ValueError(
                "timing_ok must align with df: "
                f"len(timing_ok)={len(timing_ok)} len(df)={len(df)}"
            )

    return _coerce_timing_flag_series(timing_ok, column_name="time_ok")


def _build_timing_cache_key(build_time_ok: Callable[[str], pd.DataFrame], stock_code: str) -> tuple[object, str, str, str, int]:
    """
    Build the per-process timing cache key.

    By default the cache is scoped to the timing builder plus backtest window.
    Callables that truly vary by stock can opt into per-stock cache separation
    by setting `_timing_cache_by_stock = True`.
    """
    try:
        cfg = _load_get_config()()
        start_time = str(cfg.backtest.start_time)
        end_time = str(cfg.backtest.end_time)
        offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    except Exception:
        start_time = ""
        end_time = ""
        offset_days = 0
    cache_by_stock = bool(getattr(build_time_ok, "_timing_cache_by_stock", False))
    stock_key = str(stock_code or "") if cache_by_stock else ""
    return (build_time_ok, stock_key, start_time, end_time, offset_days)


def _should_apply_timing_in_trade_func() -> bool:
    """Read whether timing should be applied inside trade_function."""
    try:
        cfg = _load_get_config()()
        run_cfg = getattr(cfg, "run", None)
        value = getattr(run_cfg, "apply_timing_in_trade_function", None)
        if value is not None:
            return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}
    except Exception:
        pass
    return False


def _resolve_cached_timing_index_frame(
    build_time_ok: Callable[[str], pd.DataFrame],
    stock_code: str,
    *,
    cache: IndexTimingCache | None = None,
) -> pd.DataFrame:
    cache_state = _INDEX_TIMING_CACHE_STATE if cache is None else cache
    return cache_state.get_or_build(build_time_ok, stock_code)


@lru_cache(maxsize=1)
def _load_board_member_dict() -> dict:
    repo_root = Path(__file__).resolve().parent.parent
    json_path = repo_root / "data" / "ths_index_member_dict.json"
    if not json_path.exists():
        raise FileNotFoundError(f"未找到板块成分文件: {json_path}")
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"读取板块成分 JSON 失败: {json_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TypeError(f"板块成分 JSON 格式错误（需 dict），实际: {type(data).__name__}")
    return data


@lru_cache(maxsize=256)
def get_board_members(ths_index_code: str) -> Set[str]:
    """Read board members from the local member dictionary cache."""
    ths_index_code = str(ths_index_code or "").strip()
    if not ths_index_code:
        return set()

    data = _load_board_member_dict()
    members = data.get(ths_index_code) or data.get(ths_index_code.upper()) or data.get(ths_index_code.lower())
    if members is None:
        import logging as _logging

        _logging.getLogger(__name__).warning(
            "board_members_not_found: %s (not in ths_index_member_dict.json), returning empty set",
            ths_index_code,
        )
        return set()
    if not isinstance(members, (list, tuple)):
        raise TypeError(f"板块成分应为列表，{ths_index_code} 实际为 {type(members).__name__}")
    return {str(code).strip().upper() for code in members if str(code).strip()}


@lru_cache(maxsize=1)
def get_all_board_codes() -> Tuple[str, ...]:
    """Return all locally available board codes in stable sorted order."""
    data = _load_board_member_dict()
    return tuple(sorted(data.keys(), key=str.casefold))


def read_board_index_cached(
    ths_index_code: str,
    df: pd.DataFrame,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """Read THS board index data. Timing-result caching is handled elsewhere."""
    return _load_read_thsindex_daily_from_mysql()(
        ths_index_code,
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )


def apply_timing_filter(
    df: pd.DataFrame,
    *,
    build_time_ok: Callable[[str], pd.DataFrame] | None = None,
    use_index_timing: bool = False,
    apply_filter: Optional[bool] = None,
    timing_cache: IndexTimingCache | None = None,
) -> pd.Series:
    """
    Align timing signal and optionally apply it immediately.

    When apply_filter is False, this returns an all-True series and leaves the
    real timing decision to the later merge/topn stage.
    """
    apply_now = _should_apply_timing_in_trade_func() if apply_filter is None else bool(apply_filter)
    timing_ok = pd.Series(True, index=df.index, dtype=bool)

    if use_index_timing and apply_now:
        if build_time_ok is None:
            raise ValueError("build_time_ok is required when use_index_timing=True")

        stock_code = ""
        if COL_STOCK_CODE in df.columns:
            codes = df[COL_STOCK_CODE].dropna().astype(str).str.strip().unique()
            if len(codes) == 1:
                stock_code = codes[0]

        index_df = _resolve_cached_timing_index_frame(build_time_ok, stock_code, cache=timing_cache)

        idx_series = pd.Series(
            index_df["time_ok"].to_numpy(dtype=bool),
            index=index_df[COL_TRADE_DATE],
        )
        timing_ok = align_timing_signal(idx_series, df)
        df["time_ok"] = timing_ok
        return timing_ok.astype(bool)

    return pd.Series(True, index=df.index, dtype=bool)


def read_index_cached(
    symbol_code: str,
    df: pd.DataFrame,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """Read index data. Timing-result caching is handled by apply_timing_filter."""
    if start_date is None or end_date is None:
        if df.empty:
            raise ValueError("df is empty; cannot infer index date range.")
        start_ts = pd.Timestamp(df[COL_TRADE_DATE].iloc[0]).normalize()
        end_ts = pd.Timestamp(df[COL_TRADE_DATE].iloc[-1]).normalize()
        if start_date is None:
            start_date = start_ts.strftime("%Y%m%d")
        if end_date is None:
            end_date = end_ts.strftime("%Y%m%d")

    out = _load_read_daily_from_mysql()(
        str(symbol_code),
        symbol_type="index",
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )
    return out.copy()


__all__ = [
    "IndexTimingCache",
    "_should_apply_timing_in_trade_func",
    "align_timing_signal",
    "apply_timing_filter",
    "clear_timing_cache",
    "create_index_timing_cache",
    "get_all_board_codes",
    "get_board_members",
    "get_timing_cache_size",
    "read_board_index_cached",
    "read_index_cached",
]
