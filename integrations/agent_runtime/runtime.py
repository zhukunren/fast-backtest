from __future__ import annotations

import json
from datetime import datetime
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.agent_runtime.result_pack import DEFAULT_AGENT_RUNS_DIR, pack_run_result
from integrations.openclaw import runtime as openclaw_runtime


TEMPLATE_PATHS = {
    "basic": ROOT / "strategies" / "templates" / "template.py",
}
GENERATED_DIR = ROOT / "strategy_library" / "generated"
DEFAULT_PROTOCOL_PATH = ROOT / "docs" / "validation" / "strategy_validation_protocol_template.json"
SUMMARY_ARTIFACT_NAME = "summary.json"
METRICS_ARTIFACT_NAME = "metrics.json"
VALIDATION_SUMMARY_ARTIFACT_NAME = "validation_summary.json"
ARTIFACTS_INDEX_NAME = "artifacts_index.json"

STATUS_RANKS = {
    "completed": 3,
    "partial": 2,
    "skipped": 1,
    "failed": 0,
}
VALIDATION_RANKS = {
    "promote": 3,
    "approved": 3,
    "pass": 2,
    "review": 1,
    "hold": 0,
    "reject": -1,
}
COMPARISON_METRICS = (
    ("status_rank", "higher", "higher status quality"),
    ("validation_rank", "higher", "stronger validation decision"),
    ("final_net_value", "higher", "higher final net value"),
    ("max_drawdown", "lower", "lower max drawdown"),
    ("duration_sec", "lower", "lower duration"),
)


def slugify_strategy_name(name: str) -> str:
    return openclaw_runtime.slugify_strategy_name(name)


def build_generated_module_name(strategy_name: str) -> str:
    slug = slugify_strategy_name(strategy_name)
    return f"strategy_library.generated.agent_{slug}"


def module_to_path(module_name: str) -> Path:
    module_name = str(module_name or "").strip()
    if not module_name:
        raise ValueError("module_name is required")
    if module_name.endswith(".py") or "/" in module_name or "\\" in module_name:
        path = Path(module_name)
        return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()
    return (ROOT / Path(*module_name.split("."))).with_suffix(".py")


def build_health_report() -> dict[str, Any]:
    templates = [
        {
            "name": name,
            "path": path.relative_to(ROOT).as_posix(),
            "exists": path.exists(),
        }
        for name, path in sorted(TEMPLATE_PATHS.items())
    ]
    return {
        "ok": True,
        "adapter": "agent_runtime",
        "status": "transition",
        "phase": "stage2_skeleton",
        "repo_root": str(ROOT),
        "generated_dir": str(GENERATED_DIR),
        "default_protocol": str(DEFAULT_PROTOCOL_PATH),
        "backing_runtime": "integrations.openclaw.runtime",
        "docs": {
            "agent_index": "docs/agent/README.md",
            "runbook": "docs/agent/RUNBOOK.md",
            "promotion_boundaries": "docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md",
        },
        "templates": templates,
    }


def build_preflight_report() -> dict[str, Any]:
    from tests_support.offline_smoke_support import FIXTURE_ROOT

    template_checks = {
        name: {
            "path": str(path),
            "exists": path.exists(),
        }
        for name, path in sorted(TEMPLATE_PATHS.items())
    }
    checks = {
        "default_protocol": {
            "path": str(DEFAULT_PROTOCOL_PATH),
            "exists": DEFAULT_PROTOCOL_PATH.exists(),
        },
        "generated_dir": {
            "path": str(GENERATED_DIR),
            "exists": GENERATED_DIR.exists(),
        },
        "offline_smoke_fixture_root": {
            "path": str(FIXTURE_ROOT),
            "exists": FIXTURE_ROOT.exists(),
        },
    }
    ok = all(item["exists"] for item in template_checks.values()) and all(item["exists"] for item in checks.values())
    return {
        "ok": bool(ok),
        "adapter": "agent_runtime",
        "status": "preflight_ok" if ok else "preflight_failed",
        "checks": checks,
        "templates": template_checks,
    }


def _resolve_repo_path(path_like: str | Path) -> Path:
    path = Path(path_like)
    return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()


