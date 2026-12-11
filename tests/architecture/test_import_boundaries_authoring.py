from __future__ import annotations

import ast
import subprocess

import pytest

from tests.architecture.test_import_boundaries import (
    ROOT,
    _absolute_imported_modules,
    _imported_modules,
    _is_ignored_source_scan_path,
    _iter_python_files,
    _module_matches_prefix,
    _run_python_json,
)

pytestmark = pytest.mark.integration


def test_strategy_author_modules_use_only_strategies_api() -> None:
    author_files = [
        *sorted((ROOT / "strategy_library").rglob("*.py"), key=lambda path: str(path).casefold()),
        ROOT / "strategies" / "templates" / "factor_template.py",
        ROOT / "strategies" / "templates" / "iterative_template.py",
        ROOT / "strategies" / "templates" / "template.py",
        *sorted((ROOT / "strategies" / "templates" / "examples").rglob("*.py"), key=lambda path: str(path).casefold()),
    ]
    violations: list[str] = []
    for path in author_files:
        if not path.is_file() or _is_ignored_source_scan_path(path):
            continue
        forbidden = sorted(
            module
            for module in _absolute_imported_modules(path)
            if _module_matches_prefix(module, "strategies") and module != "strategies.api"
        )
        if forbidden:
            violations.append(f"{path.relative_to(ROOT)} -> {forbidden}")

    assert violations == []


def test_main_project_code_has_no_static_research_imports():
    targets = [
        ROOT / "src" / "app",
        ROOT / "src" / "backtest",
        ROOT / "config",
        ROOT / "src" / "core",
        ROOT / "data",
        ROOT / "strategies",
        ROOT / "strategy_library",
        ROOT / "tools",
        ROOT / "web",
        ROOT / "tests" / "support",
    ]
    for base in targets:
        for path in sorted(
            (p for p in base.rglob("*.py") if not _is_ignored_source_scan_path(p)), key=lambda p: str(p).casefold()
        ):
            imported = _imported_modules(path)
            assert all(not module.startswith("research") for module in imported), str(path.relative_to(ROOT))
            assert all(not module.startswith("projects." + "factor_research") for module in imported), str(
                path.relative_to(ROOT)
            )


def test_main_project_v2_bridge_entrypoints_stay_removed() -> None:
    removed_paths = (
        ROOT / "src" / "app" / "session_engine_selector.py",
        ROOT / "src" / "app" / "engine_v2_session_runner.py",
        ROOT / "src" / "app" / "engine_v2_rule_loader.py",
        ROOT / "tools" / "strategy_authoring" / "v2_signal_contract.py",
        ROOT / "tools" / "strategy_authoring" / "v2_rule_contract.py",
        ROOT / "tests" / "support" / "v2_runtime_smoke.py",
        ROOT / "tools" / "v2_acceptance_support.py",
        ROOT / "tools" / "real_backtest_acceptance_matrix.py",
        ROOT / "projects" / "engine_v2" / "src" / "engine_v2" / "adapters" / "production" / "consumer_cutover.py",
        ROOT / "projects" / "engine_v2" / "src" / "engine_v2" / "adapters" / "shadow_v1_bridge.py",
    )
    assert [str(path.relative_to(ROOT)) for path in removed_paths if path.exists()] == []
    assert not (ROOT / "strategy_authoring").exists()


def test_engine_v2_source_does_not_import_main_project_packages() -> None:
    v2_src = ROOT.parent / "engine_v2" / "src"
    if not v2_src.is_dir():
        pytest.skip("external engine_v2 project not present")
    forbidden_prefixes = ("app", "backtest", "config", "core", "data", "strategies", "trading", "web")
    violations: list[str] = []
    for path in sorted(v2_src.rglob("*.py"), key=lambda p: str(p).casefold()):
        imported = _absolute_imported_modules(path)
        forbidden = sorted(
            module
            for module in imported
            if any(_module_matches_prefix(module, prefix) for prefix in forbidden_prefixes)
        )
        if forbidden:
            violations.append(f"{path} -> {forbidden}")

    assert violations == []


