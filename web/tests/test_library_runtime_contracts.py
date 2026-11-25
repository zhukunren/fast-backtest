from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import web.run_config as run_config
import web.server as server_module
from tests_support.library_owners import library, patch_library
from tests_support.run_result_factory import curve_result
from web import library_metadata, library_queue_runtime, library_runtime
from web.backtest_queue import BacktestQueueError, WebBacktestQueue
from web.server import app
from web.task_coordinator import SQLiteTaskStore


def _snapshot_progress() -> dict:
    return library.get_progress()


def test_library_preserves_explicit_reference_and_buffer_execution_policy(tmp_path):
    overrides = run_config.build_library_run_overrides(
        {"trade_constraints.require_pre_close": "1", "trade_constraints.limit_buffer_pct": "0.002"},
        output_root=tmp_path,
    )
    assert overrides["trade_constraints.require_pre_close"] == "1"
    assert overrides["trade_constraints.limit_buffer_pct"] == "0.002"


@pytest.mark.parametrize(("flag", "enabled"), [("1", True), ("0", False)])
def test_library_preserves_per_strategy_cash_reentry_rebalance(tmp_path, flag, enabled):
    from config import apply_config_overrides, get_config

    overrides = run_config.build_library_run_overrides(
        {"portfolio.engine": "slot_broker", "portfolio.rebalance_on_reentry": flag}, output_root=tmp_path
    )
    resolved = apply_config_overrides(get_config(reload=True), overrides)

    assert resolved.run.run_mode == "curve"
    assert resolved.portfolio.rebalance_on_reentry is enabled


def test_resolve_latest_backtest_end_time_clips_to_latest_panel_data(monkeypatch):
    patch_library(monkeypatch, "_today_yyyymmdd", lambda: "20260319")
    patch_library(monkeypatch, "_latest_trade_calendar_day", lambda start_date, end_date: "20260319")
    patch_library(monkeypatch, "_probe_latest_panel_data_date", lambda start_date, end_date: "20260318")

    end_time = library._resolve_latest_backtest_end_time("20240101")

    assert end_time == "20260318"


def test_resolve_latest_backtest_end_time_fails_closed_on_missing_panel_data(monkeypatch):
    patch_library(monkeypatch, "_today_yyyymmdd", lambda: "20260319")
    patch_library(monkeypatch, "_latest_trade_calendar_day", lambda start_date, end_date: "20260319")

    def raise_missing_panel(start_date: str, end_date: str) -> str:
        raise library_metadata.BacktestWindowError("panel manifest 缺少 manifest")

    patch_library(monkeypatch, "_probe_latest_panel_data_date", raise_missing_panel)

    with pytest.raises(library_metadata.BacktestWindowError, match="panel manifest"):
        library._resolve_latest_backtest_end_time("20240101")


def test_resolve_latest_backtest_end_time_fails_closed_on_empty_trade_calendar(monkeypatch):
    patch_library(monkeypatch, "_today_yyyymmdd", lambda: "20260822")

    def raise_empty_calendar(start_date: str, end_date: str) -> str:
        raise library_metadata.BacktestWindowError(
            "trade_cal 为空: exchange='' start_date='20260822' end_date='20260822'"
        )

    patch_library(monkeypatch, "_latest_trade_calendar_day", raise_empty_calendar)

    with pytest.raises(library_metadata.BacktestWindowError, match="trade_cal 为空"):
        library._resolve_latest_backtest_end_time("20260822")


def test_start_library_backtest_rejects_empty_calendar_before_worker(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20260822\nend_time = 20260822\n", encoding="utf-8"
    )
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")

    run_calls: list[str] = []

    def fake_run_single(name: str, date_overrides=None) -> dict[str, object]:
        run_calls.append(name)
        return {"name": name, "status": "completed", "duration_sec": 0.0}

    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "list_library", lambda: [{"name": "demo"}])
    patch_library(monkeypatch, "_run_single", fake_run_single)

    def raise_empty_calendar(start_date: str, end_date: str) -> str:
        raise library_metadata.BacktestWindowError(
            "trade_cal 为空: exchange='' start_date='20260822' end_date='20260822'"
        )

    monkeypatch.setattr(library_metadata, "_latest_trade_calendar_day", raise_empty_calendar)
    monkeypatch.setattr(
        library_queue_runtime, "_queue_owner", lambda: pytest.fail("invalid window reached queue admission")
    )

    with pytest.raises(library_metadata.BacktestWindowError, match="trade_cal 为空"):
        library_queue_runtime.submit_library_backtest(["demo"])

    assert run_calls == []


def test_latest_trade_calendar_day_passes_resolved_config(monkeypatch) -> None:
    import config
    import data

    cfg = object()
    captured: dict[str, object] = {}

    def _calendar(start_date, end_date, *, cfg):
        captured.update({"start_date": start_date, "end_date": end_date, "cfg": cfg})
        return pd.DataFrame({"cal_date": pd.to_datetime(["2026-03-19"])})

    monkeypatch.setattr(config, "get_config", lambda reload=True: cfg)
    monkeypatch.setattr(data, "get_trade_calendar", _calendar)

    assert library_metadata._latest_trade_calendar_day("20240101", "20260319") == "20260319"
    assert captured == {"start_date": "20240101", "end_date": "20260319", "cfg": cfg}


