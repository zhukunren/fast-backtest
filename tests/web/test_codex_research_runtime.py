import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.support.codex_authoring_fixtures import codex_candidate as codex_candidate
from tests.support.codex_authoring_fixtures import codex_request_data as codex_request_data
from tests.support.codex_authoring_fixtures import codex_summary as codex_summary
from web.domains.codex import service
from web.domains.codex.execution.research_runtime import ResearchSession
from web.domains.codex.requests.identity import CodexPrincipal
from web.strategies import artifact_store as strategy_artifact_store
from web.tasks.projection import start_progress

TASK = "codex-" + "c" * 32


def _seed_run_record(task_id, **payload):
    state = service.runs.run_state(task_id)
    progress = start_progress(total=0, current_key="current", task_id=task_id)
    assert state.task_store.try_start(
        state_key=state._state_key,
        exclusive_group=state._exclusive_group,
        current_key=state._current_key,
        owner_token="fixture-owner",
        task_id=task_id,
        payload={**progress, **payload},
        admit=lambda active: None,
    )
    return state


@pytest.fixture
def research(monkeypatch, tmp_path, request_data):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setattr(service.runs, "paths", lambda task: (tmp_path / "candidate.py", tmp_path / "result"))
    monkeypatch.setattr(service, "available_memory_bytes", lambda: 10 * 1024**3)
    monkeypatch.setattr(strategy_artifact_store, "cache_root", lambda: tmp_path / "artifacts")
    lease = service.runs.run_state(TASK).start_task(total=3, task_id=TASK)
    lease.update_metadata(
        request=request_data, owner_id="alice", execution_backend="isolated_preview", cancellation_requested=False
    )
    yield lease
    if service.get_run(TASK)["running"]:
        lease.cancel()


def research_bridge(candidate, events, *, cancel_on_close=False, initial_valid=False):
    class Bridge:
        def __init__(self, *, native_tools):
            assert native_tools
            self.turn = 0

        def call(self, op, **kwargs):
            self.turn += 1
            assert op == "research"
            events.append(("turn", kwargs.get("external_tool")))
            if self.turn == 2:
                from strategies.authoring.public_contract import iteration_guidance

                feedback = json.loads(kwargs["prompt"])
                assert feedback["jobs"][0]["result"]["valid"] is initial_valid
                assert feedback["iteration_guidance"] == iteration_guidance()
            kwargs["on_session"]({"thread_id": "native-thread"})
            tool = kwargs["on_tool"]
            current = tool("read_candidate", {})
            if self.turn == 1:
                bad = tool(
                    "patch_candidate",
                    {**candidate, "source": "broken python !!!", "expected_revision": current["revision"]},
                )
                assert bad["ok"] is False
            patched = tool("patch_candidate", {**candidate, "expected_revision": current["revision"]})
            job = tool("run_backtest", {"idempotency_key": str(self.turn), "expected_revision": patched["revision"]})
            assert "job_id" in job
            return {"thread_id": "native-thread", "turn_id": str(self.turn)}

        def close(self):
            events.append(("close", None))
            if cancel_on_close:
                service.cancel_run(TASK, principal=CodexPrincipal("alice"))

    return Bridge


@pytest.mark.parametrize("initial_valid", [False, True])
def test_native_loop_repairs_invalid_or_unmet_then_stops_and_saves_after_cleanup(
    research, monkeypatch, candidate, request_data, summary, initial_valid
):
    calls, events = [], []

    def backtest(path, output, request, lease, settings):
        assert request == request_data
        calls.append(path)
        if len(calls) == 1:
            return (
                {**summary, "objective": {"passed": False}, "metrics": {**summary["metrics"], "cum_return": 0.1}}
                if initial_valid
                else {**summary, "contract_check": {"ok": False}}
            )
        return summary

    monkeypatch.setattr(service, "_backtest", backtest)
    service.execute_run(
        research, request_data, bridge_factory=research_bridge(candidate, events, initial_valid=initial_valid)
    )
    task = service.get_run(TASK)
    assert task["status"] == "qualified" and task["save_status"] == "saved" and not task["running"]
    assert task["backtest_used"] == 2 and len(task["results"]) == 2
    assert events == [("turn", None), ("turn", "get_job"), ("close", None)]
    saved = strategy_artifact_store.load_strategy_revision(CodexPrincipal("alice"), task["saved_strategy"])
    assert saved["source_sha256"] == task["source_hash"]
    from web.domains.codex.sessions.saved_strategies import save_run_artifact

    service.runs.run_state(TASK).update_terminal_metadata(task_id=TASK, error="previous save failure")
    assert save_run_artifact(TASK, principal=CodexPrincipal("alice"))["revision"] == saved["revision"]
    assert service.get_run(TASK)["error"] == ""
    assert len(strategy_artifact_store.list_user_strategies(CodexPrincipal("alice"))) == 1


