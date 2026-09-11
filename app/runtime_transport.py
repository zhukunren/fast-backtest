"""Loopback server and client for the resident runtime transport."""
from __future__ import annotations

from collections.abc import Callable, Mapping
import os
import secrets
import socket
import threading
import uuid
from typing import Any

from .runtime_host import RuntimeHost
from .runtime_transport_protocol import (
    _ACTIONS,
    _TransportRequestHandler,
    _TransportTCPServer,
    _decode_frame,
    _encode_frame,
    _invoke_handler,
    _is_loopback_host,
    _json_bytes,
    _require_loopback_host,
    _require_port,
    _require_positive_limit,
    DEFAULT_MAX_MESSAGE_BYTES,
    DEFAULT_MAX_RUN_PAYLOAD_BYTES,
    DEFAULT_SOCKET_TIMEOUT_SECONDS,
    RUNTIME_TRANSPORT_NAME,
    RUNTIME_TRANSPORT_VERSION,
    RuntimeTransportAuthenticationError,
    RuntimeTransportEndpoint,
    RuntimeTransportError,
    RuntimeTransportIncompatibleError,
    RuntimeTransportMessageTooLargeError,
    RuntimeTransportProtocolError,
    RuntimeTransportRemoteError,
    RuntimeTransportUnavailableError,
)


