from __future__ import annotations

import ast
import inspect
import json
import subprocess
import sys
from pathlib import Path

import pytest

from core import package_source_path

ROOT = Path(__file__).resolve().parents[2]
SOURCE_DIRS = (
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "strategies",
    "strategy_library",
    "tests",
    "tools",
    "trading",
    "runtime_lifecycle",
    "web",
)
IGNORED_SOURCE_SCAN_PARTS = {("web", "user_workspaces"), ("web", "data"), ("web", "frontend", "node_modules")}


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
        base = package_source_path(ROOT, dirname)
        if base.is_dir():
            files.extend(
                sorted(
                    (p for p in base.rglob("*.py") if not _is_ignored_source_scan_path(p)),
                    key=lambda p: str(p).casefold(),
                )
            )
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


def _assert_no_forbidden_import_prefixes(*, base_dirs: tuple[str, ...], forbidden_prefixes: tuple[str, ...]) -> None:
    violations: list[str] = []
    for dirname in base_dirs:
        base = package_source_path(ROOT, dirname)
        if not base.is_dir():
            continue
        files = sorted(
            (p for p in base.rglob("*.py") if not _is_ignored_source_scan_path(p)), key=lambda p: str(p).casefold()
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
        [sys.executable, "-c", script], cwd=str(ROOT), capture_output=True, text=True, check=True
    )
    return json.loads(completed.stdout)


def test_runtime_lifecycle_reset_has_no_domain_imports():
    imported = _imported_modules(ROOT / "src" / "runtime_lifecycle" / "reset.py")
    assert not {name for name in imported if name.split(".")[0] in {"backtest", "data", "strategies"}}


def test_runtime_lifecycle_reset_import_stays_lightweight():
    state = _run_python_json(
        """
import json
import sys
import runtime_lifecycle.reset
print(json.dumps({
    "backtest.netvalue.positions": "backtest.netvalue.positions" in sys.modules,
    "backtest.trade_state_machine": "backtest.trade_state_machine" in sys.modules,
    "core.frames.schema": "core.frames.schema" in sys.modules,
    "data.mysql_support": "data.mysql_support" in sys.modules,
}))
"""
    )
    assert state == {
        "backtest.netvalue.positions": False,
        "backtest.trade_state_machine": False,
        "core.frames.schema": False,
        "data.mysql_support": False,
    }


def test_strategy_runtime_resolver_has_no_static_backtest_or_data_imports():
    imported = _imported_modules(ROOT / "strategies" / "runtime_resolver.py")
    assert all(not module.startswith(("backtest", "data")) for module in imported)


def test_trading_market_rules_has_no_static_config_imports():
    imported = _imported_modules(ROOT / "src" / "trading" / "market_rules.py")
    assert all(not module.startswith("config") for module in imported)


def test_core_market_timing_has_no_static_config_or_data_imports():
    imported = _imported_modules(ROOT / "src" / "core" / "market" / "timing.py")
    assert all(not module.startswith("config") for module in imported)
    assert all(not module.startswith("data") for module in imported)


def test_core_layer_has_no_static_upper_layer_imports():
    _assert_no_forbidden_import_prefixes(base_dirs=("core",), forbidden_prefixes=("app", "backtest", "trading", "web"))


def test_core_layer_has_no_static_config_or_data_imports():
    _assert_no_forbidden_import_prefixes(base_dirs=("core",), forbidden_prefixes=("config", "data"))


def test_core_layer_has_no_dynamic_config_or_data_imports():
    violations: list[str] = []
    for path in sorted((ROOT / "src" / "core").rglob("*.py"), key=lambda p: str(p).casefold()):
        text = path.read_text(encoding="utf-8")
        forbidden_tokens = (
            'import_module("config',
            "import_module('config",
            'import_module("data',
            "import_module('data",
            '__import__("config',
            "__import__('config",
            '__import__("data',
            "__import__('data",
        )
        if any(token in text for token in forbidden_tokens):
            violations.append(str(path.relative_to(ROOT)))
    assert violations == []


