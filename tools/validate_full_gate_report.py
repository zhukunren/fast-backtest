from __future__ import annotations

import argparse
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from full_quality_gate import build_gate_commands


_FULL_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def required_step_names(
    *,
    profile: str,
    require_web_build: bool,
    require_topn_slice: bool = False,
) -> tuple[str, ...]:
    commands = build_gate_commands(
        profile=profile,
        skip_perf=False,
        skip_hotpath=False,
        include_topn_slice=require_topn_slice,
        include_web_build=require_web_build,
    )
    names = [command.name for command in commands if command.required]
    names.append("worktree_stability")
    return tuple(names)


def _add_error(errors: list[dict[str, str]], code: str, detail: str) -> None:
    errors.append({"code": code, "detail": detail})


def _git_identity(
    report: Mapping[str, Any],
    key: str,
    errors: list[dict[str, str]],
) -> dict[str, Any]:
    identity = report.get(key)
    if not isinstance(identity, Mapping):
        _add_error(errors, f"missing_{key}", f"report.{key} must be an object")
        return {}
    git_identity = identity.get("git")
    if not isinstance(git_identity, Mapping):
        _add_error(errors, f"missing_{key}_git", f"report.{key}.git must be an object")
        return {}
    return dict(git_identity)


def _validate_report_header(
    report: Mapping[str, Any],
    *,
    expected_profile: str,
    errors: list[dict[str, str]],
) -> None:
    if report.get("profile") != expected_profile:
        _add_error(
            errors,
            "profile_mismatch",
            f"expected {expected_profile!r}, got {report.get('profile')!r}",
        )
    if report.get("status") != "completed":
        _add_error(
            errors,
            "status_not_completed",
            f"expected 'completed', got {report.get('status')!r}",
        )
    if report.get("ok") is not True:
        _add_error(errors, "report_failed", "report.ok must be true")
    if report.get("identity_stable") is not True:
        _add_error(errors, "identity_unstable", "report.identity_stable must be true")
    if report.get("failed_step"):
        _add_error(
            errors,
            "report_failed_step",
            f"report declares failed_step={report.get('failed_step')!r}",
        )


def _validate_git_identities(
    report: Mapping[str, Any],
    *,
    expected_commit: str,
    errors: list[dict[str, str]],
) -> None:
    start_git = _git_identity(report, "identity", errors)
    end_git = _git_identity(report, "identity_end", errors)
    for label, git_identity, mismatch_code, dirty_code in (
        ("start", start_git, "start_commit_mismatch", "start_identity_dirty"),
        ("end", end_git, "end_commit_mismatch", "end_identity_dirty"),
    ):
        observed_commit = str(git_identity.get("commit") or "").casefold()
        if observed_commit != expected_commit:
            _add_error(
                errors,
                mismatch_code,
                f"{label} commit {observed_commit!r} does not match {expected_commit!r}",
            )
        if git_identity.get("dirty") is not False:
            _add_error(errors, dirty_code, f"{label} Git identity must have dirty=false")
    if start_git != end_git:
        _add_error(errors, "git_identity_mismatch", "start and end Git identities differ")


def _index_steps(
    raw_steps: Any,
    *,
    errors: list[dict[str, str]],
) -> dict[str, Mapping[str, Any]]:
    observed: dict[str, Mapping[str, Any]] = {}
    duplicate_steps: list[str] = []
    if not isinstance(raw_steps, list):
        _add_error(errors, "invalid_steps", "report.steps must be a list")
        return observed
    for index, step in enumerate(raw_steps):
        if not isinstance(step, Mapping) or not isinstance(step.get("name"), str):
            _add_error(errors, "invalid_step", f"step at index {index} is not a named object")
            continue
        name = str(step["name"])
        if name in observed:
            duplicate_steps.append(name)
            continue
        observed[name] = step
    if duplicate_steps:
        _add_error(
            errors,
            "duplicate_step",
            "duplicate steps: " + ", ".join(sorted(set(duplicate_steps), key=str.casefold)),
        )
    return observed


def _validate_steps(
    observed: Mapping[str, Mapping[str, Any]],
    *,
    required_steps: tuple[str, ...],
    errors: list[dict[str, str]],
) -> tuple[list[str], list[str]]:
    missing_steps = [name for name in required_steps if name not in observed]
    for name in missing_steps:
        _add_error(errors, "missing_required_step", f"missing required step {name!r}")
    failed_steps = sorted(
        (
            name
            for name, step in observed.items()
            if step.get("ok") is not True or step.get("returncode") != 0
        ),
        key=str.casefold,
    )
    for name in failed_steps:
        _add_error(errors, "failed_step", f"step {name!r} did not complete successfully")
    return missing_steps, failed_steps


def validate_full_gate_report(
    report: Mapping[str, Any],
    *,
    expected_profile: str,
    expected_commit: str,
    require_web_build: bool,
    require_topn_slice: bool = False,
) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    normalized_commit = str(expected_commit).strip().casefold()
    if not _FULL_SHA_RE.fullmatch(normalized_commit):
        _add_error(
            errors,
            "invalid_expected_commit",
            "expected commit must be a full 40-character hexadecimal Git SHA",
        )
    _validate_report_header(report, expected_profile=expected_profile, errors=errors)
    _validate_git_identities(report, expected_commit=normalized_commit, errors=errors)
    required_steps = required_step_names(
        profile=expected_profile,
        require_web_build=require_web_build,
        require_topn_slice=require_topn_slice,
    )
    observed = _index_steps(report.get("steps"), errors=errors)
    missing_steps, failed_steps = _validate_steps(
        observed,
        required_steps=required_steps,
        errors=errors,
    )

    return {
        "ok": not errors,
        "errors": errors,
        "expected_profile": expected_profile,
        "expected_commit": normalized_commit,
        "required_steps": list(required_steps),
        "observed_steps": list(observed),
        "missing_steps": missing_steps,
        "failed_steps": failed_steps,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate that a full-gate JSON report is clean, complete, and bound to a Git commit."
    )
    parser.add_argument("report", type=Path)
    parser.add_argument("--expected-profile", choices=("ci", "full"), required=True)
    parser.add_argument("--expected-commit", required=True)
    parser.add_argument("--require-web-build", action="store_true")
    parser.add_argument("--require-topn-slice", action="store_true")
    args = parser.parse_args(argv)

    if args.report.name.casefold() == "latest.json":
        print("[FAIL] mutable_report_name: latest.json cannot be release evidence")
        return 1
    try:
        payload = json.loads(args.report.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"[FAIL] invalid_report: {type(exc).__name__}: {exc}")
        return 1
    if not isinstance(payload, Mapping):
        print("[FAIL] invalid_report: top-level JSON value must be an object")
        return 1

    result = validate_full_gate_report(
        payload,
        expected_profile=args.expected_profile,
        expected_commit=args.expected_commit,
        require_web_build=args.require_web_build,
        require_topn_slice=args.require_topn_slice,
    )
    if not result["ok"]:
        for error in result["errors"]:
            print(f"[FAIL] {error['code']}: {error['detail']}")
        return 1
    print(
        "[OK] full-gate release evidence: "
        f"profile={args.expected_profile} commit={result['expected_commit']} "
        f"required_steps={len(result['required_steps'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
