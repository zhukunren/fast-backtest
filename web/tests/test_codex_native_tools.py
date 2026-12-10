import threading
from types import SimpleNamespace

import pytest

from web.domains.codex.execution.sdk_native import NativeRequests, denied_request
from web.domains.codex.execution.sdk_process import CodexBridge


def native_request(**changes):
    return {
        "threadId": "thread",
        "turnId": "turn",
        "callId": "call",
        "namespace": "strategy_production",
        "tool": "get_contract",
        "arguments": {},
        **changes,
    }


@pytest.fixture
def requests():
    emitted = []
    requests = NativeRequests(emitted.append)
    requests.request_id, requests.thread_id = "request", "thread"
    return requests, emitted


@pytest.mark.parametrize(
    "changes",
    [{"threadId": "foreign"}, {"namespace": "private"}, {"tool": "shell"}, {"arguments": []}, {"turnId": "other"}],
)
def test_native_calls_require_thread_turn_namespace_and_tool_ownership(requests, changes):
    requests, emitted = requests
    requests.turn_id = "turn"
    with pytest.raises(ValueError):
        requests.handler("item/tool/call", native_request(**changes))
    assert emitted == []


def test_native_result_round_trip_and_duplicate_rejection(requests):
    requests, emitted = requests
    results = []
    thread = threading.Thread(target=lambda: results.append(requests.handler("item/tool/call", native_request())))
    thread.start()
    while not emitted and thread.is_alive():
        thread.join(0.01)
    assert emitted
    requests.control({"op": "tool_result", "id": "request", "call_id": "call", "result": {"value": 7}})
    thread.join(2)
    assert not thread.is_alive() and results[0]["success"]
    assert results[0]["contentItems"] == [{"type": "inputText", "text": '{"value": 7}'}]
    with pytest.raises(ValueError):
        requests.handler("item/tool/call", native_request())
    with pytest.raises(ValueError):
        requests.control({"op": "tool_result", "id": "request", "call_id": "foreign", "result": {}})


def test_control_dispatch_does_not_block_tool_reply_reader(requests):
    requests, _emitted = requests
    entered, release = threading.Event(), threading.Event()
    requests.set_handle(SimpleNamespace(id="turn", interrupt=lambda: (entered.set(), release.wait(3))))
    requests.pending = "call"
    requests.control({"op": "interrupt"})
    assert entered.wait(1)
    try:
        requests.control({"op": "tool_result", "id": "request", "call_id": "call", "result": {"ok": True}})
        assert requests.replies.get(timeout=0.5) == {"ok": True}
    finally:
        release.set()


def test_permissions_default_to_denial():
    assert denied_request("item/commandExecution/requestApproval") == {"decision": "decline"}
    assert denied_request("item/fileChange/requestApproval") == {"decision": "decline"}
    assert denied_request("item/permissions/requestApproval")["permissions"] == {}
    with pytest.raises(RuntimeError):
        denied_request("unknown/approval")


def test_steering_received_before_turn_handle_is_retained(requests):
    requests, _emitted = requests
    accepted = threading.Event()
    messages = []
    requests.control({"op": "steer", "text": "keep the fixed dates"})
    assert not accepted.is_set()
    requests.set_handle(SimpleNamespace(id="turn", steer=lambda text: (messages.append(text), accepted.set())))
    assert accepted.wait(1)
    assert messages == ["keep the fixed dates"]


def test_parent_bridge_requires_explicit_tool_and_session_callbacks():
    bridge = CodexBridge.__new__(CodexBridge)
    sent = []
    bridge._send = sent.append
    response = {"tool_request": {"call_id": "call", "name": "get_job", "arguments": {"job_id": "owned"}}}
    with pytest.raises(RuntimeError):
        bridge._event(response, "request", None, None, None)
    assert bridge._event(response, "request", None, lambda name, args: {"status": "running"}, None)
    assert sent == [{"op": "tool_result", "id": "request", "call_id": "call", "result": {"status": "running"}}]
    with pytest.raises(RuntimeError):
        bridge._event({"session": {"thread_id": "t", "secret": "private"}}, "request", None, None, lambda value: None)


