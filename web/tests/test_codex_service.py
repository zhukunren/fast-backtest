from __future__ import annotations

import json
import queue
import threading
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

import web.codex_sdk_process as sdk_process
import web.codex_service as service
from web.codex_contract import (
    authoring_prompt,
    execution_overrides,
    fixed_candidate,
    normalize_request,
    qualified,
    single_template,
    valid_backtest,
    validate_candidate,
)

ROOT = Path(__file__).resolve().parents[2]
TASK = "codex-" + "a" * 32


@pytest.fixture
def request_data():
    return normalize_request(
        {
            "requirement": "daily momentum",
            "start_date": "20240101",
            "end_date": "20250101",
            "iterations": 3,
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "min_return": 1,
            "max_drawdown": 0.3,
            "min_win_rate": 0.5,
        }
    )


@pytest.fixture
def candidate():
    source = (ROOT / "strategies/templates/iterative_template.py").read_text(encoding="utf-8")
    explanation = {
        "summary": "Test explanation",
        "groups": [{"title": "Rules", "items": [{"title": "Signal", "description": "Daily signal"}]}],
    }
    description = {
        "profile": {
            key: "Test strategy"
            for key in ("title", "summary", "buy_logic", "sell_logic", "position_text", "style_label")
        },
        "runtime": {},
        "buy": ["signal"],
        "sell": ["signal"],
        "indicators": [{"name": "score", "formula": "close"}],
        "investor_explanation": {"buy": explanation, "sell": explanation},
    }
    return {"source": source, "description": json.dumps(description)}


@pytest.fixture
def summary(request_data):
    return {
        "ok": True,
        "status": "completed",
        "objective": {"passed": True},
        "request": {"start_time": "20240101", "end_time": "20250101"},
        "strategy_spec": {"portfolio_num_j": 1, "portfolio_num_i": 1},
        "metrics": {"cum_return": 1.2, "max_drawdown": 0.2, "actual_segment_win_rate": 0.6},
        "execution_contract": execution_overrides(request_data),
        "audit": {"status": "pass"},
        "contract_check": {"ok": True},
    }


@pytest.fixture
def task(monkeypatch, tmp_path, request_data):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setattr(service, "_paths", lambda task_id: (tmp_path / "strategy.py", tmp_path / "run"))
    monkeypatch.setattr(service, "available_memory_bytes", lambda: 10 * 1024**3)
    state = service._state(TASK)
    lease = state.start_task(total=3, task_id=TASK)
    lease.update_metadata(request=request_data, iteration=0, status="starting", cancellation_requested=False)
    yield lease, tmp_path
    if service.get_run(TASK)["running"]:
        lease.cancel()


@pytest.mark.parametrize(
    "patch",
    [
        {"iterations": 1.5},
        {"iterations": True},
        {"max_drawdown": float("nan")},
        {"min_win_rate": 2},
        {"end_date": "20240100"},
        {"cwd": "C:/"},
        {"min_return": None, "max_drawdown": None, "min_win_rate": None},
    ],
)
def test_request_rejects_invalid_or_unbounded_conditions(request_data, patch):
    with pytest.raises((ValueError, TypeError)):
        normalize_request({**request_data, **patch})


@pytest.mark.parametrize(
    "patch",
    [
        {"portfolio_engine": "unknown"},
        {"run_mode": "unknown"},
        {"portfolio_engine": "fixed_rebalance", "run_mode": "assess"},
        {"run_mode": "assess"},
        {"run_mode": "single", "portfolio_engine": "slot"},
        {"single_stock_code": "300001.SZ"},
        {"target_exposure": 0.5},
        {"target_weights": {"300001.SZ": 1}},
    ],
)
def test_mode_selection_rejects_incompatible_or_ignored_parameters(request_data, patch):
    with pytest.raises(ValueError):
        normalize_request({**request_data, **patch})


