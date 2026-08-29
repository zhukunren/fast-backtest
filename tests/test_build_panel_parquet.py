from __future__ import annotations

import json
from types import SimpleNamespace

import pandas as pd
import pytest

from core.exceptions import DataSourceError, DataValidationError
import tools.panel_build_config as panel_build_config
import tools.panel_build_runtime as panel_build_runtime
import tools.panel_build_sources as panel_build_sources
from tools.panel_build_config import resolve_workers as _resolve_workers
from tools.panel_build_outputs import (
    verify_panel_parquet,
    write_panel_manifest,
)
from tools.panel_build_runtime import build_panel_parquet, build_parser
from tools.panel_build_sources import (
    get_tushare_client as _get_tushare_client,
    load_tushare_stock_basic as _load_tushare_stock_basic,
    manifest_path as _manifest_path,
    normalize_columns as _normalize_columns,
    parse_include_stock_codes as _parse_include_stock_codes,
    table_name_from_stock_code as _table_name_from_stock_code,
)
from tools.panel_build_stats import VerifyStats


class _FakePro:
    def stock_basic(self, **kwargs):
        assert kwargs["exchange"] == ""
        assert kwargs["list_status"] == "L"
        return pd.DataFrame(
            {
                "ts_code": ["600000.SH", "000001.SZ"],
                "symbol": ["600000", "000001"],
                "name": ["Shanghai Pudong", "Ping An Bank"],
                "area": ["Shanghai", "Shenzhen"],
                "industry": ["Bank", "Bank"],
                "list_date": ["19991110", "19910403"],
            }
        )

    def trade_cal(self, **kwargs):
        assert kwargs["is_open"] == "1"
        return pd.DataFrame(
            {
                "exchange": ["SSE", "SSE"],
                "cal_date": ["20240103", "20240102"],
                "is_open": ["1", "1"],
                "pretrade_date": ["20240102", "20231229"],
            }
        )


def _fake_cfg(tmp_path, *, incomplete_ohlcv_policy: str = "drop_warn"):
    return SimpleNamespace(
        tushare=SimpleNamespace(
            token="fake-token",
            exchange="SSE",
            trade_cal_start="20240101",
            trade_cal_end="20240131",
        ),
        mysql=SimpleNamespace(stock_db="stock_data"),
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(incomplete_ohlcv_policy=incomplete_ohlcv_policy),
    )


def _install_fake_sources(
    monkeypatch,
    tmp_path,
    *,
    read_sql_calls=None,
    engine_calls=None,
    rows_by_code=None,
    incomplete_ohlcv_policy: str = "drop_warn",
):
    table_columns = {"trade_date", "open", "high", "low", "close", "vol", "amount"}
    default_rows_by_code = {
        "000001.SZ": pd.DataFrame(
            {
                "trade_date": ["20240102", "20240103"],
                "stock_code": ["000001.SZ", "000001.SZ"],
                "open": [10.0, 10.1],
                "high": [10.5, 10.6],
                "low": [9.8, 9.9],
                "close": [10.2, 10.3],
                "volume": [1234.0, 1235.0],
                "amount": [5678.0, 5679.0],
            }
        ),
        "600000.SH": pd.DataFrame(
            {
                "trade_date": ["20240102"],
                "stock_code": ["600000.SH"],
                "open": [8.0],
                "high": [8.5],
                "low": [7.8],
                "close": [8.2],
                "volume": [2234.0],
                "amount": [6678.0],
            }
        ),
    }
    rows_by_code = rows_by_code or default_rows_by_code

    monkeypatch.setattr(
        panel_build_runtime,
        "get_config",
        lambda reload=True: _fake_cfg(
            tmp_path,
            incomplete_ohlcv_policy=incomplete_ohlcv_policy,
        ),
    )
    monkeypatch.setattr(panel_build_runtime, "get_tushare_client", lambda cfg, **kwargs: _FakePro())
    monkeypatch.setattr(
        panel_build_runtime,
        "get_panel_mysql_engine",
        lambda db_name, *, cfg, workers: engine_calls.append((db_name, workers)) if engine_calls is not None else object(),
    )
    monkeypatch.setattr(
        panel_build_sources,
        "table_columns",
        lambda engine, *, db_name, table_name: table_columns,
    )

    def _fake_read_sql(query, con, params):
        code = params["stock_code"]
        if read_sql_calls is not None:
            read_sql_calls.append(code)
        return rows_by_code[code].copy()

    monkeypatch.setattr(panel_build_sources.pd, "read_sql", _fake_read_sql)


