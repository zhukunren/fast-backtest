import json

import pytest

from web import codex_service as service
from web import strategy_artifact_store
from web.codex_identity import CodexPrincipal
from web.codex_research_runtime import ResearchSession, execute_research
from web.tests import test_codex_service as common

candidate = common.candidate
request_data = common.request_data
summary = common.summary
TASK = "codex-" + "c" * 32


@pytest.fixture
def research(monkeypatch, tmp_path, request_data):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setattr(service, "_paths", lambda task: (tmp_path / "candidate.py", tmp_path / "result"))
    monkeypatch.setattr(service, "available_memory_bytes", lambda: 10 * 1024**3)
    monkeypatch.setattr(strategy_artifact_store, "cache_root", lambda: tmp_path / "artifacts")
    lease = service._state(TASK).start_task(total=3, task_id=TASK)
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
    execute_research(
        research,
        request_data,
        runtime=service.runtime_port(),
        bridge_factory=research_bridge(candidate, events, initial_valid=initial_valid),
    )
    task = service.get_run(TASK)
    assert task["status"] == "qualified" and task["save_status"] == "saved" and not task["running"]
    assert task["backtest_used"] == 2 and len(task["results"]) == 2
    assert events == [("turn", None), ("turn", "get_job"), ("close", None)]
    saved = strategy_artifact_store.load_strategy_revision(CodexPrincipal("alice"), task["saved_strategy"])
    assert saved["source_sha256"] == task["source_hash"]
    from web.codex_saved_strategies import save_run_artifact

    service._state(TASK).update_metadata(error="previous save failure")
    assert (
        save_run_artifact(TASK, principal=CodexPrincipal("alice"), runtime=service.runtime_port())["revision"]
        == saved["revision"]
    )
    assert service.get_run(TASK)["error"] == ""
    assert len(strategy_artifact_store.list_user_strategies(CodexPrincipal("alice"))) == 1


def test_cancel_after_qualification_before_finish_cannot_save(research, monkeypatch, candidate, request_data, summary):
    monkeypatch.setattr(service, "_backtest", lambda *args: summary)
    execute_research(
        research,
        request_data,
        runtime=service.runtime_port(),
        bridge_factory=research_bridge(candidate, [], cancel_on_close=True),
    )
    assert service.get_run(TASK)["status"] == "cancelled"
    assert strategy_artifact_store.list_user_strategies(CodexPrincipal("alice")) == []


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
    "change,native",
    [({"owner_id": "bob"}, True), ({"native_tools_version": None}, True), ({}, False), ({"running": True}, True)],
)
def test_resume_cannot_cross_owner_tool_contract_or_running_session(monkeypatch, request_data, change, native):
    from web.codex_task_submission import _resume_task

    previous = {
        "owner_id": "alice",
        "request": request_data,
        "running": False,
        "thread_id": "owned",
        "native_tools_version": "strategy-tools-v1",
        "public_contract_version": "web-strategy-authoring-v1",
        **change,
    }
    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: previous)
    with pytest.raises(service.CodexRequestError):
        _resume_task("previous", request_data, CodexPrincipal("alice"), native, service.runtime_port())


