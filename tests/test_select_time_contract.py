from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exceptions import DataValidationError
from data.universe_utils import (
    _coerce_select_time_trade_dates,
    _parse_select_time_boundary,
    _select_time_by_frame_structure,
    _resolve_select_time_window,
    _select_time_from_datetime_index,
    _select_time_from_trade_date_column,
    select_time,
)


pytestmark = pytest.mark.unit


def test_parse_select_time_boundary_accepts_yyyymmdd_and_timestamp() -> None:
    assert _parse_select_time_boundary("20240102") == pd.Timestamp("2024-01-02")
    assert _parse_select_time_boundary(pd.Timestamp("2024-01-03")) == pd.Timestamp("2024-01-03")


def test_resolve_select_time_window_parses_boundaries_and_rejects_descending_order() -> None:
    start, end = _resolve_select_time_window("20240102", "2024-01-03")

    assert start == pd.Timestamp("2024-01-02")
    assert end == pd.Timestamp("2024-01-03")

    with pytest.raises(DataValidationError, match="start_time 不能晚于 end_time"):
        _resolve_select_time_window("20240105", "20240103")


def test_coerce_select_time_trade_dates_supports_supported_string_formats() -> None:
    yyyymmdd = _coerce_select_time_trade_dates(pd.Series(["20240102", "20240103"]))
    yy_mm_dd = _coerce_select_time_trade_dates(pd.Series(["24/01/02", "24/01/03"]))

    assert yyyymmdd.dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert yy_mm_dd.dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]


def test_select_time_from_trade_date_column_filters_inclusive_window() -> None:
    df = pd.DataFrame(
        {
            "trade_date": ["24/01/02", "24/01/03", "24/01/05"],
            "close": [10.0, 10.5, 11.0],
        }
    )

    result = _select_time_from_trade_date_column(
        df,
        start=pd.Timestamp("2024-01-03"),
        end=pd.Timestamp("2024-01-04"),
    )

    assert result["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240103"]
    assert result["close"].tolist() == [10.5]


def test_select_time_from_datetime_index_filters_inclusive_window() -> None:
    df = pd.DataFrame(
        {"close": [10.0, 10.5, 11.0]},
        index=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-05"]),
    )

    result = _select_time_from_datetime_index(
        df,
        start=pd.Timestamp("2024-01-03"),
        end=pd.Timestamp("2024-01-04"),
    )

    assert result.index.tolist() == [pd.Timestamp("2024-01-03")]
    assert result["close"].tolist() == [10.5]


def test_select_time_by_frame_structure_prefers_trade_date_column_over_datetime_index() -> None:
    df = pd.DataFrame(
        {
            "trade_date": ["20240102", "20240104"],
            "close": [10.0, 10.5],
        },
        index=pd.to_datetime(["2024-01-03", "2024-01-04"]),
    )

    result = _select_time_by_frame_structure(
        df,
        start=pd.Timestamp("2024-01-02"),
        end=pd.Timestamp("2024-01-03"),
    )

    assert result["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102"]
    assert result["close"].tolist() == [10.0]


def test_select_time_supports_yy_mm_dd_trade_date_strings() -> None:
    df = pd.DataFrame(
        {
            "trade_date": ["24/01/02", "24/01/03", "24/01/05"],
            "close": [10.0, 10.5, 11.0],
        }
    )

    result = select_time(df, start_time="20240103", end_time="20240104")

    assert result["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240103"]
    assert result["close"].tolist() == [10.5]


def test_select_time_rejects_invalid_boundary_and_missing_trade_date() -> None:
    df = pd.DataFrame({"value": [1, 2, 3]})

    with pytest.raises(DataValidationError, match="无法解析日期"):
        select_time(pd.DataFrame({"trade_date": ["20240102"]}), start_time="bad-date", end_time="20240103")

    with pytest.raises(DataValidationError, match="既不存在 'trade_date' 列"):
        select_time(df, start_time="20240101", end_time="20240103")
