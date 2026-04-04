from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import data.trade_calendar as trade_calendar
from core.exceptions import DataValidationError
from data.trade_calendar import (
    _format_offset_clamp_warning,
    _parse_date_yyyymmdd_or_iso,
    compute_trade_date_offset,
)


pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("", None),
        ("20240102", pd.Timestamp("2024-01-02")),
        ("2024-01-03", pd.Timestamp("2024-01-03")),
        (dt.date(2024, 1, 4), pd.Timestamp("2024-01-04")),
        (dt.datetime(2024, 1, 5, 13, 20), pd.Timestamp("2024-01-05")),
    ],
)
def test_parse_date_yyyymmdd_or_iso_keeps_current_inputs(value, expected) -> None:
    assert _parse_date_yyyymmdd_or_iso(value) == expected


def test_compute_trade_date_offset_returns_original_window_when_offset_non_positive() -> None:
    assert compute_trade_date_offset("20240102", "20240131", 0) == ("20240102", "20240131")


def test_compute_trade_date_offset_raises_when_offset_exceeds_calendar_without_clamp() -> None:
    trade_days = tuple(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]))

    with patch("data.trade_calendar._resolve_tushare_runtime", return_value=("", "")), patch(
        "data.trade_calendar._cached_trade_days", return_value=trade_days
    ):
        with pytest.raises(DataValidationError, match="offset_days 超出交易日历范围"):
            compute_trade_date_offset("20240103", "20240103", 2, allow_clamp=False)


def test_compute_trade_date_offset_clamps_and_logs_once_when_enabled() -> None:
    old_warned = trade_calendar._OFFSET_CLAMP_WARNED
    trade_days = tuple(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]))
    try:
        trade_calendar._OFFSET_CLAMP_WARNED = False
        with patch("data.trade_calendar._resolve_tushare_runtime", return_value=("", "")), patch(
            "data.trade_calendar._cached_trade_days", return_value=trade_days
        ), patch("builtins.print") as print_mock:
            first = compute_trade_date_offset(
                "20240103",
                "20240103",
                2,
                allow_clamp=True,
                stock_code="AAA.SZ",
                offset_clamp_log=True,
            )
            second = compute_trade_date_offset(
                "20240103",
                "20240103",
                2,
                allow_clamp=True,
                stock_code="AAA.SZ",
                offset_clamp_log=True,
            )
    finally:
        trade_calendar._OFFSET_CLAMP_WARNED = old_warned

    assert first == ("20240102", "20240104")
    assert second == ("20240102", "20240104")
    print_mock.assert_called_once_with(
        _format_offset_clamp_warning(
            stock_code="AAA.SZ",
            start_day=pd.Timestamp("2024-01-02"),
            end_day=pd.Timestamp("2024-01-04"),
        )
    )


def test_compute_trade_date_offset_clamps_without_logging_when_disabled() -> None:
    old_warned = trade_calendar._OFFSET_CLAMP_WARNED
    trade_days = tuple(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]))
    try:
        trade_calendar._OFFSET_CLAMP_WARNED = False
        with patch("data.trade_calendar._resolve_tushare_runtime", return_value=("", "")), patch(
            "data.trade_calendar._cached_trade_days", return_value=trade_days
        ), patch("builtins.print") as print_mock:
            result = compute_trade_date_offset(
                "20240103",
                "20240103",
                2,
                allow_clamp=True,
                stock_code="AAA.SZ",
                offset_clamp_log=False,
            )
    finally:
        trade_calendar._OFFSET_CLAMP_WARNED = old_warned

    assert result == ("20240102", "20240104")
    print_mock.assert_not_called()
