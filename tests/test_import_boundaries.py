from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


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


def test_core_runtime_reset_has_no_static_backtest_imports():
    imported = _imported_modules(ROOT / "core" / "runtime_reset.py")
    assert all(not module.startswith("backtest") for module in imported)


def test_core_strategy_runtime_has_no_static_strategies_imports():
    imported = _imported_modules(ROOT / "core" / "strategy_runtime.py")
    assert all(not module.startswith("strategies") for module in imported)


def test_core_market_rules_has_no_static_config_imports():
    imported = _imported_modules(ROOT / "core" / "market_rules.py")
    assert all(not module.startswith("config") for module in imported)


def test_core_market_timing_has_no_static_config_or_data_imports():
    imported = _imported_modules(ROOT / "core" / "market_timing.py")
    assert all(not module.startswith("config") for module in imported)
    assert all(not module.startswith("data") for module in imported)


def test_factorlab_bridge_has_no_static_factors_imports():
    imported = _imported_modules(ROOT / "factorlab" / "bridge.py")
    assert all(not module.startswith("factors") for module in imported)


def test_factorlab_runner_has_no_static_factors_imports():
    imported = _imported_modules(ROOT / "factorlab" / "runner.py")
    assert all(not module.startswith("factors") for module in imported)
