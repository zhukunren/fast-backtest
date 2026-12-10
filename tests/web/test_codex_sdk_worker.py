from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest

import web.domains.codex.execution.project_worker as worker


def run_worker(monkeypatch, tmp_path, capsys, account_type, selected_model=None, *, op="generate", thread_id=None):
    captured = {}

    class FakeCodex:
        def __init__(self, config):
            captured["config"] = config
            self._client = SimpleNamespace(
                _runtime_version="0.162.1",
                request=lambda *args, **kwargs: SimpleNamespace(
                    config=SimpleNamespace(model="gpt-6-luna", model_provider="custom", model_reasoning_effort="xhigh")
                ),
            )

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def account(self):
            root = SimpleNamespace(type=account_type, secret="private")
            return SimpleNamespace(account=SimpleNamespace(root=root) if account_type else None)

        def models(self):
            captured["models_read"] = True
            return SimpleNamespace(
                data=[
                    SimpleNamespace(model=name, display_name=name, is_default=name == "gpt-6-sol")
                    for name in ("gpt-6-luna", "gpt-6-sol")
                ]
            )

        def thread_resume(self, thread_id, **kwargs):
            captured["resumed_id"] = thread_id
            return self.thread_start(**kwargs)

        def thread_start(self, **kwargs):
            captured["thread"] = kwargs

            def stream():
                yield SimpleNamespace(
                    method="item/reasoning/textDelta", payload=SimpleNamespace(delta="private reasoning")
                )
                yield SimpleNamespace(
                    method="item/reasoning/summaryTextDelta",
                    payload=SimpleNamespace(item_id="summary", summary_index=0, delta="Public strategy summary"),
                )
                yield SimpleNamespace(method="item/agentMessage/delta", payload=SimpleNamespace(delta='{"source":'))
                yield SimpleNamespace(
                    method="item/completed",
                    payload=SimpleNamespace(
                        item=SimpleNamespace(
                            root=SimpleNamespace(
                                type="agentMessage",
                                phase=SimpleNamespace(value="final_answer"),
                                id="message",
                                text='{"source":"example"}',
                            )
                        )
                    ),
                )
                yield SimpleNamespace(
                    method="turn/completed",
                    payload=SimpleNamespace(turn=SimpleNamespace(status=SimpleNamespace(value="completed"))),
                )

            def turn(*args, **kwargs):
                captured["turn_options"] = kwargs
                return SimpleNamespace(id="turn", stream=stream)

            return SimpleNamespace(id="thread", turn=turn)

    monkeypatch.setitem(
        sys.modules,
        "openai_codex",
        SimpleNamespace(
            Codex=FakeCodex,
            CodexConfig=lambda **kwargs: SimpleNamespace(**kwargs),
            ApprovalMode=SimpleNamespace(deny_all="deny_all"),
            Sandbox=SimpleNamespace(read_only="read_only", workspace_write="workspace_write"),
        ),
    )

    monkeypatch.setitem(sys.modules, "openai_codex.generated.v2_all", SimpleNamespace(ConfigReadResponse=object))

    def read_commands(commands):
        commands.put({"home": str(tmp_path / "host_home"), "workspace": str(tmp_path), "model": "gpt-6-luna"})
        commands.put({"op": "status", "id": "status"})
        if selected_model is not None:
            commands.put(
                {
                    "op": op,
                    "id": "generate",
                    "model": selected_model,
                    "prompt": "test",
                    "schema": {},
                    "workspace": str(tmp_path),
                    "thread_id": thread_id,
                }
            )
        commands.put({"op": "shutdown"})

    monkeypatch.setattr(worker, "read_commands", read_commands)
    worker.main()
    responses = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    return responses, captured


@pytest.mark.parametrize(
    "account_type,authenticated", [("apiKey", True), ("chatgpt", True), (None, False), ("unknown", False)]
)
def test_status_accepts_supported_auth_without_disclosing_credentials(
    monkeypatch, tmp_path, capsys, account_type, authenticated
):
    responses, captured = run_worker(monkeypatch, tmp_path, capsys, account_type)
    status = responses[0]["result"]
    assert status["authenticated"] is authenticated
    assert "private" not in json.dumps(responses)
    if authenticated:
        assert [model["id"] for model in status["models"] if model["default"]] == ["gpt-6-luna"]
    else:
        assert status["models"] == []
        assert "models_read" not in captured


@pytest.mark.parametrize("selected_model,actual_model", [("", "gpt-6-luna"), ("gpt-6-sol", "gpt-6-sol")])
def test_generation_uses_selected_or_server_default_model_with_host_configuration(
    monkeypatch, tmp_path, capsys, selected_model, actual_model
):
    responses, captured = run_worker(monkeypatch, tmp_path, capsys, "apiKey", selected_model)
    assert responses[-1]["ok"] is True
    assert responses[-1]["result"]["response"] == {"source": "example"}
    events = [response["event"] for response in responses if "event" in response]
    assert any(event.get("text") == "Public strategy summary" for event in events)
    assert any(event.get("characters") == len('{"source":') for event in events)
    assert "private reasoning" not in json.dumps(responses)
    assert captured["thread"]["model"] == actual_model
    assert captured["thread"]["sandbox"] == "read_only"
    assert captured["thread"]["approval_mode"] == "deny_all"
    assert captured["config"].env["CODEX_HOME"] == str(tmp_path / "host_home")
    assert not any(item.startswith("model_provider=") for item in captured["config"].config_overrides)


