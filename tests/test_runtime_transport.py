from __future__ import annotations

from dataclasses import dataclass, replace
import socket
import struct
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.runtime_host import RuntimeHost
from app.runtime_request import ResourceRequest, RuntimeRequest, _freeze, _portable_identity
from app.runtime_transport import (
    RUNTIME_TRANSPORT_NAME,
    RUNTIME_TRANSPORT_VERSION,
    RuntimeTransportClient,
    RuntimeTransportEndpoint,
    RuntimeTransportIncompatibleError,
    RuntimeTransportMessageTooLargeError,
    RuntimeTransportRemoteError,
    RuntimeTransportServer,
    RuntimeTransportUnavailableError,
    _decode_frame,
    _encode_frame,
)
from app.runtime_transport_protocol import (
    RuntimeTransportAuthenticationError,
    RuntimeTransportProtocolError,
    _invoke_handler,
    _is_loopback_host,
    _json_bytes,
    _receive_exact,
    _require_loopback_host,
    _require_port,
    _require_positive_limit,
)


pytestmark = pytest.mark.integration


def _request(run_id: str, output_root: Path) -> RuntimeRequest:
    return RuntimeRequest(
        run_id=run_id,
        snapshot_lease_identity={"dataset": "transport-test"},
        source_closure={"source": "transport-test"},
        config={"run_id": run_id},
        parameters={"value": run_id},
        output_policy={"kind": "transport-test"},
        output_root=output_root / run_id,
        resource_request=ResourceRequest(),
        compiled_plan={"plan": "transport-test"},
    )


def test_runtime_transport_connect_status_run_and_shutdown(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=64)

    def run_handler(payload, runtime_host):
        request = _request(str(payload["run_id"]), tmp_path)
        return runtime_host.run(
            request,
            runner=lambda resources: {
                "run_id": resources.request.run_id,
                "output_root": str(resources.request.output_root),
                "same_host": resources.host is runtime_host,
            },
        )

    server = RuntimeTransportServer(
        host=host,
        run_handler=run_handler,
        runtime_identity={"source_sha256": "source-v1", "dependencies": "deps-v1"},
    ).start()
    client = RuntimeTransportClient(
        server.endpoint,
        expected_runtime_identity={"source_sha256": "source-v1", "dependencies": "deps-v1"},
    )

    try:
        connected = client.connect()
        assert connected["connected"] is True
        assert connected["protocol_version"] == RUNTIME_TRANSPORT_VERSION
        assert connected["runtime_identity"]["source_sha256"] == "source-v1"

        result = client.run({"run_id": "transport-run-1"})
        assert result["run_id"] == "transport-run-1"
        assert result["same_host"] is True
        assert result["output_root"].endswith("transport-run-1")

        status = client.status()
        assert status["server_id"] == server.endpoint.server_id
        assert status["protocol_version"] == RUNTIME_TRANSPORT_VERSION
        assert status["host"]["completed"] == 1
        assert status["active_requests"] == {}

        shutdown = client.shutdown()
        assert shutdown["accepted"] is True
        assert server.wait_closed(timeout=2.0) is True
        with pytest.raises(RuntimeTransportUnavailableError):
            client.status()
    finally:
        server.stop()


def test_runtime_transport_cancel_reaches_host_and_reports_failure(tmp_path: Path) -> None:
    host = RuntimeHost(memory_budget_bytes=64)
    started = threading.Event()

    def run_handler(payload, runtime_host):
        request = _request(str(payload["run_id"]), tmp_path)

        def runner(resources):
            started.set()
            while not resources.cancellation.is_cancelled:
                time.sleep(0.005)
            resources.check_cancelled()

        return runtime_host.run(request, runner=runner)

    server = RuntimeTransportServer(host=host, run_handler=run_handler).start()
    client = RuntimeTransportClient(server.endpoint)
    error: list[BaseException] = []

    def submit() -> None:
        try:
            client.run({"run_id": "transport-cancel"})
        except BaseException as exc:  # the assertion below checks the exact transport error
            error.append(exc)

    thread = threading.Thread(target=submit)
    thread.start()
    try:
        assert started.wait(timeout=2.0) is True
        cancelled = client.cancel("transport-cancel")
        assert cancelled == {"accepted": True, "run_id": "transport-cancel"}
        thread.join(timeout=2.0)
        assert not thread.is_alive()
        assert len(error) == 1
        assert isinstance(error[0], RuntimeTransportRemoteError)
        assert error[0].code == "cancelled"
        assert client.status()["host"]["cancelled"] == 1
    finally:
        server.stop()


