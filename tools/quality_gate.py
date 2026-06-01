"""Unified quality gate for architecture, correctness, strategy, and performance checks."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STRATEGY_CHECKS = (
    str(Path("strategies") / "templates" / "v2_panel_strategy_template.py"),
    str(Path("strategies") / "templates" / "factor_driven_template.py"),
)


@dataclass(frozen=True, slots=True)
class GateCommand:
    name: str
    command: tuple[str, ...]
    required: bool = True

    @property
    def display(self) -> str:
        return " ".join(self.command)


def _compile_command() -> GateCommand:
    return GateCommand(
        "compile",
        (
            sys.executable,
            "-m",
            "compileall",
            "-q",
            "core",
            "backtest",
            "data",
            "strategies",
            "tools",
            "tests",
        ),
    )


def build_gate_commands(
    *,
    profile: str,
    strategy_paths: tuple[str, ...],
    skip_perf: bool = False,
    skip_real_matrix: bool = False,
) -> list[GateCommand]:
    commands = [
        _compile_command(),
        GateCommand("debt_boundary", (sys.executable, "-m", "pytest", "tests/test_import_boundaries.py", "tests/test_documentation_contracts.py", "-q")),
        GateCommand("offline_smoke", (sys.executable, "tests/test_offline_smoke.py")),
        GateCommand("strategy_static", (sys.executable, "tools/strategy_static_check.py", *strategy_paths)),
        GateCommand(
            "data_quality_audit",
            (sys.executable, "tools/data_quality_audit.py", "--target", "offline-smoke", "--sample-size", "200"),
        ),
    ]
    if not skip_perf:
        commands.append(GateCommand("perf_smoke", (sys.executable, "tools/perf_smoke.py")))
        commands.append(GateCommand("hotpath_smoke", (sys.executable, "tools/hotpath_smoke.py")))
    if profile == "full" and not skip_real_matrix:
        commands.append(
            GateCommand(
                "real_backtest_matrix",
                (
                    sys.executable,
                    "tools/real_backtest_acceptance_matrix.py",
                    "--engines",
                    "v2",
                    "--panel-sources",
                    "off",
                ),
            )
        )
    return commands


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")


def run_quality_gate(
    *,
    profile: str = "quick",
    strategy_paths: tuple[str, ...] = DEFAULT_STRATEGY_CHECKS,
    dry_run: bool = False,
    skip_perf: bool = False,
    skip_real_matrix: bool = False,
) -> dict[str, Any]:
    commands = build_gate_commands(
        profile=profile,
        strategy_paths=strategy_paths,
        skip_perf=skip_perf,
        skip_real_matrix=skip_real_matrix,
    )
    results: list[dict[str, Any]] = []
    for spec in commands:
        print(f"[gate] {spec.name}: {spec.display}")
        if dry_run:
            results.append({"name": spec.name, "command": list(spec.command), "returncode": None, "ok": None})
            continue
        completed = subprocess.run(list(spec.command), cwd=str(ROOT), check=False)
        item = {
            "name": spec.name,
            "command": list(spec.command),
            "returncode": int(completed.returncode),
            "ok": completed.returncode == 0,
        }
        results.append(item)
        if completed.returncode != 0 and spec.required:
            return {
                "ok": False,
                "status": "failed",
                "profile": profile,
                "failed_step": spec.name,
                "steps": results,
            }
    return {
        "ok": True,
        "status": "dry_run" if dry_run else "completed",
        "profile": profile,
        "steps": results,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the unified project quality gate.")
    parser.add_argument("--profile", choices=("quick", "full"), default="quick")
    parser.add_argument("--strategy", action="append", default=[], help="Strategy file for static checks; repeatable.")
    parser.add_argument("--skip-perf", action="store_true")
    parser.add_argument("--skip-real-matrix", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json-out", default="", help="Optional gate report path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    strategy_paths = tuple(str(path).strip() for path in args.strategy if str(path).strip()) or DEFAULT_STRATEGY_CHECKS
    payload = run_quality_gate(
        profile=args.profile,
        strategy_paths=strategy_paths,
        dry_run=bool(args.dry_run),
        skip_perf=bool(args.skip_perf),
        skip_real_matrix=bool(args.skip_real_matrix),
    )
    if str(args.json_out or "").strip():
        _write_json(Path(args.json_out), payload)
    print(json.dumps({"ok": payload["ok"], "status": payload["status"]}, ensure_ascii=True, sort_keys=True))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
