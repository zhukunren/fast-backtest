from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engine_one_stock_data import (
    _candidate_symbol_types,
    _coerce_runtime_trade_dates,
    _is_expected_missing_data_error,
    _is_probable_index_code,
    _parse_trade_day_yyyymmdd,
)
from core.exceptions import PriceDataError


pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("stock_code", "expected"),
    [
        ("000300.SH", True),
        ("399001.sz", True),
        ("300001.SZ", False),
        ("BAD.CODE", False),
        ("000300", False),
    ],
)
def test_is_probable_index_code_matches_current_heuristic(stock_code: str, expected: bool) -> None:
    assert _is_probable_index_code(stock_code) is expected


def test_candidate_symbol_types_adds_index_only_for_probable_index_codes() -> None:
    assert _candidate_symbol_types("000300.SH") == ["stock", "index"]
    assert _candidate_symbol_types("300001.SZ") == ["stock"]


def test_parse_trade_day_yyyymmdd_normalizes_to_midnight_timestamp() -> None:
    assert _parse_trade_day_yyyymmdd("20240102") == pd.Timestamp("2024-01-02")


def test_coerce_runtime_trade_dates_preserves_datetime_series_and_normalizes_strings() -> None:
    dt_series = pd.Series(pd.to_datetime(["2024-01-02 09:30:00"]))
    str_series = pd.Series(["2024-01-02 09:30:00"])

    assert _coerce_runtime_trade_dates(dt_series).equals(dt_series)
    assert _coerce_runtime_trade_dates(str_series).equals(pd.Series(pd.to_datetime(["2024-01-02"])))


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (FileNotFoundError("missing"), True),
        (PriceDataError("empty"), True),
        (RuntimeError("查询结果为空"), True),
        (RuntimeError("no such table"), True),
        (RuntimeError("MySQL 查询列不存在: db='stock_data' table='301599_SZ' wanted_cols=['open']"), True),
        (RuntimeError("行情缺少配置列: ['open', 'high']"), True),
        (RuntimeError("Unknown column 'open' in 'field list'"), True),
        (RuntimeError("permission denied"), False),
    ],
)
def test_is_expected_missing_data_error_uses_stable_hints(exc: Exception, expected: bool) -> None:
    assert _is_expected_missing_data_error(exc) is expected
