from pathlib import Path
import sys
from unittest.mock import patch

import pandas as pd

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exceptions import DataValidationError
from data import market_data


def _make_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 11.0],
            "high": [10.5, 11.5],
            "low": [9.8, 10.8],
            "close": [10.2, 11.2],
            "volume": [1000, 1200],
        }
    )


def _fake_read_daily(
    symbol_code: str,
    symbol_type: str = "stock",
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    if columns and "stock_name" in columns:
        raise DataValidationError(
            "MySQL 查询列不存在: db='stock_data' table='AAA_SZ' wanted_cols=['stock_name']"
        )
    return _make_df()


def main() -> None:
    with patch("data.market_data.read_daily_from_mysql", side_effect=_fake_read_daily):
        df = market_data.read_ohlcv_from_mysql("AAA.SZ", start_date="20240101", end_date="20240131")

    if "stock_name" in df.columns:
        raise AssertionError("stock_name should be dropped when missing")
    for col in ("trade_date", "stock_code", "open", "high", "low", "close", "volume"):
        if col not in df.columns:
            raise AssertionError(f"missing column: {col}")

    print("[OK] read_ohlcv fallback")


if __name__ == "__main__":
    main()
