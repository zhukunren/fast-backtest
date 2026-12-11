from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

import web.domains.codex.service as service
from tests.support.codex_authoring_fixtures import codex_candidate as codex_candidate
from tests.support.codex_authoring_fixtures import codex_request_data as codex_request_data
from tests.support.codex_authoring_fixtures import codex_summary as codex_summary
from tests.web import test_codex_project_service as common

project_execution_mode = common.project_execution_mode
task = common.task
deliver_files = common.deliver_files
ROOT = common.ROOT
TASK = common.TASK


def submit_agent_request(options, candidate, identity=None):
    identity = identity or uuid4().hex
    workspace = Path(options["workspace"])
    (workspace / ".codex-task/requests" / (identity + ".json")).write_text(json.dumps(candidate))
    options["checkpoint"]()
    return json.loads((workspace / ".codex-task/responses" / (identity + ".json")).read_text(encoding="utf-8"))


def test_agent_tools_repair_keys_without_spending_valid_budget(task, candidate, request_data, summary):
    lease, _ = task
    request_data["iterations"] = 1
    broken = candidate["source"].replace(
        'return df.loc[:, ["trade_date", "stock_code"]].copy()',
        'out = df.copy(deep=False)\n    out["candidate_priority"] = 0.0\n    return out[["candidate_priority"]]',
    )
    calls, backtests = [], []
    alive = []

    class Bridge:
        def __init__(self):
            alive.append(self)

        def call(self, op, **options):
            calls.append(op)
            assert "schema" not in options
            options["on_event"]({"kind": "session", "thread_id": "persistent", "runtime": {"version": "test"}})
            if len(calls) == 1:
                first = submit_agent_request(options, {**candidate, "source": broken})
                assert first["submitted"] and first["yield_turn"] and not first["stop"]
                assert not service.get_run(TASK).get("results")
            else:
                assert options["thread_id"] == "persistent"
                assert "panel 键" in options["prompt"]
                # The agent cannot replace fixed conditions through its command.
                second = submit_agent_request(options, {**candidate, "request": {"start_date": "19900101"}})
                assert second["submitted"] and second["yield_turn"]
            # Repeated polling/request delivery does not execute another run.
            options["checkpoint"]()
            return {"thread_id": "persistent", "response": "完成"}

        def close(self):
            alive.remove(self)

    def backtest(path, output, conditions, owner, settings):
        assert not alive  # Release the complete SDK tree before starting a worker.
        assert conditions == request_data
        backtests.append(output.name)
        return summary

    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=backtest)
    run = service.get_run(TASK)
    assert calls == ["research", "research"] and backtests == ["iteration_02"]
    assert run["status"] == "qualified" and run["thread_id"] == "persistent"
    assert run["valid_iterations"] == 1 and run["repair_count"] == 1 and run["completed"] == 1


def test_agent_uses_files_and_resumes_exact_thread_after_process_recycle(task, candidate, request_data, summary):
    lease, _ = task
    request_data["iterations"] = 1
    sessions = []

    class Bridge:
        def call(self, op, **options):
            sessions.append(options["thread_id"])
            if len(sessions) == 1:
                return deliver_files(options, {**candidate, "description": '{"bad_json":'})
            assert options["thread_id"] == "thread"
            return deliver_files(options, {**candidate, "description": json.loads(candidate["description"])})

        def close(self):
            pass

    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=lambda *args: summary)
    run = service.get_run(TASK)
    assert sessions == [None, "thread"]
    assert run["status"] == "qualified" and run["repair_count"] == 1