def _build_module_check(module_name: str) -> dict[str, Any]:
    module_ref = str(module_name or "").strip()
    module_path = None
    error = ""
    exists = False
    if module_ref:
        try:
            module_path = module_to_path(module_ref)
            exists = module_path.exists()
        except Exception as exc:
            error = str(exc)
    else:
        error = "module_name is required"
    return {
        "module_ref": module_ref,
        "module_path": str(module_path) if module_path is not None else "",
        "module_exists": bool(exists),
        "module_error": error,
    }


def _build_protocol_check(protocol_path: str | Path | None) -> dict[str, Any]:
    resolved = _resolve_repo_path(protocol_path) if protocol_path is not None else DEFAULT_PROTOCOL_PATH.resolve()
    return {
        "protocol_path": str(resolved),
        "protocol_exists": resolved.exists(),
    }


def _build_date_window_check(start_time: str, end_time: str) -> dict[str, Any]:
    start_text = str(start_time or "").strip()
    end_text = str(end_time or "").strip()
    payload = {
        "start_time": start_text,
        "end_time": end_text,
        "start_time_valid": False,
        "end_time_valid": False,
        "date_range_valid": False,
        "date_window_error": "",
    }
    if not start_text or not end_text:
        payload["date_window_error"] = "start_time and end_time are required"
        return payload
    try:
        start_dt = datetime.strptime(start_text, "%Y%m%d")
    except ValueError:
        payload["date_window_error"] = "start_time must use YYYYMMDD format"
        return payload
    payload["start_time_valid"] = True
    try:
        end_dt = datetime.strptime(end_text, "%Y%m%d")
    except ValueError:
        payload["date_window_error"] = "end_time must use YYYYMMDD format"
        return payload
    payload["end_time_valid"] = True
    if start_dt > end_dt:
        payload["date_window_error"] = "start_time must be earlier than or equal to end_time"
        return payload
    payload["date_range_valid"] = True
    return payload


def build_validation_precheck(
    module_name: str,
    *,
    protocol_path: str | Path | None = None,
) -> dict[str, Any]:
    module_check = _build_module_check(module_name)
    protocol_check = _build_protocol_check(protocol_path)
    ok = bool(module_check["module_exists"] and protocol_check["protocol_exists"])
    return {
        "ok": ok,
        **module_check,
        **protocol_check,
    }


def build_backtest_precheck(
    module_name: str,
    *,
    start_time: str,
    end_time: str,
) -> dict[str, Any]:
    module_check = _build_module_check(module_name)
    date_window = _build_date_window_check(start_time, end_time)
    ok = bool(module_check["module_exists"] and date_window["date_range_valid"])
    return {
        "ok": ok,
        **module_check,
        **date_window,
    }


def _failure_reason_from_precheck(precheck: dict[str, Any]) -> tuple[str, str, list[str]]:
    if not precheck.get("module_exists"):
        detail = str(precheck.get("module_error") or "").strip()
        if detail:
            return "module_not_resolved", detail, ["check the module name or file path before retrying"]
        return (
            "module_not_found",
            f"module file not found: {precheck.get('module_path')}",
            ["run init-strategy first or verify the target module path"],
        )
    if "protocol_exists" in precheck and not precheck.get("protocol_exists"):
        return (
            "protocol_not_found",
            f"validation protocol not found: {precheck.get('protocol_path')}",
            ["verify --protocol or restore the default validation protocol file"],
        )
    if "date_window_error" in precheck and not precheck.get("date_range_valid"):
        return (
            "invalid_date_window",
            str(precheck.get("date_window_error") or "invalid date window"),
            ["use YYYYMMDD format and ensure start_time is not later than end_time"],
        )
    return "precheck_failed", "precheck failed", []


