from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from uuid import uuid4
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ACTIVE_LINT_PATHS = (
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "integrations",
    "runtime_lifecycle",
    "src",
    "strategies",
    "strategy_library",
    "tests",
    "tests_support",
    "tools",
    "trading",
    "web",
)


@dataclass(frozen=True, slots=True)
class GateCommand:
    name: str
    command: tuple[str, ...]
    required: bool = True
    env: dict[str, str] | None = None

    @property
    def display(self) -> str:
        return " ".join(self.command)


def build_gate_commands(
    *,
    profile: str,
    skip_perf: bool = False,
    skip_hotpath: bool = False,
    include_topn_slice: bool = False,
    include_web_build: bool = False,
) -> list[GateCommand]:
    gate_tmp_root = ROOT / "_pytest_tmp" / "full_quality_gate" / uuid4().hex
    commands = [
        GateCommand("full_release_audit", (sys.executable, "tools/audit_full_release.py")),
        GateCommand(
            "syntax_check",
            (
                sys.executable,
                "tools/syntax_check.py",
                "app",
                "backtest",
                "config",
                "core",
                "data",
                "integrations",
                "runtime_lifecycle",
                "src",
                "strategies",
                "strategy_library",
                "tools",
                "trading",
                "web",
            ),
        ),
        GateCommand(
            "boundary_tests",
            (
                sys.executable,
                "-m",
                "pytest",
                "tests/test_import_boundaries.py",
                "tests/test_runtime_cache_boundaries.py",
                "tests/test_runtime_artifact_boundaries.py",
                "tests/test_documentation_contracts.py",
                "-q",
            ),
        ),
        GateCommand("public_contract_tests", (sys.executable, "-m", "pytest", "tests/test_public_api.py", "tests/test_public_benchmark_tool.py", "tests/test_public_contracts.py", "tests/test_public_release_surface.py", "-q")),
        GateCommand(
            "research_trust_tests",
            (
                sys.executable,
                "tools/run_curated_regression.py",
                "--group",
                "research_trust",
            ),
        ),
        GateCommand("active_source_lint", (sys.executable, "-m", "ruff", "check", *ACTIVE_LINT_PATHS)),
        GateCommand(
            "web_backend_regressions",
            (
                sys.executable,
                "-m",
                "pytest",
                "web/tests/test_strategy_library_catalog.py",
                "web/tests/test_log_service.py",
                "web/tests/test_library_regressions.py",
                "-q",
            ),
        ),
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
        GateCommand("data_quality_audit", (sys.executable, "tools/data_quality_audit.py", "--target", "offline-smoke", "--sample-size", "200")),
        GateCommand("maintainability_audit", (sys.executable, "tools/audit_maintainability.py")),
        GateCommand("complexity_audit", (sys.executable, "tools/audit_complexity.py")),
    ]
    if profile in {"ci", "full"}:
        commands.extend(
            [
                GateCommand("full_v1_tests", (sys.executable, "-m", "pytest", "-q")),
                GateCommand("public_type_check", (sys.executable, "-m", "mypy", "src/jshs")),
            ]
        )
    if not skip_perf:
        repeat_args = ("--repeat-runs", "3") if profile in {"ci", "full"} else ()
        commands.append(
            GateCommand(
                "perf_smoke",
                (sys.executable, "tools/perf_smoke.py", *repeat_args),
                env={
                    "PERF_SMOKE_TMP_ROOT": str(gate_tmp_root / "perf_tmp"),
                    "PERF_SMOKE_OUTPUT_ROOT": str(gate_tmp_root / "perf_smoke"),
                },
            )
        )
    if not skip_hotpath:
        commands.append(GateCommand("hotpath_smoke", (sys.executable, "tools/hotpath_smoke.py")))
    if include_topn_slice:
        commands.append(GateCommand("topn_slice", (sys.executable, "tools/check_topn_slice.py", "--date", "2025-05-16", "--top", "10")))
    if include_web_build:
        npm_executable = "npm.cmd" if os.name == "nt" else "npm"
        commands.append(GateCommand("web_frontend_build", (npm_executable, "run", "build"), required=True))
    return commands


def run_full_quality_gate(
    *,
    profile: str,
    dry_run: bool = False,
    skip_perf: bool = False,
    skip_hotpath: bool = False,
    include_topn_slice: bool = False,
    include_web_build: bool = False,
) -> dict[str, Any]:
    commands = build_gate_commands(
        profile=profile,
        skip_perf=skip_perf,
        skip_hotpath=skip_hotpath,
        include_topn_slice=include_topn_slice,
        include_web_build=include_web_build,
    )
    results: list[dict[str, Any]] = []
    for spec in commands:
        cwd = ROOT / "web" / "frontend" if spec.name == "web_frontend_build" else ROOT
        print(f"[full-gate] {spec.name}: {spec.display}")
        if dry_run:
            results.append({"name": spec.name, "command": list(spec.command), "returncode": None, "ok": None})
            continue
        env = os.environ.copy()
        if spec.env:
            env.update(spec.env)
        try:
            completed = subprocess.run(list(spec.command), cwd=str(cwd), env=env, check=False)
        except OSError as exc:
            item = {
                "name": spec.name,
                "command": list(spec.command),
                "returncode": None,
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
            results.append(item)
            if spec.required:
                return {
                    "ok": False,
                    "status": "failed",
                    "profile": profile,
                    "failed_step": spec.name,
                    "steps": results,
                }
            continue
        item = {
            "name": spec.name,
            "command": list(spec.command),
            "returncode": int(completed.returncode),
            "ok": completed.returncode == 0,
        }
        results.append(item)
        if completed.returncode != 0 and spec.required:
            return {"ok": False, "status": "failed", "profile": profile, "failed_step": spec.name, "steps": results}
    return {"ok": True, "status": "dry_run" if dry_run else "completed", "profile": profile, "steps": results}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run full workspace release and functionality gates.")
    parser.add_argument("--profile", choices=("quick", "ci", "full"), default="quick")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-perf", action="store_true")
    parser.add_argument("--skip-hotpath", action="store_true")
    parser.add_argument("--include-topn-slice", action="store_true")
    parser.add_argument("--include-web-build", action="store_true")
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    payload = run_full_quality_gate(
        profile=args.profile,
        dry_run=args.dry_run,
        skip_perf=args.skip_perf,
        skip_hotpath=args.skip_hotpath,
        include_topn_slice=args.include_topn_slice,
        include_web_build=args.include_web_build,
    )
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": payload["ok"], "status": payload["status"]}, ensure_ascii=True, sort_keys=True))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