def test_resolve_module_file_rejects_path_traversal_and_private_parts(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    module_path = project_root / "strategy_library" / "builtin" / "demo.py"
    module_path.parent.mkdir(parents=True, exist_ok=True)
    module_path.write_text("STRATEGY_META = {}\n", encoding="utf-8")
    patch_library(monkeypatch, "_project_root", project_root)

    assert library._resolve_module_file("strategy_library.builtin.demo") == module_path.resolve()
    assert library._resolve_module_file("strategy_library.builtin..../../config") is None
    assert library._resolve_module_file("strategy_library.builtin._demo") is None
    assert library._resolve_module_file("strategy_library/builtin/demo") is None


def test_get_progress_returns_isolated_snapshot():
    original_progress = _snapshot_progress()
    try:
        library._progress_state.replace(
            {
                "running": False,
                "total": 1,
                "completed": 0,
                "current": "demo",
                "results": [{"name": "demo", "detail": {"codes": ["AAA.SZ"]}}],
                "elapsed_sec": 0.0,
                "start_time": 123.0,
            }
        )

        snapshot = library.get_progress()

        live = library._progress_state.snapshot(deep=True)
        live["results"][0]["detail"]["codes"].append("BBB.SZ")
        live["results"].append({"name": "later"})
        library._progress_state.replace(live)

        assert snapshot["results"] == [{"name": "demo", "detail": {"codes": ["AAA.SZ"]}}]
    finally:
        library._progress_state.replace(original_progress)


def test_reset_progress_state_clears_library_progress():
    original_progress = _snapshot_progress()
    try:
        library._progress_state.replace(
            {
                "running": True,
                "total": 1,
                "completed": 1,
                "current": "demo",
                "results": [{"name": "demo"}],
                "elapsed_sec": 0.0,
                "start_time": 123.0,
            }
        )

        snapshot = library.reset_progress_state()
        snapshot["results"].append({"name": "mutated"})

        assert library.get_progress() == library._empty_progress()
        assert snapshot["running"] is False
        assert snapshot["results"] == [{"name": "mutated"}]
    finally:
        library._progress_state.replace(original_progress)


def test_write_json_atomic_replaces_target_and_cleans_temp_files(tmp_path):
    target = tmp_path / "meta.json"
    target.write_text('{"stale": true}', encoding="utf-8")

    library._write_json_atomic(target, {"fresh": True})

    assert json.loads(target.read_text(encoding="utf-8")) == {"fresh": True}
    assert [path.name for path in tmp_path.iterdir() if path.name.endswith(".tmp")] == []


def test_export_cache_writes_all_json_outputs_via_atomic_helper(tmp_path, monkeypatch):
    run_result = curve_result(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]})
    )
    cache_dir = tmp_path / "cache"
    writes: list[str] = []

    def fake_write_json_atomic(path: Path, payload, *, default=None) -> None:
        writes.append(path.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, default=default), encoding="utf-8")

    patch_library(monkeypatch, "_write_json_atomic", fake_write_json_atomic)
    patch_library(
        monkeypatch, "build_net_value_payload", lambda artifacts_arg: {"dates": ["2024-01-02"], "net_value": [1.0]}
    )
    patch_library(
        monkeypatch,
        "_build_benchmark_curves",
        lambda payload: {
            "benchmark_name": "Example",
            "benchmark_code": "399006.SZ",
            "benchmark_label": "Example 399006.SZ",
            "benchmark_source_code": "399006.SZ",
            "benchmark_net_value": [1.0],
            "excess_net_value": [1.0],
        },
    )
    patch_library(monkeypatch, "build_trades_payload", lambda artifacts_arg: {"records": []})
    patch_library(
        monkeypatch,
        "build_daily_holdings_payload",
        lambda artifacts_arg, **kwargs: {"dates": ["2024-01-02"], "holdings_by_date": {}, "summary_by_date": {}},
    )
    patch_library(
        monkeypatch,
        "build_positions_cache_payload",
        lambda artifacts_arg: {"artifact_type": "positions", "schema_version": 2, "records": [{"name": "slot"}]},
    )
    patch_library(
        monkeypatch,
        "build_position_changes_payload",
        lambda artifacts_arg: {
            "artifact_type": "position_changes",
            "schema_version": 2,
            "records": [{"trade_date": "2024-01-02"}],
        },
    )
    library._export_cache(run_result, {"name": "demo"}, cache_dir)

    assert writes == [
        "meta.json",
        "net_value.json",
        "benchmark.json",
        "trades.json",
        "daily_holdings.json",
        "positions.json",
        "position_changes.json",
    ]


