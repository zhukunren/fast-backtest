"""Executable gate command mapping for ``verify_changed``."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, Iterable

PYTHON_FORMAT_CONFIG_PATHS = frozenset({".editorconfig", "pyproject.toml"})
GOVERNANCE_TEST_PATHS = (
    "tests/test_full_quality_gate_runtime.py",
    "tests/test_maintainability_ratchets.py",
    "tests/test_module_inventory.py",
    "tests/test_public_surface_metrics.py",
    "tests/test_tool_entrypoints.py",
    "tests/test_verify_changed.py",
)
GATE_DESCRIPTIONS = {
    "ruff": "python -m ruff check --force-exclude <changed Python files>",
    "python_format": "python -m ruff format --check <changed Python files; full roots for format configuration>",
    "frontend_format": "npm --prefix web/frontend run format:check",
    "changed_tests": "python -m pytest <changed test files> -q",
    "docs_contract": "python -m pytest tests/test_documentation_contracts.py -q",
    "config_contract": "python -m pytest tests/test_app_config.py tests/test_config_sections.py tests/test_config_validation.py -q",
    "strategy_catalog": "python -m pytest tests/test_strategy_inventory.py web/tests/test_strategy_description_contract.py -q",
    "offline_smoke": "python tests/test_offline_smoke.py",
    "web_tests": "python -m pytest web/tests -q",
    "frontend_unit": "npm --prefix web/frontend run test:unit",
    "authoring": "python tools/llm_authoring_gate.py",
    "perf": "python tools/perf_smoke.py --quick",
    "hotpath": "python tools/hotpath_smoke.py --quick",
    "topn": "python tools/check_topn_slice.py --date 2025-05-16 --top 10",
    "strategy_backtest": "python tools/codex_strategy.py backtest ... (use the current target window)",
    "governance_tests": "python -m pytest " + " ".join(GOVERNANCE_TEST_PATHS) + " -q",
    "full_local": "python tools/full_quality_gate.py --profile quick",
}


def topn_input_available(root: Path) -> bool:
    try:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from tools.check_topn_slice import _candidate_default_paths

        candidates = _candidate_default_paths()
    except Exception:
        return False
    return any(
        (candidate if Path(candidate).is_absolute() else root / Path(candidate)).is_file() for candidate in candidates
    )


def runnable_gate(
    gate: str,
    paths: Iterable[str],
    *,
    root: Path,
    python: str,
    python_paths: Callable[..., tuple[str, ...]],
    changed_test_paths: Callable[[Iterable[str]], tuple[str, ...]],
    topn_available: Callable[[], bool],
) -> tuple[list[str], Path] | None:
    path_tuple = tuple(paths)
    if gate == "ruff":
        selected = python_paths(path_tuple, existing_only=True)
        return ([python, "-m", "ruff", "check", "--force-exclude", *selected], root) if selected else None
    if gate == "changed_tests":
        selected = changed_test_paths(path_tuple)
        return ([python, "-m", "pytest", *selected, "-q"], root) if selected else None
    if gate == "python_format":
        from tools._support.quality_gate_plan import ACTIVE_LINT_PATHS

        selected = python_paths(path_tuple, existing_only=True)
        if PYTHON_FORMAT_CONFIG_PATHS.intersection(path_tuple) or not selected:
            selected = ACTIVE_LINT_PATHS
        return ([python, "-m", "ruff", "format", "--check", *selected], root)
    if gate == "topn" and not topn_available():
        return None

    commands: dict[str, tuple[list[str], Path]] = {
        "frontend_format": (
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "format:check"],
            root / "web" / "frontend",
        ),
        "docs_contract": ([python, "-m", "pytest", "tests/test_documentation_contracts.py", "-q"], root),
        "config_contract": (
            [
                python,
                "-m",
                "pytest",
                "tests/test_app_config.py",
                "tests/test_config_sections.py",
                "tests/test_config_validation.py",
                "-q",
            ],
            root,
        ),
        "strategy_catalog": (
            [
                python,
                "-m",
                "pytest",
                "tests/test_strategy_inventory.py",
                "web/tests/test_strategy_description_contract.py",
                "-q",
            ],
            root,
        ),
        "offline_smoke": ([python, "tests/test_offline_smoke.py"], root),
        "web_tests": ([python, "-m", "pytest", "web/tests", "-q"], root),
        "frontend_unit": (
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "test:unit"],
            root / "web" / "frontend",
        ),
        "authoring": ([python, "tools/llm_authoring_gate.py"], root),
        "perf": ([python, "tools/perf_smoke.py", "--quick"], root),
        "hotpath": ([python, "tools/hotpath_smoke.py", "--quick"], root),
        "topn": ([python, "tools/check_topn_slice.py", "--date", "2025-05-16", "--top", "10"], root),
        "governance_tests": ([python, "-m", "pytest", *GOVERNANCE_TEST_PATHS, "-q"], root),
        "full_local": ([python, "tools/full_quality_gate.py", "--profile", "quick"], root),
    }
    return commands.get(gate)


__all__ = ["runnable_gate", "topn_input_available"]
