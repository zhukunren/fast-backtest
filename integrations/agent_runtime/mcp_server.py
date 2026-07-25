from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.agent_runtime.runtime import (
    build_health_report,
    build_preflight_report,
    compare_runs,
    emit_json,
    parse_override_items,
    run_backtest,
    run_offline_smoke,
    run_validation,
    scaffold_strategy_module,
)
from integrations.agent_runtime.promote import (
    parse_evidence_items,
    parse_evidence_ref_items,
    promote_candidate,
)
from integrations.deprecated_compatibility import with_deprecation_metadata


SERVER_NAME = "agent_runtime_mcp"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "agent-runtime-draft-2026-04-22"


def _tool_catalog() -> list[dict[str, Any]]:
    return [
        {
            "name": "health",
            "description": "Return runtime health and transition metadata.",
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
        {
            "name": "preflight",
            "description": "Check templates, default protocol, generated directory, and offline fixture readiness.",
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
        {
            "name": "init_strategy",
            "description": "Scaffold one generated strategy module from the canonical template.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "strategy_name": {"type": "string"},
                    "template": {"type": "string", "enum": ["basic"]},
                    "overwrite": {"type": "boolean"},
                },
                "required": ["strategy_name"],
                "additionalProperties": False,
            },
        },
        {
            "name": "run_validation",
            "description": "Validate one strategy module and return the report mapping in JSON.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "module": {"type": "string"},
                    "protocol_path": {"type": "string"},
                    "output_root": {"type": "string"},
                },
                "required": ["module"],
                "additionalProperties": False,
            },
        },
        {
            "name": "run_backtest",
            "description": "Run one repo-local backtest and optionally pack or record experiment memory.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "module": {"type": "string"},
                    "start_time": {"type": "string"},
                    "end_time": {"type": "string"},
                    "overrides": {
                        "oneOf": [
                            {"type": "object"},
                            {"type": "array", "items": {"type": "string"}},
                        ]
                    },
                    "pack": {"type": "boolean"},
                    "record_memory": {"type": "boolean"},
                },
                "required": ["module", "start_time", "end_time"],
                "additionalProperties": False,
            },
        },
        {
            "name": "run_offline_smoke",
            "description": "Run the controlled offline smoke fixture and optionally pack or record experiment memory.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "profile_timing": {"type": "boolean"},
                    "pack": {"type": "boolean"},
                    "record_memory": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "compare_runs",
            "description": "Compare two run packs and return comparability, deltas, and a preferred candidate when ranking is safe.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "baseline_run_ref": {"type": "string"},
                    "candidate_run_ref": {"type": "string"},
                    "runs_root": {"type": "string"},
                },
                "required": ["baseline_run_ref", "candidate_run_ref"],
                "additionalProperties": False,
            },
        },
        {
            "name": "promote_candidate",
            "description": "Assess or execute a guarded promotion from generated to validated using run-pack validation evidence.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "module": {"type": "string"},
                    "run_ref": {"type": "string"},
                    "runs_root": {"type": "string"},
                    "target": {"type": "string", "enum": ["validated", "builtin"]},
                    "evidence": {
                        "oneOf": [
                            {"type": "object"},
                            {"type": "array", "items": {"type": "string"}},
                        ]
                    },
                    "evidence_refs": {
                        "oneOf": [
                            {"type": "object"},
                            {"type": "array", "items": {"type": "string"}},
                        ]
                    },
                    "required_evidence": {"type": "array", "items": {"type": "string"}},
                    "auto_discover_evidence": {"type": "boolean"},
                    "approved": {"type": "boolean"},
                    "execute": {"type": "boolean"},
                    "overwrite": {"type": "boolean"},
                },
                "required": ["module"],
                "additionalProperties": False,
            },
        },
    ]


def _tool_catalog_by_name() -> dict[str, dict[str, Any]]:
    return {tool["name"]: tool for tool in _tool_catalog()}


def _normalize_overrides(arguments: dict[str, Any]) -> dict[str, Any]:
    overrides = arguments.get("overrides")
    if isinstance(overrides, dict):
        return overrides
    if isinstance(overrides, list):
        return parse_override_items([str(item) for item in overrides])
    return {}


