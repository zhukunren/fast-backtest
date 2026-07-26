from __future__ import annotations

import json
import operator
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

from integrations.agent_runtime import cli as agent_cli
from integrations.agent_runtime import mcp_server as agent_mcp
from integrations.deprecated_compatibility import (
    AGENT_RUNTIME_CLI_COMMANDS,
    AGENT_RUNTIME_MCP_COMMANDS,
    AGENT_RUNTIME_MCP_TOOLS,
    CANONICAL_REPLACEMENTS,
    DEPRECATION_EXPIRES_ON,
    DEPRECATION_METADATA,
    DEPRECATION_OWNER,
    DEPRECATION_REVIEW_ON,
    DEPRECATED_SINCE,
    OPENCLAW_CLI_COMMANDS,
    OPENCLAW_HTTP_ROUTES,
    OPENCLAW_WORKFLOW_COMMANDS,
    build_deprecation_metadata,
    with_deprecation_metadata,
)
from integrations.openclaw import cli_adapter as openclaw_cli
from integrations.openclaw import local_http_adapter as openclaw_http
from integrations.openclaw import strategy_workflow as openclaw_workflow


ROOT = Path(__file__).resolve().parents[1]
from tests_support.deprecated_compatibility_contracts import (
    FROZEN_AGENT_RUNTIME_CLI_COMMANDS,
    FROZEN_AGENT_RUNTIME_CLI_CONTRACT,
    FROZEN_AGENT_RUNTIME_MCP_CLI_CONTRACT,
    FROZEN_AGENT_RUNTIME_MCP_COMMANDS,
    FROZEN_AGENT_RUNTIME_MCP_INPUT_SCHEMAS,
    FROZEN_AGENT_RUNTIME_MCP_TOOLS,
    FROZEN_COMPATIBILITY_MODULES,
    FROZEN_OPENCLAW_CLI_COMMANDS,
    FROZEN_OPENCLAW_CLI_CONTRACT,
    FROZEN_OPENCLAW_HTTP_CLI_CONTRACT,
    FROZEN_OPENCLAW_HTTP_REQUEST_CONTRACT,
    FROZEN_OPENCLAW_HTTP_ROUTES,
    FROZEN_OPENCLAW_WORKFLOW_CLI_CONTRACT,
    FROZEN_OPENCLAW_WORKFLOW_COMMANDS,
    ObservedPayload as _ObservedPayload,
    _FUTURE_HTTP_FIELD_SENTINEL,
    normalized_parser_options as _normalized_parser_options,
    normalized_subcommand_contract as _normalized_subcommand_contract,
    subcommand_names as _subcommand_names,
)
from tests_support.deprecated_import_scanner import (
    compatibility_module_names as _compatibility_module_names,
    imported_modules as _imported_modules,
    is_product_python_path as _is_product_python_path,
    matches_deprecated_prefix as _matches_deprecated_prefix,
    tracked_product_python_files as _tracked_product_python_files,
)


def _valid_http_payload(method: str, path: str) -> dict[str, Any]:
    values = {
        "module": "strategy_library.generated.openclaw_demo",
        "protocol_path": "protocol.json",
        "output_root": "output/validation",
        "start_time": "20240101",
        "end_time": "20240131",
        "overrides": [],
        "strategy_name": "openclaw_demo",
        "template": "basic",
        "overwrite": False,
        "validation_output_root": "output/validation",
    }
    contract = FROZEN_OPENCLAW_HTTP_REQUEST_CONTRACT[(method, path)]
    fields = contract["required"] | contract["optional"]
    return {field: values[field] for field in fields}


def _stub_openclaw_http_operations(monkeypatch: pytest.MonkeyPatch) -> None:
    def contains_future_field(value: Any) -> bool:
        if value is _FUTURE_HTTP_FIELD_SENTINEL:
            return True
        if isinstance(value, dict):
            return any(contains_future_field(item) for item in value.values())
        if isinstance(value, (list, tuple)):
            return any(contains_future_field(item) for item in value)
        return False

    def result(*args: Any, **kwargs: Any) -> dict[str, bool]:
        assert not contains_future_field((*args, kwargs))
        return {"ok": True}

    monkeypatch.setattr(openclaw_http, "run_validation", result)
    monkeypatch.setattr(openclaw_http, "run_backtest", result)
    monkeypatch.setattr(openclaw_http, "scaffold_strategy_module", result)
    monkeypatch.setattr(openclaw_http, "run_full_workflow", result)


