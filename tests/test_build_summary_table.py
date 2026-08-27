from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest

from core.exceptions import DataSourceError
from tools.build_summary_table import (
    SourceColumn,
    SourceTable,
    _build_target_columns,
    _normalize_tushare_stock_basic_frame,
    _load_tushare_stock_basic,
    build_parser,
    build_insert_select_sql,
)


pytestmark = pytest.mark.unit


def test_normalize_tushare_stock_basic_frame_filters_and_sorts() -> None:
    data = pd.DataFrame(
        {
            "ts_code": ["600000.SH", "bad", "000001.SZ", "000001.SZ"],
            "symbol": ["600000", "BAD", "000001", "000001"],
            "name": ["浦发银行", "bad", "旧名", "平安银行"],
            "area": ["上海", "bad", "深圳", "深圳"],
            "industry": ["银行", "bad", "银行", "银行"],
            "list_date": ["19991110", "20240101", "19910403", "19910403"],
        }
    )

    out = _normalize_tushare_stock_basic_frame(data)

    assert list(out) == ["000001.SZ", "600000.SH"]
    assert out["000001.SZ"]["name"] == "平安银行"
    assert out["000001.SZ"]["list_date"] == date(1991, 4, 3)


def test_insert_select_prefers_tushare_stock_basic_metadata() -> None:
    source = SourceTable(
        table_name="000001_sz",
        stock_code="000001.SZ",
        columns={
            "trade_date": SourceColumn(name="trade_date", source_name="trade_date", sql_type="DATE"),
            "open": SourceColumn(name="open", source_name="open", sql_type="DOUBLE"),
            "name": SourceColumn(name="name", source_name="name", sql_type="VARCHAR(100)"),
        },
        metadata={
            "ts_code": "000001.SZ",
            "symbol": "000001",
            "name": "平安银行",
            "area": "深圳",
            "industry": "银行",
            "list_date": date(1991, 4, 3),
        },
    )

    columns = _build_target_columns(
        [source],
        requested_columns=("trade_date", "open", "name", "area", "industry", "list_date", "symbol"),
    )
    sql, params = build_insert_select_sql(
        source_table=source,
        target_table="stock_daily_all",
        target_columns=columns,
        start_date=None,
        end_date=None,
    )

    assert ":meta_name AS `name`" in sql
    assert ":meta_area AS `area`" in sql
    assert ":meta_list_date AS `list_date`" in sql
    assert params["meta_name"] == "平安银行"
    assert params["meta_list_date"] == date(1991, 4, 3)


def test_build_parser_defaults_to_replace_but_keeps_dry_run() -> None:
    parser = build_parser()

    default_args = parser.parse_args([])
    no_replace_args = parser.parse_args(["--no-replace", "--execute"])

    assert default_args.replace is True
    assert default_args.dry_run is True
    assert no_replace_args.replace is False
    assert no_replace_args.dry_run is False


def test_build_summary_table_requires_explicit_tushare_token(monkeypatch) -> None:
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    monkeypatch.delenv("TS_TOKEN", raising=False)
    monkeypatch.setattr(
        "data.tushare_client.create_tushare_client",
        lambda _token: (_ for _ in ()).throw(AssertionError("SDK must not be called")),
    )

    with pytest.raises(DataSourceError, match="tk.csv"):
        _load_tushare_stock_basic(cfg=SimpleNamespace(tushare=SimpleNamespace(token="")))
