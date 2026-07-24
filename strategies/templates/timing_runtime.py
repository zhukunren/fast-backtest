from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd

from core.timing_flags import coerce_timing_flag_series
from data.timing_readers import read_board_index_for_timing, read_index_for_timing


TimingSignalHook = Callable[[pd.DataFrame], pd.Series]

_INDEX_COLUMNS = ["trade_date", "close", "volume", "amount", "high", "low", "open"]
_BOARD_COLUMNS = ["trade_date", "close", "volume", "open", "high", "low"]


def resolve_backtest_window(symbol_code: str) -> tuple[Any, str, str]:
    """Return cfg/start/end with offset handled once in the fixed runtime layer."""
    from config import get_session_config
    from data import compute_trade_date_offset

    cfg = get_session_config()
    start_date = str(cfg.backtest.start_time)
    end_date = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days > 0:
        start_date, end_date = compute_trade_date_offset(
            start_date,
            end_date,
            offset_days,
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code=symbol_code,
        )
    return cfg, start_date, end_date


def _backtest_window(symbol_code: str) -> tuple[Any, str, str]:
    return resolve_backtest_window(symbol_code)


def _normalize_timing_input(df: pd.DataFrame, *, code: str, source: str) -> pd.DataFrame:
    if df is None or df.empty:
        raise ValueError(f"{source} data empty for timing filter: {code}")
    if "trade_date" not in df.columns or "close" not in df.columns:
        raise ValueError(f"{source} data missing columns: {df.columns.tolist()}")

    out = df.copy()
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise").dt.normalize()
    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    out["close"] = pd.to_numeric(out["close"], errors="raise")
    return out


def _coerce_hook_signal(signal: object, *, index: pd.Index, column_name: str) -> pd.Series:
    """Let AI hooks return any Series-like object, then enforce a bool signal."""
    series = pd.Series(signal, index=index)
    return pd.Series(
        coerce_timing_flag_series(series, column_name=column_name).to_numpy(dtype=bool),
        index=index,
    )


def build_index_time_ok(
    *,
    strategy_meta: dict[str, Any],
    build_index_timing_signal: TimingSignalHook,
    stock_code: str,
) -> pd.DataFrame:
    """Read index bars and ask the strategy hook for the final time_ok signal."""
    code = str(stock_code or "").strip().upper() or "UNKNOWN"
    index_code = str(strategy_meta.get("index_code", "399006.SZ") or "399006.SZ").strip()
    columns = list(strategy_meta.get("index_timing_columns") or _INDEX_COLUMNS)
    cfg, start_date, end_date = _backtest_window(code)

    index_df = read_index_for_timing(
        index_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        cfg=cfg,
    )
    out = _normalize_timing_input(index_df, code=index_code, source="index")
    out["time_ok"] = _coerce_hook_signal(
        build_index_timing_signal(out.copy()),
        index=out.index,
        column_name="time_ok",
    )
    return out


def build_board_time_ok(
    *,
    strategy_meta: dict[str, Any],
    build_board_timing_signal: TimingSignalHook,
    board_code: str,
) -> pd.DataFrame:
    """Read board index bars and ask the strategy hook for board_time_ok."""
    code = str(board_code or "").strip()
    if not code:
        raise ValueError("board_code 不能为空，请在 STRATEGY_META['board_index_codes'] 配置。")

    columns = list(strategy_meta.get("board_timing_columns") or _BOARD_COLUMNS)
    cfg, start_date, end_date = _backtest_window(code)
    board_df = read_board_index_for_timing(
        code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=columns,
        cfg=cfg,
    )
    out = _normalize_timing_input(board_df, code=code, source="board index")
    board_signal = _coerce_hook_signal(
        build_board_timing_signal(out.copy()),
        index=out.index,
        column_name="board_time_ok",
    )
    out["board_time_ok"] = board_signal
    out["time_ok"] = board_signal
    return out.loc[:, ["trade_date", "time_ok", "board_time_ok"]].copy()


__all__ = [
    "TimingSignalHook",
    "build_board_time_ok",
    "build_index_time_ok",
    "resolve_backtest_window",
]
