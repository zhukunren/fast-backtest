"""
Signal processing shared helpers.
"""
from __future__ import annotations

import importlib

import pandas as pd

from core.exceptions import DataValidationError
from core.reset_registry import register_reset_callback
from core.timing_flags import coerce_timing_flag_series

from core.constants import COL_TRADE_DATE

_BOARD_TIME_CACHE: dict[tuple[int, str, str, str, int], pd.Series] = {}


def _load_get_config():
    config_module = importlib.import_module("config")
    get_config = getattr(config_module, "get_config", None)
    if not callable(get_config):
        raise RuntimeError("config.get_config 不可用。")
    return get_config


def _build_board_time_cache_key(build_board_time_ok, board_code: str) -> tuple[int, str, str, str, int]:
    try:
        cfg = _load_get_config()()
        start_time = str(cfg.backtest.start_time)
        end_time = str(cfg.backtest.end_time)
        offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    except Exception:
        start_time = ""
        end_time = ""
        offset_days = 0
    return (id(build_board_time_ok), str(board_code), start_time, end_time, offset_days)


def _build_board_time_series(board_df: pd.DataFrame, *, board_code: str) -> pd.Series:
    if board_df is None or board_df.empty:
        raise DataValidationError(f"板块指数数据为空: {board_code}")
    if COL_TRADE_DATE not in board_df.columns:
        raise DataValidationError(f"板块指数缺少列 {COL_TRADE_DATE}: {board_code}")

    value_col = "board_time_ok" if "board_time_ok" in board_df.columns else "time_ok"
    if value_col not in board_df.columns:
        raise DataValidationError(f"板块指数缺少列 board_time_ok/time_ok: {board_code}")

    out = pd.Series(
        coerce_timing_flag_series(
            board_df[value_col],
            column_name=value_col,
            error_cls=DataValidationError,
        ).to_numpy(dtype=bool),
        index=pd.to_datetime(board_df[COL_TRADE_DATE], errors="raise").dt.normalize(),
    )
    return out[~out.index.duplicated(keep="last")]


def get_board_time_series_cached(build_board_time_ok, board_code: str) -> pd.Series:
    """
    Cache board timing series by (callable identity, board code).

    The cache is intentionally scoped to the exact builder callable instead of
    only `board_code`, so different strategies can reuse their own board timing
    results without accidentally sharing precomputed frames across strategies.
    """
    key = _build_board_time_cache_key(build_board_time_ok, board_code)
    cached = _BOARD_TIME_CACHE.get(key)
    if cached is not None:
        return cached

    out = _build_board_time_series(build_board_time_ok(board_code), board_code=board_code)
    _BOARD_TIME_CACHE[key] = out
    return out


def clear_board_time_cache() -> None:
    _BOARD_TIME_CACHE.clear()


register_reset_callback(
    "backtest.signal.board_cache.clear_board_time_cache",
    clear_board_time_cache,
)


__all__ = [
    "clear_board_time_cache",
    "get_board_time_series_cached",
]
