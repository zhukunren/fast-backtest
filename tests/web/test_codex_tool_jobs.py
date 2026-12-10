import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest

from strategies.authoring import run_validity
from tests_support.codex_authoring_fixtures import codex_candidate as codex_candidate
from tests_support.codex_authoring_fixtures import codex_request_data as codex_request_data
from tests_support.codex_authoring_fixtures import codex_summary as codex_summary
from web.domains.codex import service
from web.domains.codex.requests.identity import CodexPrincipal
from web.domains.codex.sessions.tools import StrategyTools

TASK = "codex-" + "b" * 32


@pytest.fixture
def tools(monkeypatch, tmp_path, request_data, candidate):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setattr(service.runs, "paths", lambda task: (tmp_path / "strategy.py", tmp_path / "run"))
    lease = service.runs.run_state(TASK).start_task(total=3, task_id=TASK)
    lease.update_metadata(
        request=request_data, owner_id="alice", execution_backend="isolated_preview", cancellation_requested=False
    )
    from web.domains.codex.requests.contract import request_execution
    from web.strategies.execution_plan import CodexWorkerSettings, StrategyExecutionPlan

    settings = CodexWorkerSettings.bind(
        service.WebWorkerSettings.from_environment(),
        StrategyExecutionPlan(request_execution(request_data), isolated=True),
    )
    tools = StrategyTools(
        task_id=TASK, principal=CodexPrincipal("alice"), lease=lease, backtest=service._backtest, settings=settings
    )
    revision = tools.call("read_candidate", {})["revision"]
    tools.call("patch_candidate", {**candidate, "expected_revision": revision})
    yield tools
    tools.stop()
    if service.get_run(TASK)["running"]:
        lease.cancel()


def arguments(tools, key="once"):
    return {"idempotency_key": key, "expected_revision": tools.call("read_candidate", {})["revision"]}


def wait_job(tools, job_id):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        result = tools.jobs.get(job_id)
        if result["status"] != "running":
            return result
        tools.jobs.changed.wait(0.05)
    raise AssertionError("job did not complete")


def blocking_backtest(monkeypatch, result, tools):
    entered, release = threading.Event(), threading.Event()
    calls = []

    def execute(path, output, request, lease, settings):
        calls.append((path, request))
        entered.set()
        while not release.wait(0.01):
            lease.checkpoint()
        return result

    tools.jobs.backtest = execute
    return entered, release, calls


def test_async_duplicate_submission_reserves_and_executes_once(tools, monkeypatch, summary, candidate):
    entered, release, calls = blocking_backtest(monkeypatch, summary, tools)
    args = arguments(tools)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: tools.call("run_backtest", args), range(2)))
    assert entered.wait(1) and responses[0]["job_id"] == responses[1]["job_id"]
    assert all(result["status"] == "running" for result in responses)
    assert service.get_run(TASK)["backtest_used"] == 1 and len(calls) == 1
    assert calls[0][0] != service.runs.paths(TASK)[0]
    with pytest.raises(service.CodexRequestError, match="locked"):
        tools.call("patch_candidate", {**candidate, "expected_revision": args["expected_revision"]})
    with pytest.raises(service.CodexRequestError, match="conflict"):
        tools.call("run_backtest", {**args, "expected_revision": "0" * 64})
    with patch.object(run_validity, "assess_run", wraps=run_validity.assess_run) as assess:
        release.set()
        assert wait_job(tools, responses[0]["job_id"])["result"]["qualified"] is True
    assess.assert_called_once()
    assert tools.call("run_backtest", args)["status"] == "completed"
    assert service.get_run(TASK)["backtest_used"] == 1


