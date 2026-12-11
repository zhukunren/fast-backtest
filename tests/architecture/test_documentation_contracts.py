from __future__ import annotations

import ast
import configparser
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


pytestmark = pytest.mark.unit

FULL_WORKSPACE_AVAILABLE = (ROOT / "config" / "config.ini").is_file()

ACTIVE_DOCS = (
    ROOT / "README.md",
    ROOT / "tools" / "README.md",
    ROOT / "docs" / "README.md",
    ROOT / "docs" / "CHANGE_RECIPES.md",
    ROOT / "docs" / "PRODUCT_BOUNDARY.md",
    ROOT / "docs" / "handbook.md",
    ROOT / "docs" / "full" / "README.md",
    ROOT / "docs" / "full" / "data_onboarding.md",
    ROOT / "docs" / "full" / "web.md",
    ROOT / "docs" / "full" / "engine_boundary.md",
    ROOT / "docs" / "full" / "release_candidate.md",
    ROOT / "docs" / "architecture" / "CURRENT_ARCHITECTURE.md",
    ROOT / "docs/architecture/RUNTIME_LAYERS.md",
    ROOT / "docs/architecture/SESSION_AND_ENGINES.md",
    ROOT / "docs/architecture/PANEL_AND_CACHE.md",
    ROOT / "docs/architecture/WEB_AND_RESULTS.md",
    ROOT / "docs/architecture/VALIDATION_BOUNDARY.md",
    ROOT / "docs" / "architecture" / "README.md",
    ROOT / "docs" / "architecture" / "DIAGRAMS.md",
    ROOT / "docs" / "architecture" / "MAINTAINABILITY_DEBT_REGISTER.md",
    ROOT / "docs" / "architecture" / "V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md",
    ROOT / "docs" / "validation" / "long_window.md",
    ROOT / "docs" / "validation" / "pydantic.md",
    ROOT / "web" / "README.md",
    ROOT / "web" / "docs" / "README.md",
    ROOT / "strategies" / "templates" / "README.md",
    ROOT / "strategies" / "templates" / "CAPABILITIES.md",
    ROOT / "strategies" / "templates" / "CONTRACT.md",
    *(ROOT / "strategies/templates/reference").glob("*.md"),
)

