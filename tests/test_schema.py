from __future__ import annotations

import pandas as pd
import pytest

from core.dataframe_schema import normalize_price_frame, normalize_signal_frame, normalize_signal_output
from core.exceptions import DataValidationError


def _signal_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": [" 000001.SZ ", "000001.SZ"],
            "direction": ["BUY", "sell"],
            "score": [1.0, 2.0],
            "buy_signal_raw": [True, False],
            "sell_signal_raw": [False, True],
        }
    )


def test_normalize_signal_output_normalizes_keys_and_direction() -> None:
    normalized = normalize_signal_output(_signal_frame(), sort_spec=["-score"])

    assert normalized["stock_code"].tolist() == ["000001.SZ", "000001.SZ"]
    assert normalized["direction"].tolist() == ["buy", "sell"]
    assert pd.api.types.is_datetime64_any_dtype(normalized["trade_date"])


def test_normalize_signal_frame_rejects_invalid_direction() -> None:
    bad = _signal_frame().iloc[:1].assign(direction="HOLD")

    with pytest.raises(DataValidationError, match="direction invalid"):
        normalize_signal_frame(bad)


def test_normalize_signal_output_requires_raw_signal_columns() -> None:
    bad = _signal_frame().drop(columns=["buy_signal_raw"])

    with pytest.raises(DataValidationError, match="buy_signal_raw/sell_signal_raw"):
        normalize_signal_output(bad, sort_spec=["-score"])


def test_normalize_signal_output_requires_sort_columns() -> None:
    with pytest.raises(DataValidationError, match="sort_spec columns"):
        normalize_signal_output(_signal_frame(), sort_spec=["-missing_score"])


def test_normalize_price_frame_normalizes_columns_and_direction() -> None:
    price_df = pd.DataFrame(
        {
            "TRADE_DATE": ["2024-01-02", "2024-01-03"],
            "STOCK_CODE": ["000001.SZ", "000001.SZ"],
            "OPEN": [1.0, 2.0],
            "HIGH": [1.1, 2.1],
            "LOW": [0.9, 1.9],
            "CLOSE": [1.05, 2.05],
            "direction": [None, "buy"],
        }
    )

    normalized = normalize_price_frame(price_df, stock_code="000001.SZ", source="test")

    assert normalized.columns.tolist() == ["trade_date", "stock_code", "open", "close", "high", "low", "direction"]
    assert normalized["direction"].tolist() == ["", "buy"]


@pytest.mark.parametrize("dtype", ["float64", "int64", "Float64", "Int64", "object"])
def test_price_normalization_preserves_numeric_conversion_and_input(dtype: str) -> None:
    price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03", "2024-01-02"]),
            "stock_code": ["000001.SZ"] * 2,
            "direction": ["", "buy"],
            **{col: pd.Series([2, 1], dtype=dtype) for col in ("open", "high", "low", "close")},
        }
    )
    original = price_df.copy(deep=True)
    result = normalize_price_frame(price_df)
    for col in ("open", "high", "low", "close"):
        expected = pd.to_numeric(original[col], errors="raise").iloc[::-1].reset_index(drop=True)
        pd.testing.assert_series_equal(result[col], expected)
    result.loc[0, "open"] = 99
    pd.testing.assert_frame_equal(price_df, original)


@pytest.mark.parametrize("failure", ["nan", "duplicate"])
def test_price_normalization_keeps_numeric_validation(failure: str) -> None:
    price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["000001.SZ"] * 2,
            "direction": [""] * 2,
            **{col: [1.0, 2.0] for col in ("open", "high", "low", "close")},
        }
    )
    if failure == "nan":
        price_df.loc[0, "open"] = float("nan")
    else:
        price_df.loc[1, "trade_date"] = price_df.loc[0, "trade_date"]
    with pytest.raises(DataValidationError, match="NaN|重复"):
        normalize_price_frame(price_df)
