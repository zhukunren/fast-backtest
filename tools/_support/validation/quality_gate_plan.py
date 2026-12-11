"""Canonical required/additional command plans for the full quality gate."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from uuid import uuid4

from core.runtime.artifact_paths import pytest_workspace_root
from tools._support.validation.coverage_grouping import coverage_sources_from_manifest
from tools._support.validation.quality_gate_runtime import GateCommand

ROOT = Path(__file__).resolve().parents[3]
ACTIVE_LINT_PATHS = (
    "src/app",
    "src/backtest",
    "config",
    "conftest.py",
    "src/core",
    "data",
    "main.py",
    "projects/factor_research/__main__.py",
    "projects/factor_research/src",
    "projects/strategy_lab/src",
    "projects/strategy_lab/tests",
    "src/quant_runtime",
    "src/runtime_lifecycle",
    "strategies",
    "strategy_library",
    "tests",
    "tools",
    "src/trading",
    "web",
)


def _required_base_commands(gate_tmp_root: Path) -> list[GateCommand]:
    return [
        GateCommand("full_release_audit", (sys.executable, "tools/audit_full_release.py")),
        GateCommand("module_inventory_audit", (sys.executable, "tools/audit_module_inventory.py")),
        GateCommand("web_strategy_drift", (sys.executable, "tools/audit_web_strategy_drift.py", "--current-catalog")),
        GateCommand("dependency_graph", (sys.executable, "tools/audit_dependency_graph.py")),
        GateCommand("ci_constraints_audit", (sys.executable, "tools/audit_ci_constraints.py")),
        GateCommand(
            "python_dependency_audit",
            (
                sys.executable,
                "tools/audit_python_dependencies.py",
                "--json-out",
                str(gate_tmp_root / "python-dependency-audit.json"),
            ),
        ),
        GateCommand(
            "syntax_check",
            (
                sys.executable,
                "tools/syntax_check.py",
                "src/app",
                "src/backtest",
                "config",
                "src/core",
                "data",
                "src/runtime_lifecycle",
                "strategies",
                "strategy_library",
                "tools",
                "src/trading",
                "web",
            ),
        ),
        GateCommand(
            "boundary_tests",
            (
                sys.executable,
                "-m",
                "pytest",
                "tests/architecture/test_import_boundaries.py",
                "tests/architecture/test_runtime_import_footprint.py",
                "tests/architecture/test_layer_ownership_boundaries.py",
                "tests/data/test_panel_native_contracts.py",
                "tests/architecture/test_retired_panel_paths.py",
                "tests/architecture/test_retired_compatibility_paths.py",
                "tests/runtime/test_runtime_artifact_boundaries.py",
                "tests/runtime/test_artifact_generation.py",
                "tests/runtime/test_run_protocol_artifacts.py",
                "tests/architecture/test_documentation_contracts.py",
                "-q",
            ),
        ),
        GateCommand(
            "workspace_contract_tests",
            (
                sys.executable,
                "-m",
                "pytest",
                "tests/backtest/test_basic.py",
                "tests/test_offline_smoke.py",
                "tests/web/test_strategy_description_contract.py",
                "-q",
            ),
        ),
        GateCommand(
            "research_trust_tests", (sys.executable, "tools/run_curated_regression.py", "--group", "research_trust")
        ),
        GateCommand("llm_authoring_gate", (sys.executable, "tools/llm_authoring_gate.py", "--skip-offline-smoke")),
        GateCommand("active_source_lint", (sys.executable, "-m", "ruff", "check", *ACTIVE_LINT_PATHS)),
        GateCommand("strategy_lab_regressions", (sys.executable, "-m", "pytest", "projects/strategy_lab/tests", "-q")),
        GateCommand("active_source_format", (sys.executable, "-m", "ruff", "format", "--check", *ACTIVE_LINT_PATHS)),
        GateCommand("offline_smoke", (sys.executable, "tests/test_offline_smoke.py")),
        GateCommand(
            "strategy_static",
            (
                sys.executable,
                "tools/strategy_static_check.py",
                "strategies/templates/template.py",
                "strategy_library/builtin/offline_smoke.py",
            ),
        ),
        GateCommand(
            "data_quality_audit",
            (sys.executable, "tools/data_quality_audit.py", "--target", "offline-smoke", "--sample-size", "200"),
        ),
        GateCommand("maintainability_audit", (sys.executable, "tools/audit_maintainability.py")),
        GateCommand("complexity_audit", (sys.executable, "tools/audit_complexity.py")),
    ]


def _coverage_commands(gate_tmp_root: Path) -> list[GateCommand]:
    coverage_root = gate_tmp_root / "coverage"
    coverage_json = coverage_root / "coverage.json"
    junit_xml = gate_tmp_root / "full_v1_tests.xml"
    metrics_json = gate_tmp_root / "test-run-metrics.json"
    coverage_args = tuple(f"--cov={source}" for source in coverage_sources_from_manifest())
    return [
        GateCommand(
            "full_v1_tests",
            (
                sys.executable,
                "-m",
                "pytest",
                "tests",
                "--include-research-experiments",
                "-m",
                "not external_evidence",
                "-q",
                "--cov-config=config/coverage-v1.ini",
                *coverage_args,
                "--cov-report=term:skip-covered",
                f"--cov-report=json:{coverage_json}",
                "--cov-fail-under=75",
                "--junitxml",
                str(junit_xml),
            ),
            env={"COVERAGE_FILE": str(coverage_root / ".coverage")},
        ),
        GateCommand(
            "test_run_metrics",
            (
                sys.executable,
                "tools/test_run_metrics.py",
                "--junitxml",
                str(junit_xml),
                "--json-out",
                str(metrics_json),
            ),
        ),
        GateCommand(
            "grouped_coverage_audit",
            (
                sys.executable,
                "tools/audit_grouped_coverage.py",
                "--manifest",
                "config/coverage-groups-v1.json",
                "--coverage-json",
                str(coverage_json),
                "--json-out",
                str(coverage_root / "grouped-coverage.json"),
            ),
        ),
        GateCommand(
            "v1_progressive_type_check",
            (sys.executable, "-m", "mypy", "--config-file", "config/mypy-v1-progressive.ini"),
        ),
        GateCommand(
            "v1_contract_type_check", (sys.executable, "-m", "mypy", "--config-file", "config/mypy-v1-contracts.ini")
        ),
    ]


def _additional_commands(profile: str, gate_tmp_root: Path) -> list[GateCommand]:
    repeat_args = ("--repeat-runs", "3") if profile in {"ci", "full"} else ()
    return [
        GateCommand(
            "perf_smoke",
            (sys.executable, "tools/perf_smoke.py", *repeat_args),
            env={
                "PERF_SMOKE_TMP_ROOT": str(gate_tmp_root / "perf_tmp"),
                "PERF_SMOKE_OUTPUT_ROOT": str(gate_tmp_root / "perf_smoke"),
            },
        ),
        GateCommand("hotpath_smoke", (sys.executable, "tools/hotpath_smoke.py")),
        GateCommand(
            "external_evidence_tests", (sys.executable, "-m", "pytest", "tests", "-m", "external_evidence", "-q")
        ),
    ]


def _web_commands(gate_tmp_root: Path) -> list[GateCommand]:
    npm = "npm.cmd" if os.name == "nt" else "npm"
    frontend_cwd = "web/frontend"
    return [
        GateCommand(
            "web_frontend_dependency_audit",
            (
                sys.executable,
                "tools/audit_frontend_dependencies.py",
                "--json-out",
                str(gate_tmp_root / "frontend-dependency-audit.json"),
            ),
        ),
        GateCommand("web_frontend_format", (npm, "run", "format:check"), cwd=frontend_cwd),
        GateCommand("web_frontend_unit_tests", (npm, "run", "test:unit"), cwd=frontend_cwd),
        GateCommand("web_frontend_all_source_coverage", (npm, "run", "test:coverage:all"), cwd=frontend_cwd),
        GateCommand("web_frontend_build", (npm, "run", "build"), cwd=frontend_cwd),
        GateCommand("web_frontend_bundle_audit", (sys.executable, "tools/audit_frontend_bundle.py")),
    ]


def build_gate_commands(
    *, profile: str, gate_set: str = "required", include_topn_slice: bool = False, include_web_build: bool = False
) -> list[GateCommand]:
    if gate_set not in {"required", "additional", "all"}:
        raise ValueError(f"unsupported gate_set: {gate_set}")
    if include_topn_slice and gate_set == "required":
        raise ValueError("topn_slice belongs to the additional gate set")
    if include_web_build and gate_set == "additional":
        raise ValueError("web build belongs to the required gate set")

    gate_tmp_root = pytest_workspace_root() / "full_quality_gate" / uuid4().hex
    required = _required_base_commands(gate_tmp_root)
    additional = _additional_commands(profile, gate_tmp_root)
    if profile == "quick":
        required.append(GateCommand("web_backend_regressions", (sys.executable, "-m", "pytest", "tests/web", "-q")))
    if profile in {"ci", "full"}:
        required.extend(_coverage_commands(gate_tmp_root))
    if include_topn_slice:
        additional.append(
            GateCommand(
                "topn_slice",
                (
                    sys.executable,
                    "tools/check_topn_slice.py",
                    "--date",
                    "2025-05-16",
                    "--top",
                    "10",
                    "--json-out",
                    str(gate_tmp_root / "topn-slice.json"),
                ),
            )
        )
    if include_web_build:
        required.extend(_web_commands(gate_tmp_root))
    if gate_set == "required":
        return required
    if gate_set == "additional":
        return additional
    return [*required, *additional]


__all__ = ["ACTIVE_LINT_PATHS", "build_gate_commands"]