def selected_request(request_data, engine, mode="curve", **parameters):
    data = {**request_data, "portfolio_engine": engine, "run_mode": mode, "min_win_rate": None}
    if engine in {"fixed_rebalance", "target_weight"} or mode == "single":
        data.pop("portfolio_num_j")
        data.pop("portfolio_num_i")
    if mode in {"assess", "single"}:
        data.update(min_return=None, max_drawdown=None)
    return normalize_request({**data, **parameters})


@pytest.mark.parametrize("weights", [{"300001.SZ": 0.5}, {"300001.SZ": float("nan")}, {"300001.BJ": 1}, {}])
def test_fixed_weights_reject_invalid_symbols_or_incomplete_allocation(request_data, weights):
    with pytest.raises(ValueError):
        selected_request(request_data, "fixed_rebalance", target_weights=weights)


def test_explicit_stock_selection_cannot_bypass_st_or_catalog_admission(monkeypatch):
    import pandas as pd

    import data
    from web.codex_backtest_worker import validate_selected_stocks

    catalog = pd.DataFrame({"stock_code": ["300001.SZ", "300002.SZ"], "stock_name": ["普通股票", "*ST股票"]})
    monkeypatch.setattr(data, "get_all_stocks", lambda **kwargs: catalog)
    validate_selected_stocks(["300001.SZ"])
    for code in ("300002.SZ", "999999.SZ", "830001.BJ"):
        with pytest.raises(ValueError, match="指定股票"):
            validate_selected_stocks([code])


@pytest.mark.parametrize(
    "field,value", [("portfolio.engine", "legacy"), ("run.run_mode", "assess"), ("transaction_cost.enable", False)]
)
def test_real_execution_settings_must_match_user_selection(summary, request_data, field, value):
    summary["execution_contract"][field] = value
    assert not valid_backtest(summary, request_data)
    assert not qualified(summary, request_data)


def test_dynamic_metadata_and_actual_construction_cannot_change_conditions(candidate, request_data, summary):
    request = selected_request(request_data, "target_weight", target_exposure=0.3, max_positions=1)
    source = (ROOT / "strategy_library/generated/target_weight_reference.py").read_text(encoding="utf-8")
    validate_candidate({**candidate, "source": source}, request)
    with pytest.raises(ValueError, match="用户选择"):
        validate_candidate({**candidate, "source": source}, {**request, "target_exposure": 0.5})
    summary.update(execution_contract=execution_overrides(request), portfolio_construction={})
    assert not valid_backtest(summary, request)


def test_fixed_configuration_runs_once_without_sdk_or_account(task, request_data, summary, monkeypatch):
    lease, root = task
    request = selected_request(request_data, "fixed_rebalance", target_weights={"300001.SZ": 1})
    lease.update_metadata(request=request)
    summary["execution_contract"] = execution_overrides(request)
    calls = []

    def forbidden(*args, **kwargs):
        raise AssertionError("fixed configuration called the SDK")

    def backtest(path, output, actual_request, owner, settings):
        calls.append(actual_request)
        return summary

    monkeypatch.setattr(service, "account_operation", forbidden)
    service.execute_run(lease, request, bridge_factory=forbidden, backtest=backtest)
    assert calls == [request]
    assert service.get_run(TASK)["status"] == "qualified"
    assert "target_weights" in (root / "run/config.ini").read_text(encoding="utf-8")
    description = json.loads((root / "run/strategy_description.json").read_text(encoding="utf-8"))
    assert description["authoring"]["method"] == "user_fixed_allocation"


