from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from backtest.result import CurvePayload, RunResult
from core.artifact_schema import (
    ARTIFACT_MANIFEST_SCHEMA_VERSION,
    COMPILED_PLAN_SCHEMA_VERSION,
    RESEARCH_AUDIT_SCHEMA_VERSION,
    ROBUSTNESS_REPORT_SCHEMA_VERSION,
    artifact_schema_fields,
)
from core.experiment_registry import record_experiment
from core.research_identity import panel_data_identity, strategy_source_identity

from .runtime import RuntimeContext


RUN_PROTOCOL_SCHEMA_VERSION = 2
_HASH_MAX_BYTES = 50 * 1024 * 1024
_ROWS_MAX_BYTES = 50 * 1024 * 1024
_REQUIRED_MANIFEST_ARTIFACTS = frozenset(
    {
        "audit_research",
        "compiled_plan",
        "robustness",
        "run_metadata",
    }
)


def _run_result_metrics(result: object | None) -> dict[str, object | None]:
    if not isinstance(result, RunResult) or not isinstance(result.payload, CurvePayload):
        return {
            "final_net_value": None,
            "max_drawdown": None,
            "signal_stock_count": None,
            "actual_segment_trade_count": None,
        }
    metrics = result.payload.metrics
    return {
        "final_net_value": metrics.final_net_value if metrics is not None else None,
        "max_drawdown": metrics.max_drawdown if metrics is not None else None,
        "signal_stock_count": result.request.signal_stock_count,
        "actual_segment_trade_count": (
            metrics.actual_segment_trade_count if metrics is not None else None
        ),
    }


def _json_safe(value: Any) -> Any:
    if is_dataclass(value):
        return _json_safe(asdict(value))
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return value


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(_json_safe(payload), ensure_ascii=True, indent=2, sort_keys=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))
    return path


def _stable_hash(payload: Any) -> str:
    text = json.dumps(_json_safe(payload), ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _hash_file(path: Path) -> str | None:
    try:
        if path.stat().st_size > _HASH_MAX_BYTES:
            return None
    except OSError:
        return None
    sha = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                sha.update(chunk)
    except OSError:
        return None
    return sha.hexdigest()


def _csv_rows(path: Path) -> int | None:
    try:
        if path.suffix.casefold() != ".csv" or path.stat().st_size > _ROWS_MAX_BYTES:
            return None
    except OSError:
        return None
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as handle:
            line_count = sum(1 for _ in handle)
    except OSError:
        return None
    return max(line_count - 1, 0)


def _file_entry(name: str, path: Path, *, required: bool = False) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "name": str(name),
        "path": str(path),
        "exists": False,
        "required": bool(required),
    }
    try:
        stat = path.stat()
    except OSError:
        return entry
    entry.update(
        {
            "exists": True,
            "size_bytes": int(stat.st_size),
            "mtime": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            "sha256": _hash_file(path),
        }
    )
    rows = _csv_rows(path)
    if rows is not None:
        entry["rows"] = rows
    return entry


def _strategy_source_path(ctx: RuntimeContext) -> Path | None:
    module_name = str(getattr(getattr(ctx.cfg, "strategy", None), "module", "") or "").strip()
    if not module_name:
        return None
    raw_path = Path(module_name)
    if raw_path.suffix.casefold() == ".py":
        candidates = [raw_path]
        if not raw_path.is_absolute():
            candidates = [
                Path(ctx.output_root) / raw_path,
                Path(getattr(ctx.cfg.paths, "repo_root", Path.cwd())) / raw_path,
            ]
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
            except OSError:
                resolved = candidate
            if resolved.is_file():
                return resolved
        return None
    try:
        spec = importlib.util.find_spec(module_name)
    except (ImportError, AttributeError, ValueError):
        return None
    origin = getattr(spec, "origin", None)
    if not origin or origin in {"built-in", "frozen"}:
        return None
    path = Path(str(origin))
    return path if path.is_file() else None


