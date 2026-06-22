from __future__ import annotations

from types import SimpleNamespace
import sys

import pandas as pd
import pytest

from core.exceptions import DataValidationError
import tools.build_panel_parquet as build_panel_parquet_module
from tools.build_panel_parquet import (
    _confirm_replace_existing_panel,
    _manifest_path,
    _merge_incremental_panel,
    _resolve_tushare_workers,
    build_parser,
    build_panel_parquet,
    _stats,
    _write_parquet,
    verify_panel_parquet,
    write_panel_manifest,
)


class _InteractiveStdin:
    def isatty(self) -> bool:
        return True


def test_verify_panel_parquet_reports_basic_stats(tmp_path) -> None:
    path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240102", "20240103", "20240102"],
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "open": [1.0, 1.1, 2.0],
            "high": [1.2, 1.2, 2.1],
            "low": [0.9, 1.0, 1.9],
            "close": [1.1, 1.0, 2.0],
            "volume": [100, 120, 200],
        }
    ).to_parquet(path, index=False)

    stats = verify_panel_parquet(path)

    assert stats.rows == 3
    assert stats.stocks == 2
    assert stats.min_trade_date == "2024-01-02"
    assert stats.max_trade_date == "2024-01-03"
    assert stats.duplicate_keys == 0


def test_manifest_path_stays_outside_partitioned_dataset(tmp_path) -> None:
    output = tmp_path / "stock_daily"

    assert _manifest_path(output, partition_by_year=True) == tmp_path / "stock_daily.manifest.json"


def test_write_panel_manifest_records_dataset_stats(tmp_path) -> None:
    output = tmp_path / "stock_daily"
    manifest = _manifest_path(output, partition_by_year=True)
    stats = _stats(
        pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "stock_code": ["AAA.SZ"],
                "close": [1.0],
            }
        )
    )

    payload = write_panel_manifest(
        manifest_path=manifest,
        source="summary_table",
        source_table="stock_daily_all",
        source_db="stock_data_qfq",
        output=output,
        partition_by_year=True,
        columns=stats.columns,
        stats=stats,
        mode="incremental",
        refresh_start_date="20240102",
        refresh_end_date="20240103",
    )

    assert manifest.exists()
    assert payload["mode"] == "incremental"
    assert payload["rows"] == 1
    assert payload["duplicate_keys"] == 0


def test_incremental_merge_replaces_refresh_window(tmp_path) -> None:
    existing_path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240101", "20240102", "20240103"],
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "close": [1.0, 2.0, 3.0],
        }
    ).to_parquet(existing_path, index=False)
    delta = pd.DataFrame(
        {
            "trade_date": ["20240102"],
            "stock_code": ["AAA.SZ"],
            "close": [20.0],
        }
    )

    merged = _merge_incremental_panel(
        existing_path=existing_path,
        delta=delta,
        start_date="20240102",
        end_date="20240102",
    )

    assert merged["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240101", "20240102", "20240103"]
    assert merged["close"].tolist() == [1.0, 20.0, 3.0]


def test_partitioned_write_drops_physical_year_column(tmp_path) -> None:
    output = tmp_path / "stock_daily"
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
            "close": [1.0],
            "year": [2024],
        }
    )

    _write_parquet(df, output, partition_by_year=True)
    stored = pd.read_parquet(output / "year=2024" / "part-00000.parquet")

    assert "year" not in stored.columns


def test_resolve_tushare_workers_auto_uses_conservative_cap(monkeypatch) -> None:
    monkeypatch.setattr(build_panel_parquet_module.os, "cpu_count", lambda: 16)
    monkeypatch.delenv("TUSHARE_AUTO_WORKERS_MAX", raising=False)

    assert _resolve_tushare_workers("auto", stock_count=100) == 8
    assert _resolve_tushare_workers("auto", stock_count=2) == 2

    monkeypatch.setenv("TUSHARE_AUTO_WORKERS_MAX", "6")
    assert _resolve_tushare_workers("auto", stock_count=100) == 6
    assert _resolve_tushare_workers("3", stock_count=100) == 3


def test_confirm_replace_existing_panel_prints_existing_range(monkeypatch, tmp_path, capsys) -> None:
    path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240102", "20240103"],
            "stock_code": ["000001.SZ", "000001.SZ"],
            "close": [10.0, 10.2],
        }
    ).to_parquet(path, index=False)
    monkeypatch.setattr(sys, "stdin", _InteractiveStdin())

    assert _confirm_replace_existing_panel(path, input_fn=lambda prompt: "yes") is True

    out = capsys.readouterr().out
    assert "panel_parquet_existing" in out
    assert "min_trade_date=2024-01-02" in out
    assert "max_trade_date=2024-01-03" in out


