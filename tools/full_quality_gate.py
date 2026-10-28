from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tools.quality_gate_process import (
        DEFAULT_HEARTBEAT_SECONDS,
        elapsed_text,
        heartbeat_interval,
        run_live_command,
        write_console,
    )

try:
    from quality_gate_output import ANSI_ESCAPE_RE, summarize_gate_step
    from quality_gate_output import summarize_command_output as summarize_command_output
    from quality_gate_plan import build_gate_commands

    if not TYPE_CHECKING:
        from quality_gate_process import (
            DEFAULT_HEARTBEAT_SECONDS,
            elapsed_text,
            heartbeat_interval,
            run_live_command,
            write_console,
        )
    from quality_gate_runtime import GateCommand as GateCommand
    from quality_gate_runtime import (
        collect_run_identity,
        identity_collection_ok,
        json_out_preflight_error,
        portable_command,
    )
except ModuleNotFoundError:
    from tools.quality_gate_output import ANSI_ESCAPE_RE, summarize_gate_step
    from tools.quality_gate_output import summarize_command_output as summarize_command_output
    from tools.quality_gate_plan import build_gate_commands

    if not TYPE_CHECKING:
        from tools.quality_gate_process import (
            DEFAULT_HEARTBEAT_SECONDS,
            elapsed_text,
            heartbeat_interval,
            run_live_command,
            write_console,
        )
    from tools.quality_gate_runtime import GateCommand as GateCommand
    from tools.quality_gate_runtime import (
        collect_run_identity,
        identity_collection_ok,
        json_out_preflight_error,
        portable_command,
    )


ROOT = Path(__file__).resolve().parents[1]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _required_failure_state(
    spec: GateCommand, *, step_ok: bool, deferred_failure: str | None
) -> tuple[str | None, str | None]:
    if deferred_failure and spec.name == "test_run_metrics":
        return deferred_failure, deferred_failure
    if step_ok or not spec.required:
        return deferred_failure, None
    if spec.name == "full_v1_tests" and deferred_failure is None:
        return spec.name, None
    return deferred_failure, deferred_failure or spec.name