def test_cancel_after_qualification_before_finish_cannot_save(research, monkeypatch, candidate, request_data, summary):
    monkeypatch.setattr(service, "_backtest", lambda *args: summary)
    service.execute_run(research, request_data, bridge_factory=research_bridge(candidate, [], cancel_on_close=True))
    assert service.get_run(TASK)["status"] == "cancelled"
    assert strategy_artifact_store.list_user_strategies(CodexPrincipal("alice")) == []


@pytest.mark.parametrize("failure", ["sdk_close", "jobs_stop", "both"])
def test_cleanup_failure_drains_jobs_and_blocks_qualified_publication(
    research, monkeypatch, candidate, request_data, summary, failure
):
    from web.domains.codex.sessions.tools import StrategyTools

    events, stopped = [], []
    base_bridge = research_bridge(candidate, events)
    original_stop = StrategyTools.stop

    class Bridge(base_bridge):
        def close(self):
            super().close()
            if failure in {"sdk_close", "both"}:
                raise RuntimeError("private SDK cleanup detail")

    def stop(tools):
        events.append(("stop", None))
        original_stop(tools)
        stopped.append(tools)
        if failure in {"jobs_stop", "both"}:
            raise RuntimeError("private job cleanup detail")

    monkeypatch.setattr(StrategyTools, "stop", stop)
    monkeypatch.setattr(service, "_backtest", lambda *args: summary)
    service.execute_run(research, request_data, bridge_factory=Bridge)

    task = service.get_run(TASK)
    assert task["results"][-1]["qualified"] is True
    assert task["status"] == "failed" and task["failed"] and not task["running"]
    assert events[-2:] == [("close", None), ("stop", None)]
    assert len(stopped) == 1 and stopped[0].stopped.is_set()
    assert all(not thread.is_alive() for thread in stopped[0].jobs.threads.values())
    assert not task.get("saved_strategy") and "private" not in task["error"]
    assert strategy_artifact_store.list_user_strategies(CodexPrincipal("alice")) == []


@pytest.mark.parametrize("failure", ["bridge_creation", "research_call"])
def test_research_failure_closes_acquired_resources_and_cannot_save(research, monkeypatch, request_data, failure):
    from web.domains.codex.sessions.tools import StrategyTools

    events = []
    original_stop = StrategyTools.stop

    class Bridge:
        def __init__(self, *, native_tools):
            assert native_tools
            if failure == "bridge_creation":
                raise RuntimeError("private SDK creation detail")

        def call(self, op, **kwargs):
            raise RuntimeError("private SDK request detail")

        def close(self):
            events.append("close")

    def stop(tools):
        original_stop(tools)
        events.append("stop")

    monkeypatch.setattr(StrategyTools, "stop", stop)
    service.execute_run(research, request_data, bridge_factory=Bridge)

    task = service.get_run(TASK)
    assert task["status"] == "failed" and not task["running"]
    assert task["results"] == [] and "private" not in task["error"]
    assert events == ([] if failure == "bridge_creation" else ["close", "stop"])
    assert strategy_artifact_store.list_user_strategies(CodexPrincipal("alice")) == []


