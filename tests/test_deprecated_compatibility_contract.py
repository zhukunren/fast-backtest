from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import operator
from pathlib import Path
import subprocess
import sys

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
DEPRECATED_IMPORT_PREFIXES = (
    "integrations.agent_runtime",
    "integrations.openclaw",
)
COMPATIBILITY_SOURCE_PREFIXES = {
    ("integrations", "agent_runtime"),
    ("integrations", "openclaw"),
}
NON_PRODUCT_PATH_PARTS = frozenset({"tests", "tests_support"})


pytestmark = pytest.mark.unit


def _subcommand_names(parser: argparse.ArgumentParser) -> tuple[str, ...]:
    action = next(item for item in parser._actions if isinstance(item, argparse._SubParsersAction))
    return tuple(action.choices)


def _matches_deprecated_prefix(module: str) -> bool:
    return any(module == prefix or module.startswith(f"{prefix}.") for prefix in DEPRECATED_IMPORT_PREFIXES)


def _literal_string(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _literal_string(node.left)
        right = _literal_string(node.right)
        if left is not None and right is not None:
            return left + right
    if isinstance(node, ast.JoinedStr):
        values = [_literal_string(value) for value in node.values]
        if all(value is not None for value in values):
            return "".join(value for value in values if value is not None)
    return None


def _call_string_argument(
    node: ast.Call,
    *,
    position: int,
    keyword: str,
) -> str | None:
    if len(node.args) > position:
        return _literal_string(node.args[position])
    for item in node.keywords:
        if item.arg == keyword:
            return _literal_string(item.value)
    return None


def _call_argument(node: ast.Call, *, position: int, keyword: str) -> ast.AST | None:
    if len(node.args) > position:
        return node.args[position]
    for item in node.keywords:
        if item.arg == keyword:
            return item.value
    return None


def _dynamic_import_aliases(tree: ast.AST) -> tuple[set[str], set[str]]:
    module_aliases: set[str] = set()
    function_aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "importlib":
                    module_aliases.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == "importlib":
            for alias in node.names:
                if alias.name == "import_module":
                    function_aliases.add(alias.asname or alias.name)
    return module_aliases, function_aliases


def _dynamic_import_kind(
    node: ast.Call,
    *,
    module_aliases: set[str],
    function_aliases: set[str],
) -> str | None:
    if isinstance(node.func, ast.Name):
        if node.func.id == "__import__":
            return "builtin"
        if node.func.id in function_aliases:
            return "import_module"
    if (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "import_module"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in module_aliases
    ):
        return "import_module"
    return None


def _resolve_dynamic_import(module: str, package: str | None) -> str:
    if not module.startswith("."):
        return module
    if not package:
        return module
    try:
        return importlib.util.resolve_name(module, package)
    except (ImportError, ValueError):
        return module


def _source_module_names(path: Path, *, root: Path) -> tuple[str, str]:
    relative = path.relative_to(root).with_suffix("")
    parts = list(relative.parts)
    is_package = bool(parts and parts[-1] == "__init__")
    if is_package:
        parts.pop()
    module = ".".join(parts)
    package_parts = parts if is_package else parts[:-1]
    return module, ".".join(package_parts)


def _dynamic_package_argument(node: ast.Call, *, path: Path, root: Path) -> str | None:
    argument = _call_argument(node, position=1, keyword="package")
    literal = _literal_string(argument)
    if literal is not None:
        return literal
    module_name, package_name = _source_module_names(path, root=root)
    if isinstance(argument, ast.Name) and argument.id == "__package__":
        return package_name
    if isinstance(argument, ast.Name) and argument.id == "__name__":
        return module_name
    return None


def _imported_modules(path: Path, *, root: Path = ROOT) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    module_aliases, function_aliases = _dynamic_import_aliases(tree)
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                package_parts = list(path.relative_to(root).parent.parts)
                keep_parts = max(0, len(package_parts) - node.level + 1)
                base_parts = package_parts[:keep_parts]
                if node.module:
                    base_parts.extend(node.module.split("."))
                base_module = ".".join(base_parts)
            else:
                base_module = node.module or ""
            if base_module:
                modules.add(base_module)
            modules.update(
                f"{base_module}.{alias.name}" if base_module else alias.name
                for alias in node.names
                if alias.name != "*"
            )
        elif isinstance(node, ast.Call):
            import_kind = _dynamic_import_kind(
                node,
                module_aliases=module_aliases,
                function_aliases=function_aliases,
            )
            if import_kind is None:
                continue
            module = _call_string_argument(node, position=0, keyword="name")
            if module is None:
                continue
            package = None
            if import_kind == "import_module":
                package = _dynamic_package_argument(node, path=path, root=root)
            modules.add(_resolve_dynamic_import(module, package))
    return modules


def _is_product_python_path(path: Path) -> bool:
    folded_parts = tuple(part.casefold() for part in path.parts)
    if path.suffix.casefold() != ".py":
        return False
    if path.name.casefold() == "conftest.py":
        return False
    if any(part in NON_PRODUCT_PATH_PARTS for part in folded_parts):
        return False
    return tuple(folded_parts[:2]) not in COMPATIBILITY_SOURCE_PREFIXES


def _tracked_product_python_files() -> list[Path]:
    completed = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.py"],
        cwd=str(ROOT),
        capture_output=True,
        check=True,
    )
    relative_paths = [
        Path(item.decode("utf-8", errors="surrogateescape"))
        for item in completed.stdout.split(b"\0")
        if item
    ]
    product_paths = [path for path in relative_paths if _is_product_python_path(path)]
    return [ROOT / path for path in sorted(product_paths, key=lambda item: str(item).casefold())]


