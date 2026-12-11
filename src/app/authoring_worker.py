"""Protected strategy authoring worker process shared by CLI and Web."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from core.runtime.artifact_paths import REPOSITORY_ROOT as ROOT
from core.runtime.artifact_paths import codex_worker_cache_dirs

BACKTEST_WORKER_PATH = Path(__file__).with_name("agent_backtest_service.py")
_GIT_IDENTITY_ENV = "CODEX_GIT_IDENTITY_JSON"
_BACKTEST_ARTIFACT_NAMES = ("summary.json", "static_check.json", "execution_stages.json", "source_snapshot.json")
_ArtifactState = tuple[bool, int | None, bytes | None]


def _git_output(*args: str) -> str | None:
    creationflags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(ROOT),
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
            creationflags=creationflags,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout.strip() if completed.returncode == 0 else None


def _trusted_git_identity() -> dict[str, object]:
    status = _git_output("status", "--porcelain=v2", "--branch")
    if status is None:
        return {}
    headers: dict[str, str] = {}
    dirty = False
    for line in status.splitlines():
        if line.startswith("# "):
            key, _, value = line[2:].partition(" ")
            headers[key] = value
        elif line:
            dirty = True
    commit = headers.get("branch.oid")
    if not commit or commit == "(initial)":
        return {}
    branch = headers.get("branch.head", "")
    return {"commit": commit, "branch": "HEAD" if branch == "(detached)" else branch, "dirty": dirty}


def _trusted_local_env(output_root: Path) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key.casefold() not in {"pythonhome", "pythonpath"}}
    pycache_root, numba_root = codex_worker_cache_dirs()
    env.update(
        {
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPYCACHEPREFIX": str(pycache_root),
            "NUMBA_CACHE_DIR": str(numba_root),
            "RUN_META_GIT": "0",
        }
    )
    git_identity = _trusted_git_identity()
    if git_identity:
        env[_GIT_IDENTITY_ENV] = json.dumps(git_identity, ensure_ascii=True, sort_keys=True)
    return env


def _option_value(items: list[str], name: str) -> str:
    for index, item in enumerate(items):
        if item == name:
            if index + 1 >= len(items) or str(items[index + 1]).startswith("--"):
                raise ValueError(f"Codex worker option {name} requires a value")
            return str(items[index + 1])
        if item.startswith(f"{name}="):
            value = item.split("=", 1)[1]
            if not value:
                raise ValueError(f"Codex worker option {name} requires a value")
            return value
    return ""


def _without_options(items: list[str], names: set[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(items):
        item = items[index]
        matched = next((name for name in names if item == name or item.startswith(f"{name}=")), None)
        if matched is None:
            out.append(item)
            index += 1
            continue
        if item == matched:
            index += 2
        else:
            index += 1
    return out


def _reject_ambiguous_options(items: list[str]) -> None:
    counts: dict[str, int] = {}
    for item in items:
        if not item.startswith("--"):
            continue
        name = item.split("=", 1)[0]
        counts[name] = counts.get(name, 0) + 1
    duplicates = sorted(
        (name for name, count in counts.items() if count > 1 and name != "--override"), key=str.casefold
    )
    if duplicates:
        raise ValueError(f"Codex worker rejects duplicate options: {duplicates}")


def _worker_timeout(raw: str) -> int:
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"Codex worker --worker-timeout must be an integer: {raw!r}") from None


def _require_run_output_root(path: Path) -> Path:
    resolved = path.resolve()
    allowed = (ROOT / "output").resolve()
    try:
        relative = resolved.relative_to(allowed)
    except ValueError:
        raise ValueError(f"Codex worker output must be inside {allowed}: {resolved}") from None
    if not relative.parts:
        raise ValueError("Codex worker output must use a dedicated directory below output/")
    return resolved


def _require_backtest_json_output(path: Path, output_root: Path) -> Path:
    resolved_root = output_root.resolve()
    candidate = path if path.is_absolute() else resolved_root / path
    resolved = candidate.resolve()
    try:
        relative = resolved.relative_to(resolved_root)
    except ValueError:
        raise ValueError(f"Codex backtest --json-out must be inside {resolved_root}: {resolved}") from None
    if not relative.parts:
        raise ValueError("Codex backtest --json-out must name a file below the output directory")
    return resolved


def _require_module_reference(args: list[str], *, prefixes: tuple[str, ...] | None) -> str:
    module = _option_value(args, "--module").strip()
    if not module:
        raise ValueError("Codex worker requires an explicit --module import path")
    if prefixes is not None and not module.startswith(prefixes):
        raise ValueError(f"Codex worker module is outside approved strategy namespaces: {module}")
    return module


def _campaign_db_write_paths(args: list[str]) -> list[Path]:
    campaign_id = _option_value(args, "--campaign-id")
    raw = _option_value(args, "--campaign-db")
    if not campaign_id and not raw:
        return []
    from core.research.campaign import resolve_campaign_db_path

    db_path = resolve_campaign_db_path(raw or None, repo_root=ROOT)
    return [db_path, Path(f"{db_path}-journal"), Path(f"{db_path}-shm"), Path(f"{db_path}-wal")]


def _write_json_artifact(path: Path, payload: dict[str, object]) -> None:
    if path.name == "summary.json":
        from app.agent_backtest_service import summary_execution
        from strategies.authoring.run_validity import attach_run_validity

        attach_run_validity(payload, resolved_execution=summary_execution(payload))
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(path))


def _artifact_state(path: Path) -> _ArtifactState:
    try:
        content = path.read_bytes()
        mtime_ns = path.stat().st_mtime_ns
    except FileNotFoundError:
        return False, None, None
    except OSError:
        try:
            mtime_ns = path.stat().st_mtime_ns
        except OSError:
            mtime_ns = None
        return path.exists(), mtime_ns, None
    return True, mtime_ns, content


def _snapshot_backtest_artifacts(output_root: Path) -> dict[str, _ArtifactState]:
    return {name: _artifact_state(output_root / name) for name in _BACKTEST_ARTIFACT_NAMES}


def _artifact_updated(output_root: Path, name: str, before: dict[str, _ArtifactState]) -> bool:
    return _artifact_state(output_root / name) != before[name]


def _ensure_backtest_worker_failure_artifacts(
    output_root: Path,
    *,
    artifacts_before: dict[str, _ArtifactState],
    status: str,
    reason: str,
    exit_code: int,
    timed_out: bool = False,
    preserve_updated_summary: bool = False,
) -> None:
    summary_path = output_root / "summary.json"
    static_path = output_root / "static_check.json"
    summary_updated = _artifact_updated(output_root, "summary.json", artifacts_before)
    static_updated = _artifact_updated(output_root, "static_check.json", artifacts_before)
    stages_updated = _artifact_updated(output_root, "execution_stages.json", artifacts_before)
    if not static_updated:
        _write_json_artifact(
            static_path,
            {"ok": False, "status": "not_completed", "profile": "unknown", "reports": [], "promotion_ready": False},
        )
    stages: dict[str, object] = {
        "worker_process": {
            "status": "fail",
            "failure_code": status,
            "exit_code": int(exit_code),
            "timed_out": bool(timed_out),
        }
    }
    if not preserve_updated_summary or not stages_updated:
        _write_json_artifact(output_root / "execution_stages.json", stages)
    if preserve_updated_summary and summary_updated:
        return
    snapshot = {}
    if _artifact_updated(output_root, "source_snapshot.json", artifacts_before):
        snapshot = json.loads((output_root / "source_snapshot.json").read_text(encoding="utf-8"))
    _write_json_artifact(
        summary_path,
        {
            "ok": False,
            "status": status,
            "reason": reason,
            "failure_stage": "worker_process",
            "failure_code": status,
            "error_type": "",
            "exit_code": int(exit_code),
            "timed_out": bool(timed_out),
            "output_dir": str(output_root),
            "promotion_ready": False,
            "stages": stages,
            "source_snapshot": snapshot,
        },
    )


def _run_worker(
    *, entrypoint: str, args: list[str], output_root: Path, timeout_sec: int, validation_worker: Path | None = None
) -> int:
    output_root.mkdir(parents=True, exist_ok=True)
    _campaign_db_write_paths(args)
    artifacts_before = _snapshot_backtest_artifacts(output_root) if entrypoint == "backtest" else {}
    entrypoint_path = BACKTEST_WORKER_PATH if entrypoint == "backtest" else validation_worker
    if entrypoint_path is None:
        raise ValueError(f"Unsupported Codex strategy entrypoint: {entrypoint}")
    if entrypoint == "backtest":
        from app.agent_backtest_service import _preserve_strategy_source

        target = _option_value(args, "--module")
        candidate = Path(target) if target.endswith(".py") else Path(target.replace(".", "/") + ".py")
        candidate = (candidate if candidate.is_absolute() else ROOT / candidate).resolve()
        if target and candidate.is_relative_to(ROOT.resolve()):
            try:
                _preserve_strategy_source(candidate, output_root)
            except (OSError, ValueError) as exc:
                _ensure_backtest_worker_failure_artifacts(
                    output_root,
                    artifacts_before=artifacts_before,
                    status="source_snapshot_failed",
                    reason=str(exc),
                    exit_code=1,
                )
                return 1
    command = [sys.executable, "-I", "-X", "utf8", str(entrypoint_path), *args]
    creationflags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        environment = _trusted_local_env(output_root)
        if entrypoint == "backtest":
            # Validation and resident batch hosts can run multiple requests.
            environment.setdefault("JSHS_FEATURE_NODE_CACHE", "0")
        completed = subprocess.run(
            command,
            cwd=str(ROOT),
            env=environment,
            encoding="utf-8",
            capture_output=True,
            timeout=max(1, int(timeout_sec)),
            check=False,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired as exc:
        if exc.stdout:
            print(exc.stdout, end="" if str(exc.stdout).endswith("\n") else "\n")
        if exc.stderr:
            print(exc.stderr, end="" if str(exc.stderr).endswith("\n") else "\n", file=sys.stderr)
        print(f"Codex worker timed out after {max(1, int(timeout_sec))} seconds", file=sys.stderr)
        if entrypoint == "backtest":
            _ensure_backtest_worker_failure_artifacts(
                output_root,
                artifacts_before=artifacts_before,
                status="worker_timeout",
                reason=f"worker timed out after {max(1, int(timeout_sec))} seconds",
                exit_code=124,
                timed_out=True,
            )
        return 124
    except OSError as exc:
        print(f"Unable to start Codex {entrypoint} worker: {exc}", file=sys.stderr)
        if entrypoint == "backtest":
            _ensure_backtest_worker_failure_artifacts(
                output_root,
                artifacts_before=artifacts_before,
                status="worker_launch_failed",
                reason=str(exc),
                exit_code=1,
            )
        return 1
    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    return_code = int(completed.returncode)
    if entrypoint == "backtest":
        summary_updated = _artifact_updated(output_root, "summary.json", artifacts_before)
        missing_after_success = return_code == 0 and not summary_updated
        failed_without_summary = return_code != 0 and not summary_updated
        child_reported_failure = return_code != 0 and summary_updated
        if not (missing_after_success or failed_without_summary or child_reported_failure):
            return return_code
        _ensure_backtest_worker_failure_artifacts(
            output_root,
            artifacts_before=artifacts_before,
            status="worker_artifact_missing" if missing_after_success else "worker_process_failed",
            reason=(
                "worker returned success without a current summary.json"
                if missing_after_success
                else f"worker exited with code {return_code} before writing a current summary.json"
            ),
            exit_code=return_code if return_code else 1,
            preserve_updated_summary=child_reported_failure,
        )
        if missing_after_success:
            return 1
    return return_code


def run_trusted_backtest(args: list[str]) -> int:
    """Validate backtest arguments and launch the packaged isolated worker."""
    _reject_ambiguous_options(args)
    timeout_text = _option_value(args, "--worker-timeout") or "3600"
    args = _without_options(args, {"--worker-timeout"})
    allow_outside_generated = any(
        item == "--allow-outside-generated" or item.startswith("--allow-outside-generated=") for item in args
    )
    module = _require_module_reference(
        args, prefixes=None if allow_outside_generated else ("strategy_library.generated.",)
    )
    from app.agent_backtest_service import default_output_dir

    output_text = _option_value(args, "--output-dir")
    output_root = _require_run_output_root(Path(output_text) if output_text else default_output_dir(module))
    json_output_text = _option_value(args, "--json-out")
    args = _without_options(args, {"--output-dir", "--json-out"})
    args.extend(["--output-dir", str(output_root)])
    if json_output_text:
        json_output = _require_backtest_json_output(Path(json_output_text), output_root)
        args.extend(["--json-out", str(json_output)])
    return _run_worker(
        entrypoint="backtest", args=args, output_root=output_root, timeout_sec=_worker_timeout(timeout_text)
    )


def run_trusted_validation(args: list[str], *, worker_path: Path, module_prefixes: tuple[str, ...]) -> int:
    """Validate arguments for the CLI-selected validation worker."""
    _reject_ambiguous_options(args)
    timeout_text = _option_value(args, "--worker-timeout") or "3600"
    args = _without_options(args, {"--worker-timeout"})
    _require_module_reference(args, prefixes=module_prefixes)
    output_text = _option_value(args, "--output-root")
    if output_text:
        output_root = _require_run_output_root(Path(output_text))
    else:
        from core.runtime.metadata import create_run_id

        output_root = _require_run_output_root(
            ROOT / "output" / "tools" / "strategy_validation" / f"codex_{create_run_id()}"
        )
        args.extend(["--output-root", str(output_root)])
    return _run_worker(
        entrypoint="validate",
        args=args,
        output_root=output_root,
        timeout_sec=_worker_timeout(timeout_text),
        validation_worker=worker_path,
    )
