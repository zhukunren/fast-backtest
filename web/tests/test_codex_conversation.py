import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from types import ModuleType, SimpleNamespace

import pytest

from web.domains.codex import service as codex_service
from web.domains.codex.execution import sdk_events as codex_sdk_events
from web.domains.codex.requests.identity import CodexPrincipal
from web.domains.codex.sessions import conversation_service as conversations


@pytest.fixture
def steering_task(monkeypatch, tmp_path):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "steering.sqlite3"))
    task_id = "codex-" + "e" * 32
    state = codex_service.runs.run_state(task_id)
    lease = state.start_task(total=1, task_id=task_id)
    assert lease is not None
    lease.stop_heartbeat()
    lease.update_metadata(owner_id="alice", status="generating")
    yield task_id, state, lease
    if state.read().get("running"):
        lease.cancel()


def test_concurrent_steering_keeps_fifo_sequences_without_resurrecting_delivered_input(steering_task):
    task_id, state, lease = steering_task
    lease.update_metadata(
        steer_sequence=10,
        steer_delivered=8,
        steer_messages=[{"sequence": index, "message": str(index)} for index in (7, 9, 10)],
    )
    barrier = threading.Barrier(8)

    def steer(index):
        barrier.wait(timeout=5)
        result = conversations.steer_conversation(task_id, {"message": str(index)}, principal=CodexPrincipal("alice"))
        return result["sequence"], str(index)

    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(steer, range(8)))
    messages = state.read()["steer_messages"]
    assert [message["sequence"] for message in messages] == list(range(9, 19))
    assert messages[:2] == [{"sequence": 9, "message": "9"}, {"sequence": 10, "message": "10"}]
    assert [(message["sequence"], message["message"]) for message in messages[2:]] == sorted(responses)
    assert state.read()["steer_sequence"] == 18


def test_concurrent_steering_cannot_overfill_the_queue_or_consume_a_rejected_sequence(steering_task):
    task_id, state, lease = steering_task
    lease.update_metadata(
        steer_sequence=15,
        steer_delivered=0,
        steer_messages=[{"sequence": index, "message": str(index)} for index in range(1, 16)],
    )
    barrier = threading.Barrier(2)

    def steer(message):
        barrier.wait(timeout=5)
        try:
            response = conversations.steer_conversation(
                task_id, {"message": message}, principal=CodexPrincipal("alice")
            )
            return {**response, "message": message}
        except codex_service.CodexRequestError as error:
            assert error.status_code == 429 and str(error) == "补充要求队列已满，请等待处理。"
            return {"rejected": True}

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(steer, ("first", "second")))
    accepted = [response for response in responses if response.get("accepted")]
    assert len(accepted) == 1 and sum(response.get("rejected", False) for response in responses) == 1
    payload = state.read()
    assert payload["steer_sequence"] == 16 and len(payload["steer_messages"]) == 16
    assert payload["steer_messages"][-1] == {"sequence": 16, "message": accepted[0]["message"]}


@pytest.mark.parametrize("change", ("completed", "cancelling"))
def test_steering_rechecks_worker_state_after_the_authorized_preflight(steering_task, monkeypatch, change):
    task_id, state, lease = steering_task
    prechecked, release = threading.Event(), threading.Event()
    original_get = conversations.get_run

    def preflight(task, *, principal):
        payload = original_get(task, principal=principal)
        prechecked.set()
        assert release.wait(timeout=5)
        return payload

    monkeypatch.setattr(conversations, "get_run", preflight)
    with ThreadPoolExecutor(max_workers=1) as pool:
        request = pool.submit(
            conversations.steer_conversation, task_id, {"message": "late"}, principal=CodexPrincipal("alice")
        )
        try:
            assert prechecked.wait(timeout=5)
            if change == "completed":
                lease.mutate(lambda payload: payload.update(running=False, status="qualified"))
            else:
                lease.mutate(lambda payload: payload.update(cancellation_requested=True))
        finally:
            release.set()
        with pytest.raises(codex_service.CodexRequestError) as error:
            request.result(timeout=5)
    assert error.value.status_code == 409
    assert "steer_messages" not in state.read() and "steer_sequence" not in state.read()


def test_sdk_stream_projects_activity_and_collects_only_final_schema_content(monkeypatch):
    sdk, generated, models = (
        ModuleType("openai_codex"),
        ModuleType("openai_codex.generated"),
        ModuleType("openai_codex.generated.v2_all"),
    )

    @dataclass
    class AgentMessage:
        text: str
        phase: str | None = None

    @dataclass
    class ItemDone:
        item: object

    @dataclass
    class TurnDone:
        turn: object

    models.AgentMessageThreadItem = AgentMessage
    models.ItemCompletedNotification = ItemDone
    models.TurnCompletedNotification = TurnDone
    models.MessagePhase = SimpleNamespace(final_answer="final")
    for name, value in (
        ("openai_codex", sdk),
        ("openai_codex.generated", generated),
        ("openai_codex.generated.v2_all", models),
    ):
        monkeypatch.setitem(sys.modules, name, value)
    events = [
        SimpleNamespace(payload=SimpleNamespace(raw_reasoning="private_reasoning_must_not_escape")),
        SimpleNamespace(payload=ItemDone(AgentMessage("private_commentary", "commentary"))),
        SimpleNamespace(payload=ItemDone(AgentMessage('{"source":"public","description":"{}"}', "final"))),
        SimpleNamespace(payload=TurnDone(SimpleNamespace(status=SimpleNamespace(value="completed")))),
    ]
    handle = SimpleNamespace(id="turn", stream=lambda: iter(events))
    thread = SimpleNamespace(turn=lambda *args, **kwargs: handle)
    activity = []
    result = codex_sdk_events.run_strategy_turn(thread, "prompt", {}, activity.append)
    assert result["final_response"] == '{"source":"public","description":"{}"}'
    assert all(item == {"stage": "model_active"} for item in activity)
    assert "private" not in str(activity) and "private" not in str(result)


def test_continuation_enforces_owner_and_preserves_fixed_conditions(monkeypatch):
    principal = CodexPrincipal("alice")
    request = {"requirement": "trend", "start_date": "20250102", "end_date": "20250331", "iterations": 3}
    calls = []
    monkeypatch.setattr(conversations, "get_run", lambda task, *, principal: {"request": request})
    monkeypatch.setattr(
        conversations, "start_run", lambda data, **kwargs: calls.append((data, kwargs)) or {"task_id": "next"}
    )
    conversations.continue_conversation("prior", {"message": "use momentum"}, principal=principal)
    data, kwargs = calls[0]
    assert data["start_date"] == request["start_date"] and data["end_date"] == request["end_date"]
    assert kwargs == {"principal": principal, "resume_from": "prior"}
    with pytest.raises(codex_service.CodexRequestError):
        conversations.continue_conversation("prior", {"message": "idea", "thread_id": "private"}, principal=principal)