def _static_strategy_audit(ctx: RuntimeContext) -> dict[str, Any] | None:
    engine = str(getattr(getattr(ctx.cfg, "portfolio", None), "engine", "") or "").strip().lower()
    if engine == "fixed_rebalance":
        return None
    source_path = _strategy_source_path(ctx)
    if source_path is None:
        return None
    try:
        source = source_path.read_text(encoding="utf-8")
        from strategies.static_check import check_strategy_source

        return check_strategy_source(source, path=str(source_path))
    except Exception as exc:
        return {
            "ok": False,
            "path": str(source_path),
            "issues": [
                {
                    "severity": "warning",
                    "code": "static_strategy_audit_failed",
                    "message": str(exc),
                }
            ],
        }


def _strategy_contract_audit(ctx: RuntimeContext) -> dict[str, Any] | None:
    engine = str(getattr(getattr(ctx.cfg, "portfolio", None), "engine", "") or "").strip().lower()
    if engine == "fixed_rebalance":
        return None
    strategy_spec = getattr(ctx, "strategy_spec", None)
    if strategy_spec is None:
        return None
    try:
        from core.strategy_spec import validate_strategy_contract

        return validate_strategy_contract(strategy_spec)
    except Exception as exc:
        return {
            "ok": False,
            "status": "warn",
            "issues": [
                {
                    "severity": "warning",
                    "code": "strategy_contract_audit_failed",
                    "message": str(exc),
                }
            ],
        }


def _normalize_symbol_set(values: Any) -> set[str]:
    if values is None:
        return set()
    if isinstance(values, str):
        raw_items = [item.strip() for item in values.split(",")]
    elif isinstance(values, (list, tuple, set)):
        raw_items = list(values)
    else:
        return set()
    return {str(item).strip().upper() for item in raw_items if str(item).strip()}


def _assumption_filters(assumption: dict[str, Any]) -> dict[str, Any]:
    filters = assumption.get("filters")
    return filters if isinstance(filters, dict) else {}


def _assumption_string_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        raw_items = [item.strip() for item in value.split(",")]
    elif isinstance(value, (list, tuple, set)):
        raw_items = list(value)
    else:
        return ()
    return tuple(str(item).strip() for item in raw_items if str(item).strip())


def _universe_mismatch_severity(assumption: dict[str, Any]) -> str:
    return "error" if bool(
        assumption.get("universe_locked")
        or assumption.get("locked")
        or assumption.get("require_exact_universe")
    ) else "warning"


def _strategy_universe_audit(ctx: RuntimeContext) -> dict[str, Any] | None:
    strategy_spec = getattr(ctx, "strategy_spec", None)
    assumption = getattr(strategy_spec, "universe_assumption", None)
    if not isinstance(assumption, dict) or not assumption:
        return None
    resolution = getattr(ctx, "universe_resolution", None)
    if resolution is None:
        return {
            "ok": True,
            "status": "warn",
            "issues": [
                {
                    "severity": "warning",
                    "code": "runtime_universe_missing",
                    "message": "Strategy declares universe_assumption, but runtime universe resolution is unavailable.",
                }
            ],
        }

    issues: list[dict[str, Any]] = []
    severity = _universe_mismatch_severity(assumption)
    runtime_spec = getattr(resolution, "spec", None)
    runtime_codes = _normalize_symbol_set(getattr(resolution, "stock_code_list", ()) or ())

    expected_symbols = _normalize_symbol_set(assumption.get("symbols"))
    if expected_symbols and expected_symbols != runtime_codes:
        _append_issue(
            issues,
            severity=severity,
            code="universe_symbols_mismatch",
            message=(
                "Strategy universe_assumption.symbols does not match runtime universe: "
                f"expected={len(expected_symbols)} actual={len(runtime_codes)}"
            ),
        )

    expected_prefixes = _assumption_string_tuple(assumption.get("prefixes"))
    runtime_prefixes = tuple(getattr(runtime_spec, "prefixes", ()) or ())
    if expected_prefixes and expected_prefixes != runtime_prefixes:
        _append_issue(
            issues,
            severity=severity,
            code="universe_prefixes_mismatch",
            message=(
                "Strategy universe_assumption.prefixes does not match runtime universe prefixes: "
                f"expected={list(expected_prefixes)} actual={list(runtime_prefixes)}"
            ),
        )

    filters = _assumption_filters(assumption)
    for key, runtime_attr in (("exclude_bj", "exclude_bj"), ("exclude_st", "exclude_st")):
        if key not in filters:
            continue
        expected = bool(filters.get(key))
        actual = bool(getattr(runtime_spec, runtime_attr, False))
        if expected != actual:
            _append_issue(
                issues,
                severity=severity,
                code=f"universe_filter_{key}_mismatch",
                message=(
                    f"Strategy universe_assumption.filters.{key}={expected} "
                    f"does not match runtime universe {runtime_attr}={actual}."
                ),
            )

    if bool(assumption.get("universe_locked") or assumption.get("locked")) and not (
        expected_symbols or expected_prefixes or {"exclude_bj", "exclude_st"} & set(filters)
    ):
        _append_issue(
            issues,
            severity="warning",
            code="universe_locked_without_verifiable_fields",
            message="Strategy locks universe assumptions, but no supported symbols/prefixes/filter fields were declared.",
        )

    return {
        "ok": not any(str(issue.get("severity")) == "error" for issue in issues),
        "status": _audit_status(issues),
        "issues": issues,
        "runtime_universe": resolution.to_dict() if callable(getattr(resolution, "to_dict", None)) else None,
    }