def test_actual_task_command_acknowledges_before_host_executes_backtest(task, candidate, request_data, summary):
    import subprocess
    import time

    lease, _ = task
    outputs = []

    class Bridge:
        process = None

        def call(self, op, **options):
            deliver_files(options, candidate)
            self.process = subprocess.Popen(
                [sys.executable, "-X", "utf8", ".codex-task/backtest.py"],
                cwd=options["workspace"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
            )
            deadline = time.monotonic() + 15
            while self.process.poll() is None:
                assert time.monotonic() < deadline
                options["checkpoint"]()
                time.sleep(0.02)
            stdout, stderr = self.process.communicate()
            assert self.process.returncode == 0, stderr
            outputs.append(json.loads(stdout))
            return {"thread_id": "thread", "response": "完成"}

        def close(self):
            if self.process and self.process.poll() is None:
                self.process.kill()
                self.process.communicate()

    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=lambda *args: summary)
    assert service.get_run(TASK)["status"] == "qualified"
    assert outputs[0]["submitted"] and outputs[0]["yield_turn"]
    assert "summary" not in outputs[0] and outputs[0]["stop"] is False
    feedback_path = (
        Path(service.get_run(TASK)["workspace"]) / ".codex-task/responses" / (outputs[0]["request_id"] + ".json")
    )
    feedback = json.loads(feedback_path.read_text(encoding="utf-8"))
    assert feedback["summary"]["metrics"] == summary["metrics"] and feedback["stop"]


def test_agent_ignores_fabricated_workspace_metrics(task, candidate, request_data, summary):
    lease, _ = task
    request_data["iterations"] = 1

    class Bridge:
        def call(self, op, **options):
            workspace = Path(options["workspace"])
            (workspace / "summary.json").write_text(json.dumps(summary))
            submit_agent_request(options, candidate)
            return {"thread_id": "thread", "response": "我已达标"}

        def close(self):
            pass

    actual = {**summary, "objective": {"passed": False}, "metrics": {**summary["metrics"], "cum_return": 0.1}}
    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=lambda *args: actual)
    assert service.get_run(TASK)["status"] == "unmet"
    assert service.get_run(TASK)["results"][0]["metrics"]["cum_return"] == 0.1


def test_serial_backtest_releases_session_memory_and_uses_accepted_snapshot(
    task, candidate, request_data, summary, monkeypatch
):
    lease, _ = task
    monkeypatch.setenv("WEB_CODEX_WORKER_RESERVE_MB", "1536")
    monkeypatch.setenv("WEB_BACKTEST_WORKER_RESERVE_MB", "1664")
    monkeypatch.setenv("WEB_BACKTEST_PARENT_RESERVE_MB", "512")
    alive, threads, executed = [], [], []
    monkeypatch.setattr(service, "available_memory_bytes", lambda: (2112 if alive else 2400) * 1024**2)

    class Bridge:
        def __init__(self):
            alive.append(self)

        def call(self, op, **options):
            threads.append(options["thread_id"])
            options["on_event"]({"kind": "session", "thread_id": "same-thread", "runtime": {"version": "test"}})
            assert not threads[:-1] or options["thread_id"] == "same-thread"
            if len(threads) > 1:
                assert '"cum_return": 0.1' in options["prompt"]
            deliver_files(options, candidate)
            acknowledgement = submit_agent_request(options, candidate)
            assert acknowledgement["yield_turn"] and "metrics" not in acknowledgement
            # Only one immutable snapshot may be accepted before yielding.
            edited = {**candidate, "source": candidate["source"] + "\n# after submission\n"}
            deliver_files(options, edited)
            duplicate = submit_agent_request(options, edited)
            assert duplicate["submitted"] is False
            assert len(executed) == len(threads) - 1
            return {"thread_id": "same-thread", "response": "请求已保存"}

        def close(self):
            alive.remove(self)

    def backtest(path, output, conditions, owner, settings):
        assert not alive and conditions == request_data
        assert settings.memory_bytes == 1664 * 1024**2
        assert settings.parent_reserve_bytes == 512 * 1024**2
        executed.append(path.read_text(encoding="utf-8"))
        if len(executed) == 1:
            return {**summary, "objective": {"passed": False}, "metrics": {**summary["metrics"], "cum_return": 0.1}}
        return summary

    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=backtest)
    assert threads == [None, "same-thread"]
    assert executed == [candidate["source"], candidate["source"]]
    assert service.get_run(TASK)["status"] == "qualified"


