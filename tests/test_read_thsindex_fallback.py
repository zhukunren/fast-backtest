from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest
from sqlalchemy.exc import OperationalError

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data import market_data


pytestmark = pytest.mark.unit


def _make_df(*, with_code: bool = False, volume_col: str | None = None) -> pd.DataFrame:
    data: dict[str, object] = {
        "trade_date": ["2024-01-02", "2024-01-03"],
        "open": [10.0, 10.5],
        "high": [10.8, 11.0],
        "low": [9.9, 10.2],
        "close": [10.6, 10.9],
    }
    if with_code:
        data["ts_code"] = ["883300.TI", "883300.TI"]
    if volume_col is not None:
        data[volume_col] = [1000, 1200]
    return pd.DataFrame(
        data
    )


def _fake_read_sql(query, con=None, params=None):
    query_str = str(query)
    if "volume" in query_str:
        raise OperationalError(query_str, params, Exception("Unknown column 'volume' in 'field list'"))
    if "`vol`" in query_str:
        raise OperationalError(query_str, params, Exception("Unknown column 'vol' in 'field list'"))
    return _make_df()


def test_build_thsindex_mysql_column_candidates_preserves_order_and_volume_fallback_chain() -> None:
    candidates = market_data._build_ths_index_mysql_column_candidates(
        ["ths_index_code", "close", "volume", "close", "VOLUME"]
    )

    assert candidates == [
        ["trade_date", "ts_code", "close", "volume"],
        ["trade_date", "ts_code", "close", "vol"],
        ["trade_date", "ts_code", "close"],
    ]


def test_build_thsindex_volume_fallback_candidates_preserves_replace_then_drop_order() -> None:
    assert market_data._build_ths_index_volume_fallback_candidates(
        ["trade_date", "ts_code", "close", "volume"]
    ) == [
        ["trade_date", "ts_code", "close", "vol"],
        ["trade_date", "ts_code", "close"],
    ]


def test_build_thsindex_mysql_column_candidates_returns_single_none_for_full_row_reads() -> None:
    assert market_data._build_ths_index_mysql_column_candidates(None) == [None]


def test_thsindex_daily_table_candidates_preserve_primary_then_underscore_fallback() -> None:
    assert market_data._ths_index_daily_table_candidates("883300.TI") == ["883300.TI", "883300_TI"]
    assert market_data._ths_index_daily_table_candidates("883300_TI") == ["883300_TI"]


def test_read_thsindex_mysql_retries_underscore_table_after_primary_table_missing() -> None:
    cfg = SimpleNamespace(mysql=SimpleNamespace(ths_index_db="ths_index_daily"))
    table_names: list[str] = []

    def _fake_read_query_frame(*, table_name, **kwargs):
        table_names.append(table_name)
        if table_name == "883300.TI":
            raise FileNotFoundError("missing primary table")
        return _make_df(with_code=True, volume_col="vol")

    with patch("data.market_data._try_read_local_market_daily", return_value=None), patch(
        "data.market_data.get_config", return_value=cfg
    ), patch("data.market_data._get_mysql_engine", return_value=object()), patch(
        "data.market_data._read_mysql_query_frame", side_effect=_fake_read_query_frame
    ):
        df = market_data.read_thsindex_daily_from_mysql(
            "883300.TI",
            columns=["ths_index_code", "close", "volume"],
        )

    assert table_names == ["883300.TI", "883300_TI"]
    assert df.columns.tolist() == ["trade_date", "ths_index_code", "close", "volume"]
    assert df["ths_index_code"].tolist() == ["883300.TI", "883300.TI"]
    assert df["volume"].tolist() == [1000, 1200]


def test_finalize_thsindex_daily_frame_normalizes_code_and_promotes_volume() -> None:
    df = market_data._finalize_ths_index_daily_frame(
        pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "ts_code": ["883300.TI"],
                "close": [10.6],
                "vol": [1000],
            }
        ),
        ["trade_date", "ths_index_code", "close", "volume"],
    )

    assert df.columns.tolist() == ["trade_date", "ths_index_code", "close", "volume"]
    assert df["ths_index_code"].tolist() == ["883300.TI"]
    assert df["volume"].tolist() == [1000]