def _classify_validation_failure(result: dict[str, Any]) -> dict[str, Any]:
    summary = result.get("summary")
    summary = summary if isinstance(summary, dict) else {}
    case_failures = summary.get("required_case_failures")
    case_failures = case_failures if isinstance(case_failures, list) else []
    failed_errors = [
        str(item.get("error") or "").strip()
        for item in case_failures
        if isinstance(item, dict) and str(item.get("error") or "").strip()
    ]
    first_error = failed_errors[0] if failed_errors else ""
    lowered_error = first_error.lower()
    if lowered_error.startswith("load_strategy:"):
        return {
            "status": "validation_runtime_failed",
            "error_stage": "runtime",
            "error_code": "module_load_failed",
            "reason": first_error,
            "hints": [
                "inspect the strategy file for syntax/import errors and ensure it exports class Strategy",
                "re-run validate after the strategy module imports cleanly",
            ],
        }
    if failed_errors:
        return {
            "status": "validation_runtime_failed",
            "error_stage": "runtime",
            "error_code": "validation_case_failed",
            "reason": first_error,
            "hints": [
                "inspect validation_report.json and validation_report.md for the failing case details",
                "fix the failing runtime or data issue before retrying validation",
            ],
        }

    decision = str(result.get("decision") or summary.get("decision") or "").strip().lower()
    if decision == "reject":
        return {
            "status": "validation_rejected",
            "error_stage": "validation",
            "error_code": "validation_rejected",
            "reason": "validation gates rejected this candidate",
            "hints": [
                "read validation_report.json or validation_report.md to see which gates failed",
                "treat this as a strategy-quality failure, not a transport or import failure",
            ],
        }
    return {
        "status": "validation_failed",
        "error_stage": "validation",
        "error_code": "validation_failed",
        "reason": "validation did not pass",
        "hints": [
            "inspect the validation summary and reports for the exact rejection reason",
        ],
    }


def _classify_backtest_failure(result: dict[str, Any]) -> dict[str, Any]:
    reason = str(result.get("reason") or "").strip()
    lowered_reason = reason.lower()
    if lowered_reason.startswith("load_strategy:"):
        return {
            "error_stage": "runtime",
            "error_code": "module_load_failed",
            "reason": reason,
            "hints": [
                "inspect the strategy file for syntax/import errors and ensure it exports class Strategy",
                "re-run backtest after the strategy module imports cleanly",
            ],
        }
    if "run_backtest:" in lowered_reason:
        return {
            "error_stage": "runtime",
            "error_code": "backtest_execution_failed",
            "reason": reason,
            "hints": [
                "inspect log_path and run_meta_dir for the execution-stage traceback",
                "focus on runtime exceptions raised inside the strategy or portfolio execution chain",
            ],
        }
    if "config" in lowered_reason and any(token in lowered_reason for token in ("invalid", "missing", "failed")):
        return {
            "error_stage": "runtime",
            "error_code": "config_invalid",
            "reason": reason,
            "hints": [
                "inspect the active config and overrides before retrying the backtest",
            ],
        }
    return {
        "error_stage": "runtime",
        "error_code": "backtest_failed",
        "reason": reason or "backtest failed",
        "hints": [
            "inspect log_path and run_meta_dir for the failure reason before retrying",
        ],
    }


def _build_runtime_failure(
    *,
    status: str,
    error_stage: str,
    error_code: str,
    reason: str,
    module_name: str,
    backing_runtime: str,
    precheck: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ok": False,
        "adapter": "agent_runtime",
        "backing_runtime": backing_runtime,
        "status": status,
        "error_stage": error_stage,
        "error_code": error_code,
        "reason": reason,
        "module": str(module_name or "").strip(),
    }
    if isinstance(precheck, dict):
        payload["precheck"] = precheck
        hints = precheck.get("hints")
        if isinstance(hints, list):
            payload["hints"] = hints
    if isinstance(extra, dict):
        payload.update(extra)
    return payload


def resolve_run_dir(run_ref: str | Path, *, runs_root: str | Path | None = None) -> Path:
    value = str(run_ref or "").strip()
    if not value:
        raise ValueError("run_ref is required")
    root = Path(runs_root) if runs_root is not None else DEFAULT_AGENT_RUNS_DIR
    candidate = Path(value)
    if not candidate.is_absolute() and "/" not in value and "\\" not in value:
        candidate = root / value
    if candidate.is_file():
        candidate = candidate.parent
    return candidate.resolve()


