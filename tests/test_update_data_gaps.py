from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pandas as pd
import pytest

import tools.updata_data as data_entry
from tools import update_data_runner as runner
from tools.update_data_gaps import GapRuntime, inspect_missing_trade_dates, prepare_update_context, verify_gap_backfill


pytestmark = pytest.mark.unit


class _Pool:
    def __init__(self) -> None:
        self.pools: dict[str, object] = {"stock_data": object()}
        self.returned: list[object] = []

    def init_pool(self, db: str) -> None:
        self.pools[db] = object()

    def get(self, db: str) -> object:
        return self.connection

    def put(self, db: str, connection: object) -> None:
        self.returned.append(connection)

    connection: object = object()


def _runtime(
    *,
    read_existing,
    get_open,
    read_empty,
    suspended,
    pool=None,
    effective_start=None,
    log_gap_info=None,
    logs=None,
    dry_run=False,
) -> GapRuntime:
    logs = [] if logs is None else logs
    return GapRuntime(
        check_missing_gaps=True,
        missing_scan_max_days=0,
        trade_cal_exchange="SSE",
        read_existing_trade_dates=read_existing,
        get_open_trade_dates=get_open,
        read_empty_daily_dates=read_empty,
        get_suspended_trade_dates=suspended,
        db_pools=pool or _Pool(),
        get_effective_start_date=effective_start or (lambda *args, **kwargs: ("20240101", None)),
        log_gap_info=log_gap_info or (lambda *args: None),
        format_date_list=lambda dates: ",".join(item.isoformat() for item in dates),
        log=logs.append,
        dry_run=dry_run,
    )


def test_inspect_missing_trade_dates_filters_suspensions_and_keeps_empty_rows() -> None:
    jan2 = dt.date(2024, 1, 2)
    jan3 = dt.date(2024, 1, 3)
    jan4 = dt.date(2024, 1, 4)
    jan5 = dt.date(2024, 1, 5)
    runtime = _runtime(
        read_existing=lambda *args: [jan2, jan4],
        get_open=lambda *args, **kwargs: [jan2, jan3, jan4, jan5],
        read_empty=lambda *args: [jan4],
        suspended=lambda *args: {jan3},
    )

    result = inspect_missing_trade_dates(
        object(),
        "stock_data",
        "000001_sz",
        "000001.SZ",
        "stock",
        "20240101",
        "20240105",
        jan5,
        runtime=runtime,
    )

    assert result["scan_start"] == jan2
    assert result["scan_end"] == jan5
    assert result["expected_count"] == 4
    assert result["existing_count"] == 2
    assert result["missing_dates"] == [jan4, jan5]
    assert result["empty_daily_dates"] == [jan4]
    assert result["suspended_dates"] == [jan3]


def test_prepare_update_context_adjusts_start_and_returns_connection() -> None:
    jan4 = dt.date(2024, 1, 4)
    jan5 = dt.date(2024, 1, 5)
    pool = _Pool()
    observed_gap_info: list[dict] = []
    logs: list[object] = []

    def log_gap_info(_symbol: str, info: dict) -> None:
        observed_gap_info.append(info)

    runtime = _runtime(
        read_existing=lambda *args: [jan4],
        get_open=lambda *args, **kwargs: [jan4, jan5],
        read_empty=lambda *args: [],
        suspended=lambda *args: set(),
        pool=pool,
        effective_start=lambda *args, **kwargs: ("20240106", jan5),
        log_gap_info=log_gap_info,
        logs=logs,
    )
    ctx = SimpleNamespace(
        db_name="stock_data",
        table="000001_sz",
        symbol_code="000001.SZ",
        symbol_type="stock",
        start_date="20240101",
        end_date="20240105",
        end_ts=pd.Timestamp("2024-01-05"),
        week_freq="W-FRI",
        gap_info=None,
    )

    result = prepare_update_context(ctx, runtime=runtime)

    assert result is ctx
    assert ctx.start_date == "20240105"
    assert ctx.gap_info["missing_dates"] == [jan5]
    assert len(observed_gap_info) == 1
    assert pool.returned == [pool.connection]


def test_prepare_update_context_dry_run_does_not_touch_database() -> None:
    pool = _Pool()
    runtime = _runtime(
        read_existing=lambda *args: [],
        get_open=lambda *args, **kwargs: [],
        read_empty=lambda *args: [],
        suspended=lambda *args: set(),
        pool=pool,
        dry_run=True,
    )
    ctx = SimpleNamespace(db_name="stock_data")

    assert prepare_update_context(ctx, runtime=runtime) is ctx
    assert pool.returned == []


def test_verify_gap_backfill_reports_remaining_dates() -> None:
    jan2 = dt.date(2024, 1, 2)
    jan3 = dt.date(2024, 1, 3)
    pool = _Pool()
    logs: list[object] = []
    runtime = _runtime(
        read_existing=lambda *args: [jan2],
        get_open=lambda *args, **kwargs: [],
        read_empty=lambda *args: [],
        suspended=lambda *args: set(),
        pool=pool,
        logs=logs,
    )
    ctx = SimpleNamespace(
        db_name="stock_data",
        table="000001_sz",
        symbol_code="000001.SZ",
        gap_info={"missing_dates": [jan2, jan3]},
    )

    verify_gap_backfill(ctx, runtime=runtime)

    assert any("仍缺 1 个交易日" in str(message) for message in logs)
    assert pool.returned == [pool.connection]


def test_runner_gap_adapter_uses_bound_runtime_dependencies(monkeypatch) -> None:
    jan2 = dt.date(2024, 1, 2)
    jan3 = dt.date(2024, 1, 3)
    runtime = runner.UpdateRuntime.from_namespace(vars(data_entry))
    runtime.check_missing_gaps = True
    runtime.missing_scan_max_days = 0
    runtime.trade_cal_exchange = "SSE"
    runtime.read_existing_trade_dates = lambda *args: [jan2]
    runtime.get_open_trade_dates = lambda *args, **kwargs: [jan2, jan3]
    runtime.read_empty_daily_dates = lambda *args: []
    runner.configure_runtime(runtime)
    monkeypatch.setattr(runner, "get_suspended_trade_dates", lambda *args: {jan3})

    result = runner.inspect_missing_trade_dates(
        object(),
        "stock_data",
        "000001_sz",
        "000001.SZ",
        "stock",
        "20240101",
        "20240103",
        jan3,
    )

    assert result["missing_dates"] == []
    assert result["suspended_dates"] == [jan3]