@pytest.mark.parametrize("loss_stage", ["research", "sdk_close", "terminal_commit"])
def test_stale_controller_cleans_up_without_finishing_or_saving_successor(
    research, monkeypatch, candidate, request_data, summary, loss_stage
):
    from web.domains.codex.sessions.tools import StrategyTools
    from web.tasks.lease import TaskOwnershipError

    events, successors, stopped = [], [], []
    base_bridge = research_bridge(candidate, events)
    original_stop, original_finish = StrategyTools.stop, service.runs.finish

    def replace_owner():
        assert not successors
        research.finish()
        successor = service.runs.run_state(TASK).start_task(total=1, task_id=TASK)
        assert successor is not None
        successor.update_metadata(
            owner_id="alice", request=request_data, status="successor_running", source_hash="successor-source"
        )
        successors.append(successor)
        with pytest.raises(TaskOwnershipError):
            research.checkpoint()

    class Bridge(base_bridge):
        def call(self, op, **kwargs):
            if loss_stage == "research":
                replace_owner()
                kwargs["checkpoint"]()
            return super().call(op, **kwargs)

        def close(self):
            super().close()
            if loss_stage == "sdk_close":
                replace_owner()

    def stop(tools):
        original_stop(tools)
        stopped.append(tools)

    def finish(lease, status, **values):
        if loss_stage == "terminal_commit":
            replace_owner()
        return original_finish(lease, status, **values)

    monkeypatch.setattr(StrategyTools, "stop", stop)
    monkeypatch.setattr(service.runs, "finish", finish)
    monkeypatch.setattr(service, "_backtest", lambda *args: summary)
    try:
        service.execute_run(research, request_data, bridge_factory=Bridge)
        assert len(successors) == len(stopped) == 1
        task = service.get_run(TASK)
        assert task["running"] and task["status"] == "successor_running"
        assert task["source_hash"] == "successor-source" and task["results"] == []
        assert not task.get("saved_strategy") and not task.get("finished_at")
        assert events[-1] == ("close", None)
        assert all(not thread.is_alive() for thread in stopped[0].jobs.threads.values())
        assert strategy_artifact_store.list_user_strategies(CodexPrincipal("alice")) == []
    finally:
        for successor in successors:
            successor.cancel()


@pytest.mark.parametrize("mode", ["hosted", "unknown"])
def test_unverified_hosted_auth_is_rejected_before_model_access(monkeypatch, tmp_path, request_data, mode):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setenv("WEB_CODEX_DEPLOYMENT_MODE", mode)

    def forbidden(*args):
        raise AssertionError("unverified hosted deployment reached model account")

    monkeypatch.setattr(service, "account_operation", forbidden)
    with pytest.raises(service.CodexRequestError, match="托管模型认证"):
        service.start_run(request_data)


@pytest.mark.parametrize(
    "change", [{"owner_id": "bob"}, {"native_tools_version": None}, {"native_tools_version": "old"}, {"running": True}]
)
def test_resume_cannot_cross_owner_tool_contract_or_running_session(monkeypatch, request_data, change):
    from web.domains.codex.requests.task_submission import _resume_task

    previous = {
        "owner_id": "alice",
        "request": request_data,
        "running": False,
        "thread_id": "owned",
        "native_tools_version": "strategy-tools-v1",
        "public_contract_version": "web-strategy-authoring-v1",
        **change,
    }
    monkeypatch.setattr(service.runs, "get_run", lambda *args, **kwargs: previous)
    with pytest.raises(service.CodexRequestError):
        _resume_task("previous", request_data, CodexPrincipal("alice"))


def test_native_steering_is_durable_ordered_and_retried_after_turn_boundary(research, request_data):
    from web.domains.codex.sessions.conversation_service import steer_conversation

    research.update_metadata(status="generating", research_mode="native_tools")
    sent, acknowledgements = [], []

    class Bridge:
        def _send(self, message):
            sent.append(message)

        def drain_controls(self, callback):
            while acknowledgements:
                callback(acknowledgements.pop(0))

    session = ResearchSession(research, request_data, Bridge(), backtest=service._backtest, settings=None)
    try:
        for text in ("first requirement", "second requirement"):
            steer_conversation(TASK, {"message": text}, principal=CodexPrincipal("alice"))
        session.checkpoint()
        session.checkpoint()
        assert [item["sequence"] for item in sent] == [1]
        assert len(service.get_run(TASK)["steer_messages"]) == 2
        with pytest.raises(service.CodexRequestError, match="pending_user_input"):
            session.tools.call("run_backtest", {"idempotency_key": "blocked", "expected_revision": "0" * 64})
        acknowledgements.append({"sequence": 1, "status": "accepted"})
        session.checkpoint()
        assert [item["sequence"] for item in sent] == [1, 2]
        acknowledgements.append({"sequence": 2, "status": "deferred"})
        session.checkpoint()
        session.checkpoint()
        assert len(sent) == 2
        session.turn_number += 1
        session.checkpoint()
        assert [item["sequence"] for item in sent] == [1, 2, 2]
        acknowledgements.append({"sequence": 2, "status": "accepted"})
        session.checkpoint()
        assert service.get_run(TASK)["steer_messages"] == []
        assert service.get_run(TASK)["steer_delivered"] == 2
        research.update_metadata(tool_qualified=True)
        with pytest.raises(service.CodexRequestError, match="正在结束"):
            steer_conversation(TASK, {"message": "too late"}, principal=CodexPrincipal("alice"))
    finally:
        session.tools.stop()