def _read_json_artifact(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"artifact not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"artifact must contain one JSON object: {path}")
    return payload


def _status_rank(value: Any) -> int:
    return int(STATUS_RANKS.get(str(value or "").strip().lower(), -1))


def _validation_rank(value: Any) -> int:
    return int(VALIDATION_RANKS.get(str(value or "").strip().lower(), -1))


def _build_run_snapshot(
    *,
    run_dir: Path,
    summary: dict[str, Any],
    metrics: dict[str, Any],
    validation_summary: dict[str, Any],
    artifacts_index: dict[str, Any],
) -> dict[str, Any]:
    validation_decision = summary.get("validation_decision")
    if validation_decision in (None, ""):
        validation_decision = validation_summary.get("decision")
    return {
        "run_id": summary.get("run_id") or run_dir.name,
        "run_dir": str(run_dir),
        "module": summary.get("module"),
        "status": summary.get("status"),
        "status_rank": _status_rank(summary.get("status")),
        "validation_decision": validation_decision,
        "validation_rank": _validation_rank(validation_decision),
        "final_net_value": metrics.get("final_net_value", summary.get("final_net_value")),
        "max_drawdown": metrics.get("max_drawdown", summary.get("max_drawdown")),
        "duration_sec": metrics.get("duration_sec"),
        "signal_stock_count": metrics.get("signal_stock_count", summary.get("signal_stock_count")),
        "net_value_rows": metrics.get("net_value_rows"),
        "trade_date_start": summary.get("trade_date_start"),
        "trade_date_end": summary.get("trade_date_end"),
        "request": summary.get("request", {}),
        "artifacts": artifacts_index.get("artifacts", {}),
    }


def load_run_pack(run_ref: str | Path, *, runs_root: str | Path | None = None) -> dict[str, Any]:
    run_dir = resolve_run_dir(run_ref, runs_root=runs_root)
    summary = _read_json_artifact(run_dir / SUMMARY_ARTIFACT_NAME)
    metrics = _read_json_artifact(run_dir / METRICS_ARTIFACT_NAME)
    validation_summary_path = run_dir / VALIDATION_SUMMARY_ARTIFACT_NAME
    artifacts_index_path = run_dir / ARTIFACTS_INDEX_NAME
    validation_summary = (
        _read_json_artifact(validation_summary_path) if validation_summary_path.exists() else {}
    )
    artifacts_index = _read_json_artifact(artifacts_index_path) if artifacts_index_path.exists() else {}
    return {
        "run_dir": str(run_dir),
        "summary": summary,
        "metrics": metrics,
        "validation_summary": validation_summary,
        "artifacts_index": artifacts_index,
        "snapshot": _build_run_snapshot(
            run_dir=run_dir,
            summary=summary,
            metrics=metrics,
            validation_summary=validation_summary,
            artifacts_index=artifacts_index,
        ),
    }


def _numeric_comparison(
    *,
    metric_name: str,
    preference: str,
    baseline: dict[str, Any],
    candidate: dict[str, Any],
) -> dict[str, Any]:
    baseline_value = baseline.get(metric_name)
    candidate_value = candidate.get(metric_name)
    payload = {
        "baseline": baseline_value,
        "candidate": candidate_value,
        "delta": None,
        "preference": preference,
        "better_run_id": None,
    }
    if not isinstance(baseline_value, (int, float)) or not isinstance(candidate_value, (int, float)):
        return payload
    delta = float(candidate_value) - float(baseline_value)
    payload["delta"] = delta
    if float(candidate_value) == float(baseline_value):
        return payload
    if preference == "higher":
        payload["better_run_id"] = (
            candidate.get("run_id") if float(candidate_value) > float(baseline_value) else baseline.get("run_id")
        )
        return payload
    payload["better_run_id"] = (
        candidate.get("run_id") if float(candidate_value) < float(baseline_value) else baseline.get("run_id")
    )
    return payload


def _build_comparability(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
) -> dict[str, Any]:
    same_module = str(baseline.get("module") or "") == str(candidate.get("module") or "")
    same_trade_window = (
        str(baseline.get("trade_date_start") or "") == str(candidate.get("trade_date_start") or "")
        and str(baseline.get("trade_date_end") or "") == str(candidate.get("trade_date_end") or "")
    )
    baseline_command = str(((baseline.get("request") or {}).get("command") or "")).strip().lower()
    candidate_command = str(((candidate.get("request") or {}).get("command") or "")).strip().lower()
    same_command = baseline_command == candidate_command
    warnings: list[str] = []
    if not same_module:
        warnings.append("module_mismatch")
    if not same_trade_window:
        warnings.append("trade_window_mismatch")
    if not same_command:
        warnings.append("request_command_mismatch")
    return {
        "same_module": same_module,
        "same_trade_window": same_trade_window,
        "same_command": same_command,
        "comparable_for_ranking": bool(same_trade_window and same_command),
        "warnings": warnings,
    }


def compare_runs(
    baseline_run_ref: str | Path,
    candidate_run_ref: str | Path,
    *,
    runs_root: str | Path | None = None,
) -> dict[str, Any]:
    try:
        baseline_pack = load_run_pack(baseline_run_ref, runs_root=runs_root)
        candidate_pack = load_run_pack(candidate_run_ref, runs_root=runs_root)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "adapter": "agent_runtime",
            "status": "compare_failed",
            "reason": str(exc),
            "baseline_run_ref": str(baseline_run_ref),
            "candidate_run_ref": str(candidate_run_ref),
        }

    baseline = baseline_pack["snapshot"]
    candidate = candidate_pack["snapshot"]
    comparability = _build_comparability(baseline, candidate)
    deltas = {
        metric_name: _numeric_comparison(
            metric_name=metric_name,
            preference=preference,
            baseline=baseline,
            candidate=candidate,
        )
        for metric_name, preference, _reason in COMPARISON_METRICS
    }

    baseline_wins = 0
    candidate_wins = 0
    ties = 0
    reasons: list[str] = []
    for metric_name, _preference, reason_text in COMPARISON_METRICS:
        better_run_id = deltas[metric_name]["better_run_id"]
        if better_run_id == baseline.get("run_id"):
            baseline_wins += 1
            continue
        if better_run_id == candidate.get("run_id"):
            candidate_wins += 1
            reasons.append(reason_text)
            continue
        ties += 1

    preferred_run_id = None
    preferred_label = "tie"
    if comparability["comparable_for_ranking"]:
        if candidate_wins > baseline_wins:
            preferred_run_id = candidate.get("run_id")
            preferred_label = "candidate"
        elif baseline_wins > candidate_wins:
            preferred_run_id = baseline.get("run_id")
            preferred_label = "baseline"

    return {
        "ok": True,
        "adapter": "agent_runtime",
        "status": "compared",
        "baseline_run_id": baseline.get("run_id"),
        "candidate_run_id": candidate.get("run_id"),
        "baseline": baseline,
        "candidate": candidate,
        "comparability": comparability,
        "deltas": deltas,
        "scorecard": {
            "baseline_wins": baseline_wins,
            "candidate_wins": candidate_wins,
            "ties": ties,
        },
        "preferred_run_id": preferred_run_id,
        "preferred_label": preferred_label,
        "reasons": reasons,
    }


