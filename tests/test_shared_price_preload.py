from __future__ import annotations

from unittest.mock import patch

import pandas as pd
import pytest

from core.exceptions import DataValidationError
from data.shared_price_preload import build_shared_price_frame_cache_from_mysql


pytestmark = pytest.mark.unit


def _price_frame(code: str) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": [code, code],
            "open": [10.0, 10.2],
            "high": [10.5, 10.7],
            "low": [9.8, 10.0],
            "close": [10.1, 10.4],
            "volume": [1000.0, 1200.0],
        }
    )


def test_build_shared_price_frame_cache_skips_expected_missing_data_when_allowed() -> None:
    def _fake_read(code: str, **_kwargs):
        if code == "BBB.SZ":
            raise DataValidationError("MySQL 查询列不存在: wanted_cols=['pre_close']")
        return _price_frame(code)

    with patch("data.shared_price_preload.read_ohlcv_from_mysql", side_effect=_fake_read):
        cache = build_shared_price_frame_cache_from_mysql(
            ["AAA.SZ", "BBB.SZ"],
            start_date="20240101",
            end_date="20240131",
            cfg=object(),
            allow_missing=True,
        )

    try:
        assert cache.available_codes() == {"AAA.SZ"}
        assert cache.slice_df("AAA.SZ", "20240102", "20240103") is not None
    finally:
        cache.cleanup()


def test_build_shared_price_frame_cache_reraises_unexpected_validation_errors() -> None:
    with patch(
        "data.shared_price_preload.read_ohlcv_from_mysql",
        side_effect=DataValidationError("trade_date 存在 NaT"),
    ):
        with pytest.raises(DataValidationError, match="trade_date 存在 NaT"):
            build_shared_price_frame_cache_from_mysql(
                ["AAA.SZ"],
                start_date="20240101",
                end_date="20240131",
                cfg=object(),
                allow_missing=True,
            )