ACTIVE_DOCS = tuple(path for path in ACTIVE_DOCS if path.is_file())
RETIRED_INTERNAL_DOCS = (
    ROOT / "docs" / "ACTIVE_ENTRYPOINTS.md",
    ROOT / "docs" / "internal_workspace.md",
    ROOT / "docs" / "agent" / "archive" / "README.md",
    ROOT / "docs" / "architecture" / "COMPOSABLE_BACKTEST_ENGINE_REFACTOR_2026-07-14.md",
    ROOT / "docs" / "architecture" / "ARTIFACT_SCHEMA_ENGINE_REGISTRY_IMPLEMENTATION_PLAN_2026-07-26.md",
    ROOT / "docs" / "architecture" / "DATA_INDEPENDENT_QUALITY_IMPROVEMENT_PLAN_2026-07-26.md",
    ROOT / "docs" / "architecture" / "PROJECT_9_SCORE_READINESS.md",
    ROOT / "docs" / "architecture" / "REPOSITORY_SLIM_BOUNDARY_2026-05-26.md",
    ROOT / "docs" / "architecture" / "PANEL_HYBRID_EXECUTION_IMPLEMENTATION_PLAN_2026-08-05.md",
    ROOT / "docs" / "architecture" / "S8_DECISION_PROGRAM_MIGRATION_BOUNDARY_2026-08-25.md",
    ROOT / "docs" / "architecture" / "UNIFIED_FACTOR_RESEARCH_RUNTIME_BREAKING_REFACTOR_PLAN_2026-08-25.md",
    ROOT / "docs" / "architecture" / "V1_UNIFIED_BREAKING_CUTOVER_PLAN_2026-07-28.md",
    ROOT / "docs" / "architecture" / "V1_DEBT_ARCHITECTURE_IMPLEMENTATION_PLAN_2026-07-24.md",
    ROOT / "docs" / "architecture" / "V1_BREAKING_REFACTOR_EXECUTION_PLAN_2026-07-28.md",
    ROOT / "docs" / "architecture" / "PANEL_ONLY_STRATEGY_CUTOVER_PLAN_2026-07-28.md",
    ROOT / "docs" / "agent" / "CODEX_STRATEGY_ITERATION_REDESIGN_PROPOSAL.md",
    ROOT / "docs" / "claude改进计划" / "PRACTICAL_IMPROVEMENT_PLAN_2026-08-24.md",
    ROOT / "docs" / "claude改进计划" / "REFACTORING_INDEX.md",
    ROOT / "web" / "docs" / "WEB_CACHE_GENERATION_PLAN_2026-07-16.md",
    ROOT / "CLEANUP_GUIDE.md",
    ROOT / "research" / "papers" / "chinese_journal_submission" / "cas_zone3_manuscript.md",
    ROOT / "research" / "papers" / "chinese_journal_submission" / "DELIVERY_CHECKLIST.md",
)
ACTIVE_AGENT_DOC_NAMES = {
    "AGENT_STRATEGY_BACKTEST_RUNNER.md",
    "CODEX_ONLY_WORKFLOW.md",
    "CODEX_PLUGIN.md",
    "README.md",
    "STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md",
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _require_full_workspace() -> None:
    if not FULL_WORKSPACE_AVAILABLE:
        pytest.skip("internal workspace docs are not present in the public snapshot")


def test_active_docs_point_to_current_source_of_truth() -> None:
    root_readme = _read(ROOT / "README.md")
    assert root_readme.startswith("# JSHS")
    assert "Complete daily A-share backtesting workspace" in root_readme
    assert "supported source surface: the complete V1 workspace" in root_readme
    assert "python tools\\export_full_repo.py" in root_readme
    assert "from jshs import Backtest, Broker, Strategy" not in root_readme
    assert "tools\\export_public_repo.py" not in root_readme
    assert "主项目只保留 V1 引擎" not in root_readme
    assert (ROOT / "src" / "backtest" / "engines" / "registry.py").is_file()
    assert not (ROOT / "src" / "jshs").exists()
    assert not (ROOT / "docs" / "public").exists()

    if not FULL_WORKSPACE_AVAILABLE:
        return

    docs_index = _read(ROOT / "docs" / "README.md")
    handbook = _read(ROOT / "docs" / "handbook.md")
    architecture_index = _read(ROOT / "docs" / "architecture" / "README.md")

    for token in (
        "`docs/PRODUCT_BOUNDARY.md`",
        "`docs/CHANGE_RECIPES.md`",
        "`docs/handbook.md`",
        "`docs/architecture/CURRENT_ARCHITECTURE.md`",
        "`docs/architecture/DIAGRAMS.md`",
        "`tools/README.md`",
        "`web/README.md`",
    ):
        assert token in docs_index

    assert "python main.py" in docs_index
    assert "`../engine_v2/`" in handbook
    assert "`docs/archive/README.md`" in docs_index
    assert "`docs/architecture/CURRENT_ARCHITECTURE.md`" in architecture_index
    old_plan_names = (
        "V1_DESIGN_IMPROVEMENT_PLAN_2026-07-28.md",
        "V1_BREAKING_REFACTOR_EXECUTION_PLAN_2026-07-28.md",
        "PANEL_ONLY_STRATEGY_CUTOVER_PLAN_2026-07-28.md",
    )
    markdown_docs = sorted((ROOT / "docs").rglob("*.md"), key=lambda path: str(path).casefold())
    for old_plan_name in old_plan_names:
        assert old_plan_name not in docs_index
        assert old_plan_name not in architecture_index
        assert not (ROOT / "docs" / "architecture" / old_plan_name).exists()
        for path in markdown_docs:
            assert old_plan_name not in _read(path), f"stale plan reference in {path}"
    assert "DATA_INDEPENDENT_QUALITY_IMPROVEMENT_PLAN_2026-07-26.md" not in docs_index
    assert "DATA_INDEPENDENT_QUALITY_IMPROVEMENT_PLAN_2026-07-26.md" not in architecture_index
    assert "`docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md`" in docs_index
    assert "`docs/architecture/V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md`" in architecture_index
    assert "V1_DEBT_ARCHITECTURE_IMPLEMENTATION_PLAN_2026-07-24.md" not in docs_index
    assert "V1_DEBT_ARCHITECTURE_IMPLEMENTATION_PLAN_2026-07-24.md" not in architecture_index


def test_v1_debt_closeout_has_persistent_evidence_contract() -> None:
    _require_full_workspace()
    closeout = _read(ROOT / "docs" / "architecture" / "V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md")

    assert "v1-debt-architecture-closeout-2026-07-25" in closeout
    assert "annotated Git tag" in closeout
    assert "git for-each-ref" in closeout
    for classification in (
        "completed_offline_engineering_evidence",
        "deferred_external_data",
        "not_production_capital_certification",
    ):
        assert classification in closeout


def test_full_release_candidate_requires_commit_bound_structured_evidence() -> None:
    _require_full_workspace()
    release_candidate = _read(ROOT / "docs" / "full" / "release_candidate.md")

    for token in (
        "git status --short",
        "$fullGateSha = git rev-parse HEAD",
        "--profile full",
        "--include-web-build",
        "--include-topn-slice",
        "--json-out $fullGateReport",
        "validate_full_gate_report.py",
        "--expected-commit $fullGateSha",
        "--require-web-build",
        "--require-topn-slice",
        "identity change",
    ):
        assert token in release_candidate


def test_active_agent_doc_surface_stays_bounded() -> None:
    _require_full_workspace()
    agent_root = ROOT / "docs" / "agent"
    actual = {path.name for path in agent_root.glob("*.md")}
    assert actual == ACTIVE_AGENT_DOC_NAMES


def test_superseded_docs_stay_out_of_the_active_tree() -> None:
    _require_full_workspace()
    restored = [str(path.relative_to(ROOT)) for path in RETIRED_INTERNAL_DOCS if path.exists()]
    assert restored == []


def test_default_strategy_entrypoint_is_validated_or_builtin() -> None:
    _require_full_workspace()
    parser = configparser.ConfigParser(inline_comment_prefixes=("#", ";"))
    parser.read(ROOT / "config" / "config.ini", encoding="utf-8")

    raw_module = parser.get("strategy", "module")
    normalized = raw_module.replace("\\", "/").strip()

    assert not normalized.startswith("strategy_library/generated/")
    assert normalized.startswith(("strategy_library/validated/", "strategy_library/builtin/"))
    if normalized.endswith(".py"):
        assert (ROOT / normalized).is_file()


def test_quick_regression_commands_have_one_canonical_source() -> None:
    _require_full_workspace()
    expected_lines = (
        "python tools/run_curated_regression.py --group unit",
        "python tools/run_curated_regression.py --group integration",
        "python tools/run_curated_regression.py --group e2e",
    )
    handbook = _read(ROOT / "docs" / "handbook.md")
    for line in expected_lines:
        assert line in handbook

    for path in (ROOT / "docs" / "README.md", ROOT / "docs" / "architecture" / "README.md"):
        text = _read(path)
        assert "`docs/handbook.md`" in text
        for line in expected_lines:
            assert line not in text, f"{path.relative_to(ROOT)} duplicates {line}"


def test_runtime_guides_link_to_existing_canonical_contract_anchors() -> None:
    _require_full_workspace()
    canonical = ROOT / "docs/architecture/CURRENT_ARCHITECTURE.md"
    anchors = {"session-execution-contract", "execution-policies", "panel-ownership"}
    source = _read(canonical)
    for anchor in anchors:
        assert f'<a id="{anchor}"></a>' in source
    for guide in (ROOT / "README.md", ROOT / "docs/handbook.md"):
        observed = set()
        for target, anchor in re.findall(r"\]\(([^)\s]+)#([^)]*)\)", _read(guide)):
            if anchor in anchors:
                assert (guide.parent / target).resolve() == canonical.resolve()
                observed.add(anchor)
        assert observed == anchors


def test_target_weight_risk_guides_point_to_the_strategy_contract() -> None:
    _require_full_workspace()
    contract = ROOT / "strategies/templates/reference/target_weight.md"
    assert "## 实际账户 NAV/DD 风控" in _read(contract).splitlines()
    for relative in (
        "README.md",
        "web/README.md",
        "docs/README.md",
        "docs/architecture/CURRENT_ARCHITECTURE.md",
        "docs/validation/pydantic.md",
    ):
        guide = ROOT / relative
        targets = re.findall(r"\]\(([^)\s#]+)#实际账户-navdd-风控\)", _read(guide))
        assert targets and all((guide.parent / target).resolve() == contract for target in targets), relative


def test_validation_progress_has_one_usage_owner_and_keeps_evidence_boundary() -> None:
    _require_full_workspace()
    handbook = _read(ROOT / "docs/handbook.md")
    assert "--heartbeat-seconds 10" in handbook
    assert "不是总耗时百分比" in handbook
    assert "心跳不进入子进程的原始 stdout/stderr" in handbook
    index = _read(ROOT / "docs/README.md")
    assert "不在索引重复测试数量" in index
    assert "--heartbeat-seconds 10" not in index


def test_active_docs_do_not_describe_removed_main_project_surfaces() -> None:
    forbidden = (
        "RUN_ENGINE",
        "run.engine",
        "v2_runner_mode",
        "V2_RULE_MODULE",
        "/api/v2",
        "Codex 终端",
        "AI Web",
        "projects/factor_research/factorlab/",
        "projects/factor_research/factors/",
        "factor_driven_template.py",
        "v2_panel_strategy_template.py",
        "v2_rule_template.py",
        "tools/v2_",
        "src/app/engine_v2_session_runner.py",
        "src/app/session_engine_selector.py",
        "web/codex_bridge.py",
        "web/backtest_runner.py",
    )
    violations: list[str] = []
    for path in ACTIVE_DOCS:
        text = _read(path)
        found = [token for token in forbidden if token in text]
        if found:
            violations.append(f"{path.relative_to(ROOT)} -> {found}")
    assert violations == []


def test_active_docs_preserve_v2_as_independent_project_only() -> None:
    _require_full_workspace()
    allowed_files = (
        ROOT / "docs" / "README.md",
        ROOT / "docs" / "PRODUCT_BOUNDARY.md",
        ROOT / "docs" / "handbook.md",
        ROOT / "docs" / "architecture" / "CURRENT_ARCHITECTURE.md",
        ROOT / "docs" / "architecture" / "README.md",
        ROOT / "docs" / "validation" / "pydantic.md",
    )
    for path in allowed_files:
        text = _read(path)
        if "V2" in text:
            assert any(token in text for token in ("独立", "isolated", "independent"))
            assert any(token in text for token in ("../engine_v2", "D:\\项目\\engine_v2"))


def test_web_docs_stay_within_product_boundary() -> None:
    _require_full_workspace()
    readme = _read(ROOT / "web" / "README.md")
    docs_index = _read(ROOT / "web" / "docs" / "README.md")

    assert "策略库" in readme
    assert "维护台" in readme
    assert "WEB_ADMIN_TOKEN" in readme
    assert "POST /api/admin/strategies/upload" in readme
    assert "PATCH /api/admin/strategies/<name>" in readme
    assert "可恢复删除" in readme
    assert "静态源码风险筛查" in readme
    assert "不是沙箱" in readme
    assert "代码执行凭据" in readme
    assert "明文 HTTP" in readme
    assert "WEB_SERVE_MODE" in readme
    assert "Waitress" in readme
    assert "`/strategies/<name>`" in readme
    assert "`/strategies/compare?names=a,b`" in readme
    assert "`/strategy/<name>`" not in readme
    assert "`/compare?names=a,b`" not in readme
    assert "AI 终端" not in readme
    assert "V2 API" not in readme
    assert "CODEX_TERMINAL_BRIDGE" not in docs_index
    assert not (ROOT / "web" / "docs" / "CODEX_TERMINAL_BRIDGE_PLAN_2026-05-26.md").exists()
    assert not (ROOT / "docs" / "ai").exists()

    frontend_readme = _read(ROOT / "web" / "frontend" / "README.md")
    assert "`/strategies/<name>`" in frontend_readme
    assert "`/strategy/<name>`" not in frontend_readme


def test_validation_docs_index_mentions_performance_budget_example() -> None:
    _require_full_workspace()
    docs_index = _read(ROOT / "docs" / "README.md")
    validation_index = _read(ROOT / "docs" / "validation" / "README.md")

    assert "`docs/validation/README.md`" in docs_index
    assert "`performance_budget.example.json`" in validation_index
    assert "`tools/performance_budget.py`" in validation_index
    assert "`long_window.md`" in validation_index
    assert "`tools/run_long_window_validation.py`" in validation_index
    assert (ROOT / "docs" / "validation" / "performance_budget.example.json").is_file()
    assert (ROOT / "docs" / "validation" / "long_window.md").is_file()


def test_v2_project_does_not_import_main_project_packages() -> None:
    v2_src = ROOT.parent / "engine_v2" / "src"
    if not v2_src.is_dir():
        pytest.skip("external engine_v2 project not present")
    forbidden_prefixes = (
        "app",
        "backtest",
        "config",
        "core",
        "data",
        "runtime_lifecycle",
        "strategies",
        "strategy_library",
        "trading",
        "web",
    )
    violations: list[str] = []
    for path in sorted(v2_src.rglob("*.py"), key=lambda p: str(p).casefold()):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                imports.add(node.module)
        found = [
            module
            for module in imports
            if any(module == prefix or module.startswith(f"{prefix}.") for prefix in forbidden_prefixes)
        ]
        if found:
            violations.append(f"{path} -> {found}")
    assert violations == []