def test_web_entrypoints_use_direct_web_owners_without_library_facade():
    assert not (ROOT / "web" / "library.py").exists()
    server_imported = _imported_modules(ROOT / "web" / "server.py")
    execution_imported = _imported_modules(ROOT / "web" / "execution.py")

    assert {"web.domains.library.results", "web.domains.library.catalog", "web.library.runtime"} <= server_imported
    assert "app.backtest_session_service" in execution_imported


def test_app_package_import_stays_lightweight() -> None:
    state = _run_python_json(
        """
import json
import sys
import app
print(json.dumps({
    "config": "config" in sys.modules,
    "config.app_config": "config.app_config" in sys.modules,
    "app.backtest_session_service": "app.backtest_session_service" in sys.modules,
    "backtest.orchestration": "backtest.orchestration" in sys.modules,
}))
"""
    )

    assert state == {
        "config": False,
        "config.app_config": False,
        "app.backtest_session_service": False,
        "backtest.orchestration": False,
    }


def test_main_module_import_stays_lightweight() -> None:
    state = _run_python_json(
        """
import json
import sys
import main
print(json.dumps({
    "app": "app" in sys.modules,
    "config": "config" in sys.modules,
    "backtest.orchestration": "backtest.orchestration" in sys.modules,
}))
"""
    )

    assert state == {"app": False, "config": False, "backtest.orchestration": False}


def test_web_module_entry_import_stays_lightweight() -> None:
    state = _run_python_json(
        """
import json
import sys
import web.__main__
print(json.dumps({
    "web.server": "web.server" in sys.modules,
    "web.library": "web.library" in sys.modules,
    "config": "config" in sys.modules,
}))
"""
    )

    assert state == {"web.server": False, "web.library": False, "config": False}


def test_validate_strategy_tool_import_stays_lightweight() -> None:
    state = _run_python_json(
        """
import json
import sys
import tools.validate_strategy
print(json.dumps({
    "config": "config" in sys.modules,
    "app.strategy_validation_service": "app.strategy_validation_service" in sys.modules,
    "backtest.orchestration": "backtest.orchestration" in sys.modules,
}))
"""
    )

    assert state == {"config": False, "app.strategy_validation_service": False, "backtest.orchestration": False}


def test_check_topn_slice_tool_import_stays_lightweight() -> None:
    state = _run_python_json(
        """
import json
import sys
import tools.check_topn_slice
print(json.dumps({
    "config": "config" in sys.modules,
    "pandas": "pandas" in sys.modules,
}))
"""
    )

    assert state == {"config": False, "pandas": False}


def test_run_curated_regression_tool_import_stays_lightweight() -> None:
    state = _run_python_json(
        """
import json
import sys
import tools.run_curated_regression
print(json.dumps({
    "config": "config" in sys.modules,
    "backtest.orchestration": "backtest.orchestration" in sys.modules,
    "pandas": "pandas" in sys.modules,
    "pytest": "pytest" in sys.modules,
}))
"""
    )

    assert state == {"config": False, "backtest.orchestration": False, "pandas": False, "pytest": False}


def test_session_metadata_updates_are_centralized_in_helper():
    bootstrap_imported = _imported_modules(ROOT / "src" / "app" / "runtime_bootstrap_service.py")
    session_imported = _imported_modules(ROOT / "src" / "app" / "backtest_session_service.py")

    assert "session_metadata" in bootstrap_imported
    assert "session_metadata" in session_imported


def test_strategy_validation_service_uses_session_and_protocol_components():
    imported = _imported_modules(ROOT / "src" / "app" / "strategy_validation_service.py")

    assert "strategy_validation.models" in imported
    assert "strategy_validation.protocol" in imported
    assert "strategy_validation.runner" not in imported
    assert {"backtest_session_service", "runtime_request", "diagnostics_service"}.issubset(imported)
    assert not (ROOT / "src" / "app" / "strategy_validation" / "runner.py").exists()
    assert not any(
        _module_matches_prefix(module, prefix) for module in imported for prefix in ("web", "tools", "factor_runtime")
    )
    assert "strategy_validation.gates" in imported
    assert "strategy_validation.reporting" in imported


def test_diagnostics_service_uses_backtest_reporting_without_business_entrypoints():
    imported = _imported_modules(ROOT / "src" / "app" / "diagnostics_service.py")

    assert "backtest.reporting.diagnostics" in imported
    assert "diagnostics.multi_start" in imported
    assert not any(
        _module_matches_prefix(module, prefix) for module in imported for prefix in ("web", "tools", "factor_runtime")
    )


