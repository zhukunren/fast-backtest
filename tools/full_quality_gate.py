from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from datetime import datetime, timezone
from time import perf_counter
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
    cwd: str | None = None

    @property
    def display(self) -> str:
        return " ".join(self.command)


_PYTEST_SUMMARY_RE = re.compile(
    r"(?P<count>\d+)\s+(?P<status>passed|failed|skipped|xfailed|xpassed|errors?)\b",
    flags=re.IGNORECASE,
)
_COVERAGE_TOTAL_RE = re.compile(
    r"^TOTAL(?:\s+\d+){2,5}\s+(?P<percent>\d+(?:\.\d+)?)%",
    flags=re.MULTILINE,
)
_PERF_SMOKE_RE = re.compile(
    r"\bperf_smoke\s+elapsed=(?P<elapsed>\d+(?:\.\d+)?)s\s+"
    r"compare=(?P<comparison>\d+(?:\.\d+)?)s\s+"
    r"rss=(?P<rss>\d+(?:\.\d+)?)MiB\b"
)
_PERF_TIME_BUDGET_RE = re.compile(
    r"\bwithin tolerance:\s+compare=\d+(?:\.\d+)?s\s+"
    r"baseline=(?P<baseline>\d+(?:\.\d+)?)s\s+tol=(?P<tolerance>\d+(?:\.\d+)?)%"
)
_PERF_RSS_BUDGET_RE = re.compile(
    r"\bRSS within tolerance:\s+compare=\d+(?:\.\d+)?MiB\s+"
    r"baseline=(?P<baseline>\d+(?:\.\d+)?)MiB\s+tol=(?P<tolerance>\d+(?:\.\d+)?)%"
)
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _git_output(*args: str) -> str:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError:
        return ""
    return completed.stdout.strip() if completed.returncode == 0 else ""


def _git_bytes(*args: str) -> bytes:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(ROOT),
            capture_output=True,
            check=False,
        )
    except OSError:
        return b""
    return bytes(completed.stdout) if completed.returncode == 0 else b""


def _dirty_worktree_sha256() -> str:
    digest = hashlib.sha256()
    digest.update(
        _git_bytes("diff", "--binary", "--no-ext-diff", "--no-textconv", "HEAD", "--")
    )
    raw_untracked = _git_bytes("ls-files", "--others", "--exclude-standard", "-z")
    untracked = sorted(
        (item.decode("utf-8", errors="surrogateescape") for item in raw_untracked.split(b"\0") if item),
        key=str.casefold,
    )
    for relative in untracked:
        digest.update(b"\0untracked\0")
        digest.update(relative.encode("utf-8", errors="surrogateescape"))
        try:
            digest.update((ROOT / relative).read_bytes())
        except OSError as exc:
            digest.update(f"{type(exc).__name__}:{exc}".encode("utf-8", errors="replace"))
    return digest.hexdigest()


def collect_run_identity() -> dict[str, Any]:
    status = _git_output("status", "--porcelain=v1", "--untracked-files=all")
    dirty = bool(status)
    return {
        "git": {
            "commit": _git_output("rev-parse", "HEAD"),
            "branch": _git_output("rev-parse", "--abbrev-ref", "HEAD"),
            "dirty": dirty,
            "status_sha256": hashlib.sha256(status.encode("utf-8")).hexdigest() if status else "",
            "worktree_sha256": _dirty_worktree_sha256() if dirty else "",
        },
        "python": {
            "executable": sys.executable,
            "implementation": platform.python_implementation(),
            "version": platform.python_version(),
        },
        "platform": platform.platform(),
    }


