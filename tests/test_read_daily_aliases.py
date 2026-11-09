from __future__ import annotations

import sys
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pandas as pd
import pytest
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exceptions import DataSourceError, DataValidationError, PriceDataError
from data import market_data, market_data_frames, market_data_mysql
from data.market_data import read_daily_from_mysql

pytestmark = pytest.mark.unit


def _make_cfg():
    return SimpleNamespace(mysql=SimpleNamespace(stock_db="stock_data", index_db="index_data"))


def _mysql_context(
    *,
    db_name: str = "stock_data",
    code_label: str = "symbol_code",
    code_value: str = "AAA.SZ",
    start_date: str | None = "20240101",
    end_date: str | None = "20240131",
):
    return market_data._MysqlReadContext(
        db_name=db_name, code_label=code_label, code_value=code_value, start_date=start_date, end_date=end_date
    )


def test_mysql_read_context_is_frozen_and_slotted() -> None:
    context = _mysql_context()

    assert not hasattr(context, "__dict__")
    with pytest.raises(FrozenInstanceError):
        context.db_name = "other"  # type: ignore[misc]


def test_read_daily_mysql_inserts_trade_date_and_renames_ts_code_alias() -> None:
    queries: list[str] = []
    cfg = _make_cfg()

    def _fake_read_sql(query, con=None, params=None):
        queries.append(str(query))
        return pd.DataFrame({"trade_date": ["2024-01-02"], "close": [10.5]})

    with (
        patch("data.market_data._get_mysql_engine", return_value=object()),
        patch("data.market_data.pd.read_sql", side_effect=_fake_read_sql),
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
        return pd.DataFrame({"trade_date": ["2024-01-02"], "ts_code": ["AAA.SZ"], "close": [10.5]})

    with (
        patch("data.market_data._get_mysql_engine", return_value=object()),
        patch("data.market_data.pd.read_sql", side_effect=_fake_read_sql),
    ):
        df = read_daily_from_mysql("AAA.SZ", columns=["close", "stock_code", "Stock_Code", "close", "", None], cfg=cfg)

    assert queries == ["SELECT `trade_date`, `close`, `ts_code` FROM `AAA_SZ`"]
    assert df.columns.tolist() == ["trade_date", "stock_code", "close"]
    assert df["stock_code"].tolist() == ["AAA.SZ"]


def test_read_daily_mysql_preserves_exception_text_when_sqlalchemy_error_has_no_orig() -> None:
    cfg = _make_cfg()

    class _PlainSQLAlchemyError(SQLAlchemyError):
        pass

    def _fake_read_sql(query, con=None, params=None):
        raise _PlainSQLAlchemyError("plain db failure")

    with (
        patch("data.market_data._get_mysql_engine", return_value=object()),
        patch("data.market_data.pd.read_sql", side_effect=_fake_read_sql),
    ):
        with pytest.raises(DataSourceError) as exc_info:
            read_daily_from_mysql("AAA.SZ", columns=["close"], cfg=cfg)

    text = str(exc_info.value)
    assert "plain db failure" in text
    assert "err=None" not in text


def test_read_daily_mysql_missing_engine_message_preserves_symbol_label() -> None:
    cfg = _make_cfg()

    with patch("data.market_data._get_mysql_engine", return_value=None):
        with pytest.raises(DataSourceError, match=r"MySQL engine 为空: db='stock_data' symbol_code='AAA\.SZ'"):
            read_daily_from_mysql("AAA.SZ", columns=["close"], cfg=cfg)


def test_require_mysql_engine_returns_engine_and_preserves_context_on_missing_engine() -> None:
    cfg = _make_cfg()
    context = _mysql_context()

    with patch("data.market_data._get_mysql_engine", return_value=object()) as engine_mock:
        engine = market_data._require_mysql_engine(context, cfg=cfg)

    assert engine is not None
    engine_mock.assert_called_once_with("stock_data", cfg=cfg)

    with patch("data.market_data._get_mysql_engine", return_value=None):
        with pytest.raises(DataSourceError, match=r"MySQL engine 为空: db='stock_data' symbol_code='AAA\.SZ'"):
            market_data._require_mysql_engine(context, cfg=cfg)


def test_build_mysql_read_runtime_reuses_engine_guard_and_trade_window_parser() -> None:
    cfg = _make_cfg()
    context = _mysql_context(start_date="20240102")
    where = ["`trade_date` >= :start_date"]
    params = {"start_date": "20240102"}

    with (
        patch("data.market_data._require_mysql_engine", return_value=object()) as engine_mock,
        patch("data.market_data._build_trade_date_query_window", return_value=(where, params)) as window_mock,
    ):
        engine, resolved_where, resolved_params = market_data._build_mysql_read_runtime(context, cfg=cfg)

    assert engine is not None
    assert resolved_where == where
    assert resolved_params == params
    engine_mock.assert_called_once_with(context, cfg=cfg)
    window_mock.assert_called_once_with("20240102", "20240131")


@pytest.mark.parametrize(
    "reader,symbol,db",
    [
        ("read_daily_from_mysql", "AAA.SZ", "stock_data"),
        ("read_thsindex_daily_from_mysql", "883300.TI", "ths_daily"),
        ("read_thsindex_member_from_mysql", "883300.TI", "ths_members"),
        ("probe_ohlcv_availability", ["AAA.SZ"], "stock_data"),
    ],
)
def test_mysql_readers_resolve_injected_configuration_once(reader, symbol, db) -> None:
    cfg = _make_cfg()
    cfg.mysql.ths_index_db, cfg.mysql.ths_index_member_db = "ths_daily", "ths_members"
    loader = Mock(return_value=cfg)
    engine = MagicMock()
    frame = pd.DataFrame({"trade_date": ["20240102"], "row_count": [1]})
    with (
        patch("data.market_data._get_local_data_dir", return_value=None),
        patch("data.market_data._get_mysql_engine", return_value=engine) as engine_mock,
        patch("data.market_data.pd.read_sql", return_value=frame) as query_mock,
    ):
        getattr(market_data, reader)(symbol, cfg=None, config_loader=loader)
    loader.assert_called_once_with()
    engine_mock.assert_called_once_with(db, cfg=cfg, config_loader=loader)
    query_mock.assert_called_once()


@pytest.mark.parametrize("exists", [True, False])
def test_thsindex_member_checks_table_before_reading(exists) -> None:
    cfg = SimpleNamespace(mysql=SimpleNamespace(ths_index_member_db="ths_members"))
    engine = MagicMock()
    execute = engine.connect.return_value.__enter__.return_value.execute
    execute.return_value.fetchone.return_value = (1,) if exists else None
    expected = pd.DataFrame({"stock_code": ["AAA.SZ"]})
    with (
        patch("data.market_data._get_mysql_engine", return_value=engine),
        patch("data.market_data.pd.read_sql", return_value=expected) as query_mock,
    ):
        if exists:
            assert market_data.read_thsindex_member_from_mysql("883300.TI", cfg=cfg) is expected
            query_mock.assert_called_once_with("SELECT * FROM `883300_ti`", con=engine)
        else:
            with pytest.raises(market_data.TableNotFoundError, match=r"ths_members\.883300_ti"):
                market_data.read_thsindex_member_from_mysql("883300.TI", cfg=cfg)
            query_mock.assert_not_called()
    assert execute.call_args.args[1] == {"db": "ths_members", "tbl": "883300_ti"}


def test_thsindex_member_validates_identifier_before_acquiring_engine() -> None:
    cfg = SimpleNamespace(mysql=SimpleNamespace(ths_index_member_db="ths_members"))
    with patch("data.market_data._get_mysql_engine") as engine_mock:
        with pytest.raises(DataValidationError, match="非法 SQL table"):
            market_data.read_thsindex_member_from_mysql("invalid;table", cfg=cfg)
    engine_mock.assert_not_called()


def test_build_daily_mysql_query_context_normalizes_columns_and_preserves_query_shape() -> None:
    table_name, wanted_cols, query = market_data_frames._build_daily_mysql_query_context(
        "AAA.SZ", columns=["close", "stock_code", "close"], where=["`trade_date` >= :start_date"]
    )

    assert table_name == "AAA_SZ"
    assert wanted_cols == ["trade_date", "close", "ts_code"]
    assert query == ("SELECT `trade_date`, `close`, `ts_code` FROM `AAA_SZ` WHERE `trade_date` >= :start_date")


def test_ensure_nonempty_mysql_result_returns_frame_or_raises_with_context() -> None:
    nonempty = pd.DataFrame({"trade_date": ["20240102"]})
    context = _mysql_context()

    assert market_data_mysql._ensure_nonempty_mysql_result(nonempty, context, table_name="AAA_SZ") is nonempty

    with pytest.raises(
        PriceDataError, match=r"MySQL 查询结果为空: db='stock_data' table='AAA_SZ' symbol_code='AAA\.SZ'"
    ):
        market_data_mysql._ensure_nonempty_mysql_result(pd.DataFrame(), context, table_name="AAA_SZ")


def test_finalize_nonempty_mysql_trade_date_frame_reuses_empty_guard_and_normalizes_order() -> None:
    context = _mysql_context()
    df = market_data_mysql._finalize_nonempty_mysql_trade_date_frame(
        pd.DataFrame({"trade_date": ["2024-01-03", "2024-01-02"], "close": [10.5, 10.0]}, index=[9, 3]),
        context,
        table_name="AAA_SZ",
    )

    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert df["close"].tolist() == [10.0, 10.5]
    assert isinstance(df.index, pd.RangeIndex)

    with pytest.raises(
        PriceDataError, match=r"MySQL 查询结果为空: db='stock_data' table='AAA_SZ' symbol_code='AAA\.SZ'"
    ):
        market_data_mysql._finalize_nonempty_mysql_trade_date_frame(pd.DataFrame(), context, table_name="AAA_SZ")


def test_read_daily_mysql_normalizes_unsorted_trade_dates_and_resets_index() -> None:
    cfg = _make_cfg()

    def _fake_read_sql(query, con=None, params=None):
        return pd.DataFrame({"trade_date": ["2024-01-03", "2024-01-02"], "close": [10.5, 10.0]}, index=[9, 3])

    with (
        patch("data.market_data._get_mysql_engine", return_value=object()),
        patch("data.market_data.pd.read_sql", side_effect=_fake_read_sql),
    ):
        df = read_daily_from_mysql("AAA.SZ", columns=["close"], cfg=cfg)

    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert df["close"].tolist() == [10.0, 10.5]
    assert isinstance(df.index, pd.RangeIndex)


def test_read_daily_mysql_promotes_vol_alias_to_volume() -> None:
    cfg = _make_cfg()

    def _fake_read_sql(query, con=None, params=None):
        return pd.DataFrame({"trade_date": ["2024-01-02"], "vol": [1234], "close": [10.5]})

    with (
        patch("data.market_data._get_mysql_engine", return_value=object()),
        patch("data.market_data.pd.read_sql", side_effect=_fake_read_sql),
    ):
        df = read_daily_from_mysql("AAA.SZ", columns=["close", "vol"], cfg=cfg)

    assert df["volume"].tolist() == [1234]
    assert df["vol"].tolist() == [1234]


def test_finalize_daily_frame_normalizes_ts_code_and_promotes_volume() -> None:
    df = market_data_frames._finalize_daily_frame(
        pd.DataFrame(
            {"trade_date": pd.to_datetime(["2024-01-02"]), "ts_code": ["AAA.SZ"], "close": [10.5], "vol": [1234]}
        )
    )

    assert df.columns.tolist() == ["trade_date", "stock_code", "close", "vol", "volume"]
    assert df["stock_code"].tolist() == ["AAA.SZ"]
    assert df["volume"].tolist() == [1234]


def test_build_trade_date_where_clause_uses_inclusive_start_and_exclusive_end() -> None:
    where, params = market_data_frames._build_trade_date_where_clause(
        pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-31")
    )

    assert where == ["`trade_date` >= :start_date", "`trade_date` < :end_excl"]
    assert params == {"start_date": "20240102", "end_excl": "20240201"}


def test_build_trade_date_query_window_parses_supported_date_strings() -> None:
    where, params = market_data._build_trade_date_query_window("2024-01-02", "20240131")

    assert where == ["`trade_date` >= :start_date", "`trade_date` < :end_excl"]
    assert params == {"start_date": "20240102", "end_excl": "20240201"}


def test_ensure_trade_date_requested_prepends_only_when_missing() -> None:
    assert market_data_frames._ensure_trade_date_requested(["close", "ts_code"]) == ["trade_date", "close", "ts_code"]
    assert market_data_frames._ensure_trade_date_requested(["trade_date", "close"]) == ["trade_date", "close"]


def test_clean_requested_columns_strips_and_filters_blank_entries() -> None:
    assert market_data_frames._clean_requested_columns([" close ", "", None, " ts_code "]) == ["close", "ts_code"]


def test_build_mysql_select_query_appends_where_clause_only_when_present() -> None:
    assert (
        market_data_frames._build_mysql_select_query(table_ident="`AAA_SZ`", cols_sql="`trade_date`, `close`", where=[])
        == "SELECT `trade_date`, `close` FROM `AAA_SZ`"
    )
    assert (
        market_data_frames._build_mysql_select_query(
            table_ident="`AAA_SZ`", cols_sql="*", where=["`trade_date` >= :start_date", "`trade_date` < :end_excl"]
        )
        == "SELECT * FROM `AAA_SZ` WHERE `trade_date` >= :start_date AND `trade_date` < :end_excl"
    )


def test_try_read_local_market_daily_returns_none_without_local_dir() -> None:
    with (
        patch("data.market_data._get_local_data_dir", return_value=None),
        patch("data.market_data._read_local_daily") as read_local_mock,
    ):
        df = market_data._try_read_local_market_daily(
            "AAA.SZ", start_date="20240101", end_date="20240131", columns=["close"]
        )

    assert df is None
    read_local_mock.assert_not_called()


def test_try_read_local_market_daily_forwards_symbol_window_and_columns() -> None:
    expected = pd.DataFrame({"trade_date": ["20240102"], "close": [10.5]})

    with (
        patch("data.market_data._get_local_data_dir", return_value=Path("D:/sample")),
        patch("data.market_data._read_local_daily", return_value=expected) as read_local_mock,
    ):
        df = market_data._try_read_local_market_daily(
            "AAA.SZ", start_date="20240101", end_date="20240131", columns=["close"]
        )

    assert df is expected
    read_local_mock.assert_called_once_with(
        Path("D:/sample"), "AAA.SZ", start_date="20240101", end_date="20240131", columns=["close"]
    )


def test_resolve_mysql_select_columns_handles_full_row_and_preserves_column_order() -> None:
    wanted_cols, cols_sql = market_data_frames._resolve_mysql_select_columns(None)
    assert wanted_cols is None
    assert cols_sql == "*"

    wanted_cols, cols_sql = market_data_frames._resolve_mysql_select_columns(
        ["trade_date", "close", "close", "ts_code"]
    )
    assert wanted_cols == ["trade_date", "close", "ts_code"]
    assert cols_sql == "`trade_date`, `close`, `ts_code`"


def test_quoted_column_list_sql_preserves_requested_column_order() -> None:
    assert market_data_frames._quoted_column_list_sql(["trade_date", "close", "ts_code"]) == (
        "`trade_date`, `close`, `ts_code`"
    )


def test_mysql_error_helpers_match_missing_table_and_column_patterns() -> None:
    assert market_data_mysql._is_mysql_table_missing_error("Table 'x' doesn't exist") is True
    assert market_data_mysql._is_mysql_table_missing_error("Unknown table 'daily'") is True
    assert market_data_mysql._is_mysql_table_missing_error("unknown database") is False
    assert market_data_mysql._is_mysql_unknown_column_error("Unknown column 'volume' in field list") is True
    assert market_data_mysql._is_mysql_unknown_column_error("unknown column 'volume' in field list") is True
    assert market_data_mysql._is_mysql_unknown_column_error("Unknown table 'daily'") is False


def test_missing_column_validation_error_helper_accepts_query_and_frame_messages() -> None:
    assert (
        market_data_mysql._is_missing_column_validation_error(
            DataValidationError("MySQL 查询列不存在: wanted_cols=['volume']")
        )
        is True
    )
    assert market_data_mysql._is_missing_column_validation_error(DataValidationError("行情缺少列: ['volume']")) is True
    assert market_data_mysql._is_missing_column_validation_error(DataValidationError("trade_date 存在 NaT")) is False


def test_raise_mysql_query_error_translates_missing_table_and_column_and_generic_failures() -> None:
    stock_context = _mysql_context()
    missing_table_exc = SQLAlchemyError()
    missing_table_exc.orig = Exception("Table 'stock_data.AAA_SZ' doesn't exist")
    with pytest.raises(
        FileNotFoundError, match=r"MySQL 表不存在: db='stock_data' table='AAA_SZ' symbol_code='AAA\.SZ'"
    ):
        market_data_mysql._raise_mysql_query_error(
            stock_context, exc=missing_table_exc, table_name="AAA_SZ", wanted_cols=["trade_date", "close"]
        )

    ths_context = _mysql_context(db_name="ths_index_daily", code_label="ths_index_code", code_value="883300.TI")
    missing_col_exc = SQLAlchemyError()
    missing_col_exc.orig = Exception("Unknown column 'volume' in 'field list'")
    with pytest.raises(DataValidationError, match=r"wanted_cols=\['trade_date', 'volume'\]"):
        market_data_mysql._raise_mysql_query_error(
            ths_context, exc=missing_col_exc, table_name="883300_TI", wanted_cols=["trade_date", "volume"]
        )

    class _PlainSQLAlchemyError(SQLAlchemyError):
        pass

    with pytest.raises(
        DataSourceError,
        match=r"MySQL 查询失败: db='stock_data' table='AAA_SZ' symbol_code='AAA\.SZ' err=plain db failure",
    ):
        market_data_mysql._raise_mysql_query_error(
            stock_context, exc=_PlainSQLAlchemyError("plain db failure"), table_name="AAA_SZ", wanted_cols=None
        )


def test_read_mysql_query_frame_forwards_query_engine_and_params() -> None:
    expected = pd.DataFrame({"trade_date": ["20240102"], "close": [10.5]})
    captured: dict[str, object] = {}
    engine = object()

    def _fake_read_sql(query, con=None, params=None):
        captured["query"] = str(query)
        captured["con"] = con
        captured["params"] = params
        return expected

    with patch("data.market_data.pd.read_sql", side_effect=_fake_read_sql):
        df = market_data._read_mysql_query_frame(
            context=_mysql_context(start_date="20240102"),
            query="SELECT `trade_date`, `close` FROM `AAA_SZ` WHERE `trade_date` >= :start_date",
            engine=engine,
            params={"start_date": "20240102"},
            table_name="AAA_SZ",
            wanted_cols=["trade_date", "close"],
        )

    assert df is expected
    assert captured == {
        "query": "SELECT `trade_date`, `close` FROM `AAA_SZ` WHERE `trade_date` >= :start_date",
        "con": engine,
        "params": {"start_date": "20240102"},
    }


def test_raise_empty_mysql_result_preserves_context_labels_and_time_window() -> None:
    with pytest.raises(
        PriceDataError,
        match=(
            r"MySQL 查询结果为空: db='stock_data' table='AAA_SZ' "
            r"symbol_code='AAA\.SZ' start_date='20240101' end_date='20240131'"
        ),
    ):
        market_data_mysql._raise_empty_mysql_result(_mysql_context(), table_name="AAA_SZ")


def test_mysql_result_message_helpers_preserve_context_labels_and_time_window() -> None:
    assert (
        market_data_mysql._missing_mysql_engine_message(_mysql_context())
        == "MySQL engine 为空: db='stock_data' symbol_code='AAA.SZ'"
    )
    assert market_data_mysql._empty_mysql_result_message(
        _mysql_context(db_name="ths_index_daily", code_label="ths_index_code", code_value="883300.TI"),
        table_name="883300_TI",
    ) == (
        "MySQL 查询结果为空: db='ths_index_daily' table='883300_TI' "
        "ths_index_code='883300.TI' start_date='20240101' end_date='20240131'"
    )