@pytest.mark.parametrize("interruption", ["timeout", "cancel"])
def test_waiting_memory_preserves_request_without_spending_repair_budget(
    task, candidate, request_data, summary, monkeypatch, interruption
):
    from dataclasses import replace

    from web.domains.codex.sessions.agent_session import AgentSession

    lease, _ = task
    executions = []
    session = AgentSession(
        lease,
        request_data,
        wait_for_memory=service._wait_for_memory,
        backtest=lambda *args: executions.append(args) or summary,
    )
    session.settings = replace(session.settings, resource_wait_sec=0.001)
    identity = uuid4().hex
    session.queue_candidate(identity, candidate)
    monkeypatch.setattr(service, "available_memory_bytes", lambda: None)

    def interrupt(_):
        run = service.get_run(TASK)
        assert run["status"] == "waiting_memory" and run["pending_backtest_id"] == identity
        assert run.get("repair_count", 0) == 0 and not run.get("results")
        if interruption == "timeout":
            session.deadline = -1
        else:
            service.cancel_run(TASK)

    monkeypatch.setattr(service.time, "sleep", interrupt)
    with pytest.raises(TimeoutError if interruption == "timeout" else service.Cancelled):
        session.process_pending()
    journal = session.run_root / "requests" / (identity + ".json")
    assert json.loads(journal.read_text(encoding="utf-8"))["state"] == "queued"
    assert not executions
    assert not service.get_run(TASK).get("results")
    if interruption == "timeout":
        monkeypatch.setattr(service, "available_memory_bytes", lambda: 10 * 1024**3)
        resumed = AgentSession(
            lease,
            request_data,
            wait_for_memory=service._wait_for_memory,
            backtest=lambda *args: executions.append(args) or summary,
        )
        assert resumed.pending_request_id == identity
        feedback = resumed.process_pending()
        assert feedback["qualified"] and feedback["repair_count"] == 0 and len(executions) == 1


def test_resume_finishes_legacy_pending_submission_before_starting_sdk(task, candidate, request_data, summary):
    from web.domains.codex.sessions.agent_session import AgentSession

    lease, _ = task
    session = AgentSession(
        lease, request_data, wait_for_memory=service._wait_for_memory, backtest=lambda *args: summary
    )
    identity = uuid4().hex
    (session.control / "requests" / (identity + ".json")).write_text(json.dumps(candidate))

    def forbidden():
        raise AssertionError("恢复已提交回测时不应先启动 SDK")

    resumed = AgentSession(
        lease, request_data, wait_for_memory=service._wait_for_memory, backtest=lambda *args: summary
    )
    assert resumed.run(forbidden) == ("qualified", "")
    assert service.get_run(TASK)["results"][0]["request_id"] == identity


def test_resume_does_not_repeat_backtest_after_result_was_committed(
    task, candidate, request_data, summary, monkeypatch
):
    import web.domains.codex.sessions.agent_session as agent

    lease, _ = task
    executions = []
    session = agent.AgentSession(
        lease,
        request_data,
        wait_for_memory=service._wait_for_memory,
        backtest=lambda *args: executions.append(args) or summary,
    )
    identity = uuid4().hex
    session.queue_candidate(identity, candidate)
    real_write = agent.write_task_json

    def crash_after_result(path, payload, workspace):
        if workspace == session.run_root and payload.get("state") == "completed":
            raise OSError("interrupted journal commit")
        return real_write(path, payload, workspace)

    monkeypatch.setattr(agent, "write_task_json", crash_after_result)
    with pytest.raises(OSError, match="journal commit"):
        session.process_pending()
    assert len(executions) == len(service.get_run(TASK)["results"]) == 1
    monkeypatch.setattr(agent, "write_task_json", real_write)
    resumed = agent.AgentSession(
        lease,
        request_data,
        wait_for_memory=service._wait_for_memory,
        backtest=lambda *args: executions.append(args) or summary,
    )
    feedback = resumed.process_pending()
    assert feedback["qualified"] and feedback["stop"]
    assert len(executions) == len(service.get_run(TASK)["results"]) == 1
    assert resumed.pending_request_id is None