def scaffold_strategy_module(
    strategy_name: str,
    *,
    template_name: str = "basic",
    overwrite: bool = False,
) -> dict[str, Any]:
    template_path = TEMPLATE_PATHS.get(str(template_name or "basic").strip().lower())
    if template_path is None:
        supported = ", ".join(sorted(TEMPLATE_PATHS))
        raise ValueError(f"unsupported template_name: {template_name!r}; expected one of: {supported}")
    if not template_path.exists():
        raise FileNotFoundError(f"template not found: {template_path}")

    module_name = build_generated_module_name(strategy_name)
    target_path = module_to_path(module_name)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    existed = target_path.exists()
    if existed and not overwrite:
        action = "reused"
    else:
        shutil.copyfile(template_path, target_path)
        action = "overwritten" if existed else "created"

    return {
        "ok": True,
        "action": action,
        "strategy_name": strategy_name,
        "module": module_name,
        "path": str(target_path),
        "template": str(template_name),
        "adapter": "agent_runtime",
        "status": "transition",
    }


def run_validation(
    module_name: str,
    *,
    protocol_path: str | Path | None = None,
    output_root: str | Path | None = None,
) -> dict[str, Any]:
    resolved_protocol_path = protocol_path or DEFAULT_PROTOCOL_PATH
    precheck = build_validation_precheck(module_name, protocol_path=resolved_protocol_path)
    if not precheck["ok"]:
        error_code, reason, hints = _failure_reason_from_precheck(precheck)
        precheck["hints"] = hints
        return _build_runtime_failure(
            status="validation_precheck_failed",
            error_stage="precheck",
            error_code=error_code,
            reason=reason,
            module_name=module_name,
            backing_runtime="integrations.openclaw.runtime",
            precheck=precheck,
            extra={
                "output_root": str(output_root or ""),
                "json_report": "",
                "markdown_report": "",
                "summary": {},
            },
        )
    try:
        result = openclaw_runtime.run_validation(
            module_name,
            protocol_path=resolved_protocol_path,
            output_root=output_root,
        )
    except Exception as exc:
        return _build_runtime_failure(
            status="validation_runtime_failed",
            error_stage="runtime",
            error_code="validation_runtime_exception",
            reason=str(exc),
            module_name=module_name,
            backing_runtime="integrations.openclaw.runtime",
            precheck=precheck,
            extra={
                "output_root": str(output_root or ""),
                "json_report": "",
                "markdown_report": "",
                "summary": {},
                "hints": ["inspect the validation log or report output for runtime-level details"],
            },
        )
    final_result = {
        **result,
        "adapter": "agent_runtime",
        "backing_runtime": "integrations.openclaw.runtime",
        "precheck": precheck,
    }
    if not final_result.get("ok"):
        final_result.update(_classify_validation_failure(final_result))
    return final_result


