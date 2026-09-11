"""Loopback transport for the resident runtime host.

The transport carries identities, paths and small JSON parameters only.  The
resident :class:`~app.runtime_host.RuntimeHost` remains the owner of panels,
compiled plans, caches and request execution.  A transport server instance has
one immutable protocol/runtime identity for its lifetime; it never reloads a
strategy module while a request is in flight.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import inspect
import ipaddress
import json
import socket
import socketserver
import struct
from typing import Any

from .runtime_host import RuntimeHost


RUNTIME_TRANSPORT_NAME = "resident-runtime"
RUNTIME_TRANSPORT_VERSION = 1
DEFAULT_MAX_MESSAGE_BYTES = 8 * 1024 * 1024
DEFAULT_MAX_RUN_PAYLOAD_BYTES = 256 * 1024
DEFAULT_SOCKET_TIMEOUT_SECONDS = 10.0
_FRAME_HEADER = struct.Struct(">I")
_ACTIONS = frozenset({"connect", "status", "run", "cancel", "shutdown"})


class RuntimeTransportError(RuntimeError):
    """Base error for the versioned resident-runtime transport."""

    code = "transport_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(str(message))
        if code:
            self.code = str(code)


class RuntimeTransportProtocolError(RuntimeTransportError):
    code = "protocol_error"


class RuntimeTransportAuthenticationError(RuntimeTransportError):
    code = "authentication_failed"


class RuntimeTransportMessageTooLargeError(RuntimeTransportError):
    code = "message_too_large"


class RuntimeTransportUnavailableError(RuntimeTransportError):
    code = "transport_unavailable"


class RuntimeTransportIncompatibleError(RuntimeTransportError):
    code = "incompatible_runtime"


class RuntimeTransportRemoteError(RuntimeTransportError):
    """An error returned by a running transport server."""

    def __init__(self, message: str, *, code: str, remote_type: str = "") -> None:
        super().__init__(message, code=code)
        self.remote_type = str(remote_type)


def _is_loopback_host(value: object) -> bool:
    host = str(value or "").strip()
    if host.casefold() == "localhost":
        return True
    try:
        return bool(ipaddress.ip_address(host).is_loopback)
    except ValueError:
        return False


def _require_loopback_host(value: object, *, name: str = "host") -> str:
    host = str(value or "").strip()
    if not _is_loopback_host(host):
        raise ValueError(f"{name} must be a loopback address")
    return host


def _require_port(value: object, *, allow_zero: bool = False) -> int:
    port = int(value)
    lower = 0 if allow_zero else 1
    if port < lower or port > 65535:
        raise ValueError(f"port must be between {lower or 1} and 65535")
    return port


def _require_positive_limit(value: object, *, name: str) -> int:
    limit = int(value)
    if limit < 1:
        raise ValueError(f"{name} must be >= 1")
    return limit


def _json_bytes(value: object) -> bytes:
    try:
        return json.dumps(
            value,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise RuntimeTransportProtocolError(
            f"message is not JSON serializable: {exc}",
            code="invalid_json_value",
        ) from exc


def _encode_frame(value: object, *, max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES) -> bytes:
    body = _json_bytes(value)
    limit = _require_positive_limit(max_message_bytes, name="max_message_bytes")
    if len(body) > limit:
        raise RuntimeTransportMessageTooLargeError(
            f"message body is {len(body)} bytes; limit is {limit}"
        )
    return _FRAME_HEADER.pack(len(body)) + body


def _receive_exact(connection: socket.socket, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = int(size)
    while remaining:
        try:
            chunk = connection.recv(remaining)
        except socket.timeout as exc:
            raise RuntimeTransportUnavailableError("transport read timed out") from exc
        except OSError as exc:
            raise RuntimeTransportUnavailableError(f"transport read failed: {exc}") from exc
        if not chunk:
            raise RuntimeTransportUnavailableError("transport peer closed the connection")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _decode_frame(
    connection: socket.socket,
    *,
    max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES,
) -> Mapping[str, Any]:
    limit = _require_positive_limit(max_message_bytes, name="max_message_bytes")
    try:
        header = _receive_exact(connection, _FRAME_HEADER.size)
        (body_size,) = _FRAME_HEADER.unpack(header)
    except struct.error as exc:
        raise RuntimeTransportProtocolError("invalid frame header") from exc
    if body_size < 1:
        raise RuntimeTransportProtocolError("frame body must not be empty")
    if body_size > limit:
        raise RuntimeTransportMessageTooLargeError(
            f"message body is {body_size} bytes; limit is {limit}"
        )
    body = _receive_exact(connection, body_size)
    try:
        value = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeTransportProtocolError(f"invalid JSON frame: {exc}") from exc
    if not isinstance(value, Mapping):
        raise RuntimeTransportProtocolError("frame root must be a JSON object")
    return value


def _invoke_handler(callback: Callable[..., Any], payload: Mapping[str, Any], host: RuntimeHost) -> Any:
    try:
        signature = inspect.signature(callback)
    except (TypeError, ValueError):
        return callback(payload, host)
    positional = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.kind
        in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    has_varargs = any(
        parameter.kind == inspect.Parameter.VAR_POSITIONAL
        for parameter in signature.parameters.values()
    )
    if has_varargs or len(positional) >= 2:
        return callback(payload, host)
    if positional:
        return callback(payload)
    return callback()


@dataclass(frozen=True, slots=True)
class RuntimeTransportEndpoint:
    """Small, serializable connection descriptor for one server instance."""

    host: str
    port: int
    token: str
    protocol_version: int = RUNTIME_TRANSPORT_VERSION
    server_id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "host", _require_loopback_host(self.host))
        object.__setattr__(self, "port", _require_port(self.port))
        token = str(self.token or "")
        if not token:
            raise ValueError("transport token is required")
        object.__setattr__(self, "token", token)
        version = int(self.protocol_version)
        if version < 1:
            raise ValueError("protocol_version must be >= 1")
        object.__setattr__(self, "protocol_version", version)
        object.__setattr__(self, "server_id", str(self.server_id or ""))

    def to_dict(self) -> dict[str, object]:
        return {
            "host": self.host,
            "port": self.port,
            "token": self.token,
            "protocol": RUNTIME_TRANSPORT_NAME,
            "protocol_version": self.protocol_version,
            "server_id": self.server_id,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "RuntimeTransportEndpoint":
        if str(value.get("protocol") or RUNTIME_TRANSPORT_NAME) != RUNTIME_TRANSPORT_NAME:
            raise RuntimeTransportIncompatibleError("unsupported runtime transport name")
        return cls(
            host=value.get("host", ""),
            port=value.get("port", 0),
            token=value.get("token", ""),
            protocol_version=value.get("protocol_version", RUNTIME_TRANSPORT_VERSION),
            server_id=str(value.get("server_id") or ""),
        )


class _TransportTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    block_on_close = False


class _TransportRequestHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        # The concrete server owns this handler; keeping the annotation
        # structural avoids a protocol <-> server import cycle.
        transport: Any = self.server.transport  # type: ignore[attr-defined]
        transport._handle_connection(self.request, self.client_address[0])