def test_native_steering_is_durable_ordered_and_retried_after_turn_boundary(research, request_data):
    from web.codex_conversation_service import steer_conversation

    research.update_metadata(status="generating", research_mode="native_tools")
    sent, acknowledgements = [], []

    class Bridge:
        def _send(self, message):
            sent.append(message)

        def drain_controls(self, callback):
            while acknowledgements:
                callback(acknowledgements.pop(0))

    session = ResearchSession(research, request_data, Bridge(), service.runtime_port())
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
    from web import codex_isolation_lifecycle as lifecycle

    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "recovery.sqlite3"))
    state = service._state(TASK)
    names = ["jshs-strategy-" + "a" * 32, "jshs-strategy-" + "b" * 32]
    state.update_metadata(
        task_id=TASK,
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
            state.update_metadata(restarted=True)
        return case != "cleanup_failure"

    monkeypatch.setattr(lifecycle, "remove_owned_container", remove)
    if case == "success":
        assert lifecycle.reconcile_pending_sandboxes(state._store, service.PREFIX) == 1
        assert removed == names
        assert service.get_run(TASK)["isolation_cleanup_pending"] is False
        assert lifecycle.reconcile_pending_sandboxes(state._store, service.PREFIX) == 0
    else:
        with pytest.raises(IsolationExecutionError):
            lifecycle.reconcile_pending_sandboxes(state._store, service.PREFIX)
        assert service.get_run(TASK)["isolation_cleanup_pending"] is True
        if case in {"running", "invalid_names"}:
            assert removed == []


@pytest.mark.parametrize("tampered", [False, True])
def test_resuming_research_reads_only_the_owned_verified_candidate(research, request_data, candidate, tampered):
    import hashlib

    previous_id = "codex-" + "d" * 32
    source, description = service.validate_candidate(candidate, request_data)
    directory = service._paths(TASK)[1]
    directory.mkdir()
    (directory / "candidate.py").write_text(source, encoding="utf-8", newline="\n")
    (directory / "strategy_description.json").write_text(json.dumps(description), encoding="utf-8")
    service._state(previous_id).update_metadata(
        task_id=previous_id,
        running=False,
        owner_id="alice",
        source_hash="0" * 64 if tampered else hashlib.sha256(source.encode()).hexdigest(),
    )
    research.update_metadata(resume_task_id=previous_id)
    session = ResearchSession(research, request_data, object(), service.runtime_port())
    try:
        if tampered:
            with pytest.raises(ValueError, match="integrity"):
                session.seed_candidate()
            assert not service._paths(TASK)[0].exists()
        else:
            session.seed_candidate()
            assert service._paths(TASK)[0].read_text(encoding="utf-8") == source
            assert service.get_run(TASK)["source_hash"] == hashlib.sha256(source.encode()).hexdigest()
    finally:
        session.tools.stop()


def test_research_tool_errors_do_not_disclose_private_details_and_deadlines_still_apply(
    research, request_data, monkeypatch
):
    session = ResearchSession(research, request_data, object(), service.runtime_port())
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
    from web.codex_saved_strategies import save_run_artifact

    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "save.sqlite3"))
    monkeypatch.setattr(service, "_paths", lambda _: (tmp_path / "candidate.py", tmp_path))
    source, description = service.validate_candidate(candidate, request_data)
    (tmp_path / "candidate.py").write_bytes(source.encode())
    source_hash = description["source"]["sha256"]
    if fault == "description":
        description["source"]["sha256"] = "0" * 64
    (tmp_path / "strategy_description.json").write_text(json.dumps(description), encoding="utf-8")
    service._state(TASK).update_metadata(
        task_id=TASK,
        owner_id="alice",
        status="qualified",
        running=fault == "running",
        isolation_cleanup_pending=fault == "cleanup",
        execution_backend="trusted_operator" if fault == "origin" else "isolated_preview",
        request={**request_data, "run_mode": "assess" if fault == "mode" else "curve"},
        source_hash="0" * 64 if fault == "source" else source_hash,
    )
    with pytest.raises(service.CodexRequestError):
        save_run_artifact(TASK, principal=CodexPrincipal("alice"), runtime=service.runtime_port())
    assert not service.get_run(TASK).get("saved_strategy")


def test_native_continuation_waits_for_a_persisted_save_reference(monkeypatch, request_data):
    from web.codex_result_projection import public_run
    from web.codex_task_submission import _resume_task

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
    monkeypatch.setattr(service, "get_run", lambda *args, **kwargs: previous)
    assert public_run(previous)["can_continue"] is False
    with pytest.raises(service.CodexRequestError, match="保存"):
        _resume_task(TASK, request_data, CodexPrincipal("alice"), True, service.runtime_port())
    previous.update(saved_strategy="strategy-owned", saved_revision="revision-owned")
    assert public_run(previous)["can_continue"] is True
    assert _resume_task(TASK, request_data, CodexPrincipal("alice"), True, service.runtime_port()) == previous


@pytest.mark.parametrize("native", [False, True])
def test_submission_preserves_owned_resume_and_strategy_revision_binding(monkeypatch, tmp_path, request_data, native):
    from types import SimpleNamespace

    from web import codex_task_submission as submission
    from web.codex_identity import OPERATOR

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
    service._state(previous_id).update_metadata(
        task_id=previous_id,
        request=request_data,
        owner_id=OPERATOR.user_id,
        status="qualified",
        running=False,
        thread_id="owned-thread",
        public_contract_version="web-strategy-authoring-v1",
        native_tools_version="strategy-tools-v1" if native else None,
        research_mode="native_tools" if native else "structured",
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
    finally:
        created[0]["args"][0].cancel()


@pytest.mark.parametrize("authenticated", [False, True])
def test_submission_rejects_unavailable_account_or_unoffered_model(monkeypatch, tmp_path, request_data, authenticated):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "account.sqlite3"))
    monkeypatch.setenv("WEB_CODEX_DEPLOYMENT_MODE", "local")
    monkeypatch.setattr(service, "account_operation", lambda _: {"authenticated": authenticated, "models": []})
    with pytest.raises(service.CodexRequestError):
        service.start_run({**request_data, "model": "not-offered"})