def _append_issue(issues: list[dict[str, Any]], *, severity: str, code: str, message: str) -> None:
    issues.append(
        {
            "severity": str(severity),
            "code": str(code),
            "message": str(message),
        }
    )


def _issue_counts(issues: list[dict[str, Any]]) -> dict[str, int]:
    error_count = sum(1 for issue in issues if str(issue.get("severity") or "").casefold() == "error")
    warning_count = sum(1 for issue in issues if str(issue.get("severity") or "").casefold() == "warning")
    return {
        "issue_count": len(issues),
        "warning_count": warning_count,
        "error_count": error_count,
    }


def _audit_status(issues: list[dict[str, Any]]) -> str:
    counts = _issue_counts(issues)
    if counts["error_count"]:
        return "fail"
    if counts["warning_count"]:
        return "warn"
    return "pass"


def _audit_section(
    name: str,
    issues: list[dict[str, Any]],
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    counts = _issue_counts(issues)
    section = {
        "name": str(name),
        "status": _audit_status(issues),
        **counts,
        "issues": issues,
    }
    if isinstance(details, dict) and details:
        section["details"] = details
    return section


def _tag_issue(issue: dict[str, Any], *, phase: str, source: str) -> dict[str, Any]:
    out = dict(issue)
    out.setdefault("phase", phase)
    out.setdefault("source", source)
    return out


def _legacy_config_universe_payload(ctx: RuntimeContext) -> dict[str, Any]:
    return {
        "prefixes": list(getattr(getattr(ctx.cfg, "backtest", None), "universe_prefixes", ()) or ()),
        "exclude_bj": bool(getattr(getattr(ctx.cfg, "backtest", None), "exclude_bj", False)),
        "exclude_st": bool(getattr(getattr(ctx.cfg, "backtest", None), "exclude_st", False)),
        "benchmark_code": getattr(getattr(ctx.cfg, "backtest", None), "benchmark_code", ""),
        "benchmark_name": getattr(getattr(ctx.cfg, "backtest", None), "benchmark_name", ""),
    }


def _runtime_universe_payload(ctx: RuntimeContext) -> dict[str, Any]:
    resolution = getattr(ctx, "universe_resolution", None)
    to_dict = getattr(resolution, "to_dict", None)
    if callable(to_dict):
        try:
            payload = to_dict()
        except Exception:
            payload = {}
        if isinstance(payload, dict):
            legacy = _legacy_config_universe_payload(ctx)
            legacy.update(payload)
            return legacy
    return _legacy_config_universe_payload(ctx)


def build_compiled_plan(ctx: RuntimeContext, meta: dict[str, Any]) -> dict[str, Any]:
    config = meta.get("config") if isinstance(meta, dict) else {}
    strategy_spec = meta.get("strategy_meta") if isinstance(meta, dict) else None
    strategy_module = getattr(getattr(ctx.cfg, "strategy", None), "module", None)
    repo_root = Path(getattr(getattr(ctx.cfg, "paths", None), "repo_root", Path.cwd()))
    plan = {
        **artifact_schema_fields("compiled_plan", COMPILED_PLAN_SCHEMA_VERSION),
        "run_id": ctx.run_id,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "strategy_module": strategy_module,
        "strategy_source": strategy_source_identity(str(strategy_module or ""), repo_root=repo_root),
        "strategy_spec": strategy_spec,
        "risk_control": meta.get("risk_control") if isinstance(meta, dict) else None,
        "execution_policy": meta.get("execution_policy") if isinstance(meta, dict) else None,
        "universe": _runtime_universe_payload(ctx),
        "window": {
            "start_time": getattr(getattr(ctx.cfg, "backtest", None), "start_time", None),
            "end_time": getattr(getattr(ctx.cfg, "backtest", None), "end_time", None),
            "offset_days": getattr(getattr(ctx.cfg, "backtest", None), "offset_days", None),
        },
        "data": {
            "panel": _json_safe(config.get("panel", {})) if isinstance(config, dict) else {},
            "mysql": _json_safe(config.get("mysql", {})) if isinstance(config, dict) else {},
            "data_manifest": meta.get("data_manifest") if isinstance(meta, dict) else None,
            "price_l2_cache": meta.get("price_l2_cache") if isinstance(meta, dict) else None,
            "panel_identity": panel_data_identity(ctx.cfg, verify_content=False),
        },
        "portfolio": _json_safe(config.get("portfolio", {})) if isinstance(config, dict) else {},
        "transaction_cost": _json_safe(config.get("transaction_cost", {})) if isinstance(config, dict) else {},
        "trade_constraints": _json_safe(config.get("trade_constraints", {})) if isinstance(config, dict) else {},
    }
    plan["strategy_spec_hash"] = _stable_hash(strategy_spec or {})
    plan["strategy_source_hash"] = str(plan["strategy_source"].get("sha256") or "")
    plan["config_hash"] = _stable_hash(config or {})
    plan["compiled_plan_hash"] = _stable_hash({key: value for key, value in plan.items() if key != "compiled_plan_hash"})
    return plan


def build_research_audit(ctx: RuntimeContext, meta: dict[str, Any], result: object | None) -> dict[str, Any]:
    static_issues: list[dict[str, Any]] = []
    pre_run_issues: list[dict[str, Any]] = []
    post_run_issues: list[dict[str, Any]] = []
    static_report = _static_strategy_audit(ctx)
    if isinstance(static_report, dict):
        for issue in static_report.get("issues", []) or []:
            if isinstance(issue, dict):
                static_issues.append(_tag_issue(issue, phase="static", source="strategy_static_check"))
    strategy_contract_report = _strategy_contract_audit(ctx)
    if isinstance(strategy_contract_report, dict):
        for issue in strategy_contract_report.get("issues", []) or []:
            if isinstance(issue, dict):
                pre_run_issues.append(_tag_issue(issue, phase="pre_run", source="strategy_contract"))
    strategy_universe_report = _strategy_universe_audit(ctx)
    if isinstance(strategy_universe_report, dict):
        for issue in strategy_universe_report.get("issues", []) or []:
            if isinstance(issue, dict):
                pre_run_issues.append(_tag_issue(issue, phase="pre_run", source="strategy_universe"))

    git = meta.get("git") if isinstance(meta, dict) else None
    if isinstance(git, dict) and bool(git.get("dirty")):
        _append_issue(
            pre_run_issues,
            severity="warning",
            code="git_worktree_dirty",
            message="Run was produced from a dirty git worktree.",
        )

    tc = getattr(ctx.cfg, "transaction_cost", None)
    if tc is not None and not bool(getattr(tc, "enable", False)):
        _append_issue(
            pre_run_issues,
            severity="warning",
            code="transaction_cost_disabled",
            message="Transaction costs are disabled for this run.",
        )
    elif tc is not None:
        costs = [
            float(getattr(tc, "commission_rate", 0.0) or 0.0),
            float(getattr(tc, "min_commission", 0.0) or 0.0),
            float(getattr(tc, "stamp_duty_rate", 0.0) or 0.0),
            float(getattr(tc, "slippage_bps", 0.0) or 0.0),
        ]
        if all(value == 0.0 for value in costs):
            _append_issue(
                pre_run_issues,
                severity="warning",
                code="zero_transaction_cost",
                message="All transaction cost parameters are zero.",
            )

    trade_constraints = getattr(ctx.cfg, "trade_constraints", None)
    if trade_constraints is not None and not bool(getattr(trade_constraints, "require_next_bar", True)):
        _append_issue(
            pre_run_issues,
            severity="warning",
            code="require_next_bar_disabled",
            message="require_next_bar is disabled; missing next-bar data can pass with warnings.",
        )

    if "data_manifest" not in meta:
        _append_issue(
            pre_run_issues,
            severity="warning",
            code="data_manifest_missing",
            message="Run metadata does not include a data manifest.",
        )

    if not bool(getattr(getattr(ctx.cfg, "diagnostics", None), "multi_start_enabled", False)):
        _append_issue(
            pre_run_issues,
            severity="warning",
            code="multi_start_robustness_disabled",
            message="Multi-start robustness diagnostics are disabled.",
        )

    diagnostics = meta.get("diagnostics") if isinstance(meta, dict) else None
    if not isinstance(diagnostics, dict):
        _append_issue(
            post_run_issues,
            severity="warning",
            code="diagnostics_missing",
            message="No diagnostics snapshot was attached to run metadata.",
        )
    elif int(diagnostics.get("issue_count") or 0) > 0:
        _append_issue(
            post_run_issues,
            severity="warning",
            code="diagnostics_reported_issues",
            message=f"Diagnostics reported {int(diagnostics.get('issue_count') or 0)} issue(s).",
        )

    if result is not None and _run_result_metrics(result)["final_net_value"] is None:
        _append_issue(
            post_run_issues,
            severity="warning",
            code="final_net_value_missing",
            message="Run result did not produce final_net_value.",
        )

    pre_run_issues = [_tag_issue(issue, phase="pre_run", source="run_protocol") for issue in pre_run_issues]
    post_run_issues = [_tag_issue(issue, phase="post_run", source="run_protocol") for issue in post_run_issues]
    issues = [*static_issues, *pre_run_issues, *post_run_issues]
    counts = _issue_counts(issues)
    sections = {
        "static": _audit_section(
            "static",
            static_issues,
            details={"strategy_static_check": static_report} if isinstance(static_report, dict) else None,
        ),
        "pre_run": _audit_section("pre_run", pre_run_issues),
        "post_run": _audit_section("post_run", post_run_issues),
    }
    return {
        **artifact_schema_fields("research_audit", RESEARCH_AUDIT_SCHEMA_VERSION),
        "run_id": ctx.run_id,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "status": _audit_status(issues),
        **counts,
        "issues": issues,
        "sections": sections,
        "section_summary": [
            {
                "name": name,
                "status": section["status"],
                "issue_count": section["issue_count"],
                "warning_count": section["warning_count"],
                "error_count": section["error_count"],
            }
            for name, section in sorted(sections.items(), key=lambda item: item[0].casefold())
        ],
        "static_strategy_check": static_report,
        "strategy_contract_check": strategy_contract_report,
        "strategy_universe_check": strategy_universe_report,
    }


def build_robustness_report(ctx: RuntimeContext, result: object | None) -> dict[str, Any]:
    diagnostic_report = ctx.diagnostic_report if isinstance(ctx.diagnostic_report, dict) else {}
    multi_start = diagnostic_report.get("multi_start") if isinstance(diagnostic_report, dict) else None
    diagnostics_cfg = getattr(ctx.cfg, "diagnostics", None)
    enabled = bool(getattr(diagnostics_cfg, "multi_start_enabled", False))
    status = "not_run"
    if isinstance(multi_start, dict):
        status = "pass"
        robust_score = multi_start.get("robust_score")
        floor = float(getattr(diagnostics_cfg, "min_multi_start_robust_score", -1e9))
        try:
            if robust_score is not None and float(robust_score) < floor:
                status = "warn"
        except (TypeError, ValueError):
            status = "warn"
    elif enabled:
        status = "missing"

    result_metrics = _run_result_metrics(result)
    return {
        **artifact_schema_fields("robustness_report", ROBUSTNESS_REPORT_SCHEMA_VERSION),
        "run_id": ctx.run_id,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "multi_start_enabled": enabled,
        "multi_start": multi_start if isinstance(multi_start, dict) else None,
        "result": result_metrics,
        "config": {
            "multi_start_step_days": getattr(diagnostics_cfg, "multi_start_step_days", None),
            "multi_start_window_days": getattr(diagnostics_cfg, "multi_start_window_days", None),
            "multi_start_max_starts": getattr(diagnostics_cfg, "multi_start_max_starts", None),
            "robust_lambda": getattr(diagnostics_cfg, "robust_lambda", None),
            "robust_gamma": getattr(diagnostics_cfg, "robust_gamma", None),
            "min_multi_start_robust_score": getattr(diagnostics_cfg, "min_multi_start_robust_score", None),
        },
    }


def _result_payload(ctx: RuntimeContext, result: object | None) -> dict[str, Any]:
    extra = (ctx.meta or {}).get("extra") if isinstance(ctx.meta, dict) else {}
    metrics = _run_result_metrics(result)
    return {
        "ok": result is not None,
        "module": getattr(getattr(ctx.cfg, "strategy", None), "module", ""),
        "run_id": ctx.run_id,
        "status": str(extra.get("status") if isinstance(extra, dict) else "completed") or "completed",
        "reason": str(extra.get("reason") if isinstance(extra, dict) else ""),
        "final_net_value": metrics["final_net_value"],
        "max_drawdown": metrics["max_drawdown"],
        "signal_stock_count": metrics["signal_stock_count"],
        "duration_sec": getattr(result, "duration_sec", None),
        "log_path": str(ctx.tag_log_path),
        "run_meta_dir": str(ctx.run_meta_dir),
    }


def _decision_from_protocol(*, audit_status: str, robustness_status: str) -> str:
    audit_status = str(audit_status or "").casefold()
    robustness_status = str(robustness_status or "").casefold()
    if audit_status == "fail":
        return "reject"
    if audit_status == "warn" or robustness_status in {"warn", "missing"}:
        return "watch"
    return "promote_candidate"


def _data_manifest_hash(compiled_plan: dict[str, Any] | None) -> str:
    if not isinstance(compiled_plan, dict):
        return ""
    data = compiled_plan.get("data")
    if not isinstance(data, dict):
        return ""
    manifest = data.get("data_manifest")
    if not manifest:
        return ""
    return _stable_hash(manifest)


def _experiment_protocol_payload(
    *,
    compiled_plan: dict[str, Any] | None,
    audit_report: dict[str, Any],
    robustness_report: dict[str, Any] | None,
) -> dict[str, Any]:
    audit_status = str(audit_report.get("status") or "")
    robustness_status = str((robustness_report or {}).get("status") or "")
    return {
        "strategy_spec_hash": (compiled_plan or {}).get("strategy_spec_hash", ""),
        "compiled_plan_hash": (compiled_plan or {}).get("compiled_plan_hash", ""),
        "config_hash": (compiled_plan or {}).get("config_hash", ""),
        "data_manifest_hash": _data_manifest_hash(compiled_plan),
        "audit_status": audit_status,
        "audit_issue_count": int(audit_report.get("issue_count") or 0),
        "robustness_status": robustness_status,
        "decision": _decision_from_protocol(
            audit_status=audit_status,
            robustness_status=robustness_status,
        ),
        "decision_reason": (
            f"audit={audit_status or 'unknown'}; "
            f"robustness={robustness_status or 'unknown'}"
        ),
        "audit": {
            "status": audit_report.get("status"),
            "issue_count": audit_report.get("issue_count"),
            "warning_count": audit_report.get("warning_count"),
            "error_count": audit_report.get("error_count"),
            "sections": audit_report.get("section_summary", []),
        },
        "robustness": {
            "status": (robustness_report or {}).get("status"),
            "multi_start_enabled": (robustness_report or {}).get("multi_start_enabled"),
            "robust_score": (
                (robustness_report or {}).get("multi_start", {}).get("robust_score")
                if isinstance((robustness_report or {}).get("multi_start"), dict)
                else None
            ),
        },
    }


def record_run_experiment(
    ctx: RuntimeContext,
    result: object | None,
    audit_report: dict[str, Any],
    *,
    compiled_plan: dict[str, Any] | None = None,
    robustness_report: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    status = str(audit_report.get("status") or "").casefold()
    protocol = _experiment_protocol_payload(
        compiled_plan=compiled_plan,
        audit_report=audit_report,
        robustness_report=robustness_report,
    )
    validation_result = {
        "ok": status != "fail",
        "decision": protocol["decision"],
        "summary": {
            "audit_status": audit_report.get("status"),
            "robustness_status": protocol["robustness_status"],
            "decision": protocol["decision"],
            "reason": protocol["decision_reason"],
            "issue_count": audit_report.get("issue_count"),
            "warning_count": audit_report.get("warning_count"),
            "error_count": audit_report.get("error_count"),
        },
    }
    try:
        return record_experiment(
            backtest_result=_result_payload(ctx, result),
            validation_result=validation_result,
            request={
                "command": "backtest_session",
                "module": getattr(getattr(ctx.cfg, "strategy", None), "module", ""),
                "start_time": getattr(getattr(ctx.cfg, "backtest", None), "start_time", ""),
                "end_time": getattr(getattr(ctx.cfg, "backtest", None), "end_time", ""),
            },
            pack_result={"run_dir": str(ctx.output_root)},
            protocol=protocol,
            memory_root=Path(ctx.output_root) / "experiments",
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _known_artifact_paths(ctx: RuntimeContext, paths: dict[str, Path]) -> dict[str, Path]:
    signal_dir = Path(ctx.cfg.paths.signal_data)
    output_root = Path(ctx.output_root)
    net_value_dir = Path(ctx.cfg.paths.net_value_unique_date)
    known = {
        "run_metadata": Path(ctx.run_meta_dir) / f"{ctx.run_id}.json",
        "strategy_spec": signal_dir / "strategy_spec.json",
        "backtest_summary": output_root / "backtest_summary.csv",
        "market_state": output_root / "market_state.json",
        "merged_signals": signal_dir / "merged_signals.csv",
        "merged_signals_candidates": signal_dir / "merged_signals_candidates.csv",
        "signal_input_report": signal_dir / "signal_input_report.csv",
        "signal_daily_summary": signal_dir / "signal_daily_summary.csv",
        "topn_trade_segments": signal_dir / "topn_trade_segments.csv",
        "topn_trade_segments_summary": signal_dir / "topn_trade_segments_summary.csv",
        "net_value": net_value_dir / "merged_net_value_with_sum.csv",
        "trade_segments_summary": net_value_dir / "trade_segments_summary.csv",
        "portfolio_orders": net_value_dir / "portfolio_orders.csv",
        "portfolio_fills": net_value_dir / "portfolio_fills.csv",
        "risk_control_summary": net_value_dir / "risk_control_summary.csv",
        "risk_control_events": net_value_dir / "risk_control_events.csv",
        "portfolio_daily_state": net_value_dir / "portfolio_daily_state.csv",
    }
    known.update(paths)
    return known


def write_artifact_manifest(
    ctx: RuntimeContext,
    *,
    paths: dict[str, Path],
) -> Path:
    manifest_path = paths["artifact_manifest"]
    known = {
        name: path
        for name, path in _known_artifact_paths(ctx, paths).items()
        if name != "artifact_manifest"
    }
    entries = [
        _file_entry(name, path, required=name in _REQUIRED_MANIFEST_ARTIFACTS)
        for name, path in sorted(known.items(), key=lambda item: str(item[0]).casefold())
    ]
    missing_required = [
        entry["name"]
        for entry in entries
        if bool(entry.get("required")) and not bool(entry.get("exists"))
    ]
    missing_optional = [
        entry["name"]
        for entry in entries
        if not bool(entry.get("required")) and not bool(entry.get("exists"))
    ]
    payload = {
        **artifact_schema_fields("artifact_manifest", ARTIFACT_MANIFEST_SCHEMA_VERSION),
        "run_id": ctx.run_id,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "output_root": str(ctx.output_root),
        "required_artifacts": sorted(_REQUIRED_MANIFEST_ARTIFACTS, key=str.casefold),
        "summary": {
            "total": len(entries),
            "existing": sum(1 for entry in entries if bool(entry.get("exists"))),
            "missing_required": missing_required,
            "missing_optional": missing_optional,
        },
        "artifacts": entries,
    }
    return _write_json(manifest_path, payload)


def write_completed_run_protocol_artifacts(
    ctx: RuntimeContext,
    *,
    meta: dict[str, Any],
    result: object | None,
) -> dict[str, Path]:
    run_meta_dir = Path(ctx.run_meta_dir)
    paths = {
        "compiled_plan": run_meta_dir / f"{ctx.run_id}_compiled_plan.json",
        "audit_research": run_meta_dir / f"{ctx.run_id}_audit_research.json",
        "robustness": run_meta_dir / f"{ctx.run_id}_robustness.json",
        "artifact_manifest": run_meta_dir / f"{ctx.run_id}_artifact_manifest.json",
    }

    compiled_plan = build_compiled_plan(ctx, meta)
    audit_report = build_research_audit(ctx, meta, result)
    robustness_report = build_robustness_report(ctx, result)

    _write_json(paths["compiled_plan"], compiled_plan)
    _write_json(paths["audit_research"], audit_report)
    _write_json(paths["robustness"], robustness_report)

    experiment_result = record_run_experiment(
        ctx,
        result,
        audit_report,
        compiled_plan=compiled_plan,
        robustness_report=robustness_report,
    )
    if isinstance(experiment_result, dict):
        experiments_jsonl = experiment_result.get("experiments_jsonl")
        best_candidates_json = experiment_result.get("best_candidates_json")
        if experiments_jsonl:
            paths["experiments_jsonl"] = Path(str(experiments_jsonl))
        if best_candidates_json:
            paths["best_candidates"] = Path(str(best_candidates_json))

    artifacts = meta.setdefault("artifacts", {})
    artifacts["compiled_plan_path"] = str(paths["compiled_plan"])
    artifacts["audit_research_path"] = str(paths["audit_research"])
    artifacts["robustness_path"] = str(paths["robustness"])
    artifacts["artifact_manifest_path"] = str(paths["artifact_manifest"])
    if "experiments_jsonl" in paths:
        artifacts["experiments_jsonl"] = str(paths["experiments_jsonl"])
    if "best_candidates" in paths:
        artifacts["best_candidates_json"] = str(paths["best_candidates"])

    meta["audit"] = {
        "status": audit_report.get("status"),
        "issue_count": audit_report.get("issue_count"),
        "warning_count": audit_report.get("warning_count"),
        "error_count": audit_report.get("error_count"),
        "sections": {
            str(item.get("name")): {
                "status": item.get("status"),
                "issue_count": item.get("issue_count"),
                "warning_count": item.get("warning_count"),
                "error_count": item.get("error_count"),
            }
            for item in audit_report.get("section_summary", [])
            if isinstance(item, dict) and str(item.get("name") or "").strip()
        },
    }
    meta["robustness"] = {
        "status": robustness_report.get("status"),
        "multi_start_enabled": robustness_report.get("multi_start_enabled"),
        "robust_score": (
            robustness_report.get("multi_start", {}).get("robust_score")
            if isinstance(robustness_report.get("multi_start"), dict)
            else None
        ),
    }
    if isinstance(experiment_result, dict):
        meta["experiment_registry"] = {
            "ok": bool(experiment_result.get("ok")),
            "experiments_jsonl": experiment_result.get("experiments_jsonl", ""),
            "best_candidates_json": experiment_result.get("best_candidates_json", ""),
            "error": experiment_result.get("error", ""),
        }
    return paths


__all__ = [
    "RUN_PROTOCOL_SCHEMA_VERSION",
    "build_compiled_plan",
    "build_research_audit",
    "build_robustness_report",
    "write_artifact_manifest",
    "write_completed_run_protocol_artifacts",
]