class RuntimeTransportServer:
    """Threaded loopback server around one resident :class:`RuntimeHost`."""

    def __init__(
        self,
        *,
        host: RuntimeHost | None = None,
        run_handler: Callable[..., Any] | None = None,
        bind_host: str = "127.0.0.1",
        port: int = 0,
        token: str | None = None,
        server_id: str | None = None,
        runtime_identity: Mapping[str, Any] | None = None,
        max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES,
        max_run_payload_bytes: int = DEFAULT_MAX_RUN_PAYLOAD_BYTES,
        socket_timeout_seconds: float = DEFAULT_SOCKET_TIMEOUT_SECONDS,
        close_host_on_stop: bool = True,
    ) -> None:
        self.host = host or RuntimeHost()
        self._close_host_on_stop = bool(close_host_on_stop)
        self.run_handler = run_handler
        if run_handler is not None and not callable(run_handler):
            raise TypeError("run_handler must be callable")
        self.max_message_bytes = _require_positive_limit(
            max_message_bytes,
            name="max_message_bytes",
        )
        self.max_run_payload_bytes = _require_positive_limit(
            max_run_payload_bytes,
            name="max_run_payload_bytes",
        )
        self.socket_timeout_seconds = float(socket_timeout_seconds)
        if self.socket_timeout_seconds <= 0:
            raise ValueError("socket_timeout_seconds must be > 0")
        self.runtime_identity = dict(runtime_identity or {})
        _json_bytes(self.runtime_identity)
        self.server_id = str(server_id or uuid.uuid4().hex)
        self._token = str(token or secrets.token_urlsafe(32))
        if not self._token:
            raise ValueError("transport token is required")
        self._state_lock = threading.RLock()
        self._active_requests: dict[str, str] = {}
        self._closed = False
        self._serve_active = False
        self._serve_thread: threading.Thread | None = None
        self._shutdown_requested = threading.Event()
        bind_host = _require_loopback_host(bind_host, name="bind_host")
        self._server = _TransportTCPServer((bind_host, _require_port(port, allow_zero=True)), _TransportRequestHandler)
        self._server.transport = self  # type: ignore[attr-defined]
        actual_host, actual_port = self._server.server_address[:2]
        self._endpoint = RuntimeTransportEndpoint(
            host=str(actual_host),
            port=int(actual_port),
            token=self._token,
            protocol_version=RUNTIME_TRANSPORT_VERSION,
            server_id=self.server_id,
        )

    @property
    def endpoint(self) -> RuntimeTransportEndpoint:
        return self._endpoint

    @property
    def closed(self) -> bool:
        with self._state_lock:
            return self._closed

    def start(self) -> "RuntimeTransportServer":
        with self._state_lock:
            if self._closed:
                raise RuntimeTransportError("runtime transport server is closed")
            if self._serve_thread is not None and self._serve_thread.is_alive():
                return self
            thread = threading.Thread(
                target=self.serve_forever,
                name=f"resident-runtime-{self.server_id[:8]}",
                daemon=True,
            )
            self._serve_thread = thread
            thread.start()
        return self

    def serve_forever(self) -> None:
        with self._state_lock:
            if self._closed:
                return
            self._serve_active = True
            self._serve_thread = threading.current_thread()
        try:
            self._server.serve_forever(poll_interval=0.05)
        finally:
            with self._state_lock:
                self._serve_active = False

    def wait_closed(self, timeout: float | None = None) -> bool:
        thread = self._serve_thread
        if thread is None or thread is threading.current_thread():
            return self.closed
        thread.join(timeout=timeout)
        return not thread.is_alive()

    def stop(self) -> None:
        with self._state_lock:
            if self._closed:
                return
            self._closed = True
            serve_active = self._serve_active
            serve_thread = self._serve_thread
        if serve_active and serve_thread is not threading.current_thread():
            try:
                self._server.shutdown()
            except Exception:
                pass
        try:
            self._server.server_close()
        finally:
            if self._close_host_on_stop:
                self.host.close()

    close = stop

    def __enter__(self) -> "RuntimeTransportServer":
        return self.start()

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.stop()

    def _error_response(
        self,
        request_id: str,
        exc: RuntimeTransportError,
    ) -> dict[str, object]:
        return {
            "protocol": RUNTIME_TRANSPORT_NAME,
            "protocol_version": RUNTIME_TRANSPORT_VERSION,
            "request_id": request_id,
            "ok": False,
            "error": {
                "code": exc.code,
                "type": type(exc).__name__,
                "message": str(exc),
            },
        }

    def _success_response(self, request_id: str, result: Mapping[str, Any]) -> dict[str, object]:
        response = {
            "protocol": RUNTIME_TRANSPORT_NAME,
            "protocol_version": RUNTIME_TRANSPORT_VERSION,
            "request_id": request_id,
            "ok": True,
            "result": dict(result),
        }
        _json_bytes(response)
        return response

    def _handle_connection(self, connection: socket.socket, peer_host: str) -> None:
        request_id = ""
        message: Mapping[str, Any] = {}
        try:
            if not _is_loopback_host(peer_host):
                raise RuntimeTransportAuthenticationError("transport accepts loopback peers only")
            connection.settimeout(self.socket_timeout_seconds)
            message = _decode_frame(connection, max_message_bytes=self.max_message_bytes)
            request_id = str(message.get("request_id") or "")
            result = self._dispatch(message)
            response = self._success_response(request_id, result)
        except RuntimeTransportError as exc:
            response = self._error_response(request_id, exc)
        except Exception as exc:
            response = self._error_response(
                request_id,
                RuntimeTransportError(
                    f"transport server error: {type(exc).__name__}: {exc}",
                    code="server_error",
                ),
            )
        try:
            connection.sendall(_encode_frame(response, max_message_bytes=self.max_message_bytes))
        except (OSError, RuntimeTransportError):
            return
        if str(message.get("action") or "").strip().casefold() == "shutdown" and response.get("ok"):
            threading.Thread(
                target=self.stop,
                name="resident-runtime-shutdown",
                daemon=True,
            ).start()

    def _validate_request(self, message: Mapping[str, Any]) -> tuple[str, str, Mapping[str, Any]]:
        if str(message.get("protocol") or "") != RUNTIME_TRANSPORT_NAME:
            raise RuntimeTransportIncompatibleError("unsupported runtime transport name")
        try:
            version = int(message.get("protocol_version"))
        except (TypeError, ValueError) as exc:
            raise RuntimeTransportProtocolError("protocol_version is required") from exc
        if version != RUNTIME_TRANSPORT_VERSION:
            raise RuntimeTransportIncompatibleError(
                f"protocol version {version} is unsupported; expected {RUNTIME_TRANSPORT_VERSION}"
            )
        token = str(message.get("token") or "")
        if not secrets.compare_digest(token, self._token):
            raise RuntimeTransportAuthenticationError("invalid runtime transport credential")
        request_id = str(message.get("request_id") or "").strip()
        if not request_id or len(request_id) > 200:
            raise RuntimeTransportProtocolError("request_id must be a non-empty short string")
        action = str(message.get("action") or "").strip().casefold()
        if action not in _ACTIONS:
            raise RuntimeTransportProtocolError(f"unsupported runtime action: {action!r}")
        payload = message.get("payload", {})
        if not isinstance(payload, Mapping):
            raise RuntimeTransportProtocolError("payload must be a JSON object")
        return request_id, action, payload

    def _dispatch(self, message: Mapping[str, Any]) -> Mapping[str, Any]:
        request_id, action, payload = self._validate_request(message)
        if action == "connect":
            return {
                "connected": True,
                "server_id": self.server_id,
                "protocol_version": RUNTIME_TRANSPORT_VERSION,
                "runtime_identity": dict(self.runtime_identity),
            }
        if action == "status":
            with self._state_lock:
                active_requests = dict(self._active_requests)
            return {
                "server_id": self.server_id,
                "pid": os.getpid(),
                "protocol_version": RUNTIME_TRANSPORT_VERSION,
                "runtime_identity": dict(self.runtime_identity),
                "host": self.host.stats(),
                "active_requests": active_requests,
                "shutdown_requested": self._shutdown_requested.is_set(),
            }
        if action == "cancel":
            run_id = str(payload.get("run_id") or "").strip()
            if not run_id:
                raise RuntimeTransportProtocolError("cancel requires payload.run_id")
            return {"run_id": run_id, "accepted": bool(self.host.cancel(run_id))}
        if action == "shutdown":
            self._shutdown_requested.set()
            # Keep the listening socket alive until this response is flushed;
            # the shutdown worker is started by _handle_connection after the
            # response has been written.
            return {"accepted": True, "server_id": self.server_id}
        if self.run_handler is None:
            raise RuntimeTransportError("runtime run handler is not configured", code="run_unavailable")
        payload_bytes = len(_json_bytes(payload))
        if payload_bytes > self.max_run_payload_bytes:
            raise RuntimeTransportMessageTooLargeError(
                f"run payload is {payload_bytes} bytes; limit is {self.max_run_payload_bytes}",
                code="run_payload_too_large",
            )
        run_id = str(payload.get("run_id") or "").strip()
        if not run_id:
            raise RuntimeTransportProtocolError("run requires payload.run_id")
        with self._state_lock:
            self._active_requests[request_id] = run_id
        try:
            try:
                result = _invoke_handler(self.run_handler, payload, self.host)
            except RuntimeTransportError:
                raise
            except Exception as exc:
                code = "handler_failed"
                if type(exc).__name__ == "RuntimeCancelledError":
                    code = "cancelled"
                raise RuntimeTransportError(
                    f"runtime run failed: {type(exc).__name__}: {exc}",
                    code=code,
                ) from exc
            if result is None:
                return {"completed": True, "run_id": run_id}
            if not isinstance(result, Mapping):
                raise RuntimeTransportError(
                    "runtime run handler must return a JSON object",
                    code="invalid_run_result",
                )
            _json_bytes(result)
            return dict(result)
        finally:
            with self._state_lock:
                self._active_requests.pop(request_id, None)

