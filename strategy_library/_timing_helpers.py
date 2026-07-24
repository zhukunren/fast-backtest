from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from data.timing_readers import read_board_index_for_timing, read_index_for_timing


def resolve_backtest_window(symbol_code: str) -> tuple[object, str, str]:
    """Resolve the configured backtest window for strategy timing helpers."""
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
            stock_code=str(symbol_code or ""),
            cfg=cfg,
        )
    return cfg, start_date, end_date


def read_index_timing_frame(
    index_code: str,
    symbol_code: str,
    *,
    columns: Sequence[str] | None = None,
) -> pd.DataFrame:
    cfg, start_date, end_date = resolve_backtest_window(symbol_code)
    return read_index_for_timing(
        str(index_code),
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=list(columns) if columns is not None else None,
        cfg=cfg,
    )


def read_board_timing_frame(
    board_code: str,
    *,
    columns: Sequence[str] | None = None,
) -> pd.DataFrame:
    cfg, start_date, end_date = resolve_backtest_window(board_code)
    return read_board_index_for_timing(
        str(board_code),
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=list(columns) if columns is not None else None,
        cfg=cfg,
    )


def resolve_main_limit_percent_for_strategy() -> float:
    from config import get_session_config
    from trading.market_rules import resolve_main_limit_percent

    return resolve_main_limit_percent(cfg=get_session_config())


__all__ = [
    "read_board_timing_frame",
    "read_index_timing_frame",
    "resolve_main_limit_percent_for_strategy",
    "resolve_backtest_window",
]
