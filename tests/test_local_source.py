from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.local_source import _read_local_daily


def test_read_local_daily_supports_alias_columns_and_date_window(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "trade_date": ["20240101", "20240102", "20240103", "20240104"],
            "ts_code": ["AAA.SZ"] * 4,
            "open": [10.0, 10.5, 10.8, 11.0],
            "high": [10.2, 10.7, 11.0, 11.2],
            "low": [9.8, 10.3, 10.6, 10.9],
            "close": [10.1, 10.6, 10.9, 11.1],
            "vol": [1000, 1100, 1200, 1300],
            "extra_col": [1, 2, 3, 4],
        }
    ).to_csv(prices_dir / "AAA.SZ.csv", index=False)

    df = _read_local_daily(
        local_dir,
        "AAA.SZ",
        start_date="20240102",
        end_date="20240103",
        columns=["trade_date", "stock_code", "close", "volume"],
    )

    assert df.columns.tolist() == ["trade_date", "stock_code", "close", "volume"]
    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert df["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ"]
    assert df["volume"].tolist() == [1100, 1200]