@pytest.mark.parametrize("case", ["success", "running", "invalid_names", "cleanup_failure", "owner_changed"])
def test_recovery_keeps_pending_until_cleanup_and_ownership_are_confirmed(monkeypatch, tmp_path, case):
    from strategies.isolation.client import IsolationExecutionError
    from web.domains.codex.execution import isolation_lifecycle as lifecycle

    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "recovery.sqlite3"))
    names = ["jshs-strategy-" + "a" * 32, "jshs-strategy-" + "b" * 32]
    state = _seed_run_record(
        TASK,
        running=case == "running",
        status="failed",
        owner_id="alice",
        isolation_cleanup_pending=True,
        active_sandbox_names=[None] if case == "invalid_names" else names,
    )
    removed = []

    def remove(_docker, name):
        removed.append(name)
        if case == "owner_changed":
            with state.task_store.connection(write=True) as connection:
                connection.execute(
                    "UPDATE web_task_state SET owner_token = ? WHERE task_id = ?", ("restarted-owner", TASK)
                )
        return case != "cleanup_failure"

    monkeypatch.setattr(lifecycle, "remove_owned_container", remove)
    if case == "success":
        assert lifecycle.reconcile_pending_sandboxes(state.task_store, service.runs.PREFIX) == 1
        assert removed == names
        assert service.get_run(TASK)["isolation_cleanup_pending"] is False
        assert lifecycle.reconcile_pending_sandboxes(state.task_store, service.runs.PREFIX) == 0
    else:
        with pytest.raises(IsolationExecutionError):
            lifecycle.reconcile_pending_sandboxes(state.task_store, service.runs.PREFIX)
        assert service.get_run(TASK)["isolation_cleanup_pending"] is True
        if case in {"running", "invalid_names"}:
            assert removed == []


@pytest.mark.parametrize("change", ("owner", "names", "running", "deleted", "corrupt_json"))
def test_recovery_rechecks_current_owner_and_names_after_removal_before_clearing(monkeypatch, tmp_path, change):
    from strategies.isolation.client import IsolationExecutionError
    from web.domains.codex.execution import isolation_lifecycle as lifecycle

    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "recovery-race.sqlite3"))
    names = ["jshs-strategy-" + "a" * 32, "jshs-strategy-" + "b" * 32]
    replacement_name = "jshs-strategy-" + "d" * 32
    state = _seed_run_record(TASK, running=False, isolation_cleanup_pending=True, active_sandbox_names=names)
    removing, release = threading.Event(), threading.Event()
    removed = []

    def remove(docker, name):
        assert docker == "docker" and name in names
        removed.append(name)
        if name == names[-1]:
            removing.set()
            assert release.wait(timeout=5)
        return True

    monkeypatch.setattr(lifecycle, "remove_owned_container", remove)
    with ThreadPoolExecutor(max_workers=1) as pool:
        recovery = pool.submit(lifecycle.reconcile_pending_sandboxes, state.task_store, service.runs.PREFIX)
        try:
            assert removing.wait(timeout=5)
            # The Docker operation must not hold the SQLite write transaction.
            # Another process can replace the owner or payload before its ack.
            with sqlite3.connect(state.task_store.path, timeout=1) as connection:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute("SELECT * FROM web_task_state WHERE task_id = ?", (TASK,)).fetchone()
                payload = json.loads(row[5])
                owner_token = row[3]
                if change == "deleted":
                    connection.execute("DELETE FROM web_task_state WHERE task_id = ?", (TASK,))
                else:
                    if change == "owner":
                        owner_token = "replacement-owner"
                        payload["active_sandbox_names"] = [replacement_name]
                    elif change == "names":
                        payload["active_sandbox_names"] = [replacement_name]
                    elif change == "running":
                        payload["running"] = True
                    encoded = "{invalid" if change == "corrupt_json" else json.dumps(payload)
                    connection.execute(
                        "UPDATE web_task_state SET owner_token = ?, payload_json = ? WHERE task_id = ?",
                        (owner_token, encoded, TASK),
                    )
                connection.commit()
                before_ack = connection.execute("SELECT * FROM web_task_state WHERE task_id = ?", (TASK,)).fetchone()
        finally:
            release.set()
        if change == "corrupt_json":
            with pytest.raises(RuntimeError, match="invalid JSON"):
                recovery.result(timeout=5)
        else:
            with pytest.raises(IsolationExecutionError, match="sandbox_owner_changed"):
                recovery.result(timeout=5)
    with sqlite3.connect(state.task_store.path) as connection:
        assert connection.execute("SELECT * FROM web_task_state WHERE task_id = ?", (TASK,)).fetchone() == before_ack
    assert removed == names and replacement_name not in removed