def test_deprecation_metadata_is_central_and_additive() -> None:
    payload = {"ok": True, "status": "transition", "phase": "stage2_skeleton"}
    enriched = with_deprecation_metadata(payload)

    assert payload == {"ok": True, "status": "transition", "phase": "stage2_skeleton"}
    assert enriched["status"] == "transition"
    assert enriched["phase"] == "stage2_skeleton"
    assert enriched["deprecation"] == {
        "status": "deprecated_compatibility",
        "owner": DEPRECATION_OWNER,
        "since": DEPRECATED_SINCE,
        "review_on": DEPRECATION_REVIEW_ON,
        "expires_on": DEPRECATION_EXPIRES_ON,
        "canonical_replacements": list(CANONICAL_REPLACEMENTS),
    }
    assert build_deprecation_metadata() == enriched["deprecation"]


def test_deprecation_metadata_has_no_shared_mutable_state() -> None:
    with pytest.raises(TypeError):
        operator.setitem(DEPRECATION_METADATA, "owner", "mutated")

    first = build_deprecation_metadata()
    second = build_deprecation_metadata()
    first["owner"] = "mutated"
    first["canonical_replacements"].append("mutated")

    assert second == build_deprecation_metadata()
    assert second["owner"] == DEPRECATION_OWNER
    assert second["canonical_replacements"] == list(CANONICAL_REPLACEMENTS)


def test_agent_runtime_cli_command_set_is_frozen() -> None:
    assert AGENT_RUNTIME_CLI_COMMANDS == FROZEN_AGENT_RUNTIME_CLI_COMMANDS
    assert _subcommand_names(agent_cli.build_parser()) == FROZEN_AGENT_RUNTIME_CLI_COMMANDS
    assert _normalized_subcommand_contract(agent_cli.build_parser()) == FROZEN_AGENT_RUNTIME_CLI_CONTRACT


def test_other_compatibility_command_and_route_sets_are_frozen() -> None:
    assert AGENT_RUNTIME_MCP_COMMANDS == FROZEN_AGENT_RUNTIME_MCP_COMMANDS
    assert OPENCLAW_CLI_COMMANDS == FROZEN_OPENCLAW_CLI_COMMANDS
    assert OPENCLAW_WORKFLOW_COMMANDS == FROZEN_OPENCLAW_WORKFLOW_COMMANDS
    assert OPENCLAW_HTTP_ROUTES == FROZEN_OPENCLAW_HTTP_ROUTES

    assert _normalized_subcommand_contract(agent_mcp.build_parser()) == FROZEN_AGENT_RUNTIME_MCP_CLI_CONTRACT
    assert _normalized_subcommand_contract(openclaw_cli.build_parser()) == FROZEN_OPENCLAW_CLI_CONTRACT
    assert (
        _normalized_subcommand_contract(openclaw_workflow.build_parser())
        == FROZEN_OPENCLAW_WORKFLOW_CLI_CONTRACT
    )
    assert _normalized_parser_options(openclaw_http.build_parser()) == FROZEN_OPENCLAW_HTTP_CLI_CONTRACT


def test_agent_runtime_mcp_tool_names_and_complete_input_schemas_are_frozen() -> None:
    catalog = agent_mcp._tool_catalog()

    assert AGENT_RUNTIME_MCP_TOOLS == FROZEN_AGENT_RUNTIME_MCP_TOOLS
    assert tuple(tool["name"] for tool in catalog) == FROZEN_AGENT_RUNTIME_MCP_TOOLS
    assert {tool["name"]: tool["inputSchema"] for tool in catalog} == FROZEN_AGENT_RUNTIME_MCP_INPUT_SCHEMAS


def test_openclaw_http_routes_only_consume_frozen_request_fields(monkeypatch) -> None:
    _stub_openclaw_http_operations(monkeypatch)

    for method, path in FROZEN_OPENCLAW_HTTP_ROUTES:
        contract = FROZEN_OPENCLAW_HTTP_REQUEST_CONTRACT[(method, path)]
        allowed_fields = contract["required"] | contract["optional"]
        payload = _ObservedPayload(
            _valid_http_payload(method, path)
            | {"future_capability_must_remain_unused": _FUTURE_HTTP_FIELD_SENTINEL}
        )

        status_code, result = openclaw_http.dispatch_request(method, path, payload)

        assert int(status_code) == 200
        assert result["ok"] is True
        assert payload.accessed == allowed_fields