def run_full_quality_gate(
    *,
    profile: str,
    gate_set: str = "required",
    dry_run: bool = False,
    include_topn_slice: bool = False,
    include_web_build: bool = False,
    heartbeat_seconds: float = DEFAULT_HEARTBEAT_SECONDS,
) -> dict[str, Any]:
    heartbeat_interval(heartbeat_seconds)
    gate_started_at = _utc_now()
    gate_started = perf_counter()
    identity = collect_run_identity()
    commands = build_gate_commands(
        profile=profile, gate_set=gate_set, include_topn_slice=include_topn_slice, include_web_build=include_web_build
    )
    results: list[dict[str, Any]] = []
    deferred_failure: str | None = None

    def finish(*, ok: bool, status: str, failed_step: str = "") -> dict[str, Any]:
        identity_check_started_at = _utc_now()
        identity_check_started = perf_counter()
        identity_end = collect_run_identity()
        start_identity_ok = identity_collection_ok(identity)
        end_identity_ok = identity_collection_ok(identity_end)
        identity_stable = (
            start_identity_ok
            and end_identity_ok
            and identity.get("git", {}) == identity_end.get("git", {})
            and identity.get("python", {}) == identity_end.get("python", {})
        )
        if not dry_run:
            start_git = identity.get("git", {})
            end_git = identity_end.get("git", {})
            results.append(
                {
                    "name": "worktree_stability",
                    "command": [],
                    "cwd": ".",
                    "returncode": 0 if identity_stable else 1,
                    "ok": identity_stable,
                    "started_at": identity_check_started_at,
                    "duration_sec": round(perf_counter() - identity_check_started, 6),
                    "summary": {
                        "start_status_sha256": start_git.get("status_sha256", ""),
                        "end_status_sha256": end_git.get("status_sha256", ""),
                        "start_worktree_sha256": start_git.get("worktree_sha256", ""),
                        "end_worktree_sha256": end_git.get("worktree_sha256", ""),
                        "start_collection_ok": start_identity_ok,
                        "end_collection_ok": end_identity_ok,
                        "start_error": start_git.get("error", ""),
                        "end_error": end_git.get("error", ""),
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
            "schema_version": 2,
            "ok": effective_ok,
            "status": effective_status,
            "profile": profile,
            "gate_set": gate_set,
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
        if not dry_run:
            write_console(f"[GATE] {effective_status}; elapsed={elapsed_text(payload['duration_sec'])}\n")
            timed = [item for item in results if isinstance(item.get("duration_sec"), (int, float))]
            for item in sorted(timed, key=lambda item: float(item["duration_sec"]), reverse=True)[:3]:
                write_console(f"[TIME] {item['name']}: {elapsed_text(float(item['duration_sec']))}\n")
        return payload

    if not identity_collection_ok(identity):
        return finish(ok=False, status="failed", failed_step="worktree_stability")
    python_identity = identity.get("python")
    python_token = str(python_identity.get("executable") or "") if isinstance(python_identity, dict) else ""

    for step_number, spec in enumerate(commands, 1):
        cwd = ROOT / spec.cwd if spec.cwd else ROOT
        label = f"{step_number}/{len(commands)} {spec.name}"
        write_console(f"[{gate_set}-gate {label}] {spec.display}\n")
        if dry_run:
            results.append(
                {
                    "name": spec.name,
                    "command": portable_command(spec.command, python_token=python_token),
                    "cwd": spec.cwd or ".",
                    "returncode": None,
                    "ok": None,
                }
            )
            continue
        env = os.environ.copy()
        env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        if spec.env:
            env.update(spec.env)
        coverage_file = str(env.get("COVERAGE_FILE") or "").strip()
        if coverage_file:
            Path(coverage_file).parent.mkdir(parents=True, exist_ok=True)
        step_started_at = _utc_now()
        step_started = perf_counter()
        try:
            completed = run_live_command(
                list(spec.command),
                cwd=str(cwd),
                env=env,
                label=label,
                heartbeat_seconds=heartbeat_seconds,
                overall_started=gate_started,
            )
        except OSError as exc:
            write_console(
                f"[FAIL] {label}; elapsed={elapsed_text(perf_counter() - step_started)}; {type(exc).__name__}: {exc}\n"
            )
            results.append(
                {
                    "name": spec.name,
                    "command": portable_command(spec.command, python_token=python_token),
                    "cwd": spec.cwd or ".",
                    "returncode": None,
                    "ok": False,
                    "started_at": step_started_at,
                    "duration_sec": round(perf_counter() - step_started, 6),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            if spec.required:
                return finish(ok=False, status="failed", failed_step=spec.name)
            continue
        stdout = str(completed.stdout or "")
        stderr = str(completed.stderr or "")
        summary, evidence_error = summarize_gate_step(
            spec, returncode=int(completed.returncode), stdout=stdout, stderr=stderr
        )
        step_ok = completed.returncode == 0 and not evidence_error
        item = {
            "name": spec.name,
            "command": portable_command(spec.command, python_token=python_token),
            "cwd": spec.cwd or ".",
            "returncode": int(completed.returncode),
            "ok": step_ok,
            "started_at": step_started_at,
            "duration_sec": round(perf_counter() - step_started, 6),
            "summary": summary,
        }
        if evidence_error:
            item["error"] = evidence_error
        if not step_ok:
            item["output_tail"] = ANSI_ESCAPE_RE.sub("", "\n".join((stdout, stderr)))[-4000:]
        results.append(item)
        write_console(
            f"[{'OK' if step_ok else 'FAIL'}] {label}; "
            f"elapsed={elapsed_text(float(item['duration_sec']))} "
            f"total={elapsed_text(perf_counter() - gate_started)} returncode={completed.returncode}\n"
        )
        deferred_failure, immediate_failure = _required_failure_state(
            spec, step_ok=step_ok, deferred_failure=deferred_failure
        )
        if immediate_failure:
            return finish(ok=False, status="failed", failed_step=immediate_failure)
    return finish(
        ok=deferred_failure is None,
        status="dry_run" if dry_run and deferred_failure is None else "completed",
        failed_step=deferred_failure or "",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run required or additional workspace quality gates.")
    parser.add_argument("--profile", choices=("quick", "ci", "full"), default="quick")
    parser.add_argument("--gate-set", choices=("required", "additional", "all"), default="required")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--include-topn-slice", action="store_true")
    parser.add_argument("--include-web-build", action="store_true")
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument(
        "--heartbeat-seconds",
        type=heartbeat_interval,
        default=DEFAULT_HEARTBEAT_SECONDS,
        help="Elapsed-time heartbeat interval while a command runs (default: 30).",
    )
    args = parser.parse_args(argv)

    if args.include_topn_slice and args.gate_set == "required":
        parser.error("--include-topn-slice requires --gate-set additional or all")
    if args.include_web_build and args.gate_set == "additional":
        parser.error("--include-web-build requires --gate-set required or all")
    if args.json_out is not None:
        preflight_error = json_out_preflight_error(args.json_out)
        if preflight_error:
            print(f"[FAIL] unsafe_json_out: {preflight_error}")
            return 2

    payload = run_full_quality_gate(
        profile=args.profile,
        gate_set=args.gate_set,
        dry_run=args.dry_run,
        include_topn_slice=args.include_topn_slice,
        include_web_build=args.include_web_build,
        heartbeat_seconds=args.heartbeat_seconds,
    )
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": payload["ok"], "status": payload["status"]}, ensure_ascii=True, sort_keys=True))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