def test_single_validation_stops_without_claiming_portfolio_qualification(task, candidate, request_data, summary):
    lease, root = task
    request = selected_request(request_data, None, "single", single_stock_code="300001.SZ")
    lease.update_metadata(request=request)
    summary.update(execution_contract=execution_overrides(request), metrics={"final_net_value": 1.1})
    calls = []

    class Bridge:
        def call(self, op, **kwargs):
            calls.append(op)
            return {"thread_id": "thread", "response": {**candidate, "source": single_template()}}

        def close(self):
            pass

    service.execute_run(lease, request, bridge_factory=Bridge, backtest=lambda *args: summary)
    run = service.get_run(TASK)
    assert calls == ["generate"] and run["status"] == "validated"
    assert run["results"][0]["validated"] is True and run["results"][0]["qualified"] is False
    assert "run_mode = single" in (root / "run/config.ini").read_text(encoding="utf-8")
    with pytest.raises(service.CodexRequestError):
        service.install_run(TASK)
    for value in (None, True, float("nan"), float("inf"), 0, -1):
        summary["metrics"]["final_net_value"] = value
        assert not valid_backtest(summary, request)


def test_candidate_binds_description_and_rejects_conditions_or_imports(candidate, request_data):
    source, description = validate_candidate(candidate, request_data)
    assert source == candidate["source"]
    assert len(description["source"]["sha256"]) == 64
    with pytest.raises(ValueError, match="槽位"):
        validate_candidate(candidate, {**request_data, "portfolio_num_i": 2})
    with pytest.raises(ValueError, match="unsafe_import"):
        validate_candidate({**candidate, "source": source + "\nimport subprocess\n"}, request_data)


@pytest.mark.parametrize(
    "patch",
    [
        {"ok": False},
        {"audit": {"status": "fail"}},
        {"contract_check": {"ok": False}},
        {"status": "failed"},
        {"audit": None},
        {"audit": {}},
        {"audit": {"status": "unknown"}},
        {"contract_check": None},
        {"contract_check": {}},
        {"strategy_spec": None},
        {"request": None},
        {"request": {}},
        {"request": {"start_time": "20240102", "end_time": "20250101"}},
        {"request": {"start_time": "20240101", "end_time": "20250102"}},
        {"objective": {"passed": None}},
        {"metrics": {"cum_return": float("inf")}},
        {"objective": None},
        {"metrics": None},
        {"metrics": {"cum_return": True, "max_drawdown": 0.2, "actual_segment_win_rate": 0.6}},
        {"metrics": {"cum_return": 1.2, "max_drawdown": -0.2, "actual_segment_win_rate": 0.6}},
        {"metrics": {"cum_return": 1.2, "max_drawdown": 0.2, "actual_segment_win_rate": 1.2}},
        {"strategy_spec": {"portfolio_num_j": 2, "portfolio_num_i": 1}},
    ],
)
def test_invalid_or_changed_backtest_cannot_qualify(summary, request_data, patch):
    assert qualified(summary, request_data)
    assert not qualified({**summary, **patch}, request_data)


def test_canonical_audit_warnings_do_not_require_promotion(summary, request_data):
    summary["audit"]["status"] = "warn"
    assert qualified(summary, request_data)


def test_authoring_prompt_provides_complete_framework_wiring(request_data):
    prompt = authoring_prompt(ROOT, request_data)
    for relative in ("strategies/templates/FRAMEWORK_CAPABILITIES.md", "strategies/templates/capability_showcase.py"):
        assert (ROOT / relative).read_text(encoding="utf-8") in prompt
    assert "slot_broker" in prompt


def test_iteration_stops_immediately_after_real_target_pass(task, candidate, request_data, summary):
    lease, root = task
    calls = []

    class Bridge:
        def call(self, op, **kwargs):
            calls.append(op)
            return {"thread_id": "thread", "response": candidate}

        def close(self):
            calls.append("close")

    def backtest(path, output, conditions, owner, settings):
        assert path.read_text(encoding="utf-8") == candidate["source"]
        assert conditions == request_data
        calls.append("backtest")
        return summary

    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=backtest)
    run = service.get_run(TASK)
    assert run["status"] == "qualified" and not run["failed"] and not run["running"]
    assert run["iteration"] == 1 and len(run["results"]) == 1
    assert calls == ["generate", "backtest", "close"]
    assert (root / "run/candidate.py").is_file()