def test_cancel_during_agent_requested_backtest_preserves_cancellation(task, candidate, request_data):
    lease, _ = task
    closed = []

    class Bridge:
        def call(self, op, **options):
            submit_agent_request(options, candidate)
            return {"thread_id": "thread", "response": "请求已提交"}

        def close(self):
            closed.append(True)

    def backtest(path, output, conditions, owner, settings):
        service.cancel_run(TASK)
        owner.checkpoint()

    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=backtest)
    assert service.get_run(TASK)["status"] == "cancelled"
    assert closed == [True]


def test_resume_preserves_workspace_thread_fixed_conditions_and_counters(task, request_data, monkeypatch):
    lease, root = task
    workspace = root / "run/workspace/.codex-task"
    workspace.mkdir(parents=True)
    (workspace / "task.json").write_text("{}")
    lease.update_metadata(
        execution_mode="project_agent",
        thread_id="saved-thread",
        valid_iterations=1,
        repair_count=1,
        max_repairs=3,
        results=[{"iteration": 1, "valid": False}, {"iteration": 2, "valid": True}],
        runtime={"version": "test"},
    )
    service.runs.finish(lease, "cancelled")
    started = []
    monkeypatch.setattr(
        service.threading, "Thread", lambda **kwargs: SimpleNamespace(start=lambda: started.append(kwargs))
    )
    run = service.resume_run(TASK)
    assert run["running"] and not run["cancellation_requested"]
    assert run["thread_id"] == "saved-thread" and run["request"] == request_data
    assert run["valid_iterations"] == run["repair_count"] == 1 and len(run["results"]) == 2
    assert started[0]["target"] is service.execute_run
    with pytest.raises(service.CodexRequestError, match="中断或失败"):
        service.resume_run(TASK)
    started[0]["args"][0].cancel()


def test_resume_after_session_memory_limit_supplies_feedback_to_same_thread(
    task, candidate, request_data, summary, monkeypatch
):
    lease, root = task
    workspace = root / "run/workspace/.codex-task"
    workspace.mkdir(parents=True)
    (workspace / "task.json").write_text("{}")
    usage = {"scope": "codex_project_session_tree_rss", "peak_rss_bytes": 2211348480, "limit_bytes": 2048 * 1024**2}
    error = "Codex 项目会话超出内存限制：采样峰值 2108.9 MiB，上限 2048 MiB（包含诊断子进程）"
    lease.update_metadata(
        execution_mode="project_agent",
        thread_id="saved-thread",
        valid_iterations=1,
        repair_count=0,
        max_repairs=3,
        results=[{"iteration": 1, "valid": True}],
        agent_memory_usage=usage,
    )
    service.runs.finish(lease, "failed", error=error)
    started = []
    monkeypatch.setenv("WEB_CODEX_WORKER_RESERVE_MB", "2048")
    monkeypatch.setattr(
        service.threading, "Thread", lambda **kwargs: SimpleNamespace(start=lambda: started.append(kwargs))
    )
    resumed = service.resume_run(TASK)
    assert resumed["error"] == ""
    assert resumed["resume_feedback"] == {"previous_status": "failed", "error": error, "agent_memory_usage": usage}
    closed = []

    class Bridge:
        def call(self, op, **options):
            assert options["thread_id"] == "saved-thread"
            assert options["memory_bytes"] == usage["limit_bytes"]
            assert error in options["prompt"]
            assert "不要原样重跑超限命令" in options["prompt"]
            assert "完整当日母体" in options["prompt"]
            task_file = json.loads((Path(options["workspace"]) / ".codex-task/task.json").read_text(encoding="utf-8"))
            assert task_file["resume_feedback"] == resumed["resume_feedback"]
            assert task_file["agent_memory_budget"]["limit_bytes"] == usage["limit_bytes"]
            return deliver_files(options, candidate)

        def close(self):
            closed.append(True)

    def backtest(path, output, conditions, owner, settings):
        assert conditions == request_data
        return summary

    invocation = started[0]
    invocation["target"](*invocation["args"], **invocation["kwargs"], bridge_factory=Bridge, backtest=backtest)
    run = service.get_run(TASK)
    assert run["status"] == "qualified"
    assert len(run["results"]) == run["valid_iterations"] == 2
    assert run["repair_count"] == 0 and closed == [True]