def run_backtest(
    module_name: str,
    *,
    start_time: str,
    end_time: str,
    overrides: dict[str, Any] | None = None,
    pack: bool = False,
    validation_result: dict[str, Any] | None = None,
    request: dict[str, Any] | None = None,
    record_memory: bool = False,
    pack_output_root: str | Path | None = None,
    memory_root: str | Path | None = None,
) -> dict[str, Any]:
    precheck = build_backtest_precheck(
        module_name,
        start_time=start_time,
        end_time=end_time,
    )
    if not precheck["ok"]:
        error_code, reason, hints = _failure_reason_from_precheck(precheck)
        precheck["hints"] = hints
        return _build_runtime_failure(
            status="backtest_precheck_failed",
            error_stage="precheck",
            error_code=error_code,
            reason=reason,
            module_name=module_name,
            backing_runtime="integrations.openclaw.runtime",
            precheck=precheck,
            extra={
                "start_time": str(start_time or ""),
                "end_time": str(end_time or ""),
                "log_path": "",
                "run_meta_dir": "",
                "hints": hints,
            },
        )
    try:
        result = openclaw_runtime.run_backtest(
            module_name,
            start_time=start_time,
            end_time=end_time,
            overrides=overrides,
        )
    except Exception as exc:
        return _build_runtime_failure(
            status="backtest_runtime_failed",
            error_stage="runtime",
            error_code="backtest_runtime_exception",
            reason=str(exc),
            module_name=module_name,
            backing_runtime="integrations.openclaw.runtime",
            precheck=precheck,
            extra={
                "start_time": str(start_time or ""),
                "end_time": str(end_time or ""),
                "log_path": "",
                "run_meta_dir": "",
                "hints": ["inspect the backtest log and run_meta output for runtime-level details"],
            },
        )
    final_result = {
        **result,
        "adapter": "agent_runtime",
        "backing_runtime": "integrations.openclaw.runtime",
        "precheck": precheck,
    }
    if not final_result.get("ok"):
        final_result.update(_classify_backtest_failure(final_result))
    pack_result = None
    if pack:
        pack_result = pack_run_result(
            backtest_result=final_result,
            validation_result=validation_result,
            request=request,
            output_root=pack_output_root,
        )
        final_result["pack_result"] = pack_result
    if record_memory:
        final_result["memory_result"] = {
            "ok": False,
            "status": "removed_use_codex_campaign_sqlite",
            "memory_root": str(memory_root or ""),
        }
    return final_result