def test_try_read_local_thsindex_daily_reads_full_local_frame_then_applies_finalizer() -> None:
    local_df = pd.DataFrame({"trade_date": ["2024-01-02"], "stock_code": ["883300.TI"]})
    finalized = pd.DataFrame({"trade_date": ["2024-01-02"], "ths_index_code": ["883300.TI"]})

    with patch("data.market_data._try_read_local_market_daily", return_value=local_df) as local_mock, patch(
        "data.market_data._finalize_ths_index_daily_frame",
        return_value=finalized,
    ) as finalize_mock:
        df = market_data._try_read_local_thsindex_daily(
            "883300.TI",
            start_date="20240101",
            end_date="20240131",
            columns=["trade_date", "ths_index_code"],
        )

    assert df is finalized
    local_mock.assert_called_once_with(
        "883300.TI",
        start_date="20240101",
        end_date="20240131",
        columns=None,
    )
    finalize_mock.assert_called_once_with(local_df, ["trade_date", "ths_index_code"])


def test_read_thsindex_mysql_fallback_promotes_vol_to_canonical_volume() -> None:
    cfg = SimpleNamespace(mysql=SimpleNamespace(ths_index_db="ths_index_daily"))
    queries: list[str] = []

    def _fake_read_sql_with_vol(query, con=None, params=None):
        query_str = str(query)
        queries.append(query_str)
        if "volume" in query_str:
            raise OperationalError(query_str, params, Exception("Unknown column 'volume' in 'field list'"))
        return _make_df(with_code=True, volume_col="vol")

    with patch("data.market_data.get_config", return_value=cfg), patch(
        "data.market_data._get_mysql_engine", return_value=object()
    ), patch("data.market_data.pd.read_sql", side_effect=_fake_read_sql_with_vol):
        df = market_data.read_thsindex_daily_from_mysql(
            "883300.TI",
            start_date="20240101",
            end_date="20240131",
            columns=["ths_index_code", "close", "volume"],
        )

    assert len(queries) == 2
    assert "`volume`" in queries[0]
    assert "`vol`" in queries[1]
    assert df.columns.tolist() == ["trade_date", "ths_index_code", "close", "volume"]
    assert df["ths_index_code"].tolist() == ["883300.TI", "883300.TI"]
    assert df["volume"].tolist() == [1000, 1200]


def test_read_thsindex_mysql_fallback_drops_volume_after_all_aliases_fail() -> None:
    cfg = SimpleNamespace(mysql=SimpleNamespace(ths_index_db="ths_index_daily"))
    queries: list[str] = []

    def _fake_read_sql_drop_volume(query, con=None, params=None):
        query_str = str(query)
        queries.append(query_str)
        if "volume" in query_str:
            raise OperationalError(query_str, params, Exception("Unknown column 'volume' in 'field list'"))
        if "`vol`" in query_str:
            raise OperationalError(query_str, params, Exception("Unknown column 'vol' in 'field list'"))
        return _make_df(with_code=True)

    with patch("data.market_data.get_config", return_value=cfg), patch(
        "data.market_data._get_mysql_engine", return_value=object()
    ), patch("data.market_data.pd.read_sql", side_effect=_fake_read_sql_drop_volume):
        df = market_data.read_thsindex_daily_from_mysql(
            "883300.TI",
            start_date="20240101",
            end_date="20240131",
            columns=["ths_index_code", "close", "volume"],
        )

    assert len(queries) == 3
    assert "`volume`" in queries[0]
    assert "`vol`" in queries[1]
    assert "`volume`" not in queries[2]
    assert "`vol`" not in queries[2]
    assert df.columns.tolist() == ["trade_date", "ths_index_code", "close"]
    assert df["ths_index_code"].tolist() == ["883300.TI", "883300.TI"]


def main() -> None:
    cfg = SimpleNamespace(mysql=SimpleNamespace(ths_index_db="ths_index_daily"))
    with patch("data.market_data.get_config", return_value=cfg), patch(
        "data.market_data._get_mysql_engine", return_value=object()
    ), patch("data.market_data.pd.read_sql", side_effect=_fake_read_sql):
        df = market_data.read_thsindex_daily_from_mysql(
            "883300.TI",
            start_date="20240101",
            end_date="20240131",
            columns=["trade_date", "close", "volume", "open", "high", "low"],
        )

    for col in ("trade_date", "open", "high", "low", "close"):
        if col not in df.columns:
            raise AssertionError(f"missing column: {col}")
    if "volume" in df.columns:
        raise AssertionError("volume should be dropped when missing")

    print("[OK] read_thsindex fallback")


if __name__ == "__main__":
    main()
