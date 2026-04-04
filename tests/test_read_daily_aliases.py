from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.market_data import read_daily_from_mysql


pytestmark = pytest.mark.unit


def _make_cfg():
    return SimpleNamespace(mysql=SimpleNamespace(stock_db="stock_data", index_db="index_data"))


def test_read_daily_mysql_inserts_trade_date_and_renames_ts_code_alias() -> None:
    queries: list[str] = []
    cfg = _make_cfg()

    def _fake_read_sql(query, con=None, params=None):
        queries.append(str(query))
        return pd.DataFrame(
            {
                "trade_date": ["2024-01-02"],
                "close": [10.5],
            }
        )

    with patch("data.market_data._get_mysql_engine", return_value=object()), patch(
        "data.market_data.pd.read_sql", side_effect=_fake_read_sql
    ):
        df = read_daily_from_mysql("AAA.SZ", columns=["close"], cfg=cfg)

    assert queries == ["SELECT `trade_date`, `close` FROM `AAA_SZ`"]
    assert df.columns.tolist() == ["trade_date", "close"]
    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102"]


def test_read_daily_mysql_dedupes_stock_code_aliases_in_requested_columns() -> None:
    queries: list[str] = []
    cfg = _make_cfg()

    def _fake_read_sql(query, con=None, params=None):
        queries.append(str(query))
        return pd.DataFrame(
            {
                "trade_date": ["2024-01-02"],
                "ts_code": ["AAA.SZ"],
                "close": [10.5],
            }
        )

    with patch("data.market_data._get_mysql_engine", return_value=object()), patch(
        "data.market_data.pd.read_sql", side_effect=_fake_read_sql
    ):
        df = read_daily_from_mysql(
            "AAA.SZ",
            columns=["close", "stock_code", "Stock_Code", "close", "", None],
            cfg=cfg,
        )

    assert queries == ["SELECT `trade_date`, `close`, `ts_code` FROM `AAA_SZ`"]
    assert df.columns.tolist() == ["trade_date", "stock_code", "close"]
    assert df["stock_code"].tolist() == ["AAA.SZ"]