@pytest.mark.parametrize("operation", ("pop", "setdefault", "delitem", "popitem", "clear"))
def test_observed_http_payload_records_destructive_field_consumption(operation: str) -> None:
    field = "future_capability_must_remain_unused"
    payload = _ObservedPayload({field: _FUTURE_HTTP_FIELD_SENTINEL})

    if operation == "pop":
        payload.pop(field)
    elif operation == "setdefault":
        payload.setdefault(field)
    elif operation == "delitem":
        del payload[field]
    elif operation == "popitem":
        payload.popitem()
    else:
        payload.clear()

    assert field in payload.accessed


@pytest.mark.parametrize(
    ("method", "path", "required_field"),
    [
        (method, path, field)
        for (method, path), contract in FROZEN_OPENCLAW_HTTP_REQUEST_CONTRACT.items()
        for field in sorted(contract["required"])
    ],
)
def test_openclaw_http_required_request_fields_are_frozen(
    monkeypatch,
    method: str,
    path: str,
    required_field: str,
) -> None:
    _stub_openclaw_http_operations(monkeypatch)
    payload = _valid_http_payload(method, path)
    del payload[required_field]

    with pytest.raises(ValueError, match=f"missing required field: {required_field}"):
        openclaw_http.dispatch_request(method, path, payload)


@pytest.mark.parametrize(
    ("method", "path", "optional_field"),
    [
        (method, path, field)
        for (method, path), contract in FROZEN_OPENCLAW_HTTP_REQUEST_CONTRACT.items()
        for field in sorted(contract["optional"])
    ],
)
def test_openclaw_http_optional_request_fields_remain_optional(
    monkeypatch,
    method: str,
    path: str,
    optional_field: str,
) -> None:
    _stub_openclaw_http_operations(monkeypatch)
    payload = _valid_http_payload(method, path)
    del payload[optional_field]

    status_code, result = openclaw_http.dispatch_request(method, path, payload)

    assert int(status_code) == 200
    assert result["ok"] is True


def test_agent_runtime_cli_preserves_health_status_and_phase(capsys) -> None:
    assert agent_cli.main(["health"]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["status"] == "transition"
    assert payload["phase"] == "stage2_skeleton"
    assert payload["deprecation"] == build_deprecation_metadata()


def test_openclaw_cli_adds_deprecation_without_stderr(capsys) -> None:
    assert openclaw_cli.main(["health"]) == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert captured.err == ""
    assert payload["adapter"] == "openclaw"
    assert payload["deprecation"] == build_deprecation_metadata()


def test_openclaw_http_adds_deprecation_without_changing_status(monkeypatch) -> None:
    monkeypatch.setattr(
        openclaw_http,
        "run_backtest",
        lambda *args, **kwargs: {"ok": True, "status": "completed"},
    )

    status_code, payload = openclaw_http.dispatch_request(
        "POST",
        "/backtest",
        {
            "module": "strategy_library.generated.openclaw_demo",
            "start_time": "20240101",
            "end_time": "20240131",
        },
    )

    assert int(status_code) == 200
    assert payload["status"] == "completed"
    assert payload["deprecation"] == build_deprecation_metadata()


def test_mcp_json_rpc_and_structured_payload_include_deprecation(monkeypatch) -> None:
    monkeypatch.setattr(
        agent_mcp,
        "dispatch_tool_call",
        lambda tool_name, arguments=None: {
            "ok": True,
            "status": "transition",
            "phase": "stage2_skeleton",
            "tool_name": tool_name,
        },
    )

    response = agent_mcp.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "health", "arguments": {}},
        }
    )
    structured = response["result"]["structuredContent"]

    assert response["deprecation"] == build_deprecation_metadata()
    assert structured["status"] == "transition"
    assert structured["phase"] == "stage2_skeleton"
    assert structured["deprecation"] == build_deprecation_metadata()
    assert json.loads(response["result"]["content"][0]["text"]) == structured


def test_deprecated_compatibility_module_inventory_is_frozen() -> None:
    assert len(FROZEN_COMPATIBILITY_MODULES) == 13
    assert _compatibility_module_names() == FROZEN_COMPATIBILITY_MODULES


