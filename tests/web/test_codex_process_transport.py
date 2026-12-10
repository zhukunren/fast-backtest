from __future__ import annotations

import queue
import threading
from io import BytesIO
from types import SimpleNamespace

import psutil
import pytest

from web.domains.codex.execution import process_transport as codex_process_transport
from web.domains.codex.execution import project_process as codex_project_process
from web.domains.codex.execution import sdk_process as codex_sdk_process
from web.domains.codex.execution.process_resources import worker_tree_rss
from web.domains.codex.sessions.run_state import Cancelled


@pytest.fixture(params=[codex_sdk_process, codex_project_process], ids=["native", "project"])
def sdk_bridge(request):
    module = request.param
    bridge = module.CodexBridge.__new__(module.CodexBridge)
    return module, bridge


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        ("send", BrokenPipeError),
        ("timeout", TimeoutError),
        ("identity", RuntimeError),
        ("result", RuntimeError),
        ("cancel", Cancelled),
    ],
)
def test_sdk_transport_closes_process_on_send_or_response_failure(sdk_bridge, monkeypatch, failure, error):
    module, bridge = sdk_bridge
    bridge.lock = threading.Lock()
    bridge.responses = queue.Queue()
    bridge.process = SimpleNamespace(pid=1, poll=lambda: None)
    closed = []
    bridge.close = lambda: closed.append(True)
    monkeypatch.setattr(module, "uuid4", lambda: SimpleNamespace(hex="request"))
    monkeypatch.setattr(codex_process_transport, "worker_tree_rss", lambda process: 0)

    def send(payload):
        if failure == "send":
            raise BrokenPipeError("pipe closed")

    def checkpoint():
        if failure == "cancel":
            raise Cancelled("cancelled")

    bridge._send = send
    if failure == "identity":
        bridge.responses.put({"id": "foreign", "ok": True, "result": {}})
    if failure == "result":
        bridge.responses.put({"id": "request", "ok": True, "result": []})
    with pytest.raises(error):
        bridge.call("generate", timeout=0 if failure == "timeout" else 1, checkpoint=checkpoint)
    assert closed == [True]


@pytest.mark.parametrize("response", [b"[]\n", b"not JSON\n", b"1234567890\n"])
def test_sdk_transport_reports_malformed_and_oversized_responses(sdk_bridge, monkeypatch, response):
    _, bridge = sdk_bridge
    bridge._closed = False
    bridge.responses = queue.Queue(maxsize=4)
    bridge.process = SimpleNamespace(stdout=BytesIO(response))
    monkeypatch.setattr(codex_process_transport, "MAX_RESPONSE_BYTES", 10)
    bridge._read()
    assert "transport_error" in bridge.responses.get_nowait()


def test_worker_memory_monitor_accepts_exit_and_keeps_live_memory_protection(monkeypatch):
    def vanished(pid):
        raise psutil.NoSuchProcess(pid)

    monkeypatch.setattr(psutil, "Process", vanished)
    assert worker_tree_rss(SimpleNamespace(pid=1, poll=lambda: 0)) is None
    with pytest.raises(RuntimeError, match="memory monitoring"):
        worker_tree_rss(SimpleNamespace(pid=1, poll=lambda: None))


def test_native_closes_the_worker_when_sending_interrupt_also_fails():
    bridge = codex_sdk_process.CodexBridge.__new__(codex_sdk_process.CodexBridge)
    bridge.lock = threading.Lock()
    closed = []
    bridge.close = lambda: closed.append(True)

    def send(payload):
        if payload["op"] == "interrupt":
            raise RuntimeError("SDK request pipe unavailable")
        raise BrokenPipeError("original send failed")

    bridge._send = send
    with pytest.raises(BrokenPipeError, match="original send failed"):
        bridge.call("generate")
    assert closed == [True]


def test_project_closes_worker_and_pipes_when_stopping_unit_fails(monkeypatch):
    from web.domains.codex.execution import agent_runtime as codex_agent_runtime

    bridge = codex_project_process.CodexBridge()
    bridge.external_unit = "task.service"
    events = []

    def stop_unit(unit):
        assert unit == bridge.external_unit
        events.append("unit")
        raise TimeoutError("systemd stop timed out")

    def close_stdin():
        events.append("stdin")
        raise BrokenPipeError("worker pipe closed")

    bridge.process = SimpleNamespace(
        poll=lambda: None,
        stdin=SimpleNamespace(close=close_stdin),
        stdout=SimpleNamespace(close=lambda: events.append("stdout")),
    )
    monkeypatch.setattr(codex_agent_runtime, "stop_unit", stop_unit)
    monkeypatch.setattr(codex_process_transport, "terminate_worker_tree", lambda process: events.append("process"))

    with pytest.raises(TimeoutError, match="systemd stop timed out"):
        bridge.close()
    bridge.close()
    assert events == ["unit", "process", "stdin", "stdout"]