def test_dead_windows_pipe_does_not_prevent_remaining_cleanup():
    bridge = CodexBridge.__new__(CodexBridge)
    bridge._closed = False
    closed = []

    def broken_close():
        raise OSError("closed pipe")

    bridge.process = SimpleNamespace(
        poll=lambda: 0,
        stdin=SimpleNamespace(close=broken_close),
        stdout=SimpleNamespace(close=lambda: closed.append("stdout")),
    )
    bridge._workspace = SimpleNamespace(cleanup=lambda: closed.append("workspace"))
    bridge.close()
    assert closed == ["stdout", "workspace"]


@pytest.mark.parametrize(
    "message", [{"op": "steer", "text": ""}, {"op": "steer", "text": 1}, {"op": "steer", "text": "x" * 12001}]
)
def test_native_steering_is_bounded_before_dispatch(requests, message):
    requests, emitted = requests
    with pytest.raises(ValueError):
        requests.control(message)
    assert emitted == []


def test_native_tool_result_limit_clears_pending_call(requests):
    requests, _emitted = requests
    requests.replies.put({"value": "x" * (1024**2 + 1)})
    with pytest.raises(ValueError, match="limit"):
        requests.handler("item/tool/call", native_request())
    assert requests.pending is None
    requests.turn_id = "original"
    with pytest.raises(RuntimeError, match="identity"):
        requests.set_handle(SimpleNamespace(id="other"))


@pytest.mark.parametrize(
    "mode", ["ok", "exit", "memory", "timeout", "cancel", "missing", "oversize", "schema", "pipe", "launch"]
)
def test_experiment_process_always_cleans_up_and_validates_worker_output(monkeypatch, tmp_path, mode):
    import io

    from web.domains.codex.execution import isolation_lifecycle as codex_isolation_lifecycle
    from web.domains.codex.execution import worker_process as codex_worker_process

    events = []
    metadata = {}
    name = "jshs-strategy-" + "a" * 32
    lease = SimpleNamespace(update_metadata=lambda **values: metadata.update(values))
    process = SimpleNamespace(stdin=None if mode == "pipe" else io.BytesIO(), returncode=1 if mode == "exit" else 0)
    polls = iter([None, 0])
    process.poll = lambda: next(polls, 0)
    result = tmp_path / "experiment.json"
    if mode != "missing":
        result.write_bytes(
            b"x" * (128 * 1024 + 1) if mode == "oversize" else b"[]" if mode == "schema" else b'{"value":6}'
        )

    def launch(*args, **kwargs):
        assert kwargs["text"] is False
        assert metadata["active_sandbox_names"] == [name]
        if mode == "launch":
            raise OSError("launch failed")
        return process

    def checkpoint():
        if mode == "cancel":
            raise InterruptedError("cancelled")

    def cleanup(_docker, container):
        assert container == name
        events.append("cleaned")
        return True

    monkeypatch.setattr(codex_worker_process.subprocess, "Popen", launch)
    monkeypatch.setattr(codex_worker_process, "worker_tree_rss", lambda _: 1025 if mode == "memory" else 512)
    monkeypatch.setattr(codex_worker_process, "terminate_worker_tree", lambda _: events.append("terminated"))
    monkeypatch.setattr(codex_isolation_lifecycle, "remove_owned_container", cleanup)
    monkeypatch.setattr(codex_worker_process.time, "sleep", lambda _: None)
    ticks = iter([0.0, 99.0 if mode == "timeout" else 1.0])
    monkeypatch.setattr(codex_worker_process.time, "monotonic", lambda: next(ticks, 1.0))

    def execute():
        return codex_worker_process.run_experiment_process(
            tmp_path,
            {"experiment": {}, "isolated": {"container_name": name}},
            SimpleNamespace(timeout_sec=1, memory_bytes=1024),
            lease,
            checkpoint=checkpoint,
        )

    errors = {
        "exit": RuntimeError,
        "memory": MemoryError,
        "timeout": TimeoutError,
        "cancel": InterruptedError,
        "missing": FileNotFoundError,
        "oversize": ValueError,
        "schema": ValueError,
        "pipe": RuntimeError,
        "launch": OSError,
    }
    if mode == "ok":
        assert execute() == {"value": 6}
    else:
        with pytest.raises(errors[mode]):
            execute()
    assert events == (["cleaned"] if mode == "launch" else ["terminated", "cleaned"])
    assert metadata["isolation_cleanup_pending"] is False
    if process.stdin is not None and mode != "launch":
        assert process.stdin.closed