def test_submission_rejects_concurrent_requests_for_the_same_strategy(monkeypatch, tmp_path):
    owner = WebBacktestQueue(SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=30))
    leases = []

    def thread(**kwargs):
        leases.append(kwargs["kwargs"]["lease"])
        return SimpleNamespace(start=lambda: None)

    patch_library(monkeypatch, "list_library", lambda: [{"name": "demo"}])
    monkeypatch.setattr(library_runtime, "_preflight_library_backtest_windows", lambda *args, **kwargs: {})
    monkeypatch.setattr(library_queue_runtime, "_queue_owner", lambda: owner)
    monkeypatch.setattr(library_queue_runtime, "threading", SimpleNamespace(Thread=thread))

    def submit(_):
        try:
            return library_queue_runtime.submit_library_backtest(["demo"])["status"]
        except BacktestQueueError as exc:
            assert exc.status_code == 409
            assert "already_queued" in str(exc)
            return "rejected"

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(submit, range(2))) == ["queued", "rejected"]
        assert len(leases) == 1
    finally:
        for lease in leases:
            lease.cancel()


def test_backtest_run_rejects_non_string_strategy_names():
    original_progress = _snapshot_progress()
    library.reset_progress_state()
    try:
        with app.test_client() as client:
            response = client.post("/api/strategy-runs", json={"names": [123]})
    finally:
        library._progress_state.replace(original_progress)

    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid name: 123"


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        ("not-json", "text/plain"),
        ("null", "application/json"),
        ("[]", "application/json"),
        ('{"other": true}', "application/json"),
        ('{"names": []}', "application/json"),
    ],
)
def test_backtest_run_rejects_non_object_or_empty_payload(body: str, content_type: str, monkeypatch):
    calls: list[object] = []
    monkeypatch.setattr(server_module, "is_backtest_running", lambda: False)
    monkeypatch.setattr(server_module, "start_library_backtest", lambda names, **kwargs: calls.append(names) or True)

    with app.test_client() as client:
        response = client.post("/api/strategy-runs", data=body, content_type=content_type)

    assert response.status_code == 400
    assert calls == []


def test_build_library_run_overrides_applies_explicit_date_overrides(tmp_path):
    overrides = run_config.build_library_run_overrides(
        {
            "strategy.module": "strategy_library.builtin.demo",
            "backtest.start_time": "20240101",
            "backtest.end_time": "20241231",
        },
        output_root=tmp_path,
        date_overrides={"start_time": "20240201", "end_time": "20240229"},
    )

    assert overrides["backtest.start_time"] == "20240201"
    assert overrides["backtest.end_time"] == "20240229"
    assert overrides["run.run_mode"] == "curve"


def test_build_library_run_overrides_preserves_library_data_source_keys(tmp_path):
    overrides = run_config.build_library_run_overrides(
        {
            "strategy.module": "strategy.py",
            "panel.source": "parquet",
            "panel.daily_fields": "amount,net_mf_amount,pre_close,pct_chg",
            "mysql.password": "do-not-forward",
        },
        output_root=tmp_path,
    )

    assert overrides["panel.source"] == "parquet"
    assert overrides["panel.daily_fields"] == "amount,net_mf_amount,pre_close,pct_chg"
    assert "mysql.password" not in overrides


def test_cache_static_signature_tracks_library_data_source_keys():
    signature = library._cache_static_signature(
        {
            "strategy.module": "strategy.py",
            "backtest.offset_days": "250",
            "backtest.universe_prefixes": "300,301,688",
            "backtest.exclude_bj": "1",
            "backtest.exclude_st": "1",
            "portfolio.engine": "legacy",
            "transaction_cost.enable": "1",
            "panel.source": "parquet",
            "panel.daily_fields": "amount,net_mf_amount,pre_close,pct_chg",
        }
    )

    assert signature["panel"] == {
        "source": "parquet",
        "daily_fields": ["amount", "net_mf_amount", "pre_close", "pct_chg"],
    }


def test_cache_static_signature_does_not_store_sensitive_strategy_overrides():
    signature = library._cache_static_signature(
        {
            "strategy.module": "strategy.py",
            "mysql.password": "secret-password",
            "tushare.token": "secret-token",
            "run.run_mode": "curve",
        }
    )

    overrides = signature["strategy_overrides"]
    assert overrides["run.run_mode"] == "curve"
    assert overrides["mysql.password"].startswith("<sha256:")
    assert overrides["tushare.token"].startswith("<sha256:")
    assert "secret-password" not in str(signature)
    assert "secret-token" not in str(signature)


def test_resolve_effective_backtest_window_clips_requested_end_time(monkeypatch):
    patch_library(monkeypatch, "_resolve_latest_backtest_end_time", lambda start_time: "20240228")

    window = library._resolve_effective_backtest_window(
        {"backtest.start_time": "20240101", "backtest.end_time": "20241231"},
        date_overrides={"start_time": "20240201", "end_time": "20240315"},
    )

    assert window == {"start_time": "20240201", "end_time": "20240228"}