@pytest.mark.parametrize("outcome", ["limit", "cancel", "host_memory", "timeout"])
def test_backtest_resource_failures_clean_up_owned_worker(task, request_data, monkeypatch, outcome):
    from io import BytesIO

    from web.domains.codex.execution import worker_process as codex_worker_process

    lease, temporary = task
    output = temporary / "probe"
    killed = []
    process = SimpleNamespace(stdin=BytesIO(), poll=lambda: None)

    def start(*args, **kwargs):
        assert kwargs["env"]["CODEX_BACKTEST_MEMORY_DIAGNOSTICS"] == "1"
        (output / "memory_stage.json").write_text(json.dumps({"stage": "strategy.py:signals:10"}))
        return process

    def checkpoint(owner):
        if outcome == "cancel":
            raise service.Cancelled()
        if outcome == "host_memory":
            raise MemoryError("host reserve")

    monkeypatch.setattr(subprocess, "Popen", start)
    monkeypatch.setattr(codex_worker_process, "terminate_worker_tree", lambda p: killed.append(p))
    monkeypatch.setattr(codex_worker_process, "worker_tree_rss", lambda p: 513 * 1024**2)
    monkeypatch.setattr(service.runs, "checkpoint", checkpoint)
    from web.domains.codex.requests.contract import request_execution
    from web.strategies.execution_plan import CodexWorkerSettings, StrategyExecutionPlan

    settings = CodexWorkerSettings.bind(
        service.WebWorkerSettings(memory_bytes=512 * 1024**2, timeout_sec=-1 if outcome == "timeout" else 5),
        StrategyExecutionPlan(request_execution(request_data), isolated=False),
    )
    if outcome == "limit":
        result = service._backtest(temporary / "strategy.py", output, request_data, lease, settings)
        assert result["ok"] is False
        assert result["failure_code"] == "backtest_memory_limit"
        assert result["failure_stage"] == "strategy.py:signals:10"
        assert result["resource_usage"]["peak_rss_bytes"] == 513 * 1024**2
        assert json.loads((output / "summary.json").read_text(encoding="utf-8")) == result
    else:
        error = {"cancel": service.Cancelled, "host_memory": MemoryError, "timeout": TimeoutError}[outcome]
        with pytest.raises(error):
            service._backtest(temporary / "strategy.py", output, request_data, lease, settings)
    assert killed == [process]
    assert process.stdin.closed
    assert (output / "memory_usage.json").is_file()


