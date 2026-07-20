"""Agent-safe single strategy backtest runner.

This tool is the narrow, reproducible entrypoint for agent-created strategy
candidates. It keeps strategy authoring under ``strategy_library/generated``,
uses the existing V1 session service, and writes machine-readable artifacts for
future agent workflows without introducing another backtest implementation.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Keep private helper names stable for existing tool integrations while their
# implementations live in focused adapter modules.
from tools.agent_strategy_config import (
    build_research_contract as _build_research_contract,
    coerce_mysql_daily_fields as _coerce_mysql_daily_fields,
    coerce_n_jobs as _coerce_n_jobs,
    validate_mysql_identifier as _validate_mysql_identifier,
)
from tools.agent_strategy_evidence import (
    archive_agent_run_manifest as _archive_agent_run_manifest,
    archive_candidate_source as _archive_candidate_source,
    load_agent_run_manifest as _load_agent_run_manifest,
)
from tools.agent_strategy_result_adapter import (
    assess_summary_from_result as _assess_summary_from_result,
    json_safe as _json_safe,
    metrics_from_result as _metrics_from_result,
)

GENERATED_DIR = ROOT / "strategy_library" / "generated"
DEFAULT_OUTPUT_ROOT = ROOT / "output" / "agent_strategy_runs"
SENSITIVE_KEY_PARTS = ("password", "passwd", "pwd", "secret", "token", "api_key", "apikey")
FIRST_CLASS_EVIDENCE = (
    "source_code",
    "run_metadata",
    "logs",
    "csv_artifacts",
    "json_artifacts",
)
PROTECTED_OVERRIDE_KEYS = frozenset(
    {
        "strategy.module",
        "backtest.start_time",
        "backtest.end_time",
        "panel.path",
        "panel.source",
        "joblib.n_jobs",
    }
)
PROTECTED_OVERRIDE_PREFIXES = ("paths.", "mysql.", "tushare.")


def _write_json(path: Path, payload: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(_json_safe(dict(payload)), ensure_ascii=True, indent=2, sort_keys=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(path))
    return path


def _is_sensitive_key(key: str) -> bool:
    lowered = str(key or "").casefold()
    return any(part in lowered for part in SENSITIVE_KEY_PARTS)


def parse_override_items(items: Sequence[str]) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    for item in items:
        key, separator, raw_value = str(item).partition("=")
        key = key.strip()
        value_text = raw_value.strip()
        if not separator:
            raise ValueError(f"override must use key=value form: {item!r}")
        if not key:
            raise ValueError(f"override key cannot be blank: {item!r}")
        if _is_sensitive_key(key):
            raise ValueError(f"sensitive override is not allowed in agent runner: {key!r}")
        if key in PROTECTED_OVERRIDE_KEYS or key.startswith(PROTECTED_OVERRIDE_PREFIXES):
            raise ValueError(f"identity or storage override is not allowed in agent runner: {key!r}")
        try:
            value = json.loads(value_text)
        except json.JSONDecodeError:
            lowered = value_text.casefold()
            if lowered in {"true", "false"}:
                value = lowered == "true"
            else:
                value = value_text
        overrides[key] = value
    return overrides


def _looks_like_path(raw: str) -> bool:
    return raw.endswith(".py") or "/" in raw or "\\" in raw


def _module_to_path(module: str) -> Path:
    return (ROOT / Path(*str(module).split("."))).with_suffix(".py")


def _path_to_module(path: Path) -> str | None:
    try:
        rel = path.resolve().relative_to(ROOT.resolve())
    except ValueError:
        return None
    if rel.suffix.casefold() != ".py":
        return None
    return ".".join(rel.with_suffix("").parts)


def resolve_strategy_target(raw: str | Path) -> tuple[str, Path]:
    text = str(raw or "").strip()
    if not text:
        raise ValueError("strategy module or path is required")
    if _looks_like_path(text):
        path = Path(text).expanduser()
        if not path.is_absolute():
            path = ROOT / path
        module = _path_to_module(path)
        if module is None:
            raise ValueError(f"strategy path must be inside repository: {path}")
        return module, path.resolve()
    return text, _module_to_path(text).resolve()


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def _module_slug(module: str) -> str:
    return str(module).rsplit(".", 1)[-1]


def default_output_dir(module: str) -> Path:
    from core.run_metadata import create_run_id

    return DEFAULT_OUTPUT_ROOT / f"{_module_slug(module)}_{create_run_id()}"


def build_precheck(
    module: str,
    path: Path,
    *,
    allow_outside_generated: bool,
) -> dict[str, Any]:
    exists = path.exists()
    in_generated = _is_relative_to(path, GENERATED_DIR)
    ok = bool(exists and (allow_outside_generated or in_generated))
    issues: list[dict[str, str]] = []
    if not exists:
        issues.append({"code": "module_not_found", "message": f"strategy file not found: {path}"})
    if exists and not in_generated and not allow_outside_generated:
        issues.append(
            {
                "code": "strategy_scope_violation",
                "message": f"agent runner only accepts strategy_library/generated by default: {path}",
            }
        )
    return {
        "ok": ok,
        "module": module,
        "path": str(path),
        "exists": exists,
        "in_generated": in_generated,
        "allow_outside_generated": bool(allow_outside_generated),
        "issues": issues,
    }


def run_static_check(path: Path) -> dict[str, Any]:
    from tools.strategy_static_check import check_strategy_files
    from tools.strategy_authoring.security import validate_strategy_path_security

    payload = check_strategy_files([path])
    try:
        validate_strategy_path_security(path)
    except Exception as exc:
        payload["ok"] = False
        payload["security"] = {"ok": False, "status": "fail", "error": str(exc)}
        reports = payload.get("reports")
        if isinstance(reports, list) and reports:
            reports[0].setdefault("issues", []).append(
                {
                    "severity": "error",
                    "code": "strategy_security_failed",
                    "message": str(exc),
                }
            )
    else:
        payload["security"] = {"ok": True, "status": "pass"}
    return payload


def build_backtest_overrides(
    *,
    module: str,
    start_time: str,
    end_time: str,
    output_dir: Path,
    panel_source: str,
    panel_path: str,
    n_jobs: str,
    profile_timing: bool,
    mysql_stock_db: str | None = None,
    mysql_daily_fields: str | Sequence[str] | None = None,
    extra_overrides: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    runtime_root = output_dir / "runtime"
    overrides: dict[str, Any] = {
        "strategy.module": module,
        "backtest.start_time": str(start_time),
        "backtest.end_time": str(end_time),
        "paths.data_root": str(runtime_root),
        "paths.signal_data": "signal_data",
        "paths.stock_data": "stock_data",
        "paths.trade_data": "trade_data",
        "paths.return_date": "return_date",
        "paths.return_date_with_returns": "return_date_with_returns",
        "paths.net_value_unique_date": "net_value_unique_date",
        "panel.source": str(panel_source),
        "run.clear_outputs": False,
        "run.clear_all_tables": False,
        "run.plot_net_value": False,
        "run.compute_metrics": True,
        "run.fast_pipeline": True,
        "run.quiet": True,
        "run.profile_timing": bool(profile_timing),
        "joblib.n_jobs": _coerce_n_jobs(n_jobs),
    }
    if str(panel_path or "").strip():
        overrides["panel.path"] = str(panel_path).strip()
    if mysql_stock_db is not None:
        overrides["mysql.stock_db"] = _validate_mysql_identifier(
            mysql_stock_db,
            option="--mysql-stock-db",
        )
    daily_fields = _coerce_mysql_daily_fields(mysql_daily_fields)
    if daily_fields is not None:
        overrides["mysql.daily_fields"] = daily_fields
    if extra_overrides:
        for key, value in extra_overrides.items():
            if _is_sensitive_key(str(key)):
                raise ValueError(f"sensitive override is not allowed in agent runner: {key!r}")
            if str(key) in PROTECTED_OVERRIDE_KEYS or str(key).startswith(PROTECTED_OVERRIDE_PREFIXES):
                raise ValueError(f"identity or storage override is not allowed in agent runner: {key!r}")
            overrides[str(key)] = value
    return overrides


def _load_runtime_deps():
    from app.backtest_session_service import run_backtest_session_with_overrides
    from config import get_config

    return get_config, run_backtest_session_with_overrides


def _strategy_spec_from_strategy(strategy: Any) -> dict[str, Any]:
    if strategy is None:
        return {}
    try:
        from core.strategy_spec import get_strategy_runtime_specs

        spec, risk_cfg = get_strategy_runtime_specs(module=strategy)
        payload = spec.to_dict() if callable(getattr(spec, "to_dict", None)) else _json_safe(spec)
        payload["risk_control"] = risk_cfg.to_dict() if callable(getattr(risk_cfg, "to_dict", None)) else _json_safe(risk_cfg)
        return payload
    except Exception as exc:
        return {"error": str(exc)}


def _contract_check_from_strategy(strategy: Any, *, strict: bool) -> dict[str, Any]:
    if strategy is None:
        return {
            "ok": False,
            "status": "fail",
            "strict": bool(strict),
            "issues": [
                {
                    "severity": "error",
                    "code": "strategy_unavailable",
                    "message": "Strategy object is unavailable; contract cannot be validated.",
                }
            ],
        }
    try:
        from core.strategy_spec import get_strategy_runtime_specs, validate_strategy_contract

        spec, _risk_cfg = get_strategy_runtime_specs(module=strategy)
        return validate_strategy_contract(spec, strict=bool(strict))
    except Exception as exc:
        return {
            "ok": False,
            "status": "fail",
            "strict": bool(strict),
            "issues": [
                {
                    "severity": "error",
                    "code": "strategy_contract_validation_failed",
                    "message": f"{type(exc).__name__}: {exc}",
                }
            ],
        }


def _read_json_file(path: str | Path | None) -> dict[str, Any]:
    if not path:
        return {}
    try:
        candidate = Path(path)
    except TypeError:
        return {}
    try:
        if not candidate.is_file():
            return {}
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _runtime_meta_from_ctx(ctx: Any) -> dict[str, Any]:
    if ctx is None:
        return {}
    meta = getattr(ctx, "meta", None)
    if isinstance(meta, dict):
        return meta

    run_id = str(getattr(ctx, "run_id", "") or "").strip()
    run_meta_dir = str(getattr(ctx, "run_meta_dir", "") or "").strip()
    if not run_id or not run_meta_dir:
        return {}
    return _read_json_file(Path(run_meta_dir) / f"{run_id}.json")


def _compact_issues(raw_issues: Any, *, max_items: int = 50) -> list[dict[str, Any]]:
    if not isinstance(raw_issues, list):
        return []
    compact: list[dict[str, Any]] = []
    for issue in raw_issues[:max_items]:
        if not isinstance(issue, dict):
            continue
        item = {
            key: issue.get(key)
            for key in ("severity", "code", "message", "phase", "source", "path")
            if key in issue
        }
        if item:
            compact.append(item)
    return compact


def _compact_sections(raw_sections: Any) -> Any:
    if isinstance(raw_sections, list):
        return raw_sections
    if not isinstance(raw_sections, dict):
        return {}
    out: dict[str, Any] = {}
    for name, section in sorted(raw_sections.items(), key=lambda item: str(item[0]).casefold()):
        if isinstance(section, dict):
            out[str(name)] = {
                key: section.get(key)
                for key in ("status", "issue_count", "warning_count", "error_count")
                if key in section
            }
    return out


def _compact_audit(report: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(report, Mapping):
        return {}
    issues = _compact_issues(report.get("issues"))
    payload: dict[str, Any] = {
        "status": report.get("status", ""),
        "issue_count": report.get("issue_count", 0),
        "warning_count": report.get("warning_count", 0),
        "error_count": report.get("error_count", 0),
        "sections": _compact_sections(report.get("section_summary", report.get("sections"))),
        "issues": issues,
    }
    if isinstance(report.get("strategy_contract_check"), dict):
        payload["strategy_contract_check"] = report.get("strategy_contract_check")
    if isinstance(report.get("strategy_universe_check"), dict):
        payload["strategy_universe_check"] = report.get("strategy_universe_check")
    if isinstance(report.get("static_strategy_check"), dict):
        payload["static_strategy_check"] = report.get("static_strategy_check")
    if isinstance(report.get("issues"), list) and len(report.get("issues", [])) > len(issues):
        payload["issues_truncated"] = True
    return payload


def _compact_robustness(report: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(report, Mapping):
        return {}
    multi_start = report.get("multi_start")
    robust_score = report.get("robust_score")
    if robust_score is None and isinstance(multi_start, dict):
        robust_score = multi_start.get("robust_score")
    return {
        "status": report.get("status", ""),
        "multi_start_enabled": report.get("multi_start_enabled"),
        "robust_score": robust_score,
        "result": report.get("result") if isinstance(report.get("result"), dict) else {},
        "config": report.get("config") if isinstance(report.get("config"), dict) else {},
    }


def _runtime_protocol_from_meta(meta: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(meta, Mapping):
        return {
            "universe": {},
            "audit": {},
            "robustness": {},
            "artifacts": {},
            "experiment_registry": {},
            "compiled_plan": {},
        }

    artifacts = meta.get("artifacts") if isinstance(meta.get("artifacts"), dict) else {}
    audit_report = _read_json_file(artifacts.get("audit_research_path"))
    robustness_report = _read_json_file(artifacts.get("robustness_path"))
    compiled_plan = _read_json_file(artifacts.get("compiled_plan_path"))

    audit_source = audit_report if audit_report else meta.get("audit")
    robustness_source = robustness_report if robustness_report else meta.get("robustness")
    universe = meta.get("universe")
    if not isinstance(universe, dict) and isinstance(compiled_plan.get("universe"), dict):
        universe = compiled_plan.get("universe")

    compiled_plan_summary: dict[str, Any] = {}
    if compiled_plan:
        compiled_plan_summary = {
            "path": artifacts.get("compiled_plan_path", ""),
            "strategy_spec_hash": compiled_plan.get("strategy_spec_hash", ""),
            "compiled_plan_hash": compiled_plan.get("compiled_plan_hash", ""),
            "config_hash": compiled_plan.get("config_hash", ""),
        }

    return {
        "universe": universe if isinstance(universe, dict) else {},
        "audit": _compact_audit(audit_source if isinstance(audit_source, Mapping) else None),
        "robustness": _compact_robustness(robustness_source if isinstance(robustness_source, Mapping) else None),
        "artifacts": dict(artifacts),
        "experiment_registry": dict(meta.get("experiment_registry")) if isinstance(meta.get("experiment_registry"), dict) else {},
        "compiled_plan": compiled_plan_summary,
    }


def _status_value(payload: Mapping[str, Any] | None) -> str:
    if not isinstance(payload, Mapping):
        return ""
    return str(payload.get("status") or "").strip().casefold()


def _contract_has_errors(contract_check: Mapping[str, Any] | None) -> bool:
    if not isinstance(contract_check, Mapping):
        return False
    issues = contract_check.get("issues")
    return isinstance(issues, list) and any(str(item.get("severity") or "").casefold() == "error" for item in issues if isinstance(item, dict))


def _derive_iteration_suggestion(
    *,
    runtime_ok: bool,
    objective: Mapping[str, Any] | None,
    contract_check: Mapping[str, Any] | None,
    audit: Mapping[str, Any] | None,
    robustness: Mapping[str, Any] | None,
) -> dict[str, Any]:
    reasons: list[str] = []
    objective = objective if isinstance(objective, Mapping) else {}
    contract_check = contract_check if isinstance(contract_check, Mapping) else {}
    audit = audit if isinstance(audit, Mapping) else {}
    robustness = robustness if isinstance(robustness, Mapping) else {}

    if not runtime_ok:
        return {
            "suggested_decision": "reject",
            "suggested_decision_reason": "backtest did not produce a usable result",
            "suggested_decision_reasons": ["runtime_failed"],
            "suggested_next_action": "fix_strategy_and_retry",
            "promotable": False,
        }

    if objective.get("passed") is False:
        unmet = objective.get("unmet")
        if isinstance(unmet, list) and unmet:
            reasons.append("objective_unmet=" + ",".join(str(item) for item in unmet))
        else:
            reasons.append("objective_unmet")
        return {
            "suggested_decision": "iterate",
            "suggested_decision_reason": "; ".join(reasons),
            "suggested_decision_reasons": reasons,
            "suggested_next_action": "revise_strategy",
            "promotable": False,
        }

    contract_status = _status_value(contract_check)
    audit_status = _status_value(audit)
    robustness_status = _status_value(robustness)

    if contract_status == "fail" or _contract_has_errors(contract_check) or contract_check.get("ok") is False:
        reasons.append(f"contract={contract_status or 'fail'}")
        return {
            "suggested_decision": "reject",
            "suggested_decision_reason": "; ".join(reasons),
            "suggested_decision_reasons": reasons,
            "suggested_next_action": "fix_contract",
            "promotable": False,
        }
    if audit_status == "fail":
        reasons.append("audit=fail")
        return {
            "suggested_decision": "reject",
            "suggested_decision_reason": "; ".join(reasons),
            "suggested_decision_reasons": reasons,
            "suggested_next_action": "inspect_audit",
            "promotable": False,
        }

    if objective.get("passed") is None:
        reasons.append("objective_not_requested")
    if not audit_status:
        reasons.append("audit_unavailable")
    elif audit_status == "warn":
        reasons.append("audit=warn")
    if contract_status == "warn":
        reasons.append("contract=warn")
    if not robustness_status:
        reasons.append("robustness_unavailable")
    elif robustness_status in {"warn", "missing"}:
        reasons.append(f"robustness={robustness_status}")

    if reasons:
        return {
            "suggested_decision": "watch",
            "suggested_decision_reason": "; ".join(reasons),
            "suggested_decision_reasons": reasons,
            "suggested_next_action": "inspect_protocol_evidence",
            "promotable": False,
        }

    return {
        "suggested_decision": "promote_candidate",
        "suggested_decision_reason": "objective and protocol checks passed",
        "suggested_decision_reasons": ["objective_and_protocol_passed"],
        "suggested_next_action": "promotion_review",
        "promotable": True,
    }


def _with_advisory_suggestion_fields(payload: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(payload)
    out["decision_authority"] = "advisory"
    out["codex_override_allowed"] = True
    out["evidence_policy"] = {
        "json_artifacts_role": "stable_index",
        "first_class_evidence": list(FIRST_CLASS_EVIDENCE),
        "codex_may_inspect_full_workspace": True,
        "override_requires_reason": True,
        "strict_contract_default": False,
        "strict_contract_scope": "promotion_or_release",
    }
    return out


def _failure_iteration_suggestion(*, status: str, reason: str) -> dict[str, Any]:
    suggested_next_action = "fix_request"
    if status in {"static_check_failed", "runtime_exception", "failed"}:
        suggested_next_action = "fix_strategy_and_retry"
    elif status == "precheck_failed":
        suggested_next_action = "fix_precheck"
    return {
        "suggested_decision": "reject",
        "suggested_decision_reason": str(reason or status),
        "suggested_decision_reasons": [str(status or "failed")],
        "suggested_next_action": suggested_next_action,
        "promotable": False,
    }


def parse_min_slots(raw: str) -> tuple[int, int] | None:
    text = str(raw or "").strip().lower()
    if not text:
        return None
    normalized = text.replace("*", "x").replace(",", "x")
    left, sep, right = normalized.partition("x")
    if not sep:
        raise ValueError("--min-slots must use JxI format, for example 2x2")
    min_j = int(left.strip())
    min_i = int(right.strip())
    if min_j < 1 or min_i < 1:
        raise ValueError("--min-slots values must be >= 1")
    return min_j, min_i


def evaluate_objective(
    *,
    metrics: Mapping[str, Any],
    strategy_spec: Mapping[str, Any],
    min_return: float | None = None,
    max_drawdown: float | None = None,
    min_win_rate: float | None = None,
    min_slots: tuple[int, int] | None = None,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def _add(name: str, actual: Any, op: str, threshold: Any, passed: bool) -> None:
        checks.append(
            {
                "name": name,
                "actual": actual,
                "operator": op,
                "threshold": threshold,
                "passed": bool(passed),
            }
        )

    if min_return is not None:
        actual = metrics.get("cum_return")
        _add("cum_return", actual, ">=", min_return, actual is not None and float(actual) >= float(min_return))
    if max_drawdown is not None:
        actual = metrics.get("max_drawdown")
        _add("max_drawdown", actual, "<=", max_drawdown, actual is not None and float(actual) <= float(max_drawdown))
    if min_win_rate is not None:
        actual = metrics.get("actual_segment_win_rate")
        _add("actual_segment_win_rate", actual, ">=", min_win_rate, actual is not None and float(actual) >= float(min_win_rate))
    if min_slots is not None:
        min_j, min_i = min_slots
        actual_j = strategy_spec.get("portfolio_num_j")
        actual_i = strategy_spec.get("portfolio_num_i")
        passed = (
            actual_j is not None
            and actual_i is not None
            and int(actual_j) >= min_j
            and int(actual_i) >= min_i
        )
        _add("portfolio_slots", {"portfolio_num_j": actual_j, "portfolio_num_i": actual_i}, ">=", {"portfolio_num_j": min_j, "portfolio_num_i": min_i}, passed)

    requested = {
        "min_return": min_return,
        "max_drawdown": max_drawdown,
        "min_win_rate": min_win_rate,
        "min_slots": None if min_slots is None else {"portfolio_num_j": min_slots[0], "portfolio_num_i": min_slots[1]},
    }
    requested = {key: value for key, value in requested.items() if value is not None}
    unmet = [item["name"] for item in checks if not item["passed"]]
    return {
        "requested": requested,
        "checks": checks,
        "passed": None if not checks else not unmet,
        "unmet": unmet,
    }


def _failure_payload(
    *,
    status: str,
    reason: str,
    module: str,
    path: Path,
    output_dir: Path,
    precheck: Mapping[str, Any] | None = None,
    static_check: Mapping[str, Any] | None = None,
    request: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        "ok": False,
        "status": status,
        "reason": reason,
        "module": module,
        "path": str(path),
        "output_dir": str(output_dir),
        "precheck": dict(precheck or {}),
        "static_check": dict(static_check or {}),
        "request": dict(request or {}),
    }
    payload.update(_with_advisory_suggestion_fields(_failure_iteration_suggestion(status=status, reason=reason)))
    return payload


def _run_agent_strategy_backtest_once(
    *,
    module_or_path: str,
    start_time: str,
    end_time: str,
    output_dir: Path | None = None,
    panel_source: str = "parquet",
    panel_path: str = "",
    n_jobs: str = "auto",
    profile_timing: bool = False,
    mysql_stock_db: str | None = None,
    mysql_daily_fields: str | Sequence[str] | None = None,
    allow_outside_generated: bool = False,
    skip_static_check: bool = False,
    extra_overrides: Mapping[str, Any] | None = None,
    min_return: float | None = None,
    max_drawdown: float | None = None,
    min_win_rate: float | None = None,
    min_slots: tuple[int, int] | None = None,
    strict_contract: bool = False,
    agent_run_manifest: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    module, path = resolve_strategy_target(module_or_path)
    out_dir = Path(output_dir) if output_dir is not None else default_output_dir(module)
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    request_payload = {
        "module": module,
        "path": str(path),
        "start_time": str(start_time),
        "end_time": str(end_time),
        "panel_source": str(panel_source),
        "panel_path": str(panel_path or ""),
        "n_jobs": str(n_jobs),
        "profile_timing": bool(profile_timing),
        "mysql_stock_db": mysql_stock_db,
        "mysql_daily_fields": mysql_daily_fields,
        "allow_outside_generated": bool(allow_outside_generated),
        "skip_static_check": bool(skip_static_check),
        "strict_contract": bool(strict_contract),
        "objective": {
            "min_return": min_return,
            "max_drawdown": max_drawdown,
            "min_win_rate": min_win_rate,
            "min_slots": None if min_slots is None else {"portfolio_num_j": min_slots[0], "portfolio_num_i": min_slots[1]},
        },
    }
    _write_json(out_dir / "request.json", request_payload)

    precheck = build_precheck(module, path, allow_outside_generated=allow_outside_generated)
    _write_json(out_dir / "precheck.json", precheck)
    if not precheck["ok"]:
        reason = "; ".join(item["message"] for item in precheck["issues"]) or "precheck failed"
        payload = _failure_payload(
            status="precheck_failed",
            reason=reason,
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            request=request_payload,
        )
        _write_json(out_dir / "summary.json", payload)
        return payload

    try:
        precheck["candidate_source"] = _archive_candidate_source(path, output_dir=out_dir)
        if agent_run_manifest is not None:
            request_payload["agent_run"] = _archive_agent_run_manifest(agent_run_manifest, output_dir=out_dir)
        _write_json(out_dir / "precheck.json", precheck)
        _write_json(out_dir / "request.json", request_payload)
    except Exception as exc:
        payload = _failure_payload(
            status="evidence_failed",
            reason=str(exc),
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            request=request_payload,
        )
        _write_json(out_dir / "summary.json", payload)
        return payload

    static_check: dict[str, Any] = {"ok": True, "skipped": True, "reports": []}
    if not skip_static_check:
        static_check = run_static_check(path)
        _write_json(out_dir / "static_check.json", static_check)
        if not static_check.get("ok"):
            payload = _failure_payload(
                status="static_check_failed",
                reason="strategy_static_check failed",
                module=module,
                path=path,
                output_dir=out_dir,
                precheck=precheck,
                static_check=static_check,
                request=request_payload,
            )
            _write_json(out_dir / "summary.json", payload)
            return payload

    try:
        overrides = build_backtest_overrides(
            module=module,
            start_time=start_time,
            end_time=end_time,
            output_dir=out_dir,
            panel_source=panel_source,
            panel_path=panel_path,
            n_jobs=n_jobs,
            profile_timing=profile_timing,
            mysql_stock_db=mysql_stock_db,
            mysql_daily_fields=mysql_daily_fields,
            extra_overrides=extra_overrides,
        )
    except Exception as exc:
        payload = _failure_payload(
            status="override_failed",
            reason=str(exc),
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            static_check=static_check,
            request=request_payload,
        )
        _write_json(out_dir / "summary.json", payload)
        return payload
    _write_json(out_dir / "overrides.json", overrides)

    get_config, run_backtest_session_with_overrides = _load_runtime_deps()
    try:
        base_cfg = get_config(reload=True)
        outcome = run_backtest_session_with_overrides(
            base_cfg,
            overrides,
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )
    except Exception as exc:
        payload = _failure_payload(
            status="runtime_exception",
            reason=str(exc),
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            static_check=static_check,
            request=request_payload,
        )
        payload["overrides"] = overrides
        _write_json(out_dir / "summary.json", payload)
        return payload

    result = getattr(outcome, "result", None)
    ctx = getattr(outcome, "ctx", None)
    strategy = getattr(outcome, "strategy", None)
    metrics = _metrics_from_result(result)
    strategy_spec = _strategy_spec_from_strategy(strategy)
    contract_check = _contract_check_from_strategy(strategy, strict=bool(strict_contract))
    runtime_protocol = _runtime_protocol_from_meta(_runtime_meta_from_ctx(ctx))
    assess_summary = _assess_summary_from_result(result)
    assess_summary_path = ""
    if assess_summary is not None:
        assess_summary_file = _write_json(out_dir / "assess_summary.json", assess_summary)
        assess_summary_path = str(assess_summary_file)
        runtime_protocol.setdefault("artifacts", {})["assess_summary_path"] = assess_summary_path
    objective = evaluate_objective(
        metrics=metrics,
        strategy_spec=strategy_spec,
        min_return=min_return,
        max_drawdown=max_drawdown,
        min_win_rate=min_win_rate,
        min_slots=min_slots,
    )
    _write_json(out_dir / "metrics.json", metrics)
    _write_json(out_dir / "strategy_spec.json", strategy_spec)
    _write_json(out_dir / "contract_check.json", contract_check)
    _write_json(out_dir / "protocol.json", runtime_protocol)
    _write_json(out_dir / "objective.json", objective)

    ok = result is not None
    suggestion_payload = _with_advisory_suggestion_fields(
        _derive_iteration_suggestion(
            runtime_ok=bool(ok),
            objective=objective,
            contract_check=contract_check,
            audit=runtime_protocol.get("audit"),
            robustness=runtime_protocol.get("robustness"),
        )
    )
    payload = {
        "ok": bool(ok),
        "status": "completed" if ok else "failed",
        "reason": "" if ok else "backtest returned no result",
        "module": module,
        "path": str(path),
        "output_dir": str(out_dir),
        "run_id": "" if ctx is None else str(getattr(ctx, "run_id", "")),
        "log_path": "" if ctx is None else str(getattr(ctx, "tag_log_path", "")),
        "run_meta_dir": "" if ctx is None else str(getattr(ctx, "run_meta_dir", "")),
        "assess_summary_path": assess_summary_path,
        "precheck": precheck,
        "candidate_evidence": {
            "source": precheck.get("candidate_source", {}),
            "agent_run": request_payload.get("agent_run", {}),
        },
        "static_check": static_check,
        "metrics": metrics,
        "strategy_spec": strategy_spec,
        "contract_check": contract_check,
        "universe": runtime_protocol.get("universe", {}),
        "audit": runtime_protocol.get("audit", {}),
        "robustness": runtime_protocol.get("robustness", {}),
        "artifacts": runtime_protocol.get("artifacts", {}),
        "compiled_plan": runtime_protocol.get("compiled_plan", {}),
        "experiment_registry": runtime_protocol.get("experiment_registry", {}),
        "objective": objective,
        "request": request_payload,
    }
    payload.update(suggestion_payload)
    _write_json(out_dir / "summary.json", payload)
    return payload


def run_agent_strategy_backtest(
    *,
    module_or_path: str,
    start_time: str,
    end_time: str,
    output_dir: Path | None = None,
    panel_source: str = "parquet",
    panel_path: str = "",
    n_jobs: str = "auto",
    profile_timing: bool = False,
    mysql_stock_db: str | None = None,
    mysql_daily_fields: str | Sequence[str] | None = None,
    allow_outside_generated: bool = False,
    skip_static_check: bool = False,
    extra_overrides: Mapping[str, Any] | None = None,
    min_return: float | None = None,
    max_drawdown: float | None = None,
    min_win_rate: float | None = None,
    min_slots: tuple[int, int] | None = None,
    strict_contract: bool = False,
    campaign_id: str = "",
    candidate_id: str = "",
    campaign_db: str | Path | None = None,
    agent_run_manifest: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    campaign_id = str(campaign_id or "").strip()
    candidate_id = str(candidate_id or "").strip()
    db_path = Path(campaign_db or "output/codex_campaigns/campaigns.sqlite3")
    if not db_path.is_absolute():
        db_path = ROOT / db_path
    module, path = resolve_strategy_target(module_or_path)
    research_contract = _build_research_contract(
        start_time=start_time,
        end_time=end_time,
        panel_source=panel_source,
        panel_path=panel_path,
        mysql_stock_db=mysql_stock_db,
        mysql_daily_fields=mysql_daily_fields,
        min_return=min_return,
        max_drawdown=max_drawdown,
        min_win_rate=min_win_rate,
        min_slots=min_slots,
        extra_overrides=extra_overrides,
    )
    source_hash = ""
    if path.is_file():
        from core.research_identity import sha256_file

        source_hash = sha256_file(path)
    if campaign_id:
        if not candidate_id:
            return {
                "ok": False,
                "status": "campaign_precheck_failed",
                "reason": "candidate_id is required when campaign_id is set",
                "module": module,
                "path": str(path),
            }
        if not source_hash:
            return {
                "ok": False,
                "status": "campaign_precheck_failed",
                "reason": "candidate source must exist before campaign registration",
                "module": module,
                "path": str(path),
            }
        try:
            from core.research_campaign import register_candidate, verify_research_contract

            verify_research_contract(
                db_path,
                campaign_id=campaign_id,
                research_contract=research_contract,
            )

            register_candidate(
                db_path,
                campaign_id=campaign_id,
                candidate_id=candidate_id,
                source_sha256=source_hash,
                module=module,
                research_contract=research_contract,
            )
        except Exception as exc:
            return {
                "ok": False,
                "status": "campaign_precheck_failed",
                "reason": str(exc),
                "module": module,
                "path": str(path),
            }

    payload = _run_agent_strategy_backtest_once(
        module_or_path=module_or_path,
        start_time=start_time,
        end_time=end_time,
        output_dir=output_dir,
        panel_source=panel_source,
        panel_path=panel_path,
        n_jobs=n_jobs,
        profile_timing=profile_timing,
        mysql_stock_db=mysql_stock_db,
        mysql_daily_fields=mysql_daily_fields,
        allow_outside_generated=allow_outside_generated,
        skip_static_check=skip_static_check,
        extra_overrides=extra_overrides,
        min_return=min_return,
        max_drawdown=max_drawdown,
        min_win_rate=min_win_rate,
        min_slots=min_slots,
        strict_contract=strict_contract,
        agent_run_manifest=agent_run_manifest,
    )
    payload["identity"] = {
        "strategy_source_sha256": source_hash,
        "strategy_module": module,
    }
    payload["research_governance"] = {
        "role": "discovery",
        "campaign_id": campaign_id,
        "candidate_id": candidate_id,
        "campaign_db": str(db_path) if campaign_id else "",
        "research_contract": research_contract if campaign_id else {},
    }
    if campaign_id:
        from core.research_campaign import record_attempt

        record_attempt(
            db_path,
            campaign_id=campaign_id,
            candidate_id=candidate_id,
            source_sha256=source_hash,
            phase="discovery",
            status=str(payload.get("status") or "unknown"),
            run_ref=str(payload.get("run_id") or payload.get("output_dir") or ""),
            payload={
                "ok": bool(payload.get("ok")),
                "objective": payload.get("objective", {}),
                "reason": payload.get("reason", ""),
                "research_contract": research_contract,
            },
        )
    out_dir = str(payload.get("output_dir") or "").strip()
    if out_dir:
        _write_json(Path(out_dir) / "summary.json", payload)
    return payload


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run one generated strategy through static checks and the V1 backtest chain.",
        allow_abbrev=False,
    )
    parser.add_argument("--module", required=True, help="Strategy module or repo-relative .py path.")
    parser.add_argument("--start-time", required=True, help="Backtest start date, YYYYMMDD.")
    parser.add_argument("--end-time", required=True, help="Backtest end date, YYYYMMDD.")
    parser.add_argument("--output-dir", default="", help="Artifact directory; defaults under output/agent_strategy_runs/.")
    parser.add_argument("--panel-source", default="parquet", choices=["off", "summary_table", "parquet", "auto"])
    parser.add_argument("--panel-path", default="", help="Optional panel.path override.")
    parser.add_argument("--mysql-stock-db", default=None, help="Optional validated mysql.stock_db override.")
    parser.add_argument(
        "--mysql-daily-fields",
        default=None,
        help="Optional comma-separated validated mysql.daily_fields override.",
    )
    parser.add_argument("--n-jobs", default="auto", help="Worker count or auto.")
    parser.add_argument("--profile-timing", action="store_true", help="Enable stage timing in run config.")
    parser.add_argument("--allow-outside-generated", action="store_true", help="Allow non-generated strategy paths.")
    parser.add_argument("--skip-static-check", action="store_true", help="Skip strategy_static_check; intended only for debugging.")
    parser.add_argument("--override", action="append", default=[], help="Extra config override key=value. Sensitive keys are rejected.")
    parser.add_argument("--min-return", type=float, default=None, help="Optional minimum cumulative return, e.g. 4.0 for +400%%.")
    parser.add_argument("--max-drawdown", type=float, default=None, help="Optional maximum drawdown, e.g. 0.35.")
    parser.add_argument(
        "--min-win-rate",
        type=float,
        default=None,
        help="Optional minimum trade win rate: curve actual segments or assess aggregate trades, e.g. 0.55.",
    )
    parser.add_argument("--min-slots", default="", help="Optional minimum portfolio slots as JxI, e.g. 2x2.")
    parser.add_argument("--strict-contract", action="store_true", help="Treat incomplete research-contract fields as non-promotable.")
    parser.add_argument("--campaign-id", default="", help="Pre-registered Codex search campaign id.")
    parser.add_argument("--candidate-id", default="", help="Candidate id, immutable within the campaign.")
    parser.add_argument("--campaign-db", default="", help="Optional campaign SQLite path.")
    parser.add_argument(
        "--agent-run-manifest",
        default="",
        help="Optional JSON manifest containing non-sensitive Agent/model/prompt/transcript identities.",
    )
    parser.add_argument("--json-out", default="", help="Optional copy of summary JSON.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = None
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
        extra_overrides = parse_override_items(list(args.override or []))
        min_slots = parse_min_slots(args.min_slots)
        output_dir = Path(args.output_dir) if str(args.output_dir or "").strip() else None
        agent_run_manifest = (
            _load_agent_run_manifest(Path(args.agent_run_manifest))
            if str(args.agent_run_manifest or "").strip()
            else None
        )
        payload = run_agent_strategy_backtest(
            module_or_path=args.module,
            start_time=args.start_time,
            end_time=args.end_time,
            output_dir=output_dir,
            panel_source=args.panel_source,
            panel_path=args.panel_path,
            n_jobs=args.n_jobs,
            profile_timing=bool(args.profile_timing),
            mysql_stock_db=args.mysql_stock_db,
            mysql_daily_fields=args.mysql_daily_fields,
            allow_outside_generated=bool(args.allow_outside_generated),
            skip_static_check=bool(args.skip_static_check),
            extra_overrides=extra_overrides,
            min_return=args.min_return,
            max_drawdown=args.max_drawdown,
            min_win_rate=args.min_win_rate,
            min_slots=min_slots,
            strict_contract=bool(args.strict_contract),
            campaign_id=str(args.campaign_id or "").strip(),
            candidate_id=str(args.candidate_id or "").strip(),
            campaign_db=(Path(args.campaign_db) if str(args.campaign_db).strip() else None),
            agent_run_manifest=agent_run_manifest,
        )
    except Exception as exc:
        payload = {
            "ok": False,
            "status": "argument_failed",
            "reason": str(exc),
        }
        payload.update(
            _with_advisory_suggestion_fields(
                _failure_iteration_suggestion(status="argument_failed", reason=str(exc))
            )
        )
    if args is not None and str(getattr(args, "json_out", "") or "").strip():
        _write_json(Path(args.json_out), payload)
    print(json.dumps(_json_safe(payload), ensure_ascii=True, sort_keys=True))
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