def summarize_command_output(stdout: str, stderr: str = "") -> dict[str, Any]:
    text = _ANSI_ESCAPE_RE.sub("", "\n".join(part for part in (stdout, stderr) if part))
    pytest_counts: dict[str, int] = {}
    for match in _PYTEST_SUMMARY_RE.finditer(text):
        pytest_counts[match.group("status").casefold()] = int(match.group("count"))
    summary: dict[str, Any] = {}
    if pytest_counts:
        summary["pytest"] = pytest_counts
    coverage_matches = list(_COVERAGE_TOTAL_RE.finditer(text))
    if coverage_matches:
        summary["coverage_percent"] = float(coverage_matches[-1].group("percent"))
    perf_matches = list(_PERF_SMOKE_RE.finditer(text))
    if perf_matches:
        perf_match = perf_matches[-1]
        performance = {
            "elapsed_sec": float(perf_match.group("elapsed")),
            "comparison_elapsed_sec": float(perf_match.group("comparison")),
            "peak_rss_mib": float(perf_match.group("rss")),
        }
        time_budget_matches = list(_PERF_TIME_BUDGET_RE.finditer(text))
        if time_budget_matches:
            time_budget = time_budget_matches[-1]
            performance["elapsed_baseline_sec"] = float(time_budget.group("baseline"))
            performance["elapsed_tolerance_pct"] = float(time_budget.group("tolerance"))
        rss_budget_matches = list(_PERF_RSS_BUDGET_RE.finditer(text))
        if rss_budget_matches:
            rss_budget = rss_budget_matches[-1]
            performance["rss_baseline_mib"] = float(rss_budget.group("baseline"))
            performance["rss_tolerance_pct"] = float(rss_budget.group("tolerance"))
        summary["performance"] = performance
    return summary