@pytest.mark.parametrize("response", [None, [], "not an object", {"source": "invalid python !!!"}])
def test_invalid_candidate_is_feedback_and_never_backtested(task, request_data, response):
    lease, root = task

    class Bridge:
        def call(self, op, **kwargs):
            return {"thread_id": "thread", "response": response}

        def close(self):
            pass

    def forbidden(*args):
        raise AssertionError("invalid source reached backtest")

    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=forbidden)
    run = service.get_run(TASK)
    assert run["status"] == "unmet" and len(run["results"]) == 3
    assert not (root / "strategy.py").exists()
    with pytest.raises(service.CodexRequestError):
        service.install_run(TASK)


def test_invalid_and_unmet_backtests_keep_conditions_and_iterate_same_source(task, candidate, request_data, summary):
    lease, root = task
    prompts = []
    conditions = []
    summaries = iter(
        [
            {**summary, "contract_check": {"ok": False}, "reason": "causality failure"},
            {**summary, "objective": {"passed": False}, "metrics": {**summary["metrics"], "cum_return": 0.1}},
            summary,
        ]
    )

    class Bridge:
        def call(self, op, **kwargs):
            prompts.append(kwargs["prompt"])
            return {"thread_id": "thread", "response": candidate}

        def close(self):
            pass

    def backtest(path, output, fixed, owner, settings):
        assert path == root / "strategy.py"
        conditions.append(dict(fixed))
        return next(summaries)

    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=backtest)
    run = service.get_run(TASK)
    assert run["status"] == "qualified"
    assert [item["valid"] for item in run["results"]] == [False, True, True]
    assert [item["qualified"] for item in run["results"]] == [False, False, True]
    assert conditions == [request_data] * 3
    assert "causality failure" in prompts[1]
    assert '"cum_return": 0.1' in prompts[2]


def test_cancel_between_generation_and_backtest_is_terminal(task, candidate, request_data):
    lease, root = task

    class Bridge:
        def call(self, op, **kwargs):
            service.cancel_run(TASK)
            return {"thread_id": "thread", "response": candidate}

        def close(self):
            pass

    service.execute_run(lease, request_data, bridge_factory=Bridge)
    run = service.get_run(TASK)
    assert run["status"] == "cancelled" and not run["running"]
    assert not (root / "strategy.py").exists()


def test_install_rejects_source_changed_after_backtest(task):
    lease, root = task
    (root / "run").mkdir()
    (root / "run/candidate.py").write_text("changed", encoding="utf-8")
    service._finish(lease, "qualified", source_hash="0" * 64)
    with pytest.raises(service.CodexRequestError, match="变化"):
        service.install_run(TASK)


def test_task_uses_shared_maintenance_exclusion(task):
    state = service._state("codex-" + "b" * 32)
    assert state.start_task(total=1) is None
    maintenance = service.create_web_progress_state(state_key="maintenance", current_key="current")
    assert maintenance.start_task(total=1) is None


def test_cancel_wins_when_target_completion_is_committed(task):
    lease, _ = task
    service.cancel_run(TASK)
    service._finish(lease, "qualified")
    run = service.get_run(TASK)
    assert run["status"] == "cancelled" and not run["running"]
    with pytest.raises(service.CodexRequestError):
        service.install_run(TASK)


def test_account_failure_never_starts_task(monkeypatch, request_data):
    monkeypatch.setattr(service, "account_operation", lambda op: {"authenticated": False})
    with pytest.raises(service.CodexRequestError, match="登录"):
        service.start_run(request_data)