@pytest.mark.parametrize("same_key", (True, False))
def test_independent_controllers_cannot_double_reserve_or_execute(tools, monkeypatch, summary, same_key):
    entered, release, calls = blocking_backtest(monkeypatch, summary, tools)
    other = StrategyTools(
        task_id=TASK,
        principal=tools.principal,
        lease=tools.lease,
        backtest=tools.jobs.backtest,
        settings=tools.jobs.settings,
    )
    barrier = threading.Barrier(2)
    args = arguments(tools)

    def submit(controller, key):
        barrier.wait(timeout=5)
        try:
            return controller.call("run_backtest", {**args, "idempotency_key": key})
        except service.CodexRequestError as error:
            return {"error": str(error), "status_code": error.status_code}

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(submit, tools, "first")
            second = pool.submit(submit, other, "first" if same_key else "second")
            responses = [first.result(timeout=5), second.result(timeout=5)]
        assert entered.wait(timeout=5)
        task = service.get_run(TASK)
        assert task["backtest_used"] == 1 and len(task["tool_jobs"]) == 1 and len(calls) == 1
        if same_key:
            assert responses[0]["job_id"] == responses[1]["job_id"]
        else:
            rejected = [response for response in responses if "error" in response]
            assert rejected == [{"error": "research_job_in_progress", "status_code": 409}]
        release.set()
        job_id = next(iter(task["tool_jobs"]))
        owner = tools if job_id in tools.jobs.threads else other
        assert wait_job(owner, job_id)["status"] == "completed"
        completed = service.get_run(TASK)
        assert completed["backtest_used"] == 1 and len(completed["results"]) == 1
    finally:
        release.set()
        other.stop()


def test_cancel_stops_job_and_prevents_result_publication(tools, monkeypatch, summary):
    entered, _release, calls = blocking_backtest(monkeypatch, summary, tools)
    tools.call("run_backtest", arguments(tools))
    assert entered.wait(1)
    service.cancel_run(TASK, principal=tools.principal)
    tools.stop()
    task = service.get_run(TASK)
    assert len(calls) == 1 and not task.get("tool_qualified") and not task.get("results")
    assert next(iter(task["tool_jobs"].values()))["status"] == "cancelled"


def test_changed_source_cannot_publish_even_if_snapshot_backtest_passes(tools, monkeypatch, summary):
    entered, release, _calls = blocking_backtest(monkeypatch, summary, tools)
    job = tools.call("run_backtest", arguments(tools))
    assert entered.wait(1)
    service.runs.paths(TASK)[0].write_text("externally changed", encoding="utf-8")
    release.set()
    assert wait_job(tools, job["job_id"])["status"] == "failed"
    assert not service.get_run(TASK).get("tool_qualified")


def test_invalid_financial_result_consumes_budget_and_remains_unqualified(tools, monkeypatch, summary):
    tools.jobs.backtest = lambda *args: {**summary, "contract_check": {"ok": False}}
    for attempt in range(3):
        job = tools.call("run_backtest", arguments(tools, str(attempt)))
        result = wait_job(tools, job["job_id"])["result"]
        assert not result["valid"] and not result["qualified"]
    with pytest.raises(service.CodexRequestError, match="budget"):
        tools.call("run_backtest", arguments(tools, "extra"))
    assert service.get_run(TASK)["backtest_used"] == 3


def test_foreign_job_and_reconnected_unknown_job_are_not_executed(tools, monkeypatch, summary):
    entered, _release, calls = blocking_backtest(monkeypatch, summary, tools)
    job = tools.call("run_backtest", arguments(tools))
    assert entered.wait(1)
    replacement = StrategyTools(
        task_id=TASK, principal=tools.principal, lease=tools.lease, backtest=service._backtest, settings=None
    )
    assert replacement.jobs.get(job["job_id"])["status"] == "outcome_unconfirmed"
    assert replacement.call("run_backtest", arguments(tools))["status"] == "outcome_unconfirmed"
    assert len(calls) == 1 and service.get_run(TASK)["backtest_used"] == 1
    with pytest.raises(service.CodexRequestError):
        tools.call("get_job", {"job_id": "foreign"})
    foreign = StrategyTools(
        task_id=TASK, principal=CodexPrincipal("bob"), lease=tools.lease, backtest=service._backtest, settings=None
    )
    with pytest.raises(service.CodexRequestError):
        foreign.call("get_job", {"job_id": job["job_id"]})


def test_invalid_patch_returns_safe_feedback_and_retains_previous_candidate(tools, candidate):
    previous = tools.call("read_candidate", {})
    result = tools.call(
        "patch_candidate", {**candidate, "source": "def bad(:", "expected_revision": previous["revision"]}
    )
    assert result["ok"] is False and not result["valid"]
    assert tools.call("read_candidate", {}) == previous
    assert "D:" not in str(result)


def test_save_tool_records_intent_without_qualifying_or_publishing(tools):
    result = tools.call("save_strategy", {})
    task = service.get_run(TASK)
    assert result["qualification_required"] is True and task["save_requested"] is True
    assert task["running"] and not task.get("tool_qualified")
    assert not task.get("saved_strategy") and not task.get("saved_revision")
