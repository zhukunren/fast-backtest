"""Fault injection at the Docker transport boundary, separate from real evidence."""

import queue
from types import SimpleNamespace

import numpy as np
import pytest

from strategies.isolation import client
from strategies.isolation.protocol import MessageAssembler, message_frames

IMAGE = "sha256:" + "1" * 64


class Pipe:
    def __init__(self, process, *, readable=False):
        self.process, self.readable = process, readable
        self.closed = False
        self.pending = b""
        self.assembler = MessageAssembler(max_array_bytes=1024**2)

    def write(self, encoded):
        if self.process.mode == "write_error":
            raise OSError("broken pipe")
        self.pending += encoded
        return len(encoded)

    def flush(self):
        for line in self.pending.splitlines(keepends=True):
            request = self.assembler.feed(line)
            if request is not None:
                self.process.reply(request)
        self.pending = b""

    def readline(self, limit):
        return self.process.replies.get(timeout=2)

    def close(self):
        self.closed = True


class Process:
    def __init__(self, mode):
        self.mode, self.returncode = mode, None
        self.replies = queue.Queue()
        self.stdin, self.stdout = Pipe(self), Pipe(self, readable=True)

    def reply(self, request):
        if self.mode == "silent":
            return
        if self.mode == "eof":
            self.replies.put(b"")
            return
        response = {"version": 2, "id": request["id"], "ok": True, "result": {"value": np.array([1, 2])}}
        if self.mode == "identity":
            response["id"] = "foreign"
        elif self.mode == "extra":
            response["path"] = "private"
        elif self.mode == "result":
            response["result"] = []
        elif self.mode == "diagnostic":
            response.update(
                ok=False, diagnostic={"code": "candidate_syntax_error", "line": 3, "column": 2, "secret": "private"}
            )
        elif self.mode == "private_diagnostic":
            response.update(ok=False, diagnostic={"code": "private", "line": -1, "column": True})
        for frame in message_frames(response):
            self.replies.put(frame)

    def poll(self):
        return self.returncode

    def kill(self):
        self.returncode = -9
        self.replies.put(b"")

    def wait(self, timeout):
        return self.returncode


@pytest.fixture
def transport(monkeypatch):
    calls = []
    monkeypatch.setattr(client.shutil, "which", lambda _: "docker")
    monkeypatch.setattr(client.time, "sleep", lambda _: None)

    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout=b"60\n40\n1\n" if command[1] == "exec" else "")

    monkeypatch.setattr(client.subprocess, "run", run)

    def create(mode, checkpoint=None):
        process = Process(mode)
        monkeypatch.setattr(client.subprocess, "Popen", lambda *args, **kwargs: process)
        return client.DockerStrategySession(
            image=IMAGE, limits=client.SandboxLimits(timeout_sec=0.2), checkpoint=checkpoint
        ), process

    return create, calls


def test_transport_reconstructs_readonly_arrays_and_confirms_cleanup(transport):
    create, calls = transport
    session, process = create("ok")
    with session:
        result = session.call("features", rows=2)
        np.testing.assert_array_equal(result["value"], [1, 2])
        assert not result["value"].flags.writeable
        assert session.resource_snapshot() == {"memory_peak_bytes": 60, "memory_current_bytes": 40, "pids_current": 1}
        assert session.transport_metrics["calls"] == 1 and session.transport_metrics["sent_bytes"] > 0
    assert session.cleanup_confirmed and process.stdin.closed and process.stdout.closed
    assert sum(command[1] == "ps" for command in calls) == 3
    with pytest.raises(client.IsolationExecutionError, match="closed"):
        session.call("features")
    session.close()


@pytest.mark.parametrize(
    "mode,code",
    [
        ("identity", "identity_failed"),
        ("extra", "identity_failed"),
        ("result", "result_invalid"),
        ("eof", "protocol_failed"),
        ("write_error", "protocol_failed"),
        ("silent", "timeout"),
        ("diagnostic", "syntax_error"),
        ("private_diagnostic", "execution_failed"),
    ],
)
def test_transport_faults_close_the_session_and_never_pass_private_diagnostics(transport, mode, code):
    create, _calls = transport
    session, process = create(mode)
    with pytest.raises(client.IsolationExecutionError, match=code) as failure:
        session.call("features")
    assert process.returncode == -9 and session.cleanup_confirmed
    assert "private" not in str(failure.value.diagnostic)
    if mode == "diagnostic":
        assert failure.value.diagnostic == {"code": "candidate_syntax_error", "line": 3, "column": 2}


def test_checkpoint_cancellation_and_cleanup_failure_are_not_ignored(transport, monkeypatch):
    create, _calls = transport

    def cancel():
        raise InterruptedError("cancelled")

    session, process = create("silent", cancel)
    with pytest.raises(InterruptedError):
        session.call("features")
    assert process.returncode == -9
    session, _ = create("ok")
    monkeypatch.setattr(client, "remove_owned_container", lambda *args: False)
    with pytest.raises(client.IsolationExecutionError, match="cleanup_unconfirmed"):
        session.close()


def test_unavailable_docker_and_invalid_resource_observation_fail_closed(monkeypatch, transport):
    create, _calls = transport
    remove_owned = client.remove_owned_container
    session, _ = create("ok")
    try:
        monkeypatch.setattr(client.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=b"invalid\n"))
        with pytest.raises(client.IsolationExecutionError, match="resource_observation_failed"):
            session.resource_snapshot()
    finally:
        monkeypatch.setattr(client, "remove_owned_container", lambda *args: True)
        session.close()
    monkeypatch.setattr(client.shutil, "which", lambda _: None)
    with pytest.raises(client.IsolationUnavailable):
        client.DockerStrategySession(image=IMAGE)
    with pytest.raises(ValueError):
        remove_owned("docker", "someone-elses-container")