def _emit_process_output(stdout: str, stderr: str) -> None:
    for value in (stdout, stderr):
        if not value:
            continue
        output_encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
        safe_value = value.encode(output_encoding, errors="replace").decode(
            output_encoding,
            errors="replace",
        )
        print(safe_value, end="" if safe_value.endswith("\n") else "\n")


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
        GateCommand("ci_constraints_audit", (sys.executable, "tools/audit_ci_constraints.py")),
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
                "tests/test_runtime_import_footprint.py",
                "tests/test_layer_ownership_boundaries.py",
                "tests/test_runtime_cache_boundaries.py",
                "tests/test_runtime_artifact_boundaries.py",
                "tests/test_artifact_generation.py",
                "tests/test_run_protocol_artifacts.py",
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
    performance_commands: list[GateCommand] = []
    if not skip_perf:
        repeat_args = ("--repeat-runs", "3") if profile in {"ci", "full"} else ()
        performance_commands.append(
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
        performance_commands.append(
            GateCommand("hotpath_smoke", (sys.executable, "tools/hotpath_smoke.py"))
        )
    commands[3:3] = performance_commands
    if profile == "quick":
        commands.append(
            GateCommand(
                "web_backend_regressions",
                (sys.executable, "-m", "pytest", "web/tests", "-q"),
            )
        )
    if profile in {"ci", "full"}:
        commands.extend(
            [
                GateCommand(
                    "full_v1_tests",
                    (
                        sys.executable,
                        "-m",
                        "pytest",
                        "tests",
                        "web/tests",
                        "-q",
                        "--cov-config=config/coverage-v1.ini",
                        "--cov=app",
                        "--cov=backtest",
                        "--cov=config",
                        "--cov=core",
                        "--cov=data",
                        "--cov=integrations",
                        "--cov=runtime_lifecycle",
                        "--cov=trading",
                        "--cov=web",
                        "--cov-report=term:skip-covered",
                        "--cov-fail-under=75",
                    ),
                    env={"COVERAGE_FILE": str(gate_tmp_root / "coverage" / ".coverage")},
                ),
                GateCommand(
                    "v1_contract_type_check",
                    (sys.executable, "-m", "mypy", "--config-file", "mypy-v1-contracts.ini"),
                ),
                GateCommand("public_type_check", (sys.executable, "-m", "mypy", "src/jshs")),
            ]
        )
    if include_topn_slice:
        commands.append(GateCommand("topn_slice", (sys.executable, "tools/check_topn_slice.py", "--date", "2025-05-16", "--top", "10")))
    if include_web_build:
        npm_executable = "npm.cmd" if os.name == "nt" else "npm"
        frontend_cwd = "web/frontend"
        commands.extend((
            GateCommand("web_frontend_unit_tests", (npm_executable, "run", "test:unit"), cwd=frontend_cwd),
            GateCommand("web_frontend_build", (npm_executable, "run", "build"), cwd=frontend_cwd),
            GateCommand("web_frontend_bundle_audit", (sys.executable, "tools/audit_frontend_bundle.py")),
        ))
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
    gate_started_at = _utc_now()
    gate_started = perf_counter()
    identity = collect_run_identity()
    commands = build_gate_commands(
        profile=profile,
        skip_perf=skip_perf,
        skip_hotpath=skip_hotpath,
        include_topn_slice=include_topn_slice,
        include_web_build=include_web_build,
    )
    results: list[dict[str, Any]] = []

    def finish(*, ok: bool, status: str, failed_step: str = "") -> dict[str, Any]:
        identity_check_started_at = _utc_now()
        identity_check_started = perf_counter()
        identity_end = collect_run_identity()
        identity_stable = identity.get("git", {}) == identity_end.get("git", {})
        if not dry_run:
            start_git = identity.get("git", {})
            end_git = identity_end.get("git", {})
            results.append(
                {
                    "name": "worktree_stability",
                    "command": [],
                    "returncode": 0 if identity_stable else 1,
                    "ok": identity_stable,
                    "started_at": identity_check_started_at,
                    "duration_sec": round(perf_counter() - identity_check_started, 6),
                    "summary": {
                        "start_status_sha256": start_git.get("status_sha256", ""),
                        "end_status_sha256": end_git.get("status_sha256", ""),
                        "start_worktree_sha256": start_git.get("worktree_sha256", ""),
                        "end_worktree_sha256": end_git.get("worktree_sha256", ""),
                    },
                }
            )
        effective_ok = ok
        effective_status = status
        effective_failed_step = failed_step
        if not dry_run and ok and not identity_stable:
            effective_ok = False
            effective_status = "failed"
            effective_failed_step = "worktree_stability"
        payload: dict[str, Any] = {
            "ok": effective_ok,
            "status": effective_status,
            "profile": profile,
            "started_at": gate_started_at,
            "finished_at": _utc_now(),
            "duration_sec": round(perf_counter() - gate_started, 6),
            "identity": identity,
            "identity_end": identity_end,
            "identity_stable": identity_stable,
            "steps": results,
        }
        if effective_failed_step:
            payload["failed_step"] = effective_failed_step
        return payload

    for spec in commands:
        cwd = ROOT / spec.cwd if spec.cwd else ROOT
        print(f"[full-gate] {spec.name}: {spec.display}")
        if dry_run:
            results.append({
                "name": spec.name, "command": list(spec.command), "cwd": spec.cwd or ".",
                "returncode": None, "ok": None,
            })
            continue
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        if spec.env:
            env.update(spec.env)
        coverage_file = str(env.get("COVERAGE_FILE") or "").strip()
        if coverage_file:
            Path(coverage_file).parent.mkdir(parents=True, exist_ok=True)
        step_started_at = _utc_now()
        step_started = perf_counter()
        try:
            completed = subprocess.run(
                list(spec.command),
                cwd=str(cwd),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except OSError as exc:
            item = {
                "name": spec.name,
                "command": list(spec.command),
                "cwd": spec.cwd or ".",
                "returncode": None,
                "ok": False,
                "started_at": step_started_at,
                "duration_sec": round(perf_counter() - step_started, 6),
                "error": f"{type(exc).__name__}: {exc}",
            }
            results.append(item)
            if spec.required:
                return finish(ok=False, status="failed", failed_step=spec.name)
            continue
        stdout = str(completed.stdout or "")
        stderr = str(completed.stderr or "")
        _emit_process_output(stdout, stderr)
        item = {
            "name": spec.name,
            "command": list(spec.command),
            "cwd": spec.cwd or ".",
            "returncode": int(completed.returncode),
            "ok": completed.returncode == 0,
            "started_at": step_started_at,
            "duration_sec": round(perf_counter() - step_started, 6),
            "summary": summarize_command_output(stdout, stderr),
        }
        if completed.returncode != 0:
            item["output_tail"] = _ANSI_ESCAPE_RE.sub("", "\n".join((stdout, stderr)))[-4000:]
        results.append(item)
        if completed.returncode != 0 and spec.required:
            return finish(ok=False, status="failed", failed_step=spec.name)
    return finish(ok=True, status="dry_run" if dry_run else "completed")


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
