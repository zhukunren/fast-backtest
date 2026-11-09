from __future__ import annotations

import json
import os
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import psutil
import pytest

from web import daily_refresh as refresh
from web import daily_refresh_worker as worker
from web.maintenance_common import MaintenanceTask, run_command


@pytest.fixture
def runner(tmp_path):
    return refresh.DailyRefresh(
        "20261016", root=tmp_path, settings=replace(refresh.RefreshSettings(), retry_delay=0, busy_wait=0)
    )


@pytest.mark.parametrize(("hour", "expected"), [(11, "20261015"), (12, "20261016"), (23, "20261016")])
def test_target_is_most_recent_shanghai_2000(hour, expected):
    assert refresh.scheduled_day(datetime(2026, 10, 16, hour, tzinfo=timezone.utc)) == expected


@pytest.mark.parametrize("is_open", [0, 1])
def test_calendar_uses_exact_exchange_day(monkeypatch, is_open):
    import data.tushare_client as tushare

    calls = []

    def query(**kwargs):
        calls.append(kwargs)
        return pd.DataFrame({"cal_date": ["20261016"], "is_open": [is_open]})

    monkeypatch.setattr(tushare, "resolve_required_tushare_token", lambda **kw: "test")
    monkeypatch.setattr(tushare, "create_tushare_client", lambda *a, **kw: SimpleNamespace(trade_cal=query))
    assert worker.check_trading_day("20261016") is bool(is_open)
    assert calls == [
        {"exchange": "SSE", "start_date": "20261016", "end_date": "20261016", "fields": "cal_date,is_open"}
    ]


@pytest.mark.parametrize("frame", [None, pd.DataFrame(), pd.DataFrame({"cal_date": [], "is_open": []})])
def test_unknown_calendar_fails_instead_of_assuming_holiday(monkeypatch, frame):
    import data.tushare_client as tushare

    monkeypatch.setattr(tushare, "resolve_required_tushare_token", lambda **kw: "test")
    monkeypatch.setattr(
        tushare, "create_tushare_client", lambda *a, **kw: SimpleNamespace(trade_cal=lambda **kw: frame)
    )
    with pytest.raises(RuntimeError, match="calendar response"):
        worker.check_trading_day("20261016")


def test_closed_exchange_skips_data_and_backtests(runner, monkeypatch):
    monkeypatch.setattr(runner, "calendar", lambda: False)
    monkeypatch.setattr(runner, "update", lambda: pytest.fail("holiday update"))
    runner.run()
    assert runner.state["status"] == "skipped"
    assert runner.state["reason"] == "exchange_closed"


def test_update_must_finish_before_enumeration_and_backtests(runner, monkeypatch):
    events = []
    monkeypatch.setattr(runner, "calendar", lambda: True)
    monkeypatch.setattr(runner, "update", lambda: events.append("update"))

    def dates(day):
        assert events == ["update"]
        return {"a": {"start_time": "20240101", "end_time": day}}

    monkeypatch.setattr(refresh, "strategy_dates", dates)
    monkeypatch.setattr(runner, "backtests", lambda dates: events.append("backtest"))
    runner.run()
    assert events == ["update", "backtest"]
    assert runner.state["status"] == "completed"


def test_failed_update_is_retried_three_times_and_blocks_backtests(runner, monkeypatch):
    monkeypatch.setattr(runner, "calendar", lambda: True)
    calls = []
    monkeypatch.setattr(runner, "update_once", lambda: calls.append("update") or {"status": "failed"})
    monkeypatch.setattr(runner, "backtests", lambda dates: pytest.fail("backtest on stale data"))
    with pytest.raises(RuntimeError, match="Market update failed"):
        runner.run()
    assert calls == ["update"] * 3
    assert runner.state["status"] == "failed"


def test_backtest_retries_only_failed_or_unfinished_strategies(runner, monkeypatch):
    calls = []
    dates = {name: {"start_time": "20240101", "end_time": runner.day} for name in ["a", "b", "c"]}

    def attempt(names, date_values):
        calls.append(list(names))
        assert date_values == dates
        if len(calls) == 1:
            return {"status": "failed"}, {
                "results": [{"name": "a", "status": "completed"}, {"name": "b", "status": "failed"}]
            }
        return {"status": "completed"}, {"results": [{"name": name, "status": "no_signal"} for name in names]}

    monkeypatch.setattr(runner, "backtest_once", attempt)
    runner.backtests(dates)
    assert calls == [["a", "b", "c"], ["b", "c"]]
    assert runner.state["pending"] == []
    assert runner.state["successful"] == ["a", "b", "c"]