def test_recovery_never_passes_an_unowned_container_identity_to_docker(monkeypatch, tmp_path):
    from strategies.isolation import client as isolation_client
    from web.domains.codex.execution import isolation_lifecycle as lifecycle

    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "recovery-unowned.sqlite3"))
    state = _seed_run_record(
        TASK, running=False, isolation_cleanup_pending=True, active_sandbox_names=["database-production"]
    )

    def reject_process(*args, **kwargs):
        pytest.fail("Docker must not receive an unowned container identity")

    monkeypatch.setattr(isolation_client.subprocess, "run", reject_process)
    with pytest.raises(ValueError, match="invalid owned sandbox identity"):
        lifecycle.reconcile_pending_sandboxes(state.task_store, service.runs.PREFIX)
    assert state.read()["isolation_cleanup_pending"] is True


@pytest.mark.parametrize("tampered", [False, True])
def test_resuming_research_reads_only_the_owned_verified_candidate(research, request_data, candidate, tampered):
    import hashlib

    previous_id = "codex-" + "d" * 32
    source, description = service.validate_candidate(candidate, request_data)
    directory = service.runs.paths(TASK)[1]
    directory.mkdir()
    (directory / "candidate.py").write_text(source, encoding="utf-8", newline="\n")
    (directory / "strategy_description.json").write_text(json.dumps(description), encoding="utf-8")
    _seed_run_record(
        previous_id,
        running=False,
        owner_id="alice",
        source_hash="0" * 64 if tampered else hashlib.sha256(source.encode()).hexdigest(),
    )
    research.update_metadata(resume_task_id=previous_id)
    session = ResearchSession(research, request_data, object(), backtest=service._backtest, settings=None)
    try:
        if tampered:
            with pytest.raises(ValueError, match="integrity"):
                session.seed_candidate()
            assert not service.runs.paths(TASK)[0].exists()
        else:
            session.seed_candidate()
            assert service.runs.paths(TASK)[0].read_text(encoding="utf-8") == source
            assert service.get_run(TASK)["source_hash"] == hashlib.sha256(source.encode()).hexdigest()
    finally:
        session.tools.stop()


def test_research_tool_errors_do_not_disclose_private_details_and_deadlines_still_apply(
    research, request_data, monkeypatch
):
    session = ResearchSession(research, request_data, object(), backtest=service._backtest, settings=None)
    try:
        assert session.call_tool("private_shell", {}) == {"ok": False, "error": "unknown_strategy_tool"}

        def private_failure(*args):
            raise ValueError("private-source-and-credential")

        monkeypatch.setattr(session.tools, "call", private_failure)
        response = session.call_tool("get_contract", {})
        assert response["ok"] is False and "private" not in response["error"]
        session.deadline = -1
        with pytest.raises(TimeoutError):
            session.checkpoint()
    finally:
        session.tools.stop()