def _compatibility_module_names() -> tuple[str, ...]:
    paths = [ROOT / "integrations" / "deprecated_compatibility.py"]
    for dirname in ("agent_runtime", "openclaw"):
        paths.extend((ROOT / "integrations" / dirname).glob("*.py"))
    modules: set[str] = set()
    for path in paths:
        parts = list(path.relative_to(ROOT).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        modules.add(".".join(parts))
    return tuple(sorted(modules, key=str.casefold))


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
    assert _subcommand_names(agent_cli.build_parser()) == AGENT_RUNTIME_CLI_COMMANDS


def test_other_compatibility_command_and_route_sets_are_frozen() -> None:
    assert _subcommand_names(agent_mcp.build_parser()) == AGENT_RUNTIME_MCP_COMMANDS
    assert _subcommand_names(openclaw_cli.build_parser()) == OPENCLAW_CLI_COMMANDS
    assert _subcommand_names(openclaw_workflow.build_parser()) == OPENCLAW_WORKFLOW_COMMANDS
    assert OPENCLAW_HTTP_ROUTES == (
        ("GET", "/health"),
        ("POST", "/validate"),
        ("POST", "/backtest"),
        ("POST", "/workflow/init"),
        ("POST", "/workflow/full"),
    )


def test_agent_runtime_mcp_tool_set_is_frozen() -> None:
    assert tuple(tool["name"] for tool in agent_mcp._tool_catalog()) == AGENT_RUNTIME_MCP_TOOLS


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


def test_deprecated_compatibility_imports_emit_no_output_or_warnings() -> None:
    imports = "; ".join(f"import {module}" for module in _compatibility_module_names())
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
                "import importlib as loader",
                "from importlib import import_module as load_module",
                'loader.import_module(name="integrations." + "agent_runtime")',
                'load_module(".openclaw", package="integrations")',
                '__import__(name=f"integrations.openclaw")',
            )
        ),
        encoding="utf-8",
    )

    assert {
        "integrations.agent_runtime",
        "integrations.openclaw",
    }.issubset(_imported_modules(source_path, root=tmp_path))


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