@pytest.mark.integration
@pytest.mark.parametrize(
    "engine,mode",
    [
        (engine, mode)
        for engine in ("legacy", "slot", "slot_broker", "broker", "target_weight")
        for mode in ("curve", "assess")
    ]
    + [("fixed_rebalance", "curve"), (None, "single")],
)
def test_web_authoring_runner_produces_real_canonical_summary(task, request_data, candidate, monkeypatch, engine, mode):
    from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment
    from web.backtest_queue import WebWorkerSettings

    lease, temporary = task
    sample = temporary / "prices"
    materialize_offline_smoke_data(sample)
    # Stock readers require the configured daily fields in addition to OHLCV.
    import pandas as pd

    price_path = sample / "prices/300001.SZ.csv"
    prices = pd.read_csv(price_path).sort_values("trade_date", kind="mergesort")
    prices["amount"] = prices["close"] * prices["volume"]
    prices["net_mf_amount"] = 0.0
    prices["pre_close"] = prices["close"].shift(1).fillna(prices["open"])
    prices["pct_chg"] = (prices["close"] / prices["pre_close"] - 1) * 100
    prices.to_csv(price_path, index=False)
    source_path = ROOT / "strategy_library/generated" / ("web_test_" + uuid4().hex + ".py")
    output = ROOT / "output/codex_web_runs" / ("test_" + uuid4().hex)
    source_path.write_bytes((ROOT / "strategy_library/builtin/offline_smoke.py").read_bytes())
    request = {
        **request_data,
        "start_date": "20250102",
        "end_date": "20250331",
        "min_return": 0,
        "max_drawdown": None,
        "min_win_rate": None,
    }
    request.update(portfolio_engine=engine, run_mode=mode)
    if mode == "assess":
        request.update(min_return=None, min_win_rate=0)
    if engine in {"fixed_rebalance", "target_weight"} or mode == "single":
        request.pop("portfolio_num_j")
        request.pop("portfolio_num_i")
    if engine == "target_weight":
        request.update(target_exposure=0.3, max_positions=1, rebalance_frequency="daily")
        source_path.write_bytes((ROOT / "strategy_library/generated/target_weight_reference.py").read_bytes())
    if engine == "fixed_rebalance":
        request.update(target_weights={"300001.SZ": 1.0}, rebalance_frequency="month_start")
        source_path.write_text(fixed_candidate(request)["source"], encoding="utf-8")
    if mode == "single":
        request.update(min_return=None, single_stock_code="300001.SZ")
        source_path.write_text(
            single_template()
            .replace("out = df.copy()", 'out = df.sort_values("trade_date", kind="mergesort").copy()')
            .replace("pd.Series(False, index=out.index, dtype=bool)", 'out["close"].gt(out["close"].shift(1))', 1)
            .replace("pd.Series(False, index=out.index, dtype=bool)", 'out["close"].lt(out["close"].shift(1))', 1),
            encoding="utf-8",
        )
    settings = WebWorkerSettings(memory_bytes=512 * 1024**2, timeout_sec=90)
    try:
        with offline_smoke_environment(sample):
            summary = service._backtest(source_path, output, request, lease, settings)
        assert summary["ok"] is True, summary
        assert (output / "summary.json").is_file()
        assert summary["request"]["start_time"] == "20250102"
        assert summary["request"]["end_time"] == "20250331"
        assert valid_backtest(summary, request)
        assert qualified(summary, request) is (mode != "single")
        overrides = json.loads((output / "overrides.json").read_text(encoding="utf-8"))
        assert overrides["portfolio.engine"] == (engine or "legacy")
        assert overrides["run.run_mode"] == mode
        assert overrides["transaction_cost.enable"] in {"1", True}
        source, description = validate_candidate(
            {**candidate, "source": source_path.read_text(encoding="utf-8")}, request
        )
        (output / "candidate.py").write_text(source, encoding="utf-8", newline="\n")
        (output / "strategy_description.json").write_text(json.dumps(description), encoding="utf-8")
        monkeypatch.setattr(service, "_paths", lambda task_id: (source_path, output))
        lease.update_metadata(request=request)
        service._finish(lease, "qualified", source_hash=description["source"]["sha256"])
        if mode != "curve":
            with pytest.raises(service.CodexRequestError, match="目录"):
                service.install_run(TASK)
            return
        import web.strategy_admin_service as admin

        library = temporary / "installed"
        monkeypatch.setattr(admin, "LIBRARY_ROOT", library)
        monkeypatch.setattr(admin, "_UPLOAD_TEMP_ROOT", temporary / "uploads")
        monkeypatch.setattr(admin, "log_event", lambda *args, **kwargs: None)
        installed = service.install_run(TASK)
        package = library / installed["name"]
        assert (package / "strategy.py").read_bytes() == (output / "candidate.py").read_bytes()
        assert (
            json.loads((package / "strategy_description.json").read_text(encoding="utf-8"))["source"]
            == description["source"]
        )
        config = (package / "config.ini").read_text(encoding="utf-8")
        assert "start_time = 20250102" in config and "end_time = 20250331" in config
        assert f"engine = {engine}" in config and "enable = 1" in config
        assert "run_mode = curve" in config
        assert service.get_run(TASK)["installed_strategy"] == installed["name"]
    finally:
        source_path.unlink(missing_ok=True)