@pytest.fixture
def bridge_peer(monkeypatch, tmp_path):
    """Real pipes and child cleanup, using a fixed peer instead of a model SDK."""
    import sys

    from web.domains.codex.execution import process_transport as transport

    monkeypatch.setenv("WEB_CODEX_PYTHON", sys.executable)
    monkeypatch.setenv("WEB_CODEX_HOME", str(tmp_path / "account"))
    monkeypatch.setenv("JSHS_TMP_ROOT", str(tmp_path / "workspace"))
    monkeypatch.setenv("OPENAI_API_KEY", "unit-secret-never-forwarded")
    original = transport.subprocess.Popen
    script = """import json,sys
def emit(value):
    print(json.dumps(value), flush=True)
json.loads(sys.stdin.buffer.readline())
for line in sys.stdin.buffer:
    command = json.loads(line)
    op = command['op']
    if op in ('interrupt','silent'):
        continue
    identity = command['id']
    if op == 'bad_json':
        print('invalid-json', flush=True)
    elif op == 'large_response':
        print('x' * (4 * 1024**2 + 1), flush=True)
    elif op == 'wrong_id':
        emit({'id':'foreign','ok':True,'result':{}})
    elif op == 'bad_result':
        emit({'id':identity,'ok':True,'result':[]})
    elif op == 'failed':
        emit({'id':identity,'ok':False,'error':'peer failed'})
    else:
        emit({'control':{'sequence':1,'status':'accepted'}})
        emit({'id':identity,'activity':{'stage':'model_active'}})
        emit({'id':identity,'session':{'thread_id':'owned'}})
        emit({'id':identity,'tool_request':{'call_id':'call','name':'get_job','arguments':{'job_id':'owned'}}})
        answer = json.loads(sys.stdin.buffer.readline())
        emit({'id':identity,'ok':True,'result':answer['result']})
"""

    def launch(args, **kwargs):
        assert "-I" in args and "from web.domains.codex.execution.sdk_native import main" in args[-1]
        assert "OPENAI_API_KEY" not in kwargs["env"]
        return original([sys.executable, "-u", "-I", "-c", script], **kwargs)

    monkeypatch.setattr(transport, "subprocess", SimpleNamespace(**{**vars(transport.subprocess), "Popen": launch}))
    bridge = CodexBridge(native_tools=True)
    yield bridge
    bridge.close()


def test_sdk_bridge_real_pipes_dispatch_events_tools_and_controls(bridge_peer):
    from pathlib import Path

    activity, sessions, controls = [], [], []
    result = bridge_peer.call(
        "echo",
        timeout=5,
        on_activity=activity.append,
        on_session=sessions.append,
        on_tool=lambda name, args: {"tool": name, "job": args["job_id"]},
    )
    assert result == {"tool": "get_job", "job": "owned"}
    assert activity == [{"stage": "model_active"}] and sessions == [{"thread_id": "owned"}]
    bridge_peer.drain_controls(controls.append)
    assert controls == [{"sequence": 1, "status": "accepted"}]
    workspace = Path(bridge_peer._workspace.name)
    bridge_peer.close()
    assert bridge_peer.process.poll() is not None and not workspace.exists()


@pytest.mark.parametrize("op", ["bad_json", "large_response", "wrong_id", "bad_result", "failed", "silent"])
def test_sdk_transport_faults_stop_the_real_owned_child(bridge_peer, op):
    with pytest.raises(TimeoutError if op == "silent" else RuntimeError):
        bridge_peer.call(op, timeout=0.4 if op == "silent" else 5)
    assert bridge_peer._closed and bridge_peer.process.poll() is not None


def test_sdk_request_size_and_control_ack_schema_are_bounded(bridge_peer):
    with pytest.raises(ValueError, match="request exceeds"):
        bridge_peer._send({"value": "x" * (4 * 1024**2)})
    for malformed in (
        [],
        {"sequence": 1},
        {"sequence": True, "status": "accepted"},
        {"sequence": 1, "status": "unknown"},
    ):
        bridge_peer.control_responses.put(malformed)
        with pytest.raises(RuntimeError, match="acknowledgement"):
            bridge_peer.drain_controls(lambda _: None)
