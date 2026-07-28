from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = (
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "integrations",
    "strategies",
    "strategy_library",
    "src",
    "tests",
    "tests_support",
    "tools",
    "trading",
    "runtime_lifecycle",
    "web",
)
IGNORED_SOURCE_SCAN_PARTS = {
    ("web", "user_workspaces"),
    ("web", "data"),
    ("web", "frontend", "node_modules"),
}


pytestmark = pytest.mark.integration


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    return imported


def _module_level_imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    return imported


def _absolute_imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            imported.add(node.module)
    return imported


def _iter_python_files() -> list[Path]:
    files: list[Path] = []
    for dirname in SOURCE_DIRS:
        base = ROOT / dirname
        if base.is_dir():
            files.extend(sorted((p for p in base.rglob("*.py") if not _is_ignored_source_scan_path(p)), key=lambda p: str(p).casefold()))
    return files


def _is_ignored_source_scan_path(path: Path) -> bool:
    try:
        parts = tuple(part.casefold() for part in path.relative_to(ROOT).parts)
    except ValueError:
        return False
    for ignored in IGNORED_SOURCE_SCAN_PARTS:
        ignored_parts = tuple(part.casefold() for part in ignored)
        if len(parts) >= len(ignored_parts) and parts[: len(ignored_parts)] == ignored_parts:
            return True
    return False