def run_offline_smoke(
    *,
    profile_timing: bool = False,
    pack: bool = False,
    validation_result: dict[str, Any] | None = None,
    request: dict[str, Any] | None = None,
    record_memory: bool = False,
    pack_output_root: str | Path | None = None,
    memory_root: str | Path | None = None,
) -> dict[str, Any]:
    from tests_support.offline_smoke_support import run_offline_smoke_backtest

    run = run_offline_smoke_backtest(profile_timing=profile_timing)
    result = run.result
    from backtest.decisions import SignalDecisionArtifacts
    from backtest.result import CurvePayload

    payload = result.payload
    net_value_df = payload.equity_curve if isinstance(payload, CurvePayload) else None
    summary_df = (
        payload.decision_artifacts.backtest_summary_df
        if isinstance(payload, CurvePayload)
        and isinstance(payload.decision_artifacts, SignalDecisionArtifacts)
        else None
    )
    metrics = payload.metrics if isinstance(payload, CurvePayload) else None
    trade_date_start = None
    trade_date_end = None
    if net_value_df is not None and not net_value_df.empty and "trade_date" in net_value_df.columns:
        trade_date_start = openclaw_runtime._json_safe(net_value_df["trade_date"].iloc[0])
        trade_date_end = openclaw_runtime._json_safe(net_value_df["trade_date"].iloc[-1])

    run_id = f"offline_smoke_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    final_result: dict[str, Any] = {
        "ok": True,
        "adapter": "agent_runtime",
        "backing_runtime": "tests_support.offline_smoke_support",
        "mode": result.request.mode,
        "module": "strategy_library.builtin.offline_smoke",
        "run_id": run_id,
        "status": "completed",
        "reason": "",
        "start_time": "20250102",
        "end_time": "20250331",
        "log_path": "",
        "run_meta_dir": "",
        "final_net_value": metrics.final_net_value if metrics is not None else None,
        "max_drawdown": metrics.max_drawdown if metrics is not None else None,
        "signal_stock_count": result.request.signal_stock_count,
        "duration_sec": result.duration_sec,
        "net_value_rows": int(len(net_value_df)) if net_value_df is not None else 0,
        "trade_date_start": trade_date_start,
        "trade_date_end": trade_date_end,
        "summary_preview": openclaw_runtime.dataframe_preview(summary_df),
        "net_value_preview": openclaw_runtime.dataframe_preview(net_value_df),
        "stage_timings_sec": dict(result.timings_sec),
        "actual_segment_trade_count": metrics.actual_segment_trade_count if metrics is not None else 0,
        "actual_segment_avg_trade_return": (
            metrics.actual_segment_avg_trade_return if metrics is not None else 0.0
        ),
        "actual_segment_win_rate": metrics.actual_segment_win_rate if metrics is not None else 0.0,
    }
    pack_result = None
    if pack:
        pack_result = pack_run_result(
            backtest_result=final_result,
            validation_result=validation_result,
            request=request,
            output_root=pack_output_root,
        )
        final_result["pack_result"] = pack_result
    if record_memory:
        final_result["memory_result"] = {
            "ok": False,
            "status": "removed_use_codex_campaign_sqlite",
            "memory_root": str(memory_root or ""),
        }
    return final_result


def parse_override_items(items: list[str]) -> dict[str, Any]:
    return openclaw_runtime.parse_override_items(items)


def emit_json(payload: dict[str, Any]) -> None:
    print(json.dumps(openclaw_runtime._json_safe(payload), ensure_ascii=True, indent=2, sort_keys=True))


__all__ = [
    "DEFAULT_PROTOCOL_PATH",
    "GENERATED_DIR",
    "ROOT",
    "TEMPLATE_PATHS",
    "build_backtest_precheck",
    "build_generated_module_name",
    "build_health_report",
    "build_preflight_report",
    "build_validation_precheck",
    "compare_runs",
    "emit_json",
    "load_run_pack",
    "module_to_path",
    "parse_override_items",
    "pack_run_result",
    "resolve_run_dir",
    "run_backtest",
    "run_offline_smoke",
    "run_validation",
    "scaffold_strategy_module",
    "slugify_strategy_name",
]