def test_existing_panel_cancel_stops_before_reading_source(monkeypatch, tmp_path, capsys) -> None:
    output = tmp_path / "stock_daily"
    existing_path = output.with_suffix(".parquet")
    pd.DataFrame(
        {
            "trade_date": ["20240102"],
            "stock_code": ["000001.SZ"],
            "close": [10.0],
        }
    ).to_parquet(existing_path, index=False)

    cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20240101", end_time="20240103", offset_days=0),
        tushare=SimpleNamespace(token="should_not_be_used"),
        mysql=SimpleNamespace(stock_db="stock_data_qfq"),
        paths=SimpleNamespace(repo_root=tmp_path),
    )
    monkeypatch.setattr(sys, "stdin", _InteractiveStdin())
    monkeypatch.setattr("builtins.input", lambda prompt: "no")
    monkeypatch.setattr(build_panel_parquet_module, "get_config", lambda reload=True: cfg)
    monkeypatch.setattr(
        build_panel_parquet_module,
        "_get_mysql_engine",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("mysql should not be read")),
    )

    args = build_parser().parse_args(["--output", str(output)])
    with pytest.raises(DataValidationError, match="用户取消覆盖"):
        build_panel_parquet(args)

    out = capsys.readouterr().out
    assert "panel_parquet_existing" in out
    assert "min_trade_date=2024-01-02" in out


def test_build_panel_parquet_default_source_reads_mysql_summary_table(monkeypatch, tmp_path) -> None:
    engines: dict[str, object] = {}
    read_sql_calls: list[dict[str, object]] = []
    table_columns = {"trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"}

    cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20240101", end_time="20240103", offset_days=0),
        tushare=SimpleNamespace(token="should_not_be_used"),
        mysql=SimpleNamespace(stock_db="stock_data"),
        paths=SimpleNamespace(repo_root=tmp_path),
    )
    monkeypatch.setattr(build_panel_parquet_module, "get_config", lambda reload=True: cfg)
    monkeypatch.setattr(
        build_panel_parquet_module,
        "_get_mysql_engine",
        lambda db_name, cfg: engines.setdefault(db_name, object()),
    )
    monkeypatch.setattr(
        build_panel_parquet_module,
        "_table_columns",
        lambda engine, *, db_name, table_name: table_columns if db_name == "stock_data_qfq" else set(),
    )
    monkeypatch.setattr(
        build_panel_parquet_module,
        "_get_tushare_client",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("tushare should not be used")),
    )

    def _fake_read_sql(query, con, params):
        read_sql_calls.append({"query": query, "con": con, "params": params})
        return pd.DataFrame(
            {
                "trade_date": ["20240102"],
                "stock_code": ["000001.SZ"],
                "open": [10.0],
                "high": [10.5],
                "low": [9.8],
                "close": [10.2],
                "volume": [1234.0],
                "amount": [5678.0],
            }
        )

    monkeypatch.setattr(build_panel_parquet_module.pd, "read_sql", _fake_read_sql)

    args = build_parser().parse_args(["--output", str(tmp_path / "stock_daily"), "--verify"])

    stats = build_panel_parquet(args)

    assert stats.source_table == "stock_daily_all"
    assert stats.rows == 1
    assert stats.max_trade_date == "2024-01-02"
    assert read_sql_calls[0]["con"] is engines["stock_data_qfq"]
    stored = pd.read_parquet(tmp_path / "stock_daily.parquet")
    assert stored["stock_code"].tolist() == ["000001.SZ"]
    assert stored["volume"].tolist() == [1234.0]


def test_build_panel_parquet_explicit_tushare_source_reads_tushare(monkeypatch, tmp_path) -> None:
    class FakePro:
        def stock_basic(self, **kwargs):
            assert kwargs["exchange"] == ""
            assert kwargs["list_status"] == "L"
            return pd.DataFrame(
                {
                    "ts_code": ["000001.SZ"],
                    "symbol": ["000001"],
                    "name": ["Ping An Bank"],
                    "area": ["Shenzhen"],
                    "industry": ["Bank"],
                    "list_date": ["19910403"],
                }
            )

        def daily(self, **kwargs):
            assert kwargs["ts_code"] == "000001.SZ"
            return pd.DataFrame(
                {
                    "ts_code": ["000001.SZ"],
                    "trade_date": ["20240102"],
                    "open": [10.0],
                    "high": [10.5],
                    "low": [9.8],
                    "close": [10.2],
                    "vol": [1234.0],
                    "amount": [5678.0],
                }
            )

    cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20240101", end_time="20240103"),
        tushare=SimpleNamespace(token="fake-token"),
        mysql=SimpleNamespace(stock_db="should_not_be_used"),
        paths=SimpleNamespace(repo_root=tmp_path),
    )
    monkeypatch.setattr(build_panel_parquet_module, "get_config", lambda reload=True: cfg)
    monkeypatch.setattr(build_panel_parquet_module, "_get_tushare_client", lambda cfg, **kwargs: FakePro())
    monkeypatch.setattr(
        build_panel_parquet_module,
        "_get_mysql_engine",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("mysql should not be used")),
    )

    args = build_parser().parse_args(["--source", "tushare", "--output", str(tmp_path / "stock_daily"), "--verify"])

    stats = build_panel_parquet(args)

    assert stats.source_table == "tushare.daily"
    assert stats.rows == 1
    assert stats.max_trade_date == "2024-01-02"
    stored = pd.read_parquet(tmp_path / "stock_daily.parquet")
    assert stored["stock_code"].tolist() == ["000001.SZ"]
    assert stored["volume"].tolist() == [1234.0]