class RuntimeTransportClient:
    """Short-lived socket client for one :class:`RuntimeTransportEndpoint`."""

    def __init__(
        self,
        endpoint: RuntimeTransportEndpoint | Mapping[str, Any],
        *,
        timeout_seconds: float = DEFAULT_SOCKET_TIMEOUT_SECONDS,
        max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES,
        expected_runtime_identity: Mapping[str, Any] | None = None,
    ) -> None:
        if isinstance(endpoint, RuntimeTransportEndpoint):
            resolved = endpoint
        elif isinstance(endpoint, Mapping):
            resolved = RuntimeTransportEndpoint.from_dict(endpoint)
        else:
            raise TypeError("endpoint must be RuntimeTransportEndpoint or a mapping")
        if resolved.protocol_version != RUNTIME_TRANSPORT_VERSION:
            raise RuntimeTransportIncompatibleError(
                f"client supports protocol version {RUNTIME_TRANSPORT_VERSION}; "
                f"endpoint requests {resolved.protocol_version}"
            )
        self.endpoint = resolved
        self.timeout_seconds = float(timeout_seconds)
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be > 0")
        self.max_message_bytes = _require_positive_limit(
            max_message_bytes,
            name="max_message_bytes",
        )
        self.expected_runtime_identity = dict(expected_runtime_identity or {})
        _json_bytes(self.expected_runtime_identity)

    def request(
        self,
        action: str,
        payload: Mapping[str, Any] | None = None,
        *,
        request_id: str | None = None,
    ) -> Mapping[str, Any]:
        normalized_action = str(action or "").strip().casefold()
        if normalized_action not in _ACTIONS:
            raise ValueError(f"unsupported runtime action: {normalized_action!r}")
        request_id = str(request_id or uuid.uuid4().hex)
        message = {
            "protocol": RUNTIME_TRANSPORT_NAME,
            "protocol_version": RUNTIME_TRANSPORT_VERSION,
            "token": self.endpoint.token,
            "request_id": request_id,
            "action": normalized_action,
            "payload": dict(payload or {}),
        }
        frame = _encode_frame(message, max_message_bytes=self.max_message_bytes)
        try:
            connection = socket.create_connection(
                (self.endpoint.host, self.endpoint.port),
                timeout=self.timeout_seconds,
            )
        except (OSError, socket.timeout) as exc:
            raise RuntimeTransportUnavailableError(
                f"unable to connect to runtime transport: {exc}"
            ) from exc
        with connection:
            connection.settimeout(self.timeout_seconds)
            try:
                connection.sendall(frame)
                response = _decode_frame(
                    connection,
                    max_message_bytes=self.max_message_bytes,
                )
            except RuntimeTransportError:
                raise
            except (OSError, socket.timeout) as exc:
                raise RuntimeTransportUnavailableError(
                    f"runtime transport request failed: {exc}"
                ) from exc
        self._validate_response(response, request_id)
        if not bool(response.get("ok")):
            error = response.get("error")
            if not isinstance(error, Mapping):
                raise RuntimeTransportProtocolError("runtime error response is malformed")
            raise RuntimeTransportRemoteError(
                str(error.get("message") or "runtime transport request failed"),
                code=str(error.get("code") or "remote_error"),
                remote_type=str(error.get("type") or ""),
            )
        result = response.get("result")
        if not isinstance(result, Mapping):
            raise RuntimeTransportProtocolError("runtime success response is malformed")
        return result

    def _validate_response(self, response: Mapping[str, Any], request_id: str) -> None:
        if str(response.get("protocol") or "") != RUNTIME_TRANSPORT_NAME:
            raise RuntimeTransportIncompatibleError("runtime response has an unsupported protocol")
        try:
            version = int(response.get("protocol_version"))
        except (TypeError, ValueError) as exc:
            raise RuntimeTransportProtocolError("runtime response has no protocol version") from exc
        if version != RUNTIME_TRANSPORT_VERSION:
            raise RuntimeTransportIncompatibleError(
                f"runtime response protocol version {version} is unsupported"
            )
        if str(response.get("request_id") or "") != request_id:
            raise RuntimeTransportProtocolError("runtime response request_id does not match")

    def connect(self) -> Mapping[str, Any]:
        result = self.request("connect")
        if self.expected_runtime_identity:
            actual = result.get("runtime_identity")
            if actual != self.expected_runtime_identity:
                raise RuntimeTransportIncompatibleError(
                    "runtime source/dependency identity does not match the client"
                )
        return result

    def status(self) -> Mapping[str, Any]:
        return self.request("status")

    def run(self, payload: Mapping[str, Any], *, request_id: str | None = None) -> Mapping[str, Any]:
        return self.request("run", payload, request_id=request_id)

    def cancel(self, run_id: str) -> Mapping[str, Any]:
        return self.request("cancel", {"run_id": str(run_id)})

    def shutdown(self) -> Mapping[str, Any]:
        return self.request("shutdown")


__all__ = [
    "DEFAULT_MAX_MESSAGE_BYTES",
    "DEFAULT_MAX_RUN_PAYLOAD_BYTES",
    "DEFAULT_SOCKET_TIMEOUT_SECONDS",
    "RUNTIME_TRANSPORT_NAME",
    "RUNTIME_TRANSPORT_VERSION",
    "RuntimeTransportAuthenticationError",
    "RuntimeTransportClient",
    "RuntimeTransportEndpoint",
    "RuntimeTransportError",
    "RuntimeTransportIncompatibleError",
    "RuntimeTransportMessageTooLargeError",
    "RuntimeTransportProtocolError",
    "RuntimeTransportRemoteError",
    "RuntimeTransportServer",
    "RuntimeTransportUnavailableError",
    "_decode_frame",
    "_encode_frame",
]