@pytest.mark.parametrize("fault", ["origin", "running", "cleanup", "mode", "source", "description"])
def test_saving_rejects_unverified_state_and_changed_artifact_bytes(
    monkeypatch, tmp_path, request_data, candidate, fault
):
    from web.domains.codex.sessions.saved_strategies import save_run_artifact

    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "save.sqlite3"))
    monkeypatch.setattr(service.runs, "paths", lambda _: (tmp_path / "candidate.py", tmp_path))
    source, description = service.validate_candidate(candidate, request_data)
    (tmp_path / "candidate.py").write_bytes(source.encode())
    source_hash = description["source"]["sha256"]
    if fault == "description":
        description["source"]["sha256"] = "0" * 64
    (tmp_path / "strategy_description.json").write_text(json.dumps(description), encoding="utf-8")
    _seed_run_record(
        TASK,
        owner_id="alice",
        status="qualified",
        running=fault == "running",
        isolation_cleanup_pending=fault == "cleanup",
        execution_backend="trusted_operator" if fault == "origin" else "isolated_preview",
        request={**request_data, "run_mode": "assess" if fault == "mode" else "curve"},
        source_hash="0" * 64 if fault == "source" else source_hash,
    )
    with pytest.raises(service.CodexRequestError):
        save_run_artifact(TASK, principal=CodexPrincipal("alice"))
    assert not service.get_run(TASK).get("saved_strategy")


def test_native_continuation_waits_for_a_persisted_save_reference(monkeypatch, request_data):
    from web.domains.codex.requests.result_projection import public_run
    from web.domains.codex.requests.task_submission import _resume_task

    previous = {
        "owner_id": "alice",
        "request": request_data,
        "running": False,
        "status": "qualified",
        "thread_id": "owned",
        "native_tools_version": "strategy-tools-v1",
        "research_mode": "native_tools",
        "public_contract_version": "web-strategy-authoring-v1",
        "save_status": "saved",
    }
    monkeypatch.setattr(service.runs, "get_run", lambda *args, **kwargs: previous)
    assert public_run(previous)["can_continue"] is False
    with pytest.raises(service.CodexRequestError, match="保存"):
        _resume_task(TASK, request_data, CodexPrincipal("alice"))
    previous.update(saved_strategy="strategy-owned", saved_revision="revision-owned")
    assert public_run(previous)["can_continue"] is True
    assert _resume_task(TASK, request_data, CodexPrincipal("alice")) == previous


@pytest.mark.parametrize("native", [False, True])
def test_submission_preserves_owned_resume_and_strategy_revision_binding(monkeypatch, tmp_path, request_data, native):
    from types import SimpleNamespace

    from web.domains.codex.requests import task_submission as submission
    from web.domains.codex.requests.identity import OPERATOR

    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "submission.sqlite3"))
    monkeypatch.setenv("WEB_CODEX_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("WEB_CODEX_RESEARCH_TOOLS", "1" if native else "0")
    monkeypatch.setattr(service, "account_operation", lambda _: {"authenticated": True, "models": []})
    created = []
    monkeypatch.setattr(
        submission,
        "threading",
        SimpleNamespace(Thread=lambda **kwargs: SimpleNamespace(start=lambda: created.append(kwargs))),
    )
    previous_id = "codex-" + "f" * 32
    _seed_run_record(
        previous_id,
        request=request_data,
        owner_id=OPERATOR.user_id,
        status="qualified",
        running=False,
        thread_id="owned-thread",
        public_contract_version="web-strategy-authoring-v1",
        native_tools_version="strategy-tools-v1",
        research_mode="native_tools",
        save_status="saved",
        saved_strategy="strategy-" + "a" * 32,
        saved_revision="revision-" + "b" * 32,
    )
    task = service.start_run(request_data, resume_from=previous_id)
    try:
        assert task["execution_backend"] == "isolated_preview"
        assert task["owner_id"] == OPERATOR.user_id and task["resume_thread_id"] == "owned-thread"
        assert task["strategy_id"] == "strategy-" + "a" * 32
        assert task["strategy_revision"] == "revision-" + "b" * 32
        assert len(created) == 1 and created[0]["args"][0].task_id == task["task_id"]
        assert created[0]["target"] is service.execute_run
    finally:
        created[0]["args"][0].cancel()


@pytest.mark.parametrize("authenticated", [False, True])
def test_submission_rejects_unavailable_account_or_unoffered_model(monkeypatch, tmp_path, request_data, authenticated):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "account.sqlite3"))
    monkeypatch.setenv("WEB_CODEX_DEPLOYMENT_MODE", "local")
    monkeypatch.setattr(service, "account_operation", lambda _: {"authenticated": authenticated, "models": []})
    with pytest.raises(service.CodexRequestError):
        service.start_run({**request_data, "model": "not-offered"})
