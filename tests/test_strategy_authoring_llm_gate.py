from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from strategies.authoring import capability_payload, check_strategy_path, resolve_capabilities
from strategies.authoring import scaffold as scaffold_module
from tools import codex_strategy, full_quality_gate, llm_authoring_gate, run_curated_regression

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_CODEX_COMMANDS = frozenset({"backtest", "validate", "capabilities", "fields", "scaffold", "check", "compile"})
RETIRED_AUTHORING_TOKENS = (
    "TemplateRuntime",
    "_compute_stock_features",
    "_compute_stock_signals",
    "build_panel_feature_sources",
    "build_panel_features",
    "build_panel_signals",
    "create_strategy_class",
    "create_template_runtime",
    "panel_mode",
)
AUTHORING_DOCUMENTS = tuple(
    sorted(
        (
            ROOT / ".agents" / "skills" / "strategy-research" / "SKILL.md",
            ROOT / "README.md",
            ROOT / "docs" / "handbook.md",
            ROOT / "strategies" / "API.md",
            *(ROOT / "strategies" / "authoring" / "recipes").glob("*.md"),
            *(ROOT / "strategies" / "templates").glob("*.md"),
            ROOT / "tools" / "README.md",
        ),
        key=lambda path: str(path).casefold(),
    )
)
AUTHORING_SOURCES = tuple(
    sorted(
        (
            *(path for path in (ROOT / "strategies" / "templates").glob("*.py") if path.name != "guardrails.py"),
            *(ROOT / "strategies" / "templates" / "examples").glob("*.py"),
            *(ROOT / "strategies" / "authoring" / "skeletons").glob("*.tmpl"),
        ),
        key=lambda path: str(path).casefold(),
    )
)


def test_llm_authoring_documents_and_templates_do_not_teach_retired_contracts() -> None:
    offenders: list[str] = []
    for path in (*AUTHORING_DOCUMENTS, *AUTHORING_SOURCES):
        source = path.read_text(encoding="utf-8")
        for token in RETIRED_AUTHORING_TOKENS:
            if token in source:
                offenders.append(f"{path.relative_to(ROOT).as_posix()}: {token}")

    assert offenders == []


def test_iteration_diagnostic_contract_requires_authoring_and_runtime_validation() -> None:
    from tools.verify_changed import build_plan

    plan = build_plan(["core/iteration_diagnostics.py"])
    assert not plan.unknown_paths
    assert {"authoring", "offline_smoke", "perf"} <= set(plan.local_gates)


@pytest.mark.parametrize("profile", ["rule", "factor", "panel"])
def test_rendered_scaffolds_use_only_the_stable_strategy_api(profile: str, tmp_path: Path) -> None:
    source = scaffold_module._render_strategy(f"llm_gate_{profile}", profile, resolve_capabilities(profile))
    tree = ast.parse(source)
    implementation_imports = sorted(
        {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith(("backtest.", "strategies."))
            and node.module != "strategies.api"
        },
        key=str.casefold,
    )
    assert implementation_imports == []

    path = tmp_path / f"llm_gate_{profile}.py"
    path.write_text(source, encoding="utf-8")
    report = check_strategy_path(path, profile="draft")
    assert report["ok"] is True
    assert not any(issue.get("code") == "retired_panel_symbol" for issue in report.get("issues", ()))


@pytest.mark.parametrize("profile", ["rule", "factor", "panel"])
def test_dynamic_target_weight_scaffolds_use_only_the_stable_strategy_api(profile: str, tmp_path: Path) -> None:
    source = scaffold_module._render_strategy(
        f"llm_dynamic_{profile}", profile, resolve_capabilities(profile, ["target_weight_decision"])
    )
    tree = ast.parse(source)
    implementation_imports = sorted(
        {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith(("backtest.", "strategies."))
            and node.module != "strategies.api"
        },
        key=str.casefold,
    )
    assert implementation_imports == []
    assert "def compute_signals(" not in source
    assert "portfolio_num_j" not in source
    assert "portfolio_num_i" not in source
    assert "sort_spec" not in source

    path = tmp_path / f"llm_dynamic_{profile}.py"
    path.write_text(source, encoding="utf-8")
    report = check_strategy_path(path, profile="draft")
    assert report["ok"] is True


def test_capability_registry_only_advertises_current_public_surfaces() -> None:
    payload = json.dumps(capability_payload(), ensure_ascii=True, sort_keys=True)

    assert "strategies.base.BaseStrategy" not in payload
    for token in RETIRED_AUTHORING_TOKENS:
        assert token not in payload


def test_canonical_codex_command_set_remains_available() -> None:
    assert REQUIRED_CODEX_COMMANDS <= set(codex_strategy._COMMANDS)
    help_text = codex_strategy._build_top_parser().format_help()
    for command in sorted(REQUIRED_CODEX_COMMANDS, key=str.casefold):
        assert command in help_text


def test_llm_authoring_gate_keeps_contract_tool_and_engine_stages() -> None:
    steps = llm_authoring_gate.build_gate_steps()
    assert [step.name for step in steps] == ["authoring_contracts", "offline_backtest"]
    pytest_command = steps[0].display_command
    for path in (*llm_authoring_gate.AUTHORING_TESTS, *llm_authoring_gate.FACTOR_AUTHORING_TESTS):
        assert path in pytest_command
        assert (ROOT / path).is_file()
    assert "tests/test_agent_strategy_backtest_tool.py" in pytest_command
    assert "tests/test_codex_strategy_runtime.py" in pytest_command
    assert "tests/test_factor_authoring_tools.py" in pytest_command
    assert "web/tests/test_factor_templates_api.py" in pytest_command
    assert steps[1].display_command == "python -B tests/test_offline_smoke.py"


def test_llm_authoring_gate_remains_wired_into_repository_quality_gates() -> None:
    curated = run_curated_regression._build_command("llm_authoring")
    assert curated.command[1:] == ("tools/llm_authoring_gate.py",)

    commands = full_quality_gate.build_gate_commands(profile="quick")
    by_name = {command.name: command for command in commands}
    assert "llm_authoring_gate" in by_name
    assert by_name["llm_authoring_gate"].command[1:] == ("tools/llm_authoring_gate.py", "--skip-offline-smoke")
    assert "offline_smoke" in by_name
