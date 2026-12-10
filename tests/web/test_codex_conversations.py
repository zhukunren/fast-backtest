from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import psutil
import pytest

import web.domains.codex.service as service
import web.domains.codex.sessions.conversations as conversations
from web.tasks.progress import TaskOwnershipError

TASK = "codex-" + "a" * 32


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    memory = psutil.virtual_memory()._replace(available=10 * 1024**3)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: memory)
    monkeypatch.setattr(service.runs, "paths", lambda task_id: (tmp_path / "source.py", tmp_path / "run"))
    monkeypatch.setattr(
        conversations,
        "account_operation",
        lambda op: {"authenticated": True, "models": [{"id": "gpt-6-luna", "default": True}, {"id": "other"}]},
    )
    calls = []

    class Thread:
        def __init__(self, target, args, **kwargs):
            calls.append((target, args))

        def start(self):
            pass

    monkeypatch.setattr(conversations, "threading", SimpleNamespace(Thread=Thread))
    return calls


def test_dialogue_streams_real_response_and_rebuilds_context(isolated):
    conversation = conversations.create_conversation()
    cid = conversation["id"]
    pending = conversations.send_message(cid, {"text": "如何做动量策略？", "model": "other"})
    assert pending["messages"][0]["text"] == "如何做动量策略？"
    assert pending["messages"][1]["status"] == "streaming"
    assert pending["active_chat"]
    target, args = isolated.pop()
    seen = {}

    class Bridge:
        def call(self, op, **kwargs):
            seen.update(kwargs)
            assert op == "chat"
            kwargs["checkpoint"]()
            kwargs["on_event"]({"kind": "reply", "text": "先看趋势"})
            live = conversations.get_conversation(cid)
            assert live["messages"][-1]["text"] == "先看趋势"
            assert live["messages"][-1]["status"] == "streaming"
            return {"response": "先看趋势，再加入成交量过滤。"}

        def close(self):
            seen["closed"] = True

    target(*args, bridge_factory=Bridge)
    saved = conversations.get_conversation(cid)
    assert saved["messages"][-1]["text"] == "先看趋势，再加入成交量过滤。"
    assert saved["messages"][-1]["status"] == "complete"
    assert not saved.get("active_chat") and seen["closed"]
    assert seen["model"] == "other"
    conversations.send_message(cid, {"text": "具体如何过滤？"})
    _, args2 = isolated.pop()
    assert "先看趋势，再加入成交量过滤。" in args2[-1]
    assert args2[2] == "gpt-6-luna"
    args2[0].cancel()
    assert conversations.get_conversation(cid)["messages"][-1]["status"] == "error"


def test_chat_uses_shared_exclusion_and_rejects_overlapping_turns(isolated):
    cid = conversations.create_conversation()["id"]
    conversations.send_message(cid, {"text": "first"})
    with pytest.raises(service.CodexRequestError, match="等待本轮"):
        conversations.send_message(cid, {"text": "second"})
    assert service.runs.run_state(TASK).start_task(total=1, task_id=TASK) is None
    _, args = isolated.pop()
    args[0].cancel()
    assert not conversations.get_conversation(cid).get("active_chat")
    conversations.send_message(cid, {"text": "second"})
    _, args = isolated.pop()
    args[0].cancel()


def test_cancel_retains_partial_reply_and_closes_sdk(isolated):
    cid = conversations.create_conversation()["id"]
    conversations.send_message(cid, {"text": "question"})
    target, args = isolated.pop()
    closed = []

    class Bridge:
        def call(self, op, **kwargs):
            kwargs["on_event"]({"kind": "reply", "text": "partial answer"})
            conversations.cancel_reply(cid)
            conversations.cancel_reply(cid)
            kwargs["checkpoint"]()
            pytest.fail("cancellation ignored")

        def close(self):
            closed.append(True)

    target(*args, bridge_factory=Bridge)
    saved = conversations.get_conversation(cid)
    assert saved["messages"][-1]["text"] == "partial answer"
    assert saved["messages"][-1]["error"] == "回复已停止"
    assert not saved.get("active_chat") and closed


