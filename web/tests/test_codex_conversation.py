import sys
from dataclasses import dataclass
from types import ModuleType, SimpleNamespace

import pytest

from web import codex_conversation_service as conversations
from web import codex_sdk_events, codex_service
from web.codex_identity import CodexPrincipal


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