def test_user_cancellation_does_not_retry(runner, monkeypatch):
    calls = []

    def cancelled(*args):
        calls.append(True)
        raise refresh.RefreshCancelled("cancelled")

    monkeypatch.setattr(runner, "backtest_once", cancelled)
    with pytest.raises(refresh.RefreshCancelled):
        runner.backtests({"a": {}})
    assert len(calls) == 1


def test_interrupted_service_recovers_only_unchanged_successes(tmp_path, monkeypatch):
    dates = {name: {"start_time": "20240101", "end_time": "20261016"} for name in ["a", "b", "c"]}
    refresh.write_json(
        tmp_path / "20261016" / "status.json",
        {
            "status": "running",
            "dates": dates,
            "versions": {"a": "same", "b": "old"},
            "successful": ["b"],
            "progress": {"results": [{"name": "a", "status": "completed"}]},
        },
    )
    recovered = refresh.DailyRefresh("20261016", root=tmp_path)
    monkeypatch.setattr(refresh, "strategy_versions", lambda names: {name: "same" for name in names})
    calls = []

    def attempt(names, dates):
        calls.append(names)
        return {"status": "completed"}, {"results": [{"name": name, "status": "completed"} for name in names]}

    monkeypatch.setattr(recovered, "backtest_once", attempt)
    recovered.backtests(dates)
    assert calls == [["b", "c"]]
    assert recovered.state["recovered_from_interruption"] is True


def test_existing_tasks_are_left_untouched_on_bounded_wait():
    from web.backtest_queue import BacktestQueueError

    def busy():
        raise BacktestQueueError("maintenance_running")

    with pytest.raises(TimeoutError, match="within 0s"):
        refresh.wait_for_owner(busy, 0)


def test_dates_preserve_current_start_and_include_new_uncached_strategy(tmp_path, monkeypatch):
    from web import cache_generation, library_metadata

    for name in ["z", "A"]:
        directory = tmp_path / name
        directory.mkdir()
        (directory / "config.ini").write_text("[backtest]\nstart_time=20210101\n", encoding="utf-8")
    pointer = tmp_path / "A" / "pointer.json"
    pointer.touch()
    meta = tmp_path / "A" / "meta.json"
    meta.write_text(json.dumps({"backtest": {"start_time": "20240101"}}), encoding="utf-8")
    monkeypatch.setattr(library_metadata, "LIBRARY_ROOT", tmp_path)
    monkeypatch.setattr(cache_generation, "web_cache_current_pointer_path", lambda path: path / "pointer.json")
    monkeypatch.setattr(
        cache_generation,
        "resolve_current_web_cache",
        lambda path: SimpleNamespace(artifact_path=lambda name: path / name),
    )
    dates = refresh.strategy_dates("20261016")
    assert list(dates) == ["A", "z"]
    assert dates["A"] == {"start_time": "20240101", "end_time": "20261016"}
    assert dates["z"]["start_time"] == "20210101"


def test_already_fresh_panel_does_not_rebuild(runner, monkeypatch):
    import web.maintenance_common as common

    results = []
    lease = SimpleNamespace(
        update_metadata=lambda **kw: None,
        append_result=results.append,
        finish=lambda: None,
        stop_heartbeat=lambda: None,
    )
    monkeypatch.setattr(common, "start_maintenance_task", lambda **kw: lease)
    monkeypatch.setattr(refresh, "_market_date", lambda: runner.day)
    monkeypatch.setattr(refresh, "run_command", lambda *a, **kw: pytest.fail("unnecessary rebuild"))
    assert runner.update_once()["status"] == "completed"
    assert len(results) == 1


def test_successful_updater_with_stale_manifest_is_failure(runner, monkeypatch):
    import web.maintenance_common as common
    import web.maintenance_data as data

    results = []
    lease = SimpleNamespace(
        update_metadata=lambda **kw: None,
        append_result=results.append,
        finish=lambda: None,
        stop_heartbeat=lambda: None,
        checkpoint=lambda: None,
    )
    monkeypatch.setattr(common, "start_maintenance_task", lambda **kw: lease)
    monkeypatch.setattr(
        data,
        "build_data_update_tasks",
        lambda payload: [MaintenanceTask("panel", "panel", (sys.executable, "updater"))],
    )
    monkeypatch.setattr(refresh, "_market_date", lambda: "20261015")

    def command(task, **kwargs):
        assert task.command[task.command.index("--end-date") + 1] == runner.day
        assert kwargs["timeout"] == 3600
        assert kwargs["idle_timeout"] == 600
        return {"status": "completed"}

    monkeypatch.setattr(refresh, "run_command", command)
    assert runner.update_once()["status"] == "failed"
    assert "older than target" in results[0]["error"]