def test_parser_defaults_to_single_default_build() -> None:
    args = build_parser().parse_args([])

    assert args.db == ""
    assert args.output == "data/panel_cache/stock_daily.parquet"
    assert args.columns == "trade_date,stock_code,open,high,low,close,volume,amount"
    assert args.workers == "auto"
    assert args.calendar_start == ""
    assert args.calendar_end == ""
    assert args.verify is False
    assert args.dry_run is False


def test_stock_code_helpers_accept_tushare_code_and_table_name() -> None:
    assert _table_name_from_stock_code("000001.SZ") == "000001_sz"
    assert _parse_include_stock_codes("000001.SZ,600000_sh") == {"000001.SZ", "600000.SH"}

    with pytest.raises(DataValidationError):
        _table_name_from_stock_code("bad")


def test_normalize_columns_deduplicates_and_keeps_required_front() -> None:
    assert _normalize_columns(["close", "ts_code", "trade_date", "close"]) == [
        "trade_date",
        "stock_code",
        "close",
    ]


def test_tushare_client_requires_explicit_configured_token(monkeypatch) -> None:
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    monkeypatch.delenv("TS_TOKEN", raising=False)
    cfg = SimpleNamespace(tushare=SimpleNamespace(token=""))

    with pytest.raises(DataSourceError, match="TUSHARE_TOKEN"):
        _get_tushare_client(cfg)


def test_tushare_stock_basic_error_redacts_vendor_echoed_token() -> None:
    class _FailingPro:
        def stock_basic(self, **kwargs):
            raise RuntimeError("token不对，您传过来的是fake-fixture请确认")

    with pytest.raises(DataSourceError) as exc_info:
        _load_tushare_stock_basic(
            _FailingPro(),
            include=None,
            stock_limit=0,
            token="fake-fixture",
        )

    message = str(exc_info.value)
    assert "fake-fixture" not in message
    assert "<redacted>" in message


def test_resolve_workers_auto_uses_conservative_cap(monkeypatch) -> None:
    monkeypatch.setattr(panel_build_config.os, "cpu_count", lambda: 16)
    monkeypatch.delenv("PANEL_MYSQL_AUTO_WORKERS_MAX", raising=False)

    assert _resolve_workers("auto", stock_count=100) == 8
    assert _resolve_workers("auto", stock_count=2) == 2

    monkeypatch.setenv("PANEL_MYSQL_AUTO_WORKERS_MAX", "4")
    assert _resolve_workers("auto", stock_count=100) == 4
    assert _resolve_workers("3", stock_count=100) == 3


def test_build_panel_parquet_reads_tushare_list_and_mysql_tables(monkeypatch, tmp_path) -> None:
    read_sql_calls: list[str] = []
    _install_fake_sources(monkeypatch, tmp_path, read_sql_calls=read_sql_calls)

    args = build_parser().parse_args(["--workers", "1", "--verify", "--quiet"])
    stats = build_panel_parquet(args)

    output = tmp_path / "data" / "panel_cache" / "stock_daily.parquet"
    manifest = _manifest_path(output)
    stored = pd.read_parquet(output)

    assert read_sql_calls == ["000001.SZ", "600000.SH"]
    assert stats.source_table == "mysql_stock_tables"
    assert stats.rows == 3
    assert stats.stocks == 2
    assert stats.max_trade_date == "2024-01-03"
    assert stats.verify is not None
    assert stored["stock_code"].tolist() == ["000001.SZ", "000001.SZ", "600000.SH"]
    assert manifest.exists()
    manifest_payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert manifest_payload["source"] == "mysql_tables"
    assert manifest_payload["schema_version"] == 3
    assert manifest_payload["file_sha256"]
    assert manifest_payload["source_config_hash"]
    assert "output" not in manifest_payload["source_config"]
    assert manifest_payload["dataset_id"]
    assert manifest_payload["semantic_fingerprint"]
    assert manifest_payload["canonical_manifest_sha256"]
    assert manifest_payload["symbol_coverage"][0]["stock_code"] == "000001.SZ"
    stock_basic = pd.read_csv(output.parent / "stock_basic.csv")
    trade_calendar = pd.read_csv(output.parent / "trade_calendar.csv")
    assert stock_basic["ts_code"].tolist() == ["000001.SZ", "600000.SH"]
    assert trade_calendar["cal_date"].astype(str).tolist() == ["20240102", "20240103"]
    assert stats.sidecars is not None
    assert manifest_payload["sidecars"] == stats.sidecars
    assert manifest_payload["sidecars"]["stock_basic"]["file_sha256"]
    assert manifest_payload["sidecars"]["trade_calendar"]["file_sha256"]