@pytest.mark.parametrize("failure", ["send", "timeout", "identity", "result", "cancel"])
def test_sdk_transport_closes_process_on_send_or_response_failure(monkeypatch, failure):
    bridge = sdk_process.CodexBridge.__new__(sdk_process.CodexBridge)
    bridge.lock = threading.Lock()
    bridge.responses = queue.Queue()
    bridge.process = SimpleNamespace(pid=1, poll=lambda: None)
    closed = []
    bridge.close = lambda: closed.append(True)
    monkeypatch.setattr(sdk_process, "uuid4", lambda: SimpleNamespace(hex="request"))
    import psutil

    monkeypatch.setattr(
        psutil,
        "Process",
        lambda pid: SimpleNamespace(memory_info=lambda: SimpleNamespace(rss=0), children=lambda **kwargs: []),
    )

    def send(payload):
        if failure == "send":
            raise BrokenPipeError("pipe closed")

    def checkpoint():
        if failure == "cancel":
            raise service.Cancelled("cancelled")

    bridge._send = send
    if failure == "identity":
        bridge.responses.put({"id": "foreign", "ok": True, "result": {}})
    if failure == "result":
        bridge.responses.put({"id": "request", "ok": True, "result": []})
    with pytest.raises((OSError, RuntimeError, TimeoutError)):
        bridge.call("generate", timeout=0 if failure == "timeout" else 1, checkpoint=checkpoint)
    assert closed == [True]


@pytest.mark.parametrize("response", [b"[]\n", b"not JSON\n", b"1234567890\n"])
def test_sdk_transport_reports_malformed_and_oversized_responses(monkeypatch, response):
    from io import BytesIO

    bridge = sdk_process.CodexBridge.__new__(sdk_process.CodexBridge)
    bridge._closed = False
    bridge.responses = queue.Queue(maxsize=4)
    bridge.process = SimpleNamespace(stdout=BytesIO(response))
    monkeypatch.setattr(sdk_process, "MAX_RESPONSE_BYTES", 10)
    bridge._read()
    assert "transport_error" in bridge.responses.get_nowait()


def test_worker_memory_monitor_accepts_exit_and_keeps_live_memory_protection(monkeypatch):
    import psutil

    def vanished(pid):
        raise psutil.NoSuchProcess(pid)

    monkeypatch.setattr(psutil, "Process", vanished)
    assert sdk_process.worker_tree_rss(SimpleNamespace(pid=1, poll=lambda: 0)) is None
    with pytest.raises(RuntimeError, match="memory monitoring"):
        sdk_process.worker_tree_rss(SimpleNamespace(pid=1, poll=lambda: None))
