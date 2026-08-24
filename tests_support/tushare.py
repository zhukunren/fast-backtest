from __future__ import annotations

from collections.abc import Iterable

import pandas as pd


def stub_tushare_trade_calendar(monkeypatch, trade_days: Iterable[object]) -> None:
    """Install an in-process local-calendar double for legacy test callers.

    The helper name is retained so older tests do not need a coordinated rename.
    Runtime code no longer creates a TuShare client for calendar reads, so the
    double replaces the module's cached local-calendar loader instead.
    """
    import data.trade_calendar as trade_calendar

    days = pd.DatetimeIndex(pd.to_datetime(list(trade_days), errors="raise")).normalize()
    days = days.drop_duplicates().sort_values()

    def _cached_days(
        cal_start: str,
        cal_end: str,
        exchange: str,
        calendar_path,
        *,
        cache=None,
    ) -> tuple[pd.Timestamp, ...]:
        del exchange, calendar_path, cache
        start = pd.to_datetime(cal_start, format="%Y%m%d", errors="raise").normalize()
        end = pd.to_datetime(cal_end, format="%Y%m%d", errors="raise").normalize()
        selected = days[(days >= start) & (days <= end)]
        return tuple(selected.tolist())

    monkeypatch.setattr(trade_calendar, "_cached_trade_days", _cached_days)


__all__ = ["stub_tushare_trade_calendar"]