def test_panel_debug_limit_does_not_truncate_distributed_stock_catalog(monkeypatch, tmp_path) -> None:
    _install_fake_sources(monkeypatch, tmp_path)

    stats = build_panel_parquet(
        build_parser().parse_args(["--workers", "1", "--stock-limit", "1", "--quiet"])
    )

    output = tmp_path / "data" / "panel_cache" / "stock_daily.parquet"
    stock_basic = pd.read_csv(output.parent / "stock_basic.csv")
    panel = pd.read_parquet(output)

    assert stats.stocks == 1
    assert panel["stock_code"].nunique() == 1
    assert stock_basic["ts_code"].tolist() == ["000001.SZ", "600000.SH"]


def test_manifest_source_identity_does_not_depend_on_output_path(tmp_path) -> None:
    stats = VerifyStats(
        rows=1,
        stocks=1,
        min_trade_date="2024-01-02",
        max_trade_date="2024-01-02",
        duplicate_keys=0,
        columns=["trade_date", "stock_code", "close"],
        symbol_coverage=[],
        incomplete_ohlcv={"policy": "drop_warn"},
    )
    manifests = []
    for name in ("first", "second"):
        output = tmp_path / name / "stock_daily.parquet"
        output.parent.mkdir(parents=True)
        output.write_bytes(b"same content")
        manifests.append(
            write_panel_manifest(
                manifest_path=output.with_suffix(".manifest.json"),
                source_db="stock_data",
                output=output,
                columns=stats.columns,
                stats=stats,
                incomplete_ohlcv=stats.incomplete_ohlcv,
            )
        )

    assert manifests[0]["source_config_hash"] == manifests[1]["source_config_hash"]
    assert manifests[0]["dataset_id"] == manifests[1]["dataset_id"]
    assert manifests[0]["canonical_manifest_sha256"] == manifests[1]["canonical_manifest_sha256"]


def test_build_panel_parquet_drops_incomplete_ohlcv_rows(monkeypatch, tmp_path) -> None:
    rows_by_code = {
        "000001.SZ": pd.DataFrame(
            {
                "trade_date": ["20240102", "20240103"],
                "stock_code": ["000001.SZ", "000001.SZ"],
                "open": [10.0, None],
                "high": [10.5, 10.6],
                "low": [9.8, 9.9],
                "close": [10.2, 10.3],
                "volume": [1234.0, 1235.0],
                "amount": [5678.0, 5679.0],
            }
        ),
        "600000.SH": pd.DataFrame(
            {
                "trade_date": ["20240102"],
                "stock_code": ["600000.SH"],
                "open": [8.0],
                "high": [8.5],
                "low": [7.8],
                "close": [8.2],
                "volume": [2234.0],
                "amount": [6678.0],
            }
        ),
    }
    _install_fake_sources(monkeypatch, tmp_path, rows_by_code=rows_by_code)

    args = build_parser().parse_args(["--workers", "1", "--quiet"])
    stats = build_panel_parquet(args)

    output = tmp_path / "data" / "panel_cache" / "stock_daily.parquet"
    stored = pd.read_parquet(output)

    assert stats.rows == 2
    assert stored[["stock_code", "trade_date"]].to_dict(orient="records") == [
        {"stock_code": "000001.SZ", "trade_date": pd.Timestamp("2024-01-02")},
        {"stock_code": "600000.SH", "trade_date": pd.Timestamp("2024-01-02")},
    ]
    assert not stored[["open", "high", "low", "close", "volume"]].isna().any().any()
    assert stats.incomplete_ohlcv is not None
    assert stats.incomplete_ohlcv["input_rows"] == 3
    assert stats.incomplete_ohlcv["kept_rows"] == 2
    assert stats.incomplete_ohlcv["dropped_rows"] == 1
    manifest_payload = json.loads(_manifest_path(output).read_text(encoding="utf-8"))
    assert manifest_payload["incomplete_ohlcv"] == stats.incomplete_ohlcv