def _module_matches_prefix(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(f"{prefix}.")


def _assert_no_forbidden_import_prefixes(
    *,
    base_dirs: tuple[str, ...],
    forbidden_prefixes: tuple[str, ...],
) -> None:
    violations: list[str] = []
    for dirname in base_dirs:
        base = ROOT / dirname
        if not base.is_dir():
            continue
        files = sorted(
            (p for p in base.rglob("*.py") if not _is_ignored_source_scan_path(p)),
            key=lambda p: str(p).casefold(),
        )
        for path in files:
            imported = _imported_modules(path)
            forbidden = sorted(
                module
                for module in imported
                if any(_module_matches_prefix(module, prefix) for prefix in forbidden_prefixes)
            )
            if forbidden:
                violations.append(f"{path.relative_to(ROOT)} -> {forbidden}")
    assert violations == []


def _run_python_json(script: str) -> dict[str, object]:
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


def test_runtime_lifecycle_reset_has_no_static_backtest_imports():
    imported = _module_level_imported_modules(ROOT / "runtime_lifecycle" / "reset.py")
    assert all(not module.startswith("backtest") for module in imported)


def test_runtime_lifecycle_reset_import_stays_lightweight():
    state = _run_python_json(
        """
import json
import sys
import runtime_lifecycle.reset
print(json.dumps({
    "backtest.netvalue.positions": "backtest.netvalue.positions" in sys.modules,
    "backtest.trade_state_machine": "backtest.trade_state_machine" in sys.modules,
    "core.dataframe_schema": "core.dataframe_schema" in sys.modules,
    "data.mysql_support": "data.mysql_support" in sys.modules,
}))
"""
    )

    assert state == {
        "backtest.netvalue.positions": False,
        "backtest.trade_state_machine": False,
        "core.dataframe_schema": False,
        "data.mysql_support": False,
    }


def test_strategy_runtime_resolver_has_no_static_backtest_or_data_imports():
    imported = _imported_modules(ROOT / "strategies" / "runtime_resolver.py")
    assert all(not module.startswith(("backtest", "data")) for module in imported)


def test_trading_market_rules_has_no_static_config_imports():
    imported = _imported_modules(ROOT / "trading" / "market_rules.py")
    assert all(not module.startswith("config") for module in imported)


def test_core_market_timing_has_no_static_config_or_data_imports():
    imported = _imported_modules(ROOT / "core" / "market_timing.py")
    assert all(not module.startswith("config") for module in imported)
    assert all(not module.startswith("data") for module in imported)


def test_core_layer_has_no_static_upper_layer_imports():
    _assert_no_forbidden_import_prefixes(
        base_dirs=("core",),
        forbidden_prefixes=("app", "backtest", "trading", "web"),
    )


def test_core_layer_has_no_static_config_or_data_imports():
    _assert_no_forbidden_import_prefixes(
        base_dirs=("core",),
        forbidden_prefixes=("config", "data"),
    )


def test_core_layer_has_no_dynamic_config_or_data_imports():
    violations: list[str] = []
    for path in sorted((ROOT / "core").rglob("*.py"), key=lambda p: str(p).casefold()):
        text = path.read_text(encoding="utf-8")
        forbidden_tokens = (
            'import_module("config',
            "import_module('config",
            'import_module("data',
            "import_module('data",
            "__import__(\"config",
            "__import__('config",
            "__import__(\"data",
            "__import__('data",
        )
        if any(token in text for token in forbidden_tokens):
            violations.append(str(path.relative_to(ROOT)))

    assert violations == []


def test_data_layer_has_no_static_config_imports():
    _assert_no_forbidden_import_prefixes(
        base_dirs=("data",),
        forbidden_prefixes=("config",),
    )


def test_data_layer_has_no_get_config_calls():
    violations: list[str] = []
    for path in sorted((ROOT / "data").rglob("*.py"), key=lambda p: str(p).casefold()):
        text = path.read_text(encoding="utf-8")
        if "get_config(" in text:
            violations.append(str(path.relative_to(ROOT)))

    assert violations == []


def test_config_dependent_data_entrypoints_require_explicit_cfg():
    from backtest.reporting.benchmark import build_benchmark_curves_from_net_value_payload
    from data.market_data import (
        preload_ohlcv_frames,
        probe_ohlcv_availability,
        read_daily_from_mysql,
        read_ohlcv_from_mysql,
        read_thsindex_daily_from_mysql,
        read_thsindex_member_from_mysql,
    )
    from data.market_panel import (
        preload_panel_ohlcv_frames,
        preload_panel_ohlcv_result,
        read_price_panel,
        read_price_panel_from_parquet,
        read_price_panel_from_summary_table,
    )
    from data.mysql_support import _get_mysql_engine, mysql_config_diagnostics
    from data.trade_calendar import compute_trade_date_offset, get_trade_calendar, get_trade_days_cached
    from data.universe_utils import get_all_stocks

    entrypoints = {
        "backtest.reporting.benchmark.build_benchmark_curves_from_net_value_payload": build_benchmark_curves_from_net_value_payload,
        "data.market_data.preload_ohlcv_frames": preload_ohlcv_frames,
        "data.market_data.probe_ohlcv_availability": probe_ohlcv_availability,
        "data.market_data.read_daily_from_mysql": read_daily_from_mysql,
        "data.market_data.read_ohlcv_from_mysql": read_ohlcv_from_mysql,
        "data.market_data.read_thsindex_daily_from_mysql": read_thsindex_daily_from_mysql,
        "data.market_data.read_thsindex_member_from_mysql": read_thsindex_member_from_mysql,
        "data.market_panel.preload_panel_ohlcv_frames": preload_panel_ohlcv_frames,
        "data.market_panel.preload_panel_ohlcv_result": preload_panel_ohlcv_result,
        "data.market_panel.read_price_panel": read_price_panel,
        "data.market_panel.read_price_panel_from_parquet": read_price_panel_from_parquet,
        "data.market_panel.read_price_panel_from_summary_table": read_price_panel_from_summary_table,
        "data.mysql_support._get_mysql_engine": _get_mysql_engine,
        "data.mysql_support.mysql_config_diagnostics": mysql_config_diagnostics,
        "data.trade_calendar.compute_trade_date_offset": compute_trade_date_offset,
        "data.trade_calendar.get_trade_calendar": get_trade_calendar,
        "data.trade_calendar.get_trade_days_cached": get_trade_days_cached,
        "data.universe_utils.get_all_stocks": get_all_stocks,
    }
    violations: list[str] = []
    for name, func in entrypoints.items():
        param = inspect.signature(func).parameters.get("cfg")
        if param is None:
            violations.append(f"{name}: missing cfg parameter")
            continue
        if param.kind is not inspect.Parameter.KEYWORD_ONLY:
            violations.append(f"{name}: cfg must be keyword-only")
        if param.default is not inspect.Parameter.empty:
            violations.append(f"{name}: cfg must not have a default")

    assert violations == []


def test_core_data_backtest_runtime_code_has_no_get_config_calls():
    violations: list[str] = []
    for dirname in ("core", "data", "backtest"):
        base = ROOT / dirname
        for path in sorted((p for p in base.rglob("*.py") if not _is_ignored_source_scan_path(p)), key=lambda p: str(p).casefold()):
            text = path.read_text(encoding="utf-8")
            if "get_config(" in text:
                violations.append(str(path.relative_to(ROOT)))

    assert violations == []


def test_active_code_has_no_removed_timing_or_shared_price_apis():
    forbidden_tokens = (
        "read_index_cached",
        "read_board_index_cached",
        "_should_apply_timing_in_trade_func",
        "SharedPriceFrameCache.from_mysql",
        "strategies.strategy_utils",
    )
    violations: list[str] = []
    for dirname in ("strategies", "web/strategy_library", "web"):
        base = ROOT / dirname
        if not base.is_dir():
            continue
        for path in sorted((p for p in base.rglob("*.py") if not _is_ignored_source_scan_path(p)), key=lambda p: str(p).casefold()):
            text = path.read_text(encoding="utf-8")
            found = [token for token in forbidden_tokens if token in text]
            if found:
                violations.append(f"{path.relative_to(ROOT)} -> {found}")

    assert violations == []


def test_removed_core_boundary_modules_stay_removed() -> None:
    removed_paths = (
        ROOT / "ai",
        ROOT / "docs" / "ai",
        ROOT / "core" / "price_cache.py",
        ROOT / "core" / "price_frame_cache.py",
        ROOT / "core" / "price_l2_cache.py",
        ROOT / "core" / "runtime_cache.py",
        ROOT / "core" / "shared_price_cache.py",
        ROOT / "core" / "reset_registry.py",
        ROOT / "core" / "runtime_reset.py",
        ROOT / "core" / "trade_state_machine.py",
        ROOT / "core" / "market_rules.py",
        ROOT / "core" / "signal_guardrails.py",
        ROOT / "data" / "shared_price_cache.py",
        ROOT / "runtime_lifecycle" / "process_reset.py",
        ROOT / "research",
        ROOT / "projects" / "factor_research",
        ROOT / "app" / "session_engine_selector.py",
        ROOT / "app" / "engine_v2_session_runner.py",
        ROOT / "app" / "engine_v2_rule_loader.py",
        ROOT / "web" / "backtest_runner.py",
        ROOT / "web" / "codex_bridge.py",
        ROOT / "web" / "docs" / "CODEX_TERMINAL_BRIDGE_PLAN_2026-05-26.md",
        ROOT / "projects" / "engine_v2" / "src" / "engine_v2" / "adapters" / "ai.py",
        ROOT / "projects" / "engine_v2" / "src" / "engine_v2" / "adapters" / "production" / "ai.py",
    )
    assert [str(path.relative_to(ROOT)) for path in removed_paths if path.exists()] == []


def test_source_tree_has_no_removed_core_boundary_imports() -> None:
    core_prefix = "core" + "."
    data_prefix = "data" + "."
    legacy_generation_pkg = "a" + "i"
    legacy_runtime_name = "run_" + legacy_generation_pkg + "_runtime"
    legacy_surface_name = legacy_generation_pkg + "_surface"
    forbidden_tokens = (
        "import " + legacy_generation_pkg,
        "from " + legacy_generation_pkg,
        core_prefix + "price_cache",
        core_prefix + "price_frame_cache",
        core_prefix + "price_l2_cache",
        core_prefix + "runtime_cache",
        core_prefix + "shared_price_cache",
        core_prefix + "reset_registry",
        core_prefix + "runtime_reset",
        core_prefix + "trade_state_machine",
        core_prefix + "market_rules",
        core_prefix + "signal_guardrails",
        data_prefix + "shared_price_cache",
        "engine_v2.adapters." + legacy_generation_pkg,
        "engine_v2.adapters.production." + legacy_generation_pkg,
        "app.session_engine_selector",
        "app.engine_v2_session_runner",
        "app.engine_v2_rule_loader",
        "web.backtest_runner",
        "web.codex_bridge",
        "projects.factor_research",
        "import research",
        "from research",
        legacy_runtime_name,
        legacy_surface_name,
    )
    violations: list[str] = []
    current_test = Path(__file__).resolve()
    for path in _iter_python_files():
        if path.resolve() == current_test:
            continue
        text = path.read_text(encoding="utf-8")
        found = [token for token in forbidden_tokens if token in text]
        if found:
            violations.append(f"{path.relative_to(ROOT)} -> {found}")

    assert violations == []


def test_data_layer_has_no_static_strategy_imports():
    _assert_no_forbidden_import_prefixes(
        base_dirs=("data",),
        forbidden_prefixes=("strategies",),
    )


def test_strategy_author_modules_use_only_strategies_api() -> None:
    author_files = [
        *sorted((ROOT / "strategy_library").rglob("*.py"), key=lambda path: str(path).casefold()),
        *sorted(
            (ROOT / "web" / "strategy_library").rglob("*.py"),
            key=lambda path: str(path).casefold(),
        ),
        ROOT / "strategies" / "templates" / "factor_template.py",
        ROOT / "strategies" / "templates" / "iterative_template.py",
        ROOT / "strategies" / "templates" / "template.py",
        ROOT / "strategies" / "templates" / "template_legacy_1268.py",
        *sorted(
            (ROOT / "strategies" / "templates" / "examples").rglob("*.py"),
            key=lambda path: str(path).casefold(),
        ),
    ]
    violations: list[str] = []
    for path in author_files:
        if not path.is_file() or _is_ignored_source_scan_path(path):
            continue
        forbidden = sorted(
            module
            for module in _absolute_imported_modules(path)
            if _module_matches_prefix(module, "strategies")
            and module != "strategies.api"
        )
        if forbidden:
            violations.append(f"{path.relative_to(ROOT)} -> {forbidden}")

    assert violations == []


def test_legacy_high_context_template_uses_no_project_internal_imports() -> None:
    path = ROOT / "strategies" / "templates" / "template_legacy_1268.py"
    internal_prefixes = ("core", "data", "backtest", "trading")
    forbidden = sorted(
        module
        for module in _absolute_imported_modules(path)
        if any(_module_matches_prefix(module, prefix) for prefix in internal_prefixes)
    )

    assert forbidden == []


def test_main_project_code_has_no_static_research_imports():
    targets = [
        ROOT / "app",
        ROOT / "backtest",
        ROOT / "config",
        ROOT / "core",
        ROOT / "data",
        ROOT / "strategies",
        ROOT / "strategy_library",
        ROOT / "tools",
        ROOT / "web",
        ROOT / "tests_support",
    ]
    for base in targets:
        for path in sorted((p for p in base.rglob("*.py") if not _is_ignored_source_scan_path(p)), key=lambda p: str(p).casefold()):
            imported = _imported_modules(path)
            assert all(not module.startswith("research") for module in imported), str(path.relative_to(ROOT))
            assert all(not module.startswith("projects.factor_research") for module in imported), str(path.relative_to(ROOT))


def test_main_project_v2_bridge_entrypoints_stay_removed() -> None:
    removed_paths = (
        ROOT / "app" / "session_engine_selector.py",
        ROOT / "app" / "engine_v2_session_runner.py",
        ROOT / "app" / "engine_v2_rule_loader.py",
        ROOT / "tools" / "strategy_authoring" / "v2_signal_contract.py",
        ROOT / "tools" / "strategy_authoring" / "v2_rule_contract.py",
        ROOT / "tests_support" / "v2_runtime_smoke.py",
        ROOT / "tools" / "v2_acceptance_support.py",
        ROOT / "tools" / "real_backtest_acceptance_matrix.py",
        ROOT / "projects" / "engine_v2" / "src" / "engine_v2" / "adapters" / "production" / "consumer_cutover.py",
        ROOT / "projects" / "engine_v2" / "src" / "engine_v2" / "adapters" / "shadow_v1_bridge.py",
    )
    assert [str(path.relative_to(ROOT)) for path in removed_paths if path.exists()] == []
    assert not (ROOT / "strategy_authoring").exists()


def test_engine_v2_source_does_not_import_main_project_packages() -> None:
    v2_src = ROOT / "projects" / "engine_v2" / "src"
    forbidden_prefixes = (
        "app",
        "backtest",
        "config",
        "core",
        "data",
        "strategies",
        "trading",
        "web",
    )
    violations: list[str] = []
    for path in sorted(v2_src.rglob("*.py"), key=lambda p: str(p).casefold()):
        imported = _absolute_imported_modules(path)
        forbidden = sorted(
            module
            for module in imported
            if any(_module_matches_prefix(module, prefix) for prefix in forbidden_prefixes)
        )
        if forbidden:
            violations.append(f"{path.relative_to(ROOT)} -> {forbidden}")

    assert violations == []


def test_web_entrypoints_use_shared_web_execution_facade():
    library_imported = _imported_modules(ROOT / "web" / "library.py")
    execution_imported = _imported_modules(ROOT / "web" / "execution.py")

    assert "web.execution" in library_imported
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

    assert state == {
        "app": False,
        "config": False,
        "backtest.orchestration": False,
    }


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

    assert state == {
        "web.server": False,
        "web.library": False,
        "config": False,
    }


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

    assert state == {
        "config": False,
        "app.strategy_validation_service": False,
        "backtest.orchestration": False,
    }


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

    assert state == {
        "config": False,
        "pandas": False,
    }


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

    assert state == {
        "config": False,
        "backtest.orchestration": False,
        "pandas": False,
        "pytest": False,
    }


def test_session_metadata_updates_are_centralized_in_helper():
    bootstrap_imported = _imported_modules(ROOT / "app" / "runtime_bootstrap_service.py")
    session_imported = _imported_modules(ROOT / "app" / "backtest_session_service.py")

    assert "session_metadata" in bootstrap_imported
    assert "session_metadata" in session_imported


def test_strategy_validation_service_uses_split_submodules():
    imported = _imported_modules(ROOT / "app" / "strategy_validation_service.py")

    assert "strategy_validation.models" in imported
    assert "strategy_validation.protocol" in imported
    assert "strategy_validation.runner" in imported
    assert "strategy_validation.gates" in imported
    assert "strategy_validation.reporting" in imported


def test_diagnostics_service_uses_split_helper_modules():
    imported = _imported_modules(ROOT / "app" / "diagnostics_service.py")

    assert "diagnostics.multi_start" in imported
    assert "diagnostics.reporting" in imported
    assert "diagnostics.single_run" in imported
    assert "diagnostics.snapshot" in imported


def test_run_summary_service_uses_support_helpers():
    imported = _imported_modules(ROOT / "app" / "run_summary_service.py")

    assert "run_summary_support" in imported


def test_engine_metrics_uses_execution_semantics_helper_layer():
    main_path = ROOT / "backtest" / "metrics" / "engine_metrics.py"
    fastpath_path = ROOT / "backtest" / "metrics" / "engine_metrics_fastpath.py"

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


def test_research_and_factor_subsystems_stay_removed() -> None:
    assert not (ROOT / "research").exists()
    assert not (ROOT / "projects" / "factor_research").exists()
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
    completed = subprocess.run(
        ["git", "ls-files"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    offenders = [
        path
        for path in completed.stdout.splitlines()
        if (ROOT / path).exists()
        and ("/.codex/" in path.replace("\\", "/") or "/.claude/" in path.replace("\\", "/"))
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
            if not isinstance(node, ast.ImportFrom) or node.module != "core.schema":
                continue
            heavy_names = sorted(
                alias.name
                for alias in node.names
                if alias.name in forbidden_names
            )
            if heavy_names:
                violations.append(f"{path.relative_to(ROOT)} -> {heavy_names}")
    assert violations == []


def test_backtest_packages_do_not_eager_load_heavy_submodules() -> None:
    payload = _run_python_json(
        """
import json
import sys

import backtest.allocation
import backtest.netvalue
import backtest.evaluation

print(json.dumps({
    "allocation.allocator": "backtest.allocation.allocator" in sys.modules,
    "allocation.segment": "backtest.allocation.segment" in sys.modules,
    "allocation.trade_extraction": "backtest.allocation.trade_extraction" in sys.modules,
    "netvalue.merge": "backtest.netvalue.merge" in sys.modules,
    "netvalue.positions": "backtest.netvalue.positions" in sys.modules,
    "evaluation.assess": "backtest.evaluation.assess" in sys.modules,
}))
"""
    )

    assert payload == {
        "allocation.allocator": False,
        "allocation.segment": False,
        "allocation.trade_extraction": False,
        "netvalue.merge": False,
        "netvalue.positions": False,
        "evaluation.assess": False,
    }


def test_backtest_root_package_has_no_compat_reexports() -> None:
    payload = _run_python_json(
        """
import json
import sys

import backtest

print(json.dumps({
    "has_backtest_one_stock": hasattr(backtest, "backtest_one_stock"),
    "has_backtest_all_stocks": hasattr(backtest, "backtest_all_stocks"),
    "has_backtest_results": hasattr(backtest, "backtest_results"),
    "engine_batch": "backtest.engine_batch" in sys.modules,
    "engine_one_stock": "backtest.engine_one_stock" in sys.modules,
    "engine_metrics": "backtest.metrics.engine_metrics" in sys.modules,
}))
"""
    )

    assert payload == {
        "has_backtest_one_stock": False,
        "has_backtest_all_stocks": False,
        "has_backtest_results": False,
        "engine_batch": False,
        "engine_one_stock": False,
        "engine_metrics": False,
    }


def test_backtest_package_lazy_exports_still_resolve_public_names() -> None:
    payload = _run_python_json(
        """
import json
import sys

import backtest.allocation as allocation
import backtest.netvalue as netvalue
import backtest.evaluation as evaluation

_ = allocation.build_trade_segments
_ = netvalue.merge_net_value_result_from_trading_dfs
_ = evaluation.build_assess_summary_from_segments

print(json.dumps({
    "allocation.allocator": "backtest.allocation.allocator" in sys.modules,
    "netvalue.merge": "backtest.netvalue.merge" in sys.modules,
    "evaluation.assess": "backtest.evaluation.assess" in sys.modules,
}))
"""
    )

    assert payload == {
        "allocation.allocator": True,
        "netvalue.merge": True,
        "evaluation.assess": True,
    }


def test_orchestration_import_keeps_mode_specific_modules_lazy() -> None:
    payload = _run_python_json(
        """
import json
import sys

import backtest.orchestration

print(json.dumps({
    "backtest.reporting.artifact_outputs": "backtest.reporting.artifact_outputs" in sys.modules,
    "backtest.broker.runner": "backtest.broker.runner" in sys.modules,
    "backtest.engine_batch": "backtest.engine_batch" in sys.modules,
    "backtest.evaluation.assess": "backtest.evaluation.assess" in sys.modules,
    "backtest.evaluation.topn_signal_segments": "backtest.evaluation.topn_signal_segments" in sys.modules,
    "backtest.netvalue.merge": "backtest.netvalue.merge" in sys.modules,
    "backtest.netvalue.plot": "backtest.netvalue.plot" in sys.modules,
    "backtest.signal.processor": "backtest.signal.processor" in sys.modules,
    "backtest.single_runner": "backtest.single_runner" in sys.modules,
    "strategies.spec": "strategies.spec" in sys.modules,
}))
"""
    )

    assert payload == {
        "backtest.reporting.artifact_outputs": False,
        "backtest.broker.runner": False,
        "backtest.engine_batch": False,
        "backtest.evaluation.assess": False,
        "backtest.evaluation.topn_signal_segments": False,
        "backtest.netvalue.merge": False,
        "backtest.netvalue.plot": False,
        "backtest.signal.processor": False,
        "backtest.single_runner": False,
        "strategies.spec": False,
    }


def test_offline_smoke_support_import_stays_lightweight() -> None:
    payload = _run_python_json(
        """
import json
import sys

import tests_support.offline_smoke_support

print(json.dumps({
    "numpy": "numpy" in sys.modules,
    "pandas": "pandas" in sys.modules,
}))
"""
    )

    assert payload == {
        "numpy": False,
        "pandas": False,
    }


def test_core_schema_import_stays_lightweight_when_only_contract_layer_is_loaded() -> None:
    payload = _run_python_json(
        """
import json
import os
import sys

os.environ.pop("PYDANTIC_VALIDATE", None)
import core.schema

print(json.dumps({
    "pandas": "pandas" in sys.modules,
    "core.validation": "core.validation" in sys.modules,
    "core.models": "core.models" in sys.modules,
    "pydantic": "pydantic" in sys.modules,
}))
"""
    )

    assert payload == {
        "pandas": False,
        "core.validation": False,
        "core.models": False,
        "pydantic": False,
    }


def test_dataframe_schema_import_loads_pandas_but_not_pydantic_models_when_validation_disabled() -> None:
    payload = _run_python_json(
        """
import json
import os
import sys

os.environ.pop("PYDANTIC_VALIDATE", None)
import core.dataframe_schema

print(json.dumps({
    "pandas": "pandas" in sys.modules,
    "core.validation": "core.validation" in sys.modules,
    "core.models": "core.models" in sys.modules,
    "pydantic": "pydantic" in sys.modules,
}))
"""
    )

    assert payload == {
        "pandas": True,
        "core.validation": False,
        "core.models": False,
        "pydantic": False,
    }


def test_validation_path_loads_pydantic_models_only_when_enabled() -> None:
    payload = _run_python_json(
        """
import json
import os
import sys

import pandas as pd

os.environ["PYDANTIC_VALIDATE"] = "1"
from core.validation import maybe_validate_signal_frame

df = pd.DataFrame({
    "trade_date": ["2024-01-02"],
    "stock_code": ["000001.SZ"],
    "direction": ["buy"],
})
maybe_validate_signal_frame(df, source="test")

print(json.dumps({
    "core.models": "core.models" in sys.modules,
    "pydantic": "pydantic" in sys.modules,
}))
"""
    )

    assert payload == {
        "core.models": True,
        "pydantic": True,
    }


def test_core_package_does_not_eager_load_runtime_cache_or_strategy_spec() -> None:
    payload = _run_python_json(
        """
import json
import sys

import core

print(json.dumps({
    "core.caching.runtime_cache": "core.caching.runtime_cache" in sys.modules,
    "strategies.spec": "strategies.spec" in sys.modules,
    "core.execution_policy": "core.execution_policy" in sys.modules,
}))
"""
    )

    assert payload == {
        "core.caching.runtime_cache": False,
        "strategies.spec": False,
        "core.execution_policy": False,
    }


def test_strategy_contract_is_available_only_from_strategies_api() -> None:
    payload = _run_python_json(
        """
import json
import sys

import core
import strategies
import strategies.api

_ = core.get_execution_policy
_ = strategies.api.get_strategy_spec

print(json.dumps({
    "has_runtime_cache_facade": hasattr(core, "RuntimeCache"),
    "has_core_strategy_spec": hasattr(core, "get_strategy_spec"),
    "has_root_strategy_spec": hasattr(strategies, "get_strategy_spec"),
    "core.caching.runtime_cache": "core.caching.runtime_cache" in sys.modules,
    "strategies.spec": "strategies.spec" in sys.modules,
    "core.execution_policy": "core.execution_policy" in sys.modules,
}))
"""
    )

    assert payload == {
        "has_runtime_cache_facade": False,
        "has_core_strategy_spec": False,
        "has_root_strategy_spec": False,
        "core.caching.runtime_cache": False,
        "strategies.spec": True,
        "core.execution_policy": True,
    }
