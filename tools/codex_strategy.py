"""策略作者统一入口：能力查询、脚手架、描述、检查、回测与验证。"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.local_artifact_paths import codex_worker_cache_dirs

_GIT_IDENTITY_ENV = "CODEX_GIT_IDENTITY_JSON"
_VALIDATION_MODULE_PREFIXES = (
    "strategies.",
    "strategy_library.builtin.",
    "strategy_library.custom.",
    "strategy_library.generated.",
    "strategy_library.validated.",
)
_COMPILE_MODULE_PREFIXES = _VALIDATION_MODULE_PREFIXES + ("strategy_library.published.", "web.strategy_library.")
_COMMANDS = ("backtest", "validate", "capabilities", "fields", "scaffold", "check", "compile", "contract")
_COMMAND_HELP = {
    "contract": "Read the shared local/Web authoring contract and actual task inputs.",
    "backtest": (
        "Run one generated strategy through the protected backtest worker; "
        "--target-weight-curve selects the dynamic equity-curve contract and "
        "--target-weight-assess selects actual-ledger assessment."
    ),
    "validate": "Run one strategy through the protected validation worker.",
    "capabilities": "Inspect authoring profiles and framework capabilities.",
    "fields": "Inspect strategy fields and configured daily inputs.",
    "scaffold": "Create a neutral generated-strategy scaffold.",
    "check": "Inspect a draft or run promotion checks against repository source.",
    "compile": "Compile one strategy plan and explain its runtime stages.",
}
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
    commit = _git_output("rev-parse", "HEAD")
    if not commit:
        return {}
    status = _git_output("status", "--porcelain")
    if status is None:
        return {}
    branch = _git_output("rev-parse", "--abbrev-ref", "HEAD")
    return {"commit": commit, "branch": branch or "", "dirty": bool(status)}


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
    from core.research_campaign import resolve_campaign_db_path

    db_path = resolve_campaign_db_path(raw or None, repo_root=ROOT)
    return [db_path, Path(f"{db_path}-journal"), Path(f"{db_path}-shm"), Path(f"{db_path}-wal")]


def _write_json_artifact(path: Path, payload: dict[str, object]) -> None:
    if path.name == "summary.json":
        from strategies.authoring.run_validity import attach_run_validity
        from tools.agent_strategy_backtest import summary_execution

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


def _run_worker(*, entrypoint: str, args: list[str], output_root: Path, timeout_sec: int) -> int:
    output_root.mkdir(parents=True, exist_ok=True)
    _campaign_db_write_paths(args)
    artifacts_before = _snapshot_backtest_artifacts(output_root) if entrypoint == "backtest" else {}
    entrypoint_path = {
        "backtest": ROOT / "tools" / "agent_strategy_backtest.py",
        "validate": ROOT / "tools" / "validate_strategy.py",
    }.get(entrypoint)
    if entrypoint_path is None:
        raise ValueError(f"Unsupported Codex strategy entrypoint: {entrypoint}")
    if entrypoint == "backtest":
        from tools.agent_strategy_backtest import _preserve_strategy_source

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
    command = [sys.executable, "-I", str(entrypoint_path), *args]
    creationflags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        completed = subprocess.run(
            command,
            cwd=str(ROOT),
            env=_trusted_local_env(output_root),
            text=True,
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


def _build_top_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python tools/codex_strategy.py",
        description="Author, check, backtest, and validate repository strategies.",
        allow_abbrev=False,
    )
    subparsers = parser.add_subparsers(dest="command", metavar="{" + ",".join(_COMMANDS) + "}")
    for command in _COMMANDS:
        subparsers.add_parser(command, add_help=False, help=_COMMAND_HELP[command])
    return parser


def _build_capabilities_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python tools/codex_strategy.py capabilities",
        description="Inspect the strategy-authoring capability registry.",
        allow_abbrev=False,
    )
    parser.add_argument("--id", default="", help="Show one capability by id.")
    parser.add_argument(
        "--runtime", default="", help="Runtime used to report availability (default: the standard repository runtime)."
    )
    parser.add_argument(
        "--portfolio-engine", default="", help="Optional portfolio engine used to resolve execution capabilities."
    )
    parser.add_argument("--run-mode", default="", help="Optional run mode used with --portfolio-engine.")
    parser.add_argument(
        "--available-only", action="store_true", help="Show only capabilities executable by the selected runtime."
    )
    parser.add_argument("--json", action="store_true", help="Print the complete machine-readable payload.")
    return parser


def _build_fields_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python tools/codex_strategy.py fields",
        description="Inspect the daily strategy-field catalog without exposing configuration secrets.",
        allow_abbrev=False,
    )
    parser.add_argument("--id", default="", help="Show one field by canonical name or alias.")
    parser.add_argument(
        "--configured",
        action="store_true",
        help="Include configured panel source and daily input columns (not a physical-data guarantee).",
    )
    parser.add_argument("--json", action="store_true", help="Print the complete machine-readable payload.")
    parser.add_argument(
        "--start-time", default="", help="Task input inspection start date; defaults to configured window."
    )
    parser.add_argument("--end-time", default="", help="Task input inspection end date; defaults to configured window.")
    return parser


def _build_scaffold_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python tools/codex_strategy.py scaffold",
        description="Create a neutral strategy module under strategy_library/generated/.",
        allow_abbrev=False,
    )
    parser.add_argument("--name", required=True, help="Generated module name without the .py suffix.")
    parser.add_argument("--profile", choices=("rule", "factor", "panel"), default="rule")
    parser.add_argument(
        "--capability",
        action="append",
        default=[],
        help="Optional capability id; repeat the option to select more than one.",
    )
    parser.add_argument(
        "--without-capability",
        action="append",
        default=[],
        help="Exclude an optional profile-default capability; repeat as needed.",
    )
    parser.add_argument(
        "--runtime",
        default="",
        help="Target runtime used to reject unavailable capabilities (default: standard runtime).",
    )
    parser.add_argument(
        "--portfolio-engine", default="", help="Optional portfolio engine used to resolve execution capabilities."
    )
    parser.add_argument("--run-mode", default="", help="Optional run mode used with --portfolio-engine.")
    parser.add_argument(
        "--allow-unavailable-runtime",
        action="store_true",
        help="Generate schema/programmatic-runtime scaffolds even when the selected runtime cannot execute them.",
    )
    parser.add_argument(
        "--output", default="", help="Optional explicit output path inside strategy_library/generated/."
    )
    parser.add_argument("--json", action="store_true", help="Print the scaffold result as JSON.")
    return parser


def _build_check_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python tools/codex_strategy.py check",
        description=(
            "Inspect draft diagnostics without blocking iteration, or run explicit "
            "promotion checks without importing the strategy."
        ),
        allow_abbrev=False,
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--module", default="", help="Repository Python import path.")
    target.add_argument("--path", default="", help="Repository-relative or absolute .py source path.")
    parser.add_argument(
        "--profile",
        choices=("draft", "promotion", "skipped"),
        default="draft",
        help="Check profile; draft reports authoring issues without making them a hard gate.",
    )
    parser.add_argument("--json", action="store_true", help="Print the complete static-check report.")
    return parser


def _build_compile_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python tools/codex_strategy.py compile",
        description="Compile one repository strategy into its immutable StrategyPlan.",
        allow_abbrev=False,
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--module", default="", help="Repository Python import path.")
    target.add_argument("--path", default="", help="Repository-relative or absolute .py source path.")
    parser.add_argument("--json", action="store_true", help="Print the complete compile explanation as JSON.")
    return parser


def _help_requested(args: Sequence[str]) -> bool:
    return any(item in {"-h", "--help"} for item in args)


def _json_text(value: object, *, indent: int | None = 2) -> str:
    return json.dumps(value, ensure_ascii=True, indent=indent, sort_keys=True, default=str)


def _authoring_api() -> Any:
    import strategies.authoring as authoring

    return authoring


def _human_value(value: object) -> str:
    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(item) for item in value) or "(none)"
    if isinstance(value, dict):
        return _json_text(value, indent=None)
    if value in (None, ""):
        return "(none)"
    return str(value)


def _print_capability_record(record: dict[str, object], *, prefix: str = "") -> None:
    capability_id = str(record.get("id") or record.get("capability_id") or "<unknown>")
    print(f"{prefix}id={capability_id}")
    for key in sorted((key for key in record if key not in {"id", "capability_id"}), key=str.casefold):
        print(f"{prefix}{key}={_human_value(record[key])}")


def _print_capability_summary(record: dict[str, object], *, prefix: str = "") -> None:
    capability_id = str(record.get("id") or record.get("capability_id") or "<unknown>")
    profiles = _human_value(record.get("profiles"))
    defaults = _human_value(record.get("default_profiles"))
    summary = str(record.get("summary") or record.get("description") or "").strip()
    runtime = record.get("runtime")
    runtime_text = ""
    if isinstance(runtime, dict):
        runtime_text = f" runtime={runtime.get('id', '<unknown>')}:{runtime.get('status', '<unknown>')}"
    print(f"{prefix}id={capability_id} profiles={profiles} defaults={defaults}{runtime_text} summary={summary}")


def _capabilities_command(args: list[str]) -> int:
    parser = _build_capabilities_parser()
    if _help_requested(args):
        print(parser.format_help(), end="")
        return 0
    parsed = parser.parse_args(args)
    api = _authoring_api()
    capability_id = str(parsed.id or "").strip()
    runtime_id = str(parsed.runtime or api.STANDARD_RUNTIME_ID).strip().casefold()
    portfolio_engine = str(parsed.portfolio_engine or "").strip().casefold()
    run_mode = str(parsed.run_mode or "").strip().casefold()
    payload_kwargs: dict[str, object] = {"runtime_id": runtime_id}
    if portfolio_engine:
        payload_kwargs["portfolio_engine"] = portfolio_engine
    if run_mode:
        payload_kwargs["run_mode"] = run_mode
    try:
        if portfolio_engine or run_mode:
            from backtest.engines.contracts import resolve_execution

            payload_kwargs["execution"] = resolve_execution(portfolio_engine, run_mode)
        payload = api.capability_payload(capability_id or None, **payload_kwargs)
    except (KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))

    if capability_id:
        runtime = payload.get("runtime") if isinstance(payload, dict) else None
        if parsed.available_only and isinstance(runtime, dict) and runtime.get("status") != "available":
            parser.error(f"capability {capability_id!r} is unavailable on runtime {runtime_id!r}")
    else:
        records = payload.get("capabilities", []) if isinstance(payload, dict) else []
        if parsed.available_only:
            records = [
                record
                for record in records
                if isinstance(record, dict)
                and isinstance(record.get("runtime"), dict)
                and record["runtime"].get("status") == "available"
            ]
            payload = dict(payload)
            payload["capabilities"] = records
            payload["available_only"] = True
        capability_ids = tuple(
            str(record.get("id") or record.get("capability_id") or "")
            for record in records
            if isinstance(record, dict) and str(record.get("id") or record.get("capability_id") or "")
        )

    if parsed.json:
        print(_json_text(payload))
        return 0
    if capability_id:
        _print_capability_record(dict(payload))
        return 0

    print(f"schema_version={_human_value(payload.get('schema_version'))}")
    print(f"registry_version={_human_value(payload.get('registry_version'))}")
    print(f"runtime={_human_value(payload.get('runtime'))}")
    print(f"profiles={_human_value(payload.get('profiles'))}")
    records = {
        str(record.get("id") or record.get("capability_id") or ""): record
        for record in payload.get("capabilities", [])
        if isinstance(record, dict)
    }
    print(f"capability_count={len(capability_ids)}")
    for capability_id in capability_ids:
        record = records.get(capability_id)
        if record is None:
            try:
                record = api.capability_payload(capability_id, **payload_kwargs)
            except (KeyError, TypeError, ValueError) as exc:
                parser.error(str(exc))
        _print_capability_summary(dict(record), prefix="  ")
    return 0


def _contract_command(args: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python tools/codex_strategy.py contract", allow_abbrev=False)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--capability", default="", help="Describe one capability under the fixed task conditions.")
    selection.add_argument("--compose", default="", help="Explain comma-separated selected capabilities.")
    parser.add_argument(
        "--input-field",
        action="append",
        default=[],
        help="Raw input dependency for composition checks; repeat as needed.",
    )
    parser.add_argument("--start-time", default="")
    parser.add_argument("--end-time", default="")
    parser.add_argument("--run-mode", choices=("curve", "assess", "single"), default="")
    parser.add_argument("--portfolio-engine", default="")
    parser.add_argument("--panel-source", default="parquet", choices=("parquet",))
    parser.add_argument("--panel-path", default="", help="Same panel.path override as backtest.")
    parser.add_argument("--override", action="append", default=[], help="Same safe key=value overrides as backtest.")
    target_weight_mode = parser.add_mutually_exclusive_group()
    target_weight_mode.add_argument("--target-weight-curve", action="store_true")
    target_weight_mode.add_argument("--target-weight-assess", action="store_true")
    parser.add_argument("--portfolio-num-j", type=int, default=1)
    parser.add_argument("--portfolio-num-i", type=int, default=1)
    parser.add_argument("--min-return", type=float, default=None)
    parser.add_argument("--max-drawdown", type=float, default=None)
    parser.add_argument("--min-win-rate", type=float, default=None)
    parser.add_argument("--target-exposure", type=float, default=1.0)
    parser.add_argument("--max-positions", type=int, default=5)
    parser.add_argument("--rebalance-frequency", default="daily")
    parser.add_argument("--json", action="store_true", help="Print the shared JSON contract (also the default).")
    parsed = parser.parse_args(args)
    import math

    for key in ("min_return", "max_drawdown", "min_win_rate"):
        value = getattr(parsed, key)
        if value is not None and (not math.isfinite(value) or value < 0 or (key != "min_return" and value > 1)):
            parser.error(f"invalid fixed target {key}: {value}")
    from app.authoring_inputs import inspect_task_inputs
    from config import apply_config_overrides, get_config
    from strategies.authoring.public_contract import public_authoring_contract
    from tools.agent_strategy_backtest import (
        build_task_overrides,
        parse_override_items,
        target_weight_execution_overrides,
    )

    cfg = get_config()
    try:
        overrides = parse_override_items(parsed.override)
        for key, value in (("run.run_mode", parsed.run_mode), ("portfolio.engine", parsed.portfolio_engine)):
            if value:
                if key in overrides and overrides[key] != value:
                    raise ValueError(f"explicit task option conflicts with --override {key}")
                overrides[key] = value
        if parsed.target_weight_curve or parsed.target_weight_assess:
            overrides = target_weight_execution_overrides(
                run_mode="curve" if parsed.target_weight_curve else "assess", overrides=overrides
            )
        cfg = apply_config_overrides(
            cfg,
            build_task_overrides(
                start_time=parsed.start_time or str(cfg.backtest.start_time),
                end_time=parsed.end_time or str(cfg.backtest.end_time),
                panel_source=parsed.panel_source,
                panel_path=parsed.panel_path,
                extra_overrides=overrides,
            ),
        )
    except (TypeError, ValueError) as exc:
        parser.error(str(exc))
    request = {
        "start_date": str(cfg.backtest.start_time),
        "end_date": str(cfg.backtest.end_time),
        "run_mode": str(getattr(cfg.run.run_mode, "value", cfg.run.run_mode)),
        "portfolio_engine": str(getattr(cfg.portfolio.engine, "value", cfg.portfolio.engine)),
        "portfolio_num_j": parsed.portfolio_num_j,
        "portfolio_num_i": parsed.portfolio_num_i,
        "target_exposure": parsed.target_exposure,
        "max_positions": parsed.max_positions,
        "rebalance_frequency": parsed.rebalance_frequency,
        "min_return": parsed.min_return,
        "max_drawdown": parsed.max_drawdown,
        "min_win_rate": parsed.min_win_rate,
    }
    command = [
        "python",
        "tools/codex_strategy.py",
        "backtest",
        "--module",
        "<strategy_module>",
        "--start-time",
        request["start_date"],
        "--end-time",
        request["end_date"],
        "--panel-source",
        parsed.panel_source,
    ]
    if parsed.panel_path:
        command.extend(["--panel-path", parsed.panel_path])
    fixed_overrides = {
        **overrides,
        "portfolio.engine": request["portfolio_engine"],
        "run.run_mode": request["run_mode"],
    }
    for key in sorted(fixed_overrides, key=str.casefold):
        command.extend(["--override", f"{key}={json.dumps(fixed_overrides[key], ensure_ascii=False)}"])
    for field in ("min_return", "max_drawdown", "min_win_rate"):
        if request[field] is not None:
            command.extend(["--" + field.replace("_", "-"), str(request[field])])
    from backtest.engines.contracts import resolve_execution

    execution = resolve_execution(request["portfolio_engine"], request["run_mode"])
    if execution.data_scope != "single_stock" and execution.decision_kind == "signal":
        command.extend(["--min-slots", f"{parsed.portfolio_num_j}x{parsed.portfolio_num_i}"])
    request["_local_backtest_command"] = command
    inventory = inspect_task_inputs(cfg=cfg, request=request, price_columns=parsed.input_field)
    from strategies.authoring.capability_details import capability_details, explain_composition

    try:
        if parsed.capability:
            payload = capability_details(parsed.capability, request, execution=execution, data_inventory=inventory)
        elif parsed.compose:
            payload = explain_composition(
                [item.strip() for item in parsed.compose.split(",")],
                request,
                execution=execution,
                input_fields=parsed.input_field,
                data_inventory=inventory,
            )
        else:
            payload = public_authoring_contract(request, execution=execution, data_inventory=inventory)
    except ValueError as exc:
        parser.error(str(exc))
    print(_json_text(payload))
    return 0


def _configured_field_environment(api: Any) -> dict[str, object]:
    from config import get_config

    cfg = get_config()
    base_fields = tuple(api.field_catalog_payload().get("base_input_fields", ()))
    daily_fields = tuple(str(item).strip() for item in cfg.panel.daily_fields if str(item).strip())
    configured_fields = tuple(dict.fromkeys((*base_fields, *daily_fields)))
    return {
        "claim": "configured_not_guaranteed_present",
        "panel_source": str(cfg.panel.source or "").strip().casefold(),
        "panel_daily_fields": list(daily_fields),
        "configured_input_fields": list(configured_fields),
        "runtime": api.standard_runtime_payload(),
    }


def _print_field_record(record: dict[str, object], *, prefix: str = "") -> None:
    print(f"{prefix}name={_human_value(record.get('name'))}")
    for key in sorted((key for key in record if key != "name"), key=str.casefold):
        print(f"{prefix}{key}={_human_value(record[key])}")


def _fields_command(args: list[str]) -> int:
    from core.exceptions import ConfigurationError

    parser = _build_fields_parser()
    if _help_requested(args):
        print(parser.format_help(), end="")
        return 0
    parsed = parser.parse_args(args)
    api = _authoring_api()
    field_id = str(parsed.id or "").strip()
    try:
        if field_id:
            definition = api.field_definition(field_id)
            if definition is None:
                raise ValueError(f"Unknown strategy field: {field_id!r}")
            payload: dict[str, object] = definition.to_dict()
        else:
            payload = dict(api.field_catalog_payload())
        if parsed.configured:
            payload["configured_environment"] = _configured_field_environment(api)
            from app.authoring_inputs import configured_task_inputs

            window = {
                key: value
                for key, value in {"start_time": parsed.start_time, "end_time": parsed.end_time}.items()
                if value
            }
            payload["data_inventory"] = configured_task_inputs(window)
    except (AttributeError, ConfigurationError, KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))

    if parsed.json:
        print(_json_text(payload))
        return 0
    if field_id:
        _print_field_record(payload)
    else:
        print(f"catalog_version={_human_value(payload.get('catalog_version'))}")
        print(f"base_input_fields={_human_value(payload.get('base_input_fields'))}")
        print(f"reserved_fields={_human_value(payload.get('reserved_fields'))}")
        records = payload.get("fields", [])
        print(f"field_count={len(records) if isinstance(records, list) else 0}")
        if isinstance(records, list):
            for record in records:
                if isinstance(record, dict):
                    print(
                        "  "
                        f"name={record.get('name', '<unknown>')} "
                        f"role={record.get('role', '<unknown>')} "
                        f"dtype={record.get('dtype', '<unknown>')} "
                        f"source={record.get('source', '<unknown>')} "
                        f"description={record.get('description', '')}"
                    )
    configured = payload.get("configured_environment")
    if isinstance(configured, dict):
        print(f"configured_claim={_human_value(configured.get('claim'))}")
        print(f"configured_panel_source={_human_value(configured.get('panel_source'))}")
        print(f"configured_panel_daily_fields={_human_value(configured.get('panel_daily_fields'))}")
        print(f"configured_input_fields={_human_value(configured.get('configured_input_fields'))}")
        print(f"configured_runtime={_human_value(configured.get('runtime'))}")
        print("data_inventory=" + _json_text(payload.get("data_inventory", {})))
    return 0


def _scaffold_command(args: list[str]) -> int:
    parser = _build_scaffold_parser()
    if _help_requested(args):
        print(parser.format_help(), end="")
        return 0
    parsed = parser.parse_args(args)
    api = _authoring_api()
    runtime_id = str(parsed.runtime or api.STANDARD_RUNTIME_ID).strip().casefold()
    portfolio_engine = str(parsed.portfolio_engine or "").strip().casefold()
    run_mode = str(parsed.run_mode or "").strip().casefold()
    try:
        scaffold_kwargs: dict[str, object] = {
            "name": str(parsed.name).strip(),
            "profile": str(parsed.profile),
            "capabilities": tuple(parsed.capability),
            "excluded_capabilities": tuple(parsed.without_capability),
            "output_path": (Path(parsed.output) if str(parsed.output).strip() else None),
            "force": False,
            "runtime_id": runtime_id,
            "allow_unavailable_runtime": bool(parsed.allow_unavailable_runtime),
        }
        if portfolio_engine:
            scaffold_kwargs["portfolio_engine"] = portfolio_engine
        if run_mode:
            scaffold_kwargs["run_mode"] = run_mode
        if portfolio_engine or run_mode:
            from backtest.engines.contracts import resolve_execution

            scaffold_kwargs["execution"] = resolve_execution(portfolio_engine, run_mode)
        result = api.scaffold_strategy(**scaffold_kwargs)
    except (FileExistsError, KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))

    manifest = result.get("manifest") if isinstance(result.get("manifest"), dict) else {}
    resolved = manifest.get("capabilities", ())
    excluded = manifest.get("excluded_capabilities", ())
    if parsed.json:
        output = dict(result)
        output["resolved_capabilities"] = list(resolved) if isinstance(resolved, (list, tuple, set)) else resolved
        print(_json_text(output))
        return 0
    print(f"status={_human_value(result.get('status'))}")
    print(f"path={_human_value(result.get('path'))}")
    print(f"module={_human_value(result.get('module'))}")
    print(f"profile={_human_value(manifest.get('profile', parsed.profile))}")
    print(f"runtime={_human_value(manifest.get('runtime_id', runtime_id))}")
    print(f"runtime_unavailable_capabilities={_human_value(manifest.get('runtime_unavailable_capabilities', {}))}")
    print(f"resolved_capabilities={_human_value(resolved)}")
    print(f"excluded_capabilities={_human_value(excluded)}")
    return 0


def _resolve_repo_source(*, module: str = "", path: str = "") -> Path:
    from core.strategy_catalog import published_alias, published_source

    root = ROOT.resolve()
    module_text = str(module or "").strip()
    path_text = str(path or "").strip()
    if module_text:
        parts = module_text.split(".")
        if not parts or any(not part.isidentifier() for part in parts):
            raise ValueError(f"invalid Python module path: {module_text}")
        candidate = root.joinpath(*parts).with_suffix(".py")
    else:
        if not path_text:
            raise ValueError("one of --module or --path is required")
        candidate = Path(path_text)
        if not candidate.is_absolute():
            candidate = root / candidate
    profile = published_alias(module_text or path_text, root)
    if profile is not None:
        source = published_source(profile, library=root / "strategy_library")
        if source is None:
            raise ValueError(f"published strategy source does not exist: {profile.name}")
        candidate = source
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        raise ValueError(f"strategy source must be inside repository: {resolved}") from None
    if resolved.suffix.casefold() != ".py":
        raise ValueError(f"strategy source must be a .py file: {resolved}")
    if not resolved.is_file():
        raise ValueError(f"strategy source does not exist: {resolved}")
    return resolved


def _profiled_authoring_check(path: Path, *, profile: str = "draft") -> dict[str, Any]:
    from strategies.authoring.checks import check_strategy_path

    return check_strategy_path(path, profile=profile)


def _check_command(args: list[str]) -> int:
    parser = _build_check_parser()
    if _help_requested(args):
        print(parser.format_help(), end="")
        return 0
    parsed = parser.parse_args(args)
    try:
        path = _resolve_repo_source(module=parsed.module, path=parsed.path)
        payload = _profiled_authoring_check(path, profile=str(parsed.profile))
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))

    if parsed.json:
        print(_json_text(payload))
    else:
        print(f"ok={str(bool(payload.get('ok'))).lower()}")
        print(f"profile={payload.get('profile', parsed.profile)}")
        print(f"diagnostics_ok={str(bool(payload.get('diagnostics_ok'))).lower()}")
        print(f"promotion_ready={str(bool(payload.get('promotion_ready'))).lower()}")
        print(f"path={path}")
        for report in payload.get("reports", []):
            if not isinstance(report, dict):
                continue
            for issue in report.get("issues", []):
                if not isinstance(issue, dict):
                    continue
                print(f"{issue.get('severity', 'unknown')} {issue.get('code', 'unknown')}: {issue.get('message', '')}")
    return 0 if bool(payload.get("ok")) else 1


def _compile_command(args: list[str]) -> int:
    parser = _build_compile_parser()
    if _help_requested(args):
        print(parser.format_help(), end="")
        return 0
    parsed = parser.parse_args(args)
    try:
        target = str(parsed.module or "").strip()
        if target:
            if not target.startswith(_COMPILE_MODULE_PREFIXES):
                raise ValueError(f"Codex compile module is outside approved strategy namespaces: {target}")
        else:
            target = str(_resolve_repo_source(path=parsed.path))
        from strategies.strategy_loader import load_strategy_descriptor

        descriptor = load_strategy_descriptor(target, reload_module=True)
        payload: dict[str, object] = {
            "status": "compiled",
            "module": descriptor.module_path,
            "source_path": descriptor.source_path,
            "contract_hash": descriptor.contract_hash,
            "plan": descriptor.plan.to_dict(),
            "requirements": descriptor.requirements.to_dict(),
            "strategy_spec": descriptor.spec.to_dict(),
            "advanced_spec": descriptor.advanced.to_dict(),
        }
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))

    if parsed.json:
        print(_json_text(payload))
    else:
        plan = payload["plan"]
        requirements = payload["requirements"]
        print(f"status={payload['status']}")
        print(f"module={payload['module']}")
        print(f"contract_hash={payload['contract_hash']}")
        print(f"plan_hash={plan['plan_hash']}")
        print(f"execution_mode={plan['execution_mode']}")
        print(f"hooks={_human_value(plan['hooks'])}")
        print(f"capabilities={_human_value(requirements['capabilities'])}")
        print(f"execution_stages={_human_value(requirements['execution_stages'])}")
    return 0


def _run_entrypoint_help(entrypoint: str) -> int:
    entrypoint_path = {
        "backtest": ROOT / "tools" / "agent_strategy_backtest.py",
        "validate": ROOT / "tools" / "validate_strategy.py",
    }.get(entrypoint)
    if entrypoint_path is None:
        raise ValueError(f"Unsupported Codex strategy entrypoint: {entrypoint}")
    env = {key: value for key, value in os.environ.items() if key.casefold() not in {"pythonhome", "pythonpath"}}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    creationflags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        completed = subprocess.run(
            [sys.executable, "-I", str(entrypoint_path), "--help"],
            cwd=str(ROOT),
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired:
        print(f"Codex {entrypoint} help timed out", file=sys.stderr)
        return 124
    except OSError as exc:
        print(f"Unable to load Codex {entrypoint} help: {exc}", file=sys.stderr)
        return 2
    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    return int(completed.returncode)


def _print_worker_wrapper_help(entrypoint: str) -> None:
    print("\nCodex wrapper options:")
    if entrypoint == "validate":
        print("  --module MODULE          Required by the Codex wrapper; config fallback is disabled.")
        print(
            "  --output-root PATH       Must be a dedicated directory below output/; "
            "the wrapper creates one when omitted."
        )
    elif entrypoint == "backtest":
        print("  --output-dir PATH        Must be a dedicated directory below output/.")
    print("  --worker-timeout SECONDS  Maximum wall-clock time for the isolated worker (default: 3600).")


def main(argv: Sequence[str] | None = None) -> int:
    args = list(argv) if argv is not None else list(sys.argv[1:])
    top_parser = _build_top_parser()
    if not args:
        top_parser.print_help(sys.stderr)
        return 2
    if args[0] in {"-h", "--help"}:
        print(top_parser.format_help(), end="")
        return 0
    if args[0] not in _COMMANDS:
        top_parser.error(f"argument command: invalid choice: {args[0]!r} (choose from {', '.join(_COMMANDS)})")
    command = args.pop(0)
    if command == "capabilities":
        return _capabilities_command(args)
    if command == "contract":
        return _contract_command(args)
    if command == "fields":
        return _fields_command(args)
    if command == "scaffold":
        return _scaffold_command(args)
    if command == "check":
        return _check_command(args)
    if command == "compile":
        return _compile_command(args)
    if _help_requested(args):
        return_code = _run_entrypoint_help(command)
        if return_code == 0:
            _print_worker_wrapper_help(command)
        return return_code

    _reject_ambiguous_options(args)
    timeout_text = _option_value(args, "--worker-timeout") or "3600"
    args = _without_options(args, {"--worker-timeout"})
    if command == "backtest":
        allow_outside_generated = any(
            item == "--allow-outside-generated" or item.startswith("--allow-outside-generated=") for item in args
        )
        module = _require_module_reference(
            args, prefixes=None if allow_outside_generated else ("strategy_library.generated.",)
        )
        from tools.agent_strategy_backtest import default_output_dir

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

    _require_module_reference(args, prefixes=_VALIDATION_MODULE_PREFIXES)
    output_text = _option_value(args, "--output-root")
    if output_text:
        output_root = _require_run_output_root(Path(output_text))
    else:
        from core.run_metadata import create_run_id

        output_root = _require_run_output_root(
            ROOT / "output" / "tools" / "strategy_validation" / f"codex_{create_run_id()}"
        )
        args.extend(["--output-root", str(output_root)])
    return _run_worker(
        entrypoint="validate", args=args, output_root=output_root, timeout_sec=_worker_timeout(timeout_text)
    )


def _script_main(argv: Sequence[str] | None = None) -> int:
    try:
        return main(argv)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(_script_main())
