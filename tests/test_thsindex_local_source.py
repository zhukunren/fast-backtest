from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.market_data import read_thsindex_daily_from_mysql
from tests_support import temporary_env


pytestmark = pytest.mark.unit


def test_read_thsindex_local_source_normalizes_code_and_volume_aliases(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "trade_date": ["20240103", "20240102"],
            "stock_code": ["883300.TI", "883300.TI"],
            "close": [10.9, 10.6],
            "vol": [1200, 1000],
        }
    ).to_csv(prices_dir / "883300.TI.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        df = read_thsindex_daily_from_mysql(
            "883300.TI",
            start_date="20240101",
            end_date="20240131",
            columns=["trade_date", "ths_index_code", "close", "volume"],
            cfg=None,
        )

    assert df.columns.tolist() == ["trade_date", "ths_index_code", "close", "volume"]
    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert df["ths_index_code"].tolist() == ["883300.TI", "883300.TI"]
    assert df["volume"].tolist() == [1000, 1200]


def test_read_thsindex_local_source_accepts_ts_code_alias(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    prices_dir = local_dir / "prices"
    prices_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "trade_date": ["20240102"],
            "ts_code": ["883300.TI"],
            "close": [10.6],
        }
    ).to_csv(prices_dir / "883300.TI.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        df = read_thsindex_daily_from_mysql(
            "883300.TI",
            columns=["trade_date", "ths_index_code", "close"],
            cfg=None,
        )

    assert df.columns.tolist() == ["trade_date", "ths_index_code", "close"]
    assert df["ths_index_code"].tolist() == ["883300.TI"]