@pytest.mark.parametrize("failure", ["launch", "diagnostics"])
def test_worker_failure_releases_registered_sandboxes(task, request_data, monkeypatch, failure):
    from io import BytesIO

    from web.domains.codex.execution import isolation_lifecycle as codex_isolation_lifecycle
    from web.domains.codex.execution import worker_process as codex_worker_process
    from web.domains.codex.requests.contract import request_execution
    from web.strategies.execution_plan import CodexWorkerSettings, StrategyExecutionPlan

    lease, root = task
    lease.update_metadata(execution_backend="isolated_preview")
    settings = CodexWorkerSettings.bind(
        service.WebWorkerSettings(), StrategyExecutionPlan(request_execution(request_data), isolated=True)
    )
    registered, removed = [], []
    output = root / "probe"
    if failure == "diagnostics":
        (output / "memory_usage.json").mkdir(parents=True)

    def launch(*args, **kwargs):
        registered.extend(service.get_run(TASK)["active_sandbox_names"])
        if failure == "launch":
            raise OSError("worker launch failed")
        (output / "summary.json").write_text('{"ok": true}', encoding="utf-8")
        return SimpleNamespace(stdin=BytesIO(), poll=lambda: 0)

    def remove(_docker, name):
        removed.append(name)
        return True

    monkeypatch.setenv("WEB_CODEX_SANDBOX_IMAGE", "sha256:" + "a" * 64)
    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(codex_isolation_lifecycle, "remove_owned_container", remove)
    monkeypatch.setattr(codex_worker_process, "terminate_worker_tree", lambda _process: None)
    with pytest.raises(OSError, match="worker launch failed" if failure == "launch" else "memory_usage"):
        service._backtest(root / "strategy.py", output, request_data, lease, settings)

    assert registered and removed == registered
    run = service.get_run(TASK)
    assert run["active_sandbox_names"] == []
    assert run["isolation_cleanup_pending"] is False


@pytest.mark.parametrize("repair", ["source", "budget"])
def test_agent_memory_feedback_skips_identical_retry_and_allows_repair(
    task, candidate, request_data, summary, monkeypatch, repair
):
    from dataclasses import replace

    from web.domains.codex.sessions.agent_session import AgentSession

    lease, _ = task
    request_data["iterations"] = 1
    calls = []

    def backtest(path, output, conditions, owner, settings):
        calls.append(path.read_text(encoding="utf-8"))
        assert conditions == request_data
        if len(calls) == 1:
            return {
                "ok": False,
                "status": "resource_limit",
                "failure_code": "backtest_memory_limit",
                "failure_stage": "strategy.py:signals:10",
                "reason": "memory exceeded",
                "resource_usage": {"limit_bytes": settings.memory_bytes, "peak_rss_bytes": settings.memory_bytes + 1},
            }
        return summary

    session = AgentSession(lease, request_data, wait_for_memory=service._wait_for_memory, backtest=backtest)
    budget = json.loads((session.control / "task.json").read_text(encoding="utf-8"))["memory_budget"]
    assert budget["limit_bytes"] == session.settings.memory_bytes
    assert budget["target_peak_bytes"] < budget["limit_bytes"]
    first = session.evaluate(candidate)
    assert first["valid_runs"] == 0 and not first["stop"]
    assert first["summary"]["failure_code"] == "backtest_memory_limit"
    repair_feedback = first["memory_repair"]
    assert repair_feedback["action"] == "reduce_memory_before_optimization"
    assert repair_feedback["sampled_stage"] == "strategy.py:signals:10"
    assert repair_feedback["limit_bytes"] == budget["limit_bytes"]
    assert not repair_feedback["measurement_reused"]
    assert "数值精度" in "".join(repair_feedback["steps"])
    assert (
        json.loads((session.workspace / first["summary_path"]).read_text(encoding="utf-8"))["memory_repair"]
        == repair_feedback
    )
    # Recreate the host session to exercise retry protection after resume, too.
    session = AgentSession(lease, request_data, wait_for_memory=service._wait_for_memory, backtest=backtest)
    duplicate = session.evaluate(candidate)
    assert duplicate["retry_skipped"] and duplicate["valid_runs"] == 0
    assert duplicate["previous_failure_iteration"] == first["iteration"]
    assert duplicate["memory_repair"]["measurement_reused"]
    assert len(calls) == 1
    if repair == "source":
        candidate = {**candidate, "source": candidate["source"] + "\n# reduce copies\n"}
    else:
        session.settings = replace(session.settings, memory_bytes=session.settings.memory_bytes + 1024**2)
    final = session.evaluate(candidate)
    assert final["qualified"] and final["stop"] and final["valid_runs"] == 1
    assert final["repair_count"] == 2 and len(calls) == 2


