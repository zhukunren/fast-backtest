from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from strategies.authoring import capability_payload, check_strategy_path, resolve_capabilities
from strategies.authoring import scaffold as scaffold_module
from tools import codex_strategy, full_quality_gate, llm_authoring_gate, run_curated_regression

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
REQUIRED_CODEX_COMMANDS = frozenset(
    {"backtest", "validate", "capabilities", "fields", "scaffold", "check", "compile", "contract"}
)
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
            *(ROOT / "strategies" / "templates").rglob("*.md"),
            ROOT / "tools" / "README.md",
            ROOT / "plugins/jshs-strategy-research/skills/strategy-research/SKILL.md",
        ),
        key=lambda path: str(path).casefold(),
    )
)
AUTHORING_SOURCES = tuple(
    sorted(
        (
            *(ROOT / "strategies" / "templates").glob("*.py"),
            *(ROOT / "strategies" / "templates" / "examples").rglob("*.py"),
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

    plan = build_plan(["src/core/research/diagnostics.py"])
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


def test_capability_catalog_is_generated_from_current_registry() -> None:
    from strategies.authoring.documentation import render_capability_catalog

    home = ROOT / "strategies/templates"
    assert (home / "CAPABILITIES.md").read_text(encoding="utf-8") == render_capability_catalog()
    catalog = capability_payload(runtime_id="v1")
    for record in catalog["capabilities"]:
        target = (ROOT / record["recipe"]).resolve()
        assert target.is_file() and target.is_relative_to(home.resolve()), record["id"]
        for recipe in record["recipes"]:
            assert (ROOT / recipe).is_file(), recipe


def test_authoring_home_is_included_in_strategy_package_data() -> None:
    import tomllib

    configuration = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    package = ROOT / "strategies"
    patterns = configuration["tool"]["setuptools"]["package-data"]["strategies"]
    included = {path.resolve() for pattern in patterns for path in package.glob(pattern) if path.is_file()}
    documents = {path.resolve() for path in (package / "templates").rglob("*.md")}
    assert documents <= included, sorted(str(path) for path in documents - included)


def test_authoring_home_and_legacy_navigation_have_valid_links() -> None:
    import re
    from urllib.parse import unquote, urlsplit

    home = ROOT / "strategies/templates"
    pages = [*home.rglob("*.md"), ROOT / "strategies/API.md", *(ROOT / "strategies/authoring/recipes").glob("*.md")]
    for path in sorted(pages, key=lambda item: str(item).casefold()):
        source = path.read_text(encoding="utf-8")
        if "Status: navigation-only" in source:
            assert "```" not in source, f"legacy page duplicates examples: {path}"
        for raw in re.findall(r"\]\(([^)\s]+)\)", source):
            link = urlsplit(raw)
            if link.scheme:
                continue
            target = (path.parent / unquote(link.path)).resolve() if link.path else path.resolve()
            assert target.is_file(), f"broken author link: {path} -> {raw}"
            if link.fragment:
                content = target.read_text(encoding="utf-8")
                anchors = set(re.findall(r'<a\s+id="([^"]+)"', content))
                plain = re.sub(r"```.*?```", "", content, flags=re.DOTALL)
                for heading in re.findall(r"^#{1,6}\s+(.+)$", plain, flags=re.MULTILINE):
                    anchors.add(re.sub(r"[^\w\- ]", "", heading.replace("`", "").lower()).replace(" ", "-"))
                assert unquote(link.fragment) in anchors, f"broken author anchor: {path} -> {raw}"


def test_published_capability_commands_reference_registered_ids() -> None:
    import re

    ids = {record["id"] for record in capability_payload()["capabilities"]}
    for path in AUTHORING_DOCUMENTS:
        source = path.read_text(encoding="utf-8")
        for command in re.findall(r"^.*(?:codex_strategy\.py|contract --).*?$", source, flags=re.MULTILINE):
            if " fields " in command:
                continue
            for value in re.findall(r"--(?:capability|id)\s+([a-z][a-z0-9_]*)", command):
                assert value in ids, f"retired/unknown capability {value!r} in {path}"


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
    assert "tests/authoring/test_agent_strategy_backtest_tool.py" in pytest_command
    assert "tests/authoring/test_codex_strategy_runtime.py" in pytest_command
    assert "tests/strategies/test_publication_product_panel_contract.py" in pytest_command
    assert "tests/web/test_web_strategy_inventory.py" in pytest_command
    assert "tests/factors/test_factor_authoring_tools.py" in pytest_command
    assert "tests/web/test_factor_templates_api.py" in pytest_command
    assert steps[1].display_command == "python -B tests/test_offline_smoke.py"


def test_llm_authoring_gate_remains_wired_into_repository_quality_gates() -> None:
    curated = run_curated_regression._build_command("llm_authoring")
    assert curated.command[1:] == ("tools/llm_authoring_gate.py",)

    commands = full_quality_gate.build_gate_commands(profile="quick")
    by_name = {command.name: command for command in commands}
    assert "llm_authoring_gate" in by_name
    assert by_name["llm_authoring_gate"].command[1:] == ("tools/llm_authoring_gate.py", "--skip-offline-smoke")
    assert "offline_smoke" in by_name