def test_runtime_transport_rejects_auth_version_and_identity_mismatch() -> None:
    server = RuntimeTransportServer(
        host=RuntimeHost(memory_budget_bytes=64),
        run_handler=lambda _payload, _host: {"ok": True},
        runtime_identity={"source_sha256": "source-v1"},
    ).start()
    try:
        bad_token = RuntimeTransportClient(replace(server.endpoint, token="wrong-token"))
        with pytest.raises(RuntimeTransportRemoteError) as auth_error:
            bad_token.status()
        assert auth_error.value.code == "authentication_failed"

        mismatched = RuntimeTransportClient(
            server.endpoint,
            expected_runtime_identity={"source_sha256": "source-v2"},
        )
        with pytest.raises(RuntimeTransportIncompatibleError):
            mismatched.connect()

        raw_message = {
            "protocol": RUNTIME_TRANSPORT_NAME,
            "protocol_version": RUNTIME_TRANSPORT_VERSION + 1,
            "token": server.endpoint.token,
            "request_id": "bad-version",
            "action": "status",
            "payload": {},
        }
        with socket.create_connection((server.endpoint.host, server.endpoint.port), timeout=2.0) as connection:
            connection.sendall(_encode_frame(raw_message))
            response = _decode_frame(connection)
        assert response["ok"] is False
        assert response["error"]["code"] == "incompatible_runtime"
    finally:
        server.stop()


def test_runtime_transport_enforces_frame_and_run_payload_limits() -> None:
    with pytest.raises(RuntimeTransportMessageTooLargeError):
        _encode_frame({"value": "x" * 128}, max_message_bytes=32)

    server = RuntimeTransportServer(
        host=RuntimeHost(memory_budget_bytes=64),
        run_handler=lambda _payload, _host: {"ok": True},
        max_message_bytes=4096,
        max_run_payload_bytes=64,
    ).start()
    client = RuntimeTransportClient(server.endpoint, max_message_bytes=4096)
    try:
        with pytest.raises(RuntimeTransportRemoteError) as payload_error:
            client.run({"run_id": "too-large", "value": "x" * 128})
        assert payload_error.value.code == "run_payload_too_large"
    finally:
        server.stop()


def test_runtime_transport_handler_errors_are_not_success(tmp_path: Path) -> None:
    def fail_handler(_payload, _host):
        raise ValueError("handler boom")

    server = RuntimeTransportServer(
        host=RuntimeHost(memory_budget_bytes=64),
        run_handler=fail_handler,
    ).start()
    client = RuntimeTransportClient(server.endpoint)
    try:
        with pytest.raises(RuntimeTransportRemoteError) as error:
            client.run({"run_id": "handler-failure"})
        assert error.value.code == "handler_failed"
        assert "handler boom" in str(error.value)
    finally:
        server.stop()


def test_runtime_transport_rejects_non_loopback_endpoint_and_server_exit() -> None:
    with pytest.raises(ValueError, match="loopback"):
        RuntimeTransportEndpoint(
            host="0.0.0.0",
            port=12345,
            token="token",
        )

    server = RuntimeTransportServer(
        host=RuntimeHost(memory_budget_bytes=64),
        run_handler=lambda _payload, _host: {"ok": True},
    ).start()
    client = RuntimeTransportClient(server.endpoint)
    server.stop()
    with pytest.raises(RuntimeTransportUnavailableError):
        client.status()


def test_runtime_transport_protocol_helpers_validate_frames_and_callbacks() -> None:
    assert _is_loopback_host("localhost") is True
    assert _is_loopback_host("127.0.0.1") is True
    assert _is_loopback_host("not-an-ip") is False
    assert _require_loopback_host("localhost") == "localhost"
    with pytest.raises(ValueError, match="loopback"):
        _require_loopback_host("8.8.8.8")
    assert _require_port(0, allow_zero=True) == 0
    with pytest.raises(ValueError, match="port"):
        _require_port(0)
    with pytest.raises(ValueError, match="limit"):
        _require_positive_limit(0, name="limit")
    with pytest.raises(RuntimeTransportProtocolError, match="serializable"):
        _json_bytes({"value": object()})

    observed: list[object] = []
    assert _invoke_handler(lambda: "zero", {"value": 1}, None) == "zero"
    assert _invoke_handler(lambda payload: payload["value"], {"value": 2}, None) == 2
    assert _invoke_handler(lambda payload, host: (payload, host), {"value": 3}, "host") == (
        {"value": 3},
        "host",
    )
    assert _invoke_handler(lambda *args: len(args), {"value": 4}, "host") == 2
    observed.append(RuntimeTransportAuthenticationError("bad").code)
    assert observed == ["authentication_failed"]

    class _Chunked:
        def __init__(self, chunks: list[bytes]) -> None:
            self.chunks = chunks

        def recv(self, _size: int) -> bytes:
            return self.chunks.pop(0) if self.chunks else b""

    payload = _encode_frame({"ok": True})
    frame = _decode_frame(_Chunked([payload[:4], payload[4:]]))
    assert frame == {"ok": True}
    with pytest.raises(RuntimeTransportUnavailableError, match="closed"):
        _receive_exact(_Chunked([b""]), 1)
    with pytest.raises(RuntimeTransportProtocolError, match="empty"):
        _decode_frame(_Chunked([struct.pack(">I", 0)]))
    with pytest.raises(RuntimeTransportProtocolError, match="JSON"):
        _decode_frame(_Chunked([struct.pack(">I", 3), b"bad"]))
    with pytest.raises(RuntimeTransportProtocolError, match="root"):
        body = b"[]"
        _decode_frame(_Chunked([struct.pack(">I", len(body)), body]))