def test_data_layer_has_no_static_config_imports():
    _assert_no_forbidden_import_prefixes(base_dirs=("data",), forbidden_prefixes=("config",))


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
        read_daily,
        read_ohlcv,
        read_thsindex_daily,
    )
    from data.market_panel import (
        preload_panel_ohlcv_frames,
        preload_panel_ohlcv_result,
        read_price_panel,
        read_price_panel_from_parquet,
    )
    from data.trade_calendar import compute_trade_date_offset, get_trade_calendar, get_trade_days_cached
    from data.universe_utils import get_all_stocks

    entrypoints = {
        "backtest.reporting.benchmark.build_benchmark_curves_from_net_value_payload": build_benchmark_curves_from_net_value_payload,
        "data.market_data.preload_ohlcv_frames": preload_ohlcv_frames,
        "data.market_data.probe_ohlcv_availability": probe_ohlcv_availability,
        "data.market_data.read_daily": read_daily,
        "data.market_data.read_ohlcv": read_ohlcv,
        "data.market_data.read_thsindex_daily": read_thsindex_daily,
        "data.market_panel.preload_panel_ohlcv_frames": preload_panel_ohlcv_frames,
        "data.market_panel.preload_panel_ohlcv_result": preload_panel_ohlcv_result,
        "data.market_panel.read_price_panel": read_price_panel,
        "data.market_panel.read_price_panel_from_parquet": read_price_panel_from_parquet,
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
        base = package_source_path(ROOT, dirname)
        for path in sorted(
            (p for p in base.rglob("*.py") if not _is_ignored_source_scan_path(p)), key=lambda p: str(p).casefold()
        ):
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
    from core.strategy_catalog import publication_directories, published_source

    paths = {
        path
        for base in (ROOT / "strategies", ROOT / "web")
        for path in base.rglob("*.py")
        if not _is_ignored_source_scan_path(path)
    }
    paths.update(
        source for directory in publication_directories() if (source := published_source(directory)) is not None
    )
    for path in sorted(paths, key=lambda p: str(p).casefold()):
        text = path.read_text(encoding="utf-8")
        found = [token for token in forbidden_tokens if token in text]
        if found:
            violations.append(f"{path.relative_to(ROOT)}: {found}")
    assert violations == []


def test_removed_core_boundary_modules_stay_removed() -> None:
    removed_paths = (
        ROOT / "ai",
        ROOT / "docs" / "ai",
        ROOT / "src" / "core" / "price_cache.py",
        ROOT / "src" / "core" / "price_frame_cache.py",
        ROOT / "src" / "core" / "price_l2_cache.py",
        ROOT / "src" / "core" / "runtime_cache.py",
        ROOT / "src" / "core" / "shared_price_cache.py",
        ROOT / "src" / "core" / "reset_registry.py",
        ROOT / "src" / "core" / "runtime_reset.py",
        ROOT / "src" / "core" / "trade_state_machine.py",
        ROOT / "src" / "core" / "market_rules.py",
        ROOT / "src" / "core" / "signal_guardrails.py",
        ROOT / "data" / "shared_price_cache.py",
        ROOT / "src" / "runtime_lifecycle" / "process_reset.py",
        ROOT / "research" / "__init__.py",
        ROOT / "projects" / "factor_research" / "factorlab",
        ROOT / "projects" / "factor_research" / "factors",
        ROOT / "src" / "app" / "session_engine_selector.py",
        ROOT / "src" / "app" / "engine_v2_session_runner.py",
        ROOT / "src" / "app" / "engine_v2_rule_loader.py",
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
        "projects.factor_research.factorlab",
        "projects.factor_research.factors",
        legacy_runtime_name,
        legacy_surface_name,
    )
    forbidden_imports = (legacy_generation_pkg, "research", "projects.factor_research")
    violations: list[str] = []
    current_test = Path(__file__).resolve()
    for path in _iter_python_files():
        if path.resolve() == current_test:
            continue
        text = path.read_text(encoding="utf-8")
        found = [token for token in forbidden_tokens if token in text]
        found.extend(
            module
            for module in sorted(_absolute_imported_modules(path), key=str.casefold)
            if any(_module_matches_prefix(module, prefix) for prefix in forbidden_imports)
        )
        if found:
            violations.append(f"{path.relative_to(ROOT)} -> {found}")

    assert violations == []


def test_data_layer_has_no_static_strategy_imports():
    _assert_no_forbidden_import_prefixes(base_dirs=("data",), forbidden_prefixes=("strategies",))


def test_data_layer_has_no_static_backtest_imports():
    _assert_no_forbidden_import_prefixes(base_dirs=("data",), forbidden_prefixes=("backtest",))


def test_diagnostics_do_not_import_the_session_orchestrator() -> None:
    imported = _imported_modules(ROOT / "src" / "app" / "diagnostics" / "multi_start.py")
    assert "app.backtest_session_service" not in imported


def test_production_runtime_does_not_depend_on_experimental_research() -> None:
    _assert_no_forbidden_import_prefixes(
        base_dirs=("app", "backtest", "core", "data", "strategies", "trading", "quant_runtime", "runtime_lifecycle"),
        forbidden_prefixes=(
            "factor_runtime",
            "projects.paper_q2_study",
            "tools.paper_q2_study",
            "tools.eswa_experiments",
            "tools.eswa_experiment_runner",
            "tools.eswa_protocol_audit",
            "tools.eswa_freeze",
            "tools.eswa_result_extract",
        ),
    )