def test_memory_repair_reaches_resumed_agent_before_performance_optimization(task, candidate, request_data, summary):
    lease, _ = task
    calls, prompts = [], []

    class Bridge:
        def call(self, op, **options):
            prompts.append(options["prompt"])
            source = candidate["source"]
            if len(prompts) > 1:
                source = source.replace(
                    'df.loc[:, ["trade_date", "stock_code"]].copy()',
                    'df.loc[:, ["trade_date", "stock_code"]].copy(deep=False)',
                )
            return deliver_files(options, {**candidate, "source": source})

        def close(self):
            pass

    def backtest(path, output, fixed, owner, settings):
        assert fixed == request_data
        calls.append(path.read_text(encoding="utf-8"))
        if len(calls) == 1:
            return {
                "ok": False,
                "status": "resource_limit",
                "failure_code": "backtest_memory_limit",
                "failure_stage": "strategies/market_features.py:_rank_columns:100",
                "resource_usage": {"limit_bytes": settings.memory_bytes, "peak_rss_bytes": settings.memory_bytes + 1},
            }
        return summary

    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=backtest)
    assert service.get_run(TASK)["status"] == "qualified"
    assert len(calls) == len(prompts) == 2
    assert calls[0] != calls[1]
    assert "RSS 硬上限" in prompts[0]
    assert '"memory_repair"' in prompts[1]
    assert "保留完整当日截面" in prompts[1]
    assert "保持日期、股票池、交易规则" in prompts[1]


def test_agent_memory_guard_remains_terminal(task, candidate, request_data):
    lease, _ = task

    class Bridge:
        def call(self, op, **options):
            return deliver_files(options, candidate)

        def close(self):
            pass

    def backtest(*args):
        raise MemoryError("host memory guard")

    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=backtest)
    run = service.get_run(TASK)
    assert run["status"] == "failed" and "host memory guard" in run["error"]
    assert not run.get("results")


@pytest.mark.parametrize("rss_mib,expected_status", [(1535, "qualified"), (1537, "failed")])
def test_project_session_budget_covers_diagnostics_and_preserves_backtest_limit(
    task, candidate, request_data, summary, monkeypatch, rss_mib, expected_status
):
    import web.domains.codex.sessions.agent_session as agent

    lease, _ = task
    monkeypatch.setenv("WEB_CODEX_WORKER_RESERVE_MB", "1536")
    monkeypatch.setenv("WEB_BACKTEST_WORKER_RESERVE_MB", "1664")
    monkeypatch.setattr(agent, "worker_tree_rss", lambda process: rss_mib * 1024**2)
    closed = []

    class Bridge:
        process = object()

        def call(self, op, **options):
            assert options["memory_bytes"] == 1536 * 1024**2
            task_config = json.loads((Path(options["workspace"]) / ".codex-task/task.json").read_text(encoding="utf-8"))
            assert task_config["agent_memory_budget"]["limit_bytes"] == 1536 * 1024**2
            assert task_config["memory_budget"]["limit_bytes"] == 1664 * 1024**2
            assert "项目会话内存上限为 1536 MiB" in options["prompt"]
            assert "允许只读加载多年全市场行情" in options["prompt"]
            assert "不要求缩短年份或抽样股票" in options["prompt"]
            options["checkpoint"]()
            return deliver_files(options, candidate)

        def close(self):
            closed.append(True)

    def backtest(path, output, fixed, owner, settings):
        assert settings.memory_bytes == 1664 * 1024**2
        assert fixed == request_data
        return summary

    service.execute_run(lease, request_data, bridge_factory=Bridge, backtest=backtest)
    run = service.get_run(TASK)
    assert run["status"] == expected_status
    assert run["agent_memory_usage"]["peak_rss_bytes"] == rss_mib * 1024**2
    assert run["agent_memory_usage"]["limit_bytes"] == 1536 * 1024**2
    assert closed
    if expected_status == "failed":
        assert "1537.0 MiB" in run["error"] and "上限 1536 MiB" in run["error"]
        assert not run.get("results")