def test_runtime_transport_endpoint_roundtrip_and_protocol_errors() -> None:
    endpoint = RuntimeTransportEndpoint(
        host="127.0.0.1",
        port=12345,
        token="token",
        server_id="server",
    )
    restored = RuntimeTransportEndpoint.from_dict(endpoint.to_dict())
    assert restored == endpoint
    with pytest.raises(RuntimeTransportIncompatibleError):
        RuntimeTransportEndpoint.from_dict({"protocol": "other", "host": "127.0.0.1", "port": 1, "token": "x"})
    with pytest.raises(ValueError, match="protocol_version"):
        RuntimeTransportEndpoint(host="localhost", port=1, token="x", protocol_version=0)


def test_runtime_request_freeze_identity_and_validation_edges(tmp_path: Path) -> None:
    @dataclass(frozen=True)
    class _Identity:
        module_path: str = "tests.identity"
        contract_hash: str = "contract-v1"

    class _ToDict:
        def to_dict(self):
            return {"kind": "portable"}

    frozen = _freeze({"set": {3, 1}, "path": tmp_path, "dataclass": _Identity()})
    assert tuple(frozen["set"]) == (1, 3)
    assert frozen["path"] == tmp_path.resolve()
    with pytest.raises(ValueError, match="duplicate"):
        _freeze({1: "one", "1": "string"})
    cyclic: list[object] = []
    cyclic.append(cyclic)
    assert _portable_identity(cyclic) == ["<cycle>"]
    assert _portable_identity(_ToDict()) == {"kind": "portable"}

    assert ResourceRequest.coerce(None).total_memory_bytes == 0
    assert ResourceRequest.coerce({"memory_bytes": 2, "queue": 1}).queue is True
    with pytest.raises(TypeError, match="resource_request"):
        ResourceRequest.coerce("invalid")  # type: ignore[arg-type]
    for field_name in ("memory_bytes", "scratch_bytes", "cache_bytes"):
        with pytest.raises(ValueError, match=field_name):
            ResourceRequest(**{field_name: -1})
    for field_name in ("cpu_tokens", "workers"):
        with pytest.raises(ValueError, match=field_name):
            ResourceRequest(**{field_name: 0})

    base = {"snapshot_lease_identity": {"dataset": "x"}, "source_closure": {"source": "x"}}
    with pytest.raises(ValueError, match="run_id"):
        RuntimeRequest(run_id="", **base)
    with pytest.raises(ValueError, match="snapshot_lease_identity"):
        RuntimeRequest(source_closure={"source": "x"}, snapshot_lease_identity={})
    with pytest.raises(ValueError, match="snapshot_lease_identity"):
        RuntimeRequest(snapshot_lease_identity=" ", source_closure={"source": "x"})
    with pytest.raises(ValueError, match="source_closure"):
        RuntimeRequest(snapshot_lease_identity={"x": 1}, source_closure={})
    with pytest.raises(TypeError, match="parameters"):
        RuntimeRequest(parameters=[], **base)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="schema_version"):
        RuntimeRequest(schema_version=99, **base)
    with pytest.raises(TypeError, match="runner"):
        RuntimeRequest(runner="bad", **base)  # type: ignore[arg-type]

    cfg = SimpleNamespace(
        panel=SimpleNamespace(
            source="parquet",
            path="panel.parquet",
            pit_snapshot_root="",
            pit_snapshot_id="",
            pit_snapshot_version="",
        ),
        strategy=SimpleNamespace(module="tests.strategy"),
        backtest=SimpleNamespace(start_time="2024-01-01", end_time="2024-01-31"),
        paths=SimpleNamespace(signal_data=str(tmp_path / "signals" / "signals.csv")),
    )
    session_request = RuntimeRequest.for_session(cfg, run_id="session")
    identity = session_request.to_identity_dict()
    assert session_request.request_id == "session"
    assert session_request.snapshot_identity["panel_path"] == "panel.parquet"
    assert identity["resource_request"]["workers"] == 1
    assert session_request.output_root == (tmp_path / "signals").resolve()


__all__ = []