def test_run_summary_service_uses_result_and_reporting_contracts():
    imported = _imported_modules(ROOT / "src" / "app" / "run_summary_service.py")

    assert {"backtest.result", "backtest.reporting.benchmark", "backtest.reporting.market_state"} <= imported


def test_engine_metrics_uses_execution_semantics_helper_layer():
    main_path = ROOT / "src" / "backtest" / "metrics" / "engine_metrics.py"
    fastpath_path = ROOT / "src" / "backtest" / "metrics" / "engine_metrics_fastpath.py"

    main_imported = _imported_modules(main_path)
    fastpath_imported = _imported_modules(fastpath_path)
    main_text = main_path.read_text(encoding="utf-8")
    fastpath_text = fastpath_path.read_text(encoding="utf-8")

    assert "execution_semantics" in main_imported
    assert "execution_semantics" in fastpath_imported
    assert "backtest.trade_state_machine" not in main_imported
    assert "backtest.trade_state_machine" not in fastpath_imported
    assert "resolve_trade_flags_from_frames(" in main_text
    assert "resolve_trade_flags(" in fastpath_text
    assert "apply_trade_state_machine(" not in main_text
    assert "apply_trade_state_machine(" not in fastpath_text


def test_development_research_does_not_restore_retired_runtime_packages() -> None:
    assert (ROOT / "research" / "README.md").is_file()
    assert not (ROOT / "research" / "__init__.py").exists()
    assert not (ROOT / "projects" / "factor_research" / "factorlab").exists()
    assert not (ROOT / "projects" / "factor_research" / "factors").exists()
    assert list((ROOT / "tools").glob("research_*.py")) == []


def test_source_tree_has_no_legacy_qualified_strategy_package_references():
    legacy_token = "strategies." + "qualified"
    violations: list[str] = []
    for path in _iter_python_files():
        text = path.read_text(encoding="utf-8")
        if legacy_token in text:
            violations.append(str(path.relative_to(ROOT)))

    assert not (ROOT / "strategies" / "qualified").exists()
    assert (ROOT / "strategy_library" / "validated").is_dir()
    assert not (ROOT / "strategies" / "validated").exists()
    assert violations == []


def test_core_strategies_package_has_no_concrete_strategy_tiers() -> None:
    for name in ("builtin", "custom", "generated", "validated"):
        assert not (ROOT / "strategies" / name).exists()
        assert (ROOT / "strategy_library" / name).is_dir()


def test_agent_tooling_directories_are_not_tracked_source() -> None:
    completed = subprocess.run(["git", "ls-files"], cwd=str(ROOT), capture_output=True, text=True, check=True)
    offenders = [
        path
        for path in completed.stdout.splitlines()
        if (ROOT / path).exists() and ("/.codex/" in path.replace("\\", "/") or "/.claude/" in path.replace("\\", "/"))
    ]
    assert offenders == []


def test_ai_package_and_runtime_entrypoints_stay_removed() -> None:
    assert not (ROOT / "ai" / "__init__.py").exists()
    assert not (ROOT / "ai" / "web_server.py").exists()
    assert not (ROOT / "ai" / "cli.py").exists()
    assert not (ROOT / "ai" / "backtest_executor.py").exists()


def test_active_source_tree_has_no_ai_imports() -> None:
    from_token = "from " + "ai"
    import_token = "import " + "ai"
    violations: list[str] = []
    for path in _iter_python_files():
        text = path.read_text(encoding="utf-8")
        if from_token in text or import_token in text:
            violations.append(str(path.relative_to(ROOT)))

    assert violations == []


def test_source_tree_uses_dataframe_schema_for_heavy_normalizers() -> None:
    forbidden_names = {
        "normalize_price_frame",
        "normalize_signal_frame",
        "normalize_signal_frame_strict",
        "normalize_trade_output",
    }
    violations: list[str] = []
    for path in _iter_python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or node.module != "core.contracts.schema":
                continue
            heavy_names = sorted(alias.name for alias in node.names if alias.name in forbidden_names)
            if heavy_names:
                violations.append(f"{path.relative_to(ROOT)} -> {heavy_names}")
    assert violations == []