def test_build_panel_parquet_rejects_incomplete_ohlcv_rows(monkeypatch, tmp_path) -> None:
    rows_by_code = {
        "000001.SZ": pd.DataFrame(
            {
                "trade_date": ["20240102"],
                "stock_code": ["000001.SZ"],
                "open": [None],
                "high": [10.5],
                "low": [9.8],
                "close": [10.2],
                "volume": [1234.0],
                "amount": [5678.0],
            }
        ),
        "600000.SH": pd.DataFrame(
            {
                "trade_date": ["20240102"],
                "stock_code": ["600000.SH"],
                "open": [8.0],
                "high": [8.5],
                "low": [7.8],
                "close": [8.2],
                "volume": [2234.0],
                "amount": [6678.0],
            }
        ),
    }
    _install_fake_sources(
        monkeypatch,
        tmp_path,
        rows_by_code=rows_by_code,
        incomplete_ohlcv_policy="reject",
    )

    with pytest.raises(DataValidationError, match="OHLCV rows"):
        build_panel_parquet(build_parser().parse_args(["--workers", "1", "--quiet"]))


def test_build_panel_parquet_uses_configured_read_threads(monkeypatch, tmp_path) -> None:
    engine_calls: list[tuple[str, int]] = []
    _install_fake_sources(monkeypatch, tmp_path, engine_calls=engine_calls)

    args = build_parser().parse_args(["--workers", "2", "--quiet"])
    stats = build_panel_parquet(args)

    assert engine_calls == [("stock_data", 2)]
    assert stats.rows == 3


def test_dry_run_reads_but_does_not_replace_existing_panel(monkeypatch, tmp_path) -> None:
    _install_fake_sources(monkeypatch, tmp_path)
    output = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20230102"],
            "stock_code": ["OLD.SZ"],
            "close": [1.0],
        }
    ).to_parquet(output, index=False)

    args = build_parser().parse_args(["--output", str(output), "--workers", "1", "--dry-run", "--quiet"])
    stats = build_panel_parquet(args)

    stored = pd.read_parquet(output)
    assert stats.rows == 3
    assert stats.manifest is None
    assert stored["stock_code"].tolist() == ["OLD.SZ"]
    assert not output.with_suffix(".manifest.json").exists()


def test_verify_panel_parquet_reports_stats(tmp_path) -> None:
    path = tmp_path / "stock_daily.parquet"
    pd.DataFrame(
        {
            "trade_date": ["20240102", "20240103", "20240102"],
            "stock_code": ["000001.SZ", "000001.SZ", "600000.SH"],
            "open": [10.0, 10.1, 8.0],
            "high": [10.5, 10.6, 8.5],
            "low": [9.8, 9.9, 7.8],
            "close": [10.2, 10.3, 8.2],
            "volume": [1234.0, 1235.0, 2234.0],
        }
    ).to_parquet(path, index=False)

    stats = verify_panel_parquet(path)

    assert stats.rows == 3
    assert stats.stocks == 2
    assert stats.min_trade_date == "2024-01-02"
    assert stats.max_trade_date == "2024-01-03"
    assert stats.duplicate_keys == 0
    assert stats.symbol_coverage[0]["stock_code"] == "000001.SZ"