@pytest.mark.skipif(os.name != "posix", reason="Linux scheduled-service process groups")
@pytest.mark.parametrize("idle", [True, False])
def test_timeout_kills_detached_grandchild_before_retry(tmp_path, idle):
    pid_file = tmp_path / "child.pid"
    code = (
        "import subprocess,sys,time; from pathlib import Path; "
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'], start_new_session=True); "
        "Path(sys.argv[1]).write_text(str(child.pid)); "
        "print('spawned',flush=True); time.sleep(60)"
    )
    task = MaintenanceTask("test", "test", (sys.executable, "-c", code, str(pid_file)))
    for _attempt in range(2):
        result = run_command(task, timeout=4 if idle else 0.8, idle_timeout=0.8 if idle else None)
        assert result["status"] == "failed"
        assert "无进展超时" in result["stderr_tail"] if idle else "命令执行超时" in result["stderr_tail"]
        pid = int(pid_file.read_text())
        assert not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE


def test_lease_loss_terminates_owned_command(tmp_path):
    pid_file = tmp_path / "parent.pid"
    task = MaintenanceTask(
        "test",
        "test",
        (
            sys.executable,
            "-c",
            "import os,sys,time; from pathlib import Path; Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(60)",
            str(pid_file),
        ),
    )

    def tick():
        if pid_file.exists():
            raise refresh.RefreshCancelled("lease lost")

    with pytest.raises(refresh.RefreshCancelled):
        run_command(task, timeout=5, on_tick=tick)
    assert not psutil.pid_exists(int(pid_file.read_text()))


def test_timer_uses_explicit_timezone_and_service_owns_entire_cgroup():
    root = Path(refresh.__file__).parent / "systemd"
    timer = (root / "fast-backtest-daily-refresh.timer").read_text()
    service = (root / "fast-backtest-daily-refresh.service").read_text()
    assert "OnCalendar=*-*-* 20:00:00 Asia/Shanghai" in timer
    assert "Persistent=true" in timer
    assert "KillMode=control-group" in service
    assert "MemorySwapMax=4G" in service
    assert "WEB_BACKTEST_MAX_JOBS_PER_WORKER=1" in service
    assert "Restart=on-abnormal" in service


@pytest.mark.integration
def test_real_scheduled_subprocess_publishes_two_strategies_and_reaps_workers(tmp_path, monkeypatch):
    from app.offline_smoke_service import offline_smoke_environment
    from web import task_states
    from web.backtest_queue import WebBacktestQueue
    from web.cache_generation import resolve_current_web_cache
    from web.task_coordinator import SharedProgressState, SQLiteTaskStore
    from web.tests.test_library_worker_process import _offline_library

    sample, panel, root = _offline_library(tmp_path, monkeypatch)
    state = SharedProgressState(
        store=SQLiteTaskStore(tmp_path / "scheduled-tasks.sqlite3", lease_timeout_sec=60),
        state_key="backtest",
        current_key="current",
    )
    monkeypatch.setattr(task_states, "BACKTEST_PROGRESS", state)
    monkeypatch.setenv("WEB_BACKTEST_WORKER_RESERVE_MB", "512")
    monkeypatch.setenv("WEB_BACKTEST_PARENT_RESERVE_MB", "512")
    monkeypatch.setenv("WEB_BACKTEST_SWAP_BUDGET_MB", "0")
    monkeypatch.setattr(refresh, "_market_date", lambda: "20250331")
    settings = replace(refresh.RefreshSettings(), strategy_timeout=60, resource_wait=2, batch_timeout=120)
    scheduled = refresh.DailyRefresh("20250331", root=tmp_path / "status", settings=settings)
    dates = {name: {"start_time": "20250102", "end_time": "20250331"} for name in ["alpha", "beta"]}
    with offline_smoke_environment(sample, panel_path=panel, output_root=tmp_path / "outputs"):
        result, progress = scheduled.backtest_once(list(dates), dates)
    assert result["status"] == "completed", result
    assert progress["status"] == "completed", progress
    pids = [item["worker"]["pid"] for item in progress["results"]]
    assert len(set(pids)) == 2
    assert all(not psutil.pid_exists(pid) for pid in pids)
    assert WebBacktestQueue(state.task_store).slot_count() == 0
    for name in dates:
        snapshot = resolve_current_web_cache(root / name)
        meta = json.loads(snapshot.artifact_path("meta.json").read_text())
        assert meta["backtest"]["start_time"] == "20250102"
        assert meta["backtest"]["end_time"] == "20250331"