def test_concurrent_guidance_is_atomic_and_does_not_change_conditions(isolated):
    request = {
        "requirement": "momentum",
        "portfolio_engine": "slot_broker",
        "start_date": "20240101",
        "min_return": 1.0,
    }
    state = service.runs.run_state(TASK)
    lease = state.start_task(total=2, task_id=TASK)
    lease.update_metadata(request=request, status="generating")
    cid = conversations.create_conversation()["id"]
    conversations.bind_run(cid, TASK, request)
    before = copy.deepcopy(service.get_run(TASK)["request"])
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(lambda i: conversations.send_message(cid, {"text": f"追加策略要求 {i}"}), range(8)))
    saved = conversations.get_conversation(cid)
    assert len([m for m in saved["messages"] if m["status"] == "guidance"]) == 8
    prompt = conversations.generation_context(cid, TASK)
    assert all(f"追加策略要求 {i}" in prompt for i in range(8))
    assert len([m for m in conversations.get_conversation(cid)["messages"] if m["status"] == "applied"]) == 8
    assert service.get_run(TASK)["request"] == before
    assert "不得修改本任务的固定回测条件" in prompt
    lease.finish()


def test_chat_includes_actual_results_without_modifying_run(isolated):
    lease = service.runs.run_state(TASK).start_task(total=1, task_id=TASK)
    lease.update_metadata(
        request={"requirement": "strategy"},
        status="unmet",
        results=[{"valid": True, "qualified": False, "metrics": {"cum_return": -0.2}}],
    )
    lease.finish()
    before = copy.deepcopy(service.get_run(TASK))
    cid = conversations.create_conversation({"task_id": TASK})["id"]
    conversations.send_message(cid, {"text": "为什么收益不好？"})
    _, args = isolated.pop()
    assert '"qualified": false' in args[-1] and '"cum_return": -0.2' in args[-1]
    assert service.get_run(TASK)["request"] == before["request"]
    args[0].cancel()


@pytest.mark.parametrize(
    "data",
    [
        None,
        {},
        {"text": ""},
        {"text": " "},
        {"text": "x" * 12001},
        {"text": "x", "cwd": "/tmp"},
        {"text": "x", "model": "unknown"},
        {"text": "x", "model": 1},
    ],
)
def test_invalid_messages_create_no_jobs_or_messages(isolated, data):
    cid = conversations.create_conversation()["id"]
    with pytest.raises(service.CodexRequestError):
        conversations.send_message(cid, data)
    assert conversations.get_conversation(cid)["messages"] == []
    assert isolated == []


def test_bound_refuses_new_turn_without_erasing_history(isolated):
    cid = conversations.create_conversation()["id"]
    conversations._mutate(
        cid,
        lambda p: p["messages"].extend(
            [{"id": str(i), "role": "user", "text": "x", "status": "complete"} for i in range(99)]
        ),
    )
    with pytest.raises(service.CodexRequestError, match="长度上限"):
        conversations.send_message(cid, {"text": "last"})
    assert len(conversations.get_conversation(cid)["messages"]) == 99
    assert not isolated


def test_stale_chat_owner_cannot_publish(isolated):
    cid = conversations.create_conversation()["id"]
    conversations.send_message(cid, {"text": "question"})
    _, args = isolated.pop()
    lease = args[0]
    lease.cancel()
    with pytest.raises(TaskOwnershipError):
        conversations._mutate(cid, lambda p: p["messages"][-1].update(text="stale"), lease=lease)
    assert conversations.get_conversation(cid)["messages"][-1]["text"] == ""


def test_sdk_failure_is_visible_and_does_not_invent_reply(isolated):
    cid = conversations.create_conversation()["id"]
    conversations.send_message(cid, {"text": "question"})
    target, args = isolated.pop()

    class Bridge:
        def call(self, *args, **kwargs):
            raise RuntimeError("provider unavailable")

        def close(self):
            pass

    target(*args, bridge_factory=Bridge)
    saved = conversations.get_conversation(cid)
    assert saved["messages"][-1]["text"] == ""
    assert saved["messages"][-1]["error"] == "provider unavailable"
    assert not saved.get("active_chat")