def test_stream_coalesces_large_bursts_and_rejects_incomplete_turn():
    updates = []

    def stream():
        for _ in range(1000):
            yield SimpleNamespace(
                method="item/reasoning/summaryTextDelta",
                payload=SimpleNamespace(item_id="item", summary_index=0, delta="s" * 100),
            )

    thread = SimpleNamespace(id="thread", turn=lambda *args, **kwargs: SimpleNamespace(id="turn", stream=stream))
    with pytest.raises(RuntimeError, match="did not complete"):
        worker.stream_generation(thread, {"prompt": "test", "schema": {}}, updates.append)
    assert len(updates) <= 4
    assert len(updates[-1]["text"]) == 2000


@pytest.mark.parametrize("source", ["turn", "notification", "ended_stream"])
def test_failed_turn_preserves_public_provider_error(source):
    message = "The 'gpt-5.6-sol' model is not supported when using Codex with a ChatGPT account."
    error = SimpleNamespace(
        message=json.dumps({"error": {"code": "model_not_found", "message": message}}),
        additional_details="request-id: example",
    )
    closed = []

    def stream():
        try:
            if source != "turn":
                yield SimpleNamespace(method="error", payload=SimpleNamespace(error=error, will_retry=False))
            if source != "ended_stream":
                yield SimpleNamespace(
                    method="turn/completed",
                    payload=SimpleNamespace(
                        turn=SimpleNamespace(
                            status=SimpleNamespace(value="failed"), error=error if source == "turn" else None
                        )
                    ),
                )
        finally:
            closed.append(True)

    thread = SimpleNamespace(id="thread", turn=lambda *args, **kwargs: SimpleNamespace(id="turn", stream=stream))
    with pytest.raises(RuntimeError) as failure:
        worker.stream_generation(thread, {"op": "research", "prompt": "test"}, lambda event: None)
    assert message in str(failure.value)
    assert "model_not_found" in str(failure.value)
    assert "request-id: example" in str(failure.value)
    assert closed == [True]


def test_retried_error_does_not_fail_successful_turn_or_replace_interruption():
    def stream(status):
        yield SimpleNamespace(
            method="error", payload=SimpleNamespace(error=SimpleNamespace(message="temporary failure"), will_retry=True)
        )
        yield SimpleNamespace(
            method="turn/completed", payload=SimpleNamespace(turn=SimpleNamespace(status=SimpleNamespace(value=status)))
        )

    def thread(status):
        return SimpleNamespace(
            id="thread", turn=lambda *args, **kwargs: SimpleNamespace(id="turn", stream=lambda: stream(status))
        )

    assert worker.stream_generation(thread("completed"), {"op": "research", "prompt": "test"}, lambda event: None)
    with pytest.raises(RuntimeError, match="did not complete \\(interrupted\\)") as failure:
        worker.stream_generation(thread("interrupted"), {"op": "research", "prompt": "test"}, lambda event: None)
    assert "temporary failure" not in str(failure.value)
    assert len(worker.turn_failure_message(None, SimpleNamespace(message="x" * 10000))) <= 1900


def test_chat_stream_returns_plain_reply_without_json_schema_or_private_reasoning():
    updates = []
    arguments = []

    def stream():
        yield SimpleNamespace(method="item/reasoning/textDelta", payload=SimpleNamespace(delta="private chain"))
        yield SimpleNamespace(
            method="item/reasoning/summaryTextDelta",
            payload=SimpleNamespace(item_id="summary", summary_index=0, delta="公开摘要"),
        )
        yield SimpleNamespace(
            method="item/agentMessage/delta", payload=SimpleNamespace(item_id="reply", delta="策略建议：")
        )
        yield SimpleNamespace(
            method="item/agentMessage/delta", payload=SimpleNamespace(item_id="reply", delta="增加成交量过滤。")
        )
        yield SimpleNamespace(
            method="item/completed",
            payload=SimpleNamespace(
                item=SimpleNamespace(
                    root=SimpleNamespace(
                        type="agentMessage",
                        phase=SimpleNamespace(value="final_answer"),
                        id="reply",
                        text="策略建议：增加成交量过滤。",
                    )
                )
            ),
        )
        yield SimpleNamespace(
            method="turn/completed",
            payload=SimpleNamespace(turn=SimpleNamespace(status=SimpleNamespace(value="completed"))),
        )

    def turn(*args, **kwargs):
        arguments.append((args, kwargs))
        return SimpleNamespace(id="turn", stream=stream)

    result = worker.stream_generation(
        SimpleNamespace(id="thread", turn=turn), {"op": "chat", "prompt": "test"}, updates.append
    )
    assert arguments == [(("test",), {})]
    assert result["response"] == "策略建议：增加成交量过滤。"
    assert updates[-1]["kind"] == "reply"
    assert updates[-1]["text"] == result["response"]
    assert "private chain" not in json.dumps(updates)


@pytest.mark.parametrize("thread_id", [None, "persistent-thread"])
def test_research_enables_project_tools_and_persistent_exact_session(monkeypatch, tmp_path, capsys, thread_id):
    responses, captured = run_worker(
        monkeypatch, tmp_path, capsys, "apiKey", "gpt-6-luna", op="research", thread_id=thread_id
    )
    assert responses[-1]["ok"] is True
    assert isinstance(responses[-1]["result"]["response"], str)
    options = captured["thread"]
    assert options["sandbox"] == "workspace_write"
    assert options["cwd"] == str(tmp_path)
    assert options["config"]["features"]["shell_tool"] is True
    assert options["config"]["features"]["apply_patch_freeform"] is True
    assert captured["turn_options"] == {}
    if thread_id:
        assert captured["resumed_id"] == thread_id
        assert "ephemeral" not in options
    else:
        assert options["ephemeral"] is False
    session = next(item["event"] for item in responses if item.get("event", {}).get("kind") == "session")
    assert session["runtime"]["version"] == "0.162.1"
    assert session["runtime"]["reasoning_effort"] == "xhigh"
    assert "private reasoning" not in json.dumps(responses)