def test_build_panel_parquet_include_offset_days_extends_tushare_start(monkeypatch, tmp_path) -> None:
    daily_calls: list[dict[str, object]] = []

    class FakePro:
        def stock_basic(self, **kwargs):
            return pd.DataFrame(
                {
                    "ts_code": ["000001.SZ"],
                    "symbol": ["000001"],
                    "name": ["Ping An Bank"],
                    "area": ["Shenzhen"],
                    "industry": ["Bank"],
                    "list_date": ["19910403"],
                }
            )

        def daily(self, **kwargs):
            daily_calls.append(dict(kwargs))
            return pd.DataFrame(
                {
                    "ts_code": ["000001.SZ"],
                    "trade_date": [kwargs["start_date"]],
                    "open": [10.0],
                    "high": [10.5],
                    "low": [9.8],
                    "close": [10.2],
                    "vol": [1234.0],
                    "amount": [5678.0],
                }
            )

    cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20240102", end_time="20240103", offset_days=2),
        tushare=SimpleNamespace(token="fake-token"),
        mysql=SimpleNamespace(stock_db="should_not_be_used"),
        paths=SimpleNamespace(repo_root=tmp_path),
    )
    monkeypatch.setattr(build_panel_parquet_module, "get_config", lambda reload=True: cfg)
    monkeypatch.setattr(build_panel_parquet_module, "_get_tushare_client", lambda cfg, **kwargs: FakePro())
    monkeypatch.setattr(
        build_panel_parquet_module,
        "get_trade_days_cached",
        lambda *args, **kwargs: [
            pd.Timestamp("2023-12-28"),
            pd.Timestamp("2023-12-29"),
            pd.Timestamp("2024-01-02"),
            pd.Timestamp("2024-01-03"),
        ],
    )

    args = build_parser().parse_args(
        ["--source", "tushare", "--output", str(tmp_path / "stock_daily"), "--include-offset-days", "--quiet"]
    )

    stats = build_panel_parquet(args)

    assert daily_calls[0]["start_date"] == "20231228"
    assert stats.min_trade_date == "2023-12-28"


def test_build_panel_parquet_threaded_tushare_path(monkeypatch, tmp_path) -> None:
    class FakePro:
        def stock_basic(self, **kwargs):
            return pd.DataFrame(
                {
                    "ts_code": ["000001.SZ", "600000.SH"],
                    "symbol": ["000001", "600000"],
                    "name": ["Ping An Bank", "Shanghai Pudong"],
                    "area": ["Shenzhen", "Shanghai"],
                    "industry": ["Bank", "Bank"],
                    "list_date": ["19910403", "19991110"],
                }
            )

        def daily(self, **kwargs):
            return pd.DataFrame(
                {
                    "ts_code": [kwargs["ts_code"]],
                    "trade_date": ["20240102"],
                    "open": [10.0],
                    "high": [10.5],
                    "low": [9.8],
                    "close": [10.2],
                    "vol": [1234.0],
                    "amount": [5678.0],
                }
            )

    cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20240101", end_time="20240103", offset_days=0),
        tushare=SimpleNamespace(token="fake-token"),
        mysql=SimpleNamespace(stock_db="should_not_be_used"),
        paths=SimpleNamespace(repo_root=tmp_path),
    )
    monkeypatch.setattr(build_panel_parquet_module, "get_config", lambda reload=True: cfg)
    monkeypatch.setattr(build_panel_parquet_module, "_get_tushare_client", lambda cfg, **kwargs: FakePro())

    args = build_parser().parse_args(
        ["--source", "tushare", "--output", str(tmp_path / "stock_daily"), "--tushare-workers", "2", "--quiet"]
    )

    stats = build_panel_parquet(args)

    assert stats.rows == 2
    stored = pd.read_parquet(tmp_path / "stock_daily.parquet")
    assert sorted(stored["stock_code"].tolist()) == ["000001.SZ", "600000.SH"]
