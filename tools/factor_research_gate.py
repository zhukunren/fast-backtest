"""Focused gate for the candidate factor authoring and evaluation surface."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FACTOR_TESTS = tuple(
    sorted(
        (
            "tests/factors/test_factor_authoring_tools.py",
            "tests/factors/test_factor_config.py",
            "tests/factors/test_factor_combination.py",
            "tests/factors/test_codex_factor_runtime.py",
            "tests/factors/test_factor_runtime_evaluator.py",
            "tests/factors/test_factor_visualization.py",
            "tests/factors/test_factor_workflow.py",
            "tests/data/test_quant_cross_section_kernels.py",
            "tests/data/test_quant_runtime_contracts.py",
            "tests/web/test_factor_cache_generation.py",
            "tests/web/test_factor_library_catalog.py",
            "tests/web/test_factor_routes.py",
            "tests/web/test_factor_templates_api.py",
            "tests/web/test_research_task_coordinator.py",
            "tests/web/test_web_domain_import_boundaries.py",
        ),
        key=str.casefold,
    )
)


def _steps() -> tuple[tuple[str, tuple[str, ...]], ...]:
    return (
        ("factor_tests", (sys.executable, "-m", "pytest", *FACTOR_TESTS, "-q")),
        ("factor_cli_fields", (sys.executable, "tools/codex_factor.py", "fields", "--configured")),
        (
            "factor_benchmark_smoke",
            (
                sys.executable,
                "tools/benchmark_quant_runtime.py",
                "paired",
                "--repeat",
                "1",
                "--stocks",
                "6",
                "--dates",
                "12",
            ),
        ),
    )


def _display(command: tuple[str, ...]) -> str:
    return " ".join("python" if item == sys.executable else item for item in command)


def _write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the candidate factor runtime gate.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json-out", default="")
    args = parser.parse_args(argv)
    report: dict[str, Any] = {
        "schema_version": 1,
        "status": "pending",
        "ok": False,
        "steps": [],
        "production_connected": False,
    }
    for name, command in _steps():
        display = _display(command)
        if args.dry_run:
            print(display)
            report["steps"].append({"name": name, "command": display, "returncode": None, "ok": None})
            continue
        print(f"[RUN] {name}: {display}")
        completed = subprocess.run(command, cwd=str(ROOT), check=False)
        item = {
            "name": name,
            "command": display,
            "returncode": int(completed.returncode),
            "ok": completed.returncode == 0,
        }
        report["steps"].append(item)
        if completed.returncode != 0:
            report["status"] = "failed"
            if args.json_out:
                _write_report(Path(args.json_out), report)
            print("[FAIL] factor research gate failed")
            return int(completed.returncode) or 1
    report["status"] = "dry_run" if args.dry_run else "completed"
    report["ok"] = True
    if args.json_out:
        _write_report(Path(args.json_out), report)
    print("[OK] factor research gate passed" if not args.dry_run else "[OK] factor research gate dry-run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