def test_deprecated_compatibility_imports_emit_no_output_or_warnings() -> None:
    imports = "; ".join(f"import {module}" for module in FROZEN_COMPATIBILITY_MODULES)
    completed = subprocess.run(
        [
            sys.executable,
            "-W",
            "error",
            "-c",
            imports,
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )

    assert completed.stdout == ""
    assert completed.stderr == ""


def test_import_scanner_resolves_package_and_relative_imports(tmp_path) -> None:
    package_root = tmp_path / "integrations"
    package_root.mkdir()
    source_path = package_root / "active_adapter.py"
    source_path.write_text(
        "\n".join(
            (
                "from importlib import import_module",
                "from integrations import agent_runtime",
                "from . import openclaw",
                'import_module(".agent_runtime", __package__)',
            )
        ),
        encoding="utf-8",
    )

    assert {
        "integrations.agent_runtime",
        "integrations.openclaw",
    }.issubset(_imported_modules(source_path, root=tmp_path))


def test_import_scanner_resolves_dynamic_aliases_keywords_and_literals(tmp_path) -> None:
    source_path = tmp_path / "active_adapter.py"
    source_path.write_text(
        "\n".join(
            (
                'DEPRECATED_ROOT = "integrations."',
                'AGENT_PROMOTE = DEPRECATED_ROOT + "agent_runtime.promote"',
                'AGENT_RESULT_PACK = DEPRECATED_ROOT + "agent_runtime.result_pack"',
                'OPENCLAW_WORKFLOW = f"{DEPRECATED_ROOT}openclaw.strategy_workflow"',
                "import builtins",
                "import builtins as runtime_builtins",
                "import importlib as loader",
                "import importlib.util",
                "from builtins import __import__ as load_builtin",
                "from importlib import import_module as load_module",
                "assigned_loader = loader.import_module",
                "chained_loader = assigned_loader",
                "assigned_builtin = runtime_builtins.__import__",
                'loader.import_module(name="integrations." + "agent_runtime")',
                'load_module(".openclaw", package="integrations")',
                '__import__(name=f"integrations.openclaw")',
                'builtins.__import__("integrations.agent_runtime.runtime")',
                'runtime_builtins.__import__(name="integrations.openclaw.runtime")',
                'load_builtin("integrations.agent_runtime.cli")',
                'importlib.import_module("integrations.openclaw.cli_adapter")',
                "chained_loader(AGENT_PROMOTE)",
                "assigned_builtin(OPENCLAW_WORKFLOW)",
                "def scoped_import():",
                "    scoped_loader = loader.import_module",
                "    scoped_loader(AGENT_RESULT_PACK)",
            )
        ),
        encoding="utf-8",
    )

    assert {
        "integrations.agent_runtime",
        "integrations.agent_runtime.cli",
        "integrations.agent_runtime.promote",
        "integrations.agent_runtime.result_pack",
        "integrations.agent_runtime.runtime",
        "integrations.openclaw",
        "integrations.openclaw.cli_adapter",
        "integrations.openclaw.runtime",
        "integrations.openclaw.strategy_workflow",
    }.issubset(_imported_modules(source_path, root=tmp_path))


def test_import_scanner_respects_reassignment_order_and_local_shadowing(tmp_path) -> None:
    source_path = tmp_path / "active_adapter.py"
    source_path.write_text(
        "\n".join(
            (
                "import importlib",
                'MODULE_NAME = "integrations.openclaw.runtime"',
                "load = importlib.import_module",
                "load(MODULE_NAME)",
                "def parameter_shadow(load):",
                '    load("integrations.openclaw.cli_adapter")',
                "def local_shadow():",
                "    load = lambda name: name",
                '    load("integrations.openclaw.strategy_workflow")',
                "safe_loaders = [lambda name: name]",
                '[load("integrations.agent_runtime.cli") for load in safe_loaders]',
                "try:",
                "    raise RuntimeError()",
                "except RuntimeError as load:",
                '    load("integrations.agent_runtime.promote")',
                "load = lambda name: name",
                'load("integrations.agent_runtime")',
            )
        ),
        encoding="utf-8",
    )

    forbidden = {
        module for module in _imported_modules(source_path, root=tmp_path) if _matches_deprecated_prefix(module)
    }

    assert forbidden == {"integrations.openclaw.runtime"}


def test_product_inventory_covers_present_and_future_top_level_roots() -> None:
    for path in (
        Path("main.py"),
        Path("examples/quickstart.py"),
        Path("projects/engine_v2/src/engine_v2/api/runner.py"),
        Path("future_product/runtime.py"),
    ):
        assert _is_product_python_path(path)

    for path in (
        Path("conftest.py"),
        Path("tests/test_runtime.py"),
        Path("projects/engine_v2/tests/test_runtime.py"),
        Path("integrations/agent_runtime/runtime.py"),
        Path("integrations/openclaw/runtime.py"),
    ):
        assert not _is_product_python_path(path)


def test_active_product_code_does_not_import_deprecated_integrations() -> None:
    violations: list[str] = []
    for path in _tracked_product_python_files():
        forbidden = sorted(module for module in _imported_modules(path) if _matches_deprecated_prefix(module))
        if forbidden:
            violations.append(f"{path.relative_to(ROOT).as_posix()} -> {forbidden}")

    assert violations == []
