from __future__ import annotations

import argparse
import json
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.openclaw.runtime import (
    build_health_report,
    emit_json,
    parse_override_items,
    run_backtest,
    run_full_workflow,
    run_validation,
    scaffold_strategy_module,
)
from integrations.deprecated_compatibility import (
    OPENCLAW_HTTP_ROUTES,
    with_deprecation_metadata,
)


_EXECUTION_PATHS = frozenset({"/validate", "/backtest", "/workflow/full"})
_EXECUTION_SLOT = BoundedSemaphore(value=1)


def _normalize_overrides(payload: dict[str, Any]) -> dict[str, Any]:
    overrides = payload.get("overrides")
    if isinstance(overrides, dict):
        return overrides
    if isinstance(overrides, list):
        return parse_override_items([str(item) for item in overrides])
    return {}


def _require_text(payload: dict[str, Any], name: str) -> str:
    value = str(payload.get(name) or "").strip()
    if not value:
        raise ValueError(f"missing required field: {name}")
    return value


def _dispatch_request(method: str, path: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    if (method, path) not in OPENCLAW_HTTP_ROUTES:
        return HTTPStatus.NOT_FOUND, {
            "ok": False,
            "error": f"unsupported route: {method} {path}",
        }

    if method == "GET" and path == "/health":
        return HTTPStatus.OK, build_health_report()

    if method == "POST" and path == "/validate":
        result = run_validation(
            _require_text(payload, "module"),
            protocol_path=(payload.get("protocol_path") or None),
            output_root=(payload.get("output_root") or None),
        )
        return (HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST), result

    if method == "POST" and path == "/backtest":
        result = run_backtest(
            _require_text(payload, "module"),
            start_time=_require_text(payload, "start_time"),
            end_time=_require_text(payload, "end_time"),
            overrides=_normalize_overrides(payload),
        )
        return (HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST), result

    if method == "POST" and path == "/workflow/init":
        result = scaffold_strategy_module(
            _require_text(payload, "strategy_name"),
            template_name=str(payload.get("template") or "basic"),
            overwrite=bool(payload.get("overwrite", False)),
        )
        return HTTPStatus.OK, result

    if method == "POST" and path == "/workflow/full":
        result = run_full_workflow(
            _require_text(payload, "strategy_name"),
            template_name=str(payload.get("template") or "basic"),
            overwrite=bool(payload.get("overwrite", False)),
            protocol_path=(payload.get("protocol_path") or None),
            validation_output_root=(payload.get("validation_output_root") or None),
            start_time=_require_text(payload, "start_time"),
            end_time=_require_text(payload, "end_time"),
            backtest_overrides=_normalize_overrides(payload),
        )
        return (HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST), result

    raise AssertionError(f"declared compatibility route is not dispatched: {method} {path}")


def _finalize_response(response: tuple[int, dict[str, Any]]) -> tuple[int, dict[str, Any]]:
    status_code, payload = response
    return status_code, with_deprecation_metadata(payload)


def dispatch_request(method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    normalized_method = str(method).upper()
    normalized_payload = payload or {}
    requires_execution_slot = normalized_method == "POST" and path in _EXECUTION_PATHS
    if not requires_execution_slot:
        return _finalize_response(_dispatch_request(normalized_method, path, normalized_payload))

    if not _EXECUTION_SLOT.acquire(blocking=False):
        return _finalize_response(
            (
                HTTPStatus.CONFLICT,
                {
                    "ok": False,
                    "status": "busy",
                    "error_code": "session_busy",
                    "error": "another validation or backtest session is already running",
                    "retryable": True,
                },
            )
        )
    try:
        return _finalize_response(_dispatch_request(normalized_method, path, normalized_payload))
    finally:
        _EXECUTION_SLOT.release()


class OpenClawRequestHandler(BaseHTTPRequestHandler):
    server_version = "OpenClawLocalAdapter/1.0"

    def _write_json(self, status_code: int, payload: dict[str, Any]) -> None:
        response = with_deprecation_metadata(payload)
        body = json.dumps(response, ensure_ascii=True, sort_keys=True).encode("utf-8")
        self.send_response(int(status_code))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        content_length = int(self.headers.get("Content-Length") or "0")
        if content_length <= 0:
            return {}
        raw = self.rfile.read(content_length)
        if not raw:
            return {}
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("request body must be a JSON object")
        return payload

    def do_GET(self) -> None:  # noqa: N802
        try:
            status_code, payload = dispatch_request("GET", self.path, None)
        except ValueError as exc:
            status_code = HTTPStatus.BAD_REQUEST
            payload = {"ok": False, "error": str(exc)}
        except Exception as exc:  # pragma: no cover - defensive runtime path
            status_code = HTTPStatus.INTERNAL_SERVER_ERROR
            payload = {"ok": False, "error": str(exc)}
        self._write_json(int(status_code), payload)

    def do_POST(self) -> None:  # noqa: N802
        try:
            payload = self._read_json_body()
            status_code, result = dispatch_request("POST", self.path, payload)
        except ValueError as exc:
            status_code = HTTPStatus.BAD_REQUEST
            result = {"ok": False, "error": str(exc)}
        except Exception as exc:  # pragma: no cover - defensive runtime path
            status_code = HTTPStatus.INTERNAL_SERVER_ERROR
            result = {"ok": False, "error": str(exc)}
        self._write_json(int(status_code), result)

    def log_message(self, format: str, *args: Any) -> None:
        return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local HTTP bridge for OpenClaw.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--print-health",
        action="store_true",
        help="Print one health payload and exit instead of starting the server.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.print_health:
        emit_json(build_health_report())
        return 0

    server = ThreadingHTTPServer((args.host, args.port), OpenClawRequestHandler)
    print(f"OpenClaw local adapter listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
