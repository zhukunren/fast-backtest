from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backtest.allocation.static_contracts import validate_explicit_trade_days
from backtest.trade_calendar import (
    clip_trade_days_to_range,
    extract_frame_date_range,
    normalize_trade_days,
    normalize_trade_days_index,
)
from core.exceptions import DataValidationError

pytestmark = pytest.mark.unit


def _calendar_container(kind: str, values):
    if kind == "index":
        return pd.DatetimeIndex(values)
    if kind in {"trade_date", "cal_date"}:
        return pd.DataFrame({kind: values})
    return values


@pytest.mark.parametrize("kind", ["list", "index", "trade_date", "cal_date"])
def test_normalized_calendar_is_independent_of_container_and_preserves_input(kind: str) -> None:
    values = [pd.Timestamp("2024-01-04 13:00"), pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-04")]
    calendar = _calendar_container(kind, values)
    expected = pd.DatetimeIndex(["2024-01-02", "2024-01-04"])
    actual = normalize_trade_days_index(calendar)
    assert actual.equals(expected)
    assert normalize_trade_days(calendar) == expected.to_list()
    if isinstance(calendar, pd.DataFrame):
        assert calendar.iloc[:, 0].to_list() == values
    else:
        assert list(calendar) == values


@pytest.mark.parametrize("kind", ["list", "index", "trade_date", "cal_date"])
@pytest.mark.parametrize("missing", [None, np.nan, pd.NaT, np.datetime64("NaT", "ns"), "NaT", ""])
def test_calendar_rejects_missing_dates_consistently(kind: str, missing) -> None:
    calendar = _calendar_container(kind, [pd.Timestamp("2024-01-02"), missing, pd.Timestamp("2024-01-04")])
    with pytest.raises(DataValidationError, match="portfolio_calendar"):
        normalize_trade_days_index(calendar, name="portfolio_calendar")


@pytest.mark.parametrize("kind", ["list", "index", "trade_date", "cal_date"])
def test_calendar_rejects_timezone_conversion_of_trading_dates(kind: str) -> None:
    values = [pd.Timestamp("2024-01-02", tz="Asia/Shanghai")]
    with pytest.raises(DataValidationError, match="timezone-naive"):
        normalize_trade_days_index(_calendar_container(kind, values))


@pytest.mark.parametrize("numeric", [20240102, 1.0, True, np.int64(20240102)])
@pytest.mark.parametrize("normalize", [normalize_trade_days_index, validate_explicit_trade_days])
def test_calendar_rejects_numbers_instead_of_interpreting_them_as_epoch_nanoseconds(numeric, normalize) -> None:
    with pytest.raises(DataValidationError, match="numeric"):
        normalize([numeric])


@pytest.mark.parametrize("calendar", ["2024-01-02", 123, {"2024-01-02"}, {"2024-01-02": 1}, object()])
def test_calendar_rejects_scalar_or_unordered_inputs(calendar) -> None:
    with pytest.raises(DataValidationError, match="ordered sequence"):
        normalize_trade_days_index(calendar)


@pytest.mark.parametrize("normalize", [normalize_trade_days_index, validate_explicit_trade_days])
def test_calendar_reports_invalid_dates_as_domain_errors(normalize) -> None:
    with pytest.raises(DataValidationError, match="valid dates"):
        normalize(["not-a-date"])


def test_calendar_uses_the_same_values_for_generator_inputs() -> None:
    assert normalize_trade_days_index(day for day in ("2024-01-04", "2024-01-02")).equals(
        pd.DatetimeIndex(["2024-01-02", "2024-01-04"])
    )


@pytest.mark.parametrize(
    "calendar",
    [pd.DatetimeIndex([pd.Timestamp.min]), pd.DatetimeIndex(np.array(["2500-01-02"], dtype="datetime64[s]"))],
)
def test_daily_labels_outside_nanosecond_range_cannot_wrap_into_another_century(calendar) -> None:
    with pytest.raises(DataValidationError, match="nanosecond range"):
        normalize_trade_days_index(calendar)


@pytest.mark.parametrize("invalid", [pd.NaT, "not-a-date", pd.Timestamp("2024-01-02", tz="UTC")])
@pytest.mark.parametrize("bound", ["start_date", "end_date"])
def test_explicit_calendar_rejects_invalid_window_bounds(invalid, bound: str) -> None:
    with pytest.raises(DataValidationError, match=bound):
        validate_explicit_trade_days(["2024-01-02"], **{bound: invalid})


def test_explicit_calendar_keeps_strict_order_and_window_checks() -> None:
    with pytest.raises(DataValidationError, match="sorted"):
        validate_explicit_trade_days(["2024-01-04", "2024-01-02"])
    with pytest.raises(DataValidationError, match="duplicate"):
        validate_explicit_trade_days(["2024-01-02", "2024-01-02 12:00"])
    with pytest.raises(DataValidationError, match="outside the requested window"):
        validate_explicit_trade_days(["2024-01-02"], start_date="2024-01-03")
    with pytest.raises(DataValidationError, match="start_date > end_date"):
        validate_explicit_trade_days(["2024-01-02"], start_date="2024-01-04", end_date="2024-01-01")


def test_frame_date_range_and_clipping_use_validated_trading_dates() -> None:
    frame = pd.DataFrame({"trade_date": ["2024-01-04", "2024-01-02", "2024-01-04"]})
    assert extract_frame_date_range(frame) == (pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-04"))
    assert clip_trade_days_to_range(
        [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-04")],
        start=pd.Timestamp("2024-01-03"),
        end=pd.Timestamp("2024-01-04 12:00"),
    ) == [pd.Timestamp("2024-01-04")]
    assert extract_frame_date_range(None) is None
    assert extract_frame_date_range(pd.DataFrame()) is None
    with pytest.raises(DataValidationError):
        extract_frame_date_range(pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02"), pd.NaT]}))
    with pytest.raises(DataValidationError):
        clip_trade_days_to_range([pd.Timestamp("2024-01-02")], start=pd.NaT, end=pd.Timestamp("2024-01-04"))