def _normalize_evidence(arguments: dict[str, Any]) -> dict[str, Any]:
    evidence = arguments.get("evidence")
    if isinstance(evidence, dict):
        return evidence
    if isinstance(evidence, list):
        return parse_evidence_items([str(item) for item in evidence])
    return {}


def _normalize_evidence_refs(arguments: dict[str, Any]) -> dict[str, Any]:
    evidence_refs = arguments.get("evidence_refs")
    if isinstance(evidence_refs, dict):
        return evidence_refs
    if isinstance(evidence_refs, list):
        return parse_evidence_ref_items([str(item) for item in evidence_refs])
    return {}


def _normalize_string_list(arguments: dict[str, Any], name: str) -> list[str]:
    value = arguments.get(name)
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _require_text(arguments: dict[str, Any], name: str) -> str:
    value = str(arguments.get(name) or "").strip()
    if not value:
        raise ValueError(f"missing required field: {name}")
    return value


def dispatch_tool_call(tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    arguments = arguments if isinstance(arguments, dict) else {}

    if tool_name == "health":
        return build_health_report()

    if tool_name == "preflight":
        return build_preflight_report()

    if tool_name == "init_strategy":
        return scaffold_strategy_module(
            _require_text(arguments, "strategy_name"),
            template_name=str(arguments.get("template") or "basic"),
            overwrite=bool(arguments.get("overwrite", False)),
        )

    if tool_name == "run_validation":
        return run_validation(
            _require_text(arguments, "module"),
            protocol_path=(arguments.get("protocol_path") or None),
            output_root=(arguments.get("output_root") or None),
        )

    if tool_name == "run_backtest":
        request_payload = {
            "tool": "run_backtest",
            "module": _require_text(arguments, "module"),
            "start_time": _require_text(arguments, "start_time"),
            "end_time": _require_text(arguments, "end_time"),
            "overrides": _normalize_overrides(arguments),
        }
        return run_backtest(
            request_payload["module"],
            start_time=request_payload["start_time"],
            end_time=request_payload["end_time"],
            overrides=request_payload["overrides"],
            pack=bool(arguments.get("pack", False)),
            request=request_payload,
            record_memory=bool(arguments.get("record_memory", False)),
        )

    if tool_name == "run_offline_smoke":
        request_payload = {
            "tool": "run_offline_smoke",
            "module": "strategy_library.builtin.offline_smoke",
            "start_time": "20250102",
            "end_time": "20250331",
            "profile_timing": bool(arguments.get("profile_timing", False)),
        }
        return run_offline_smoke(
            profile_timing=bool(arguments.get("profile_timing", False)),
            pack=bool(arguments.get("pack", False)),
            request=request_payload,
            record_memory=bool(arguments.get("record_memory", False)),
        )

    if tool_name == "compare_runs":
        return compare_runs(
            _require_text(arguments, "baseline_run_ref"),
            _require_text(arguments, "candidate_run_ref"),
            runs_root=(arguments.get("runs_root") or None),
        )

    if tool_name == "promote_candidate":
        return promote_candidate(
            _require_text(arguments, "module"),
            run_ref=(arguments.get("run_ref") or None),
            runs_root=(arguments.get("runs_root") or None),
            target=str(arguments.get("target") or "validated"),
            evidence=_normalize_evidence(arguments),
            evidence_refs=_normalize_evidence_refs(arguments),
            required_evidence=_normalize_string_list(arguments, "required_evidence"),
            auto_discover_evidence=bool(arguments.get("auto_discover_evidence", True)),
            approved=bool(arguments.get("approved", False)),
            execute=bool(arguments.get("execute", False)),
            overwrite=bool(arguments.get("overwrite", False)),
        )

    raise ValueError(f"unsupported tool: {tool_name}")


def _text_content(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True)


def _success_response(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return with_deprecation_metadata({
        "jsonrpc": "2.0",
        "id": request_id,
        "result": result,
    })


def _error_response(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return with_deprecation_metadata({
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {
            "code": int(code),
            "message": str(message),
        },
    })


def handle_request(request: dict[str, Any]) -> dict[str, Any]:
    request_id = request.get("id")
    method = str(request.get("method") or "").strip()
    params = request.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return _error_response(request_id, -32602, "params must be a JSON object")

    if method == "initialize":
        return _success_response(
            request_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "serverInfo": {
                    "name": SERVER_NAME,
                    "version": SERVER_VERSION,
                },
                "capabilities": {
                    "tools": {},
                },
            },
        )

    if method == "tools/list":
        return _success_response(request_id, {"tools": _tool_catalog()})

    if method == "tools/call":
        tool_name = str(params.get("name") or "").strip()
        arguments = params.get("arguments")
        if not tool_name:
            return _error_response(request_id, -32602, "missing tool name")
        if tool_name not in _tool_catalog_by_name():
            return _error_response(request_id, -32601, f"unknown tool: {tool_name}")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return _error_response(request_id, -32602, "tool arguments must be a JSON object")
        try:
            payload = with_deprecation_metadata(dispatch_tool_call(tool_name, arguments))
        except ValueError as exc:
            return _error_response(request_id, -32602, str(exc))
        except Exception as exc:  # pragma: no cover - defensive runtime path
            return _error_response(request_id, -32000, str(exc))
        return _success_response(
            request_id,
            {
                "content": [
                    {
                        "type": "text",
                        "text": _text_content(payload),
                    }
                ],
                "structuredContent": payload,
                "isError": not bool(payload.get("ok", True)),
            },
        )

    return _error_response(request_id, -32601, f"unsupported method: {method}")


def serve_stdio() -> int:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                response = _error_response(None, -32600, "request must be a JSON object")
            else:
                response = handle_request(request)
        except json.JSONDecodeError as exc:
            response = _error_response(None, -32700, f"invalid JSON: {exc}")
        sys.stdout.write(json.dumps(response, ensure_ascii=True, sort_keys=True) + "\n")
        sys.stdout.flush()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Dependency-light MCP-style server skeleton for the agent runtime."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("stdio", help="Serve a line-delimited JSON-RPC subset over stdin/stdout.")
    subparsers.add_parser("list-tools", help="Print the current tool catalog in JSON.")

    call_parser = subparsers.add_parser("call-tool", help="Call one tool directly and print the JSON payload.")
    call_parser.add_argument("--tool", required=True, help="Tool name from the current catalog.")
    call_parser.add_argument(
        "--arguments",
        default="{}",
        help="JSON object string with tool arguments.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "stdio":
        return serve_stdio()

    if args.command == "list-tools":
        emit_json(
            {
                "ok": True,
                "adapter": "agent_runtime_mcp",
                "status": "tool_catalog",
                "protocol_version": PROTOCOL_VERSION,
                "tools": _tool_catalog(),
            }
        )
        return 0

    if args.command == "call-tool":
        try:
            arguments = json.loads(args.arguments or "{}")
        except json.JSONDecodeError as exc:
            emit_json(
                {
                    "ok": False,
                    "adapter": "agent_runtime_mcp",
                    "status": "invalid_arguments",
                    "reason": str(exc),
                }
            )
            return 1
        if not isinstance(arguments, dict):
            emit_json(
                {
                    "ok": False,
                    "adapter": "agent_runtime_mcp",
                    "status": "invalid_arguments",
                    "reason": "--arguments must decode to a JSON object",
                }
            )
            return 1
        try:
            payload = dispatch_tool_call(args.tool, arguments)
        except ValueError as exc:
            emit_json(
                {
                    "ok": False,
                    "adapter": "agent_runtime_mcp",
                    "status": "tool_call_failed",
                    "reason": str(exc),
                    "tool": args.tool,
                }
            )
            return 1
        emit_json(payload)
        return 0 if payload.get("ok", True) else 1

    parser.error(f"unsupported command: {args.command}")
    return 2


__all__ = [
    "PROTOCOL_VERSION",
    "SERVER_NAME",
    "SERVER_VERSION",
    "build_parser",
    "dispatch_tool_call",
    "handle_request",
    "main",
    "serve_stdio",
]


if __name__ == "__main__":
    raise SystemExit(main())
