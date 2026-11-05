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
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence, cast

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

GENERATED_DIR = ROOT / "strategy_library" / "generated"
DEFAULT_OUTPUT_ROOT = ROOT / "output" / "agent_strategy_runs"
SENSITIVE_KEY_PARTS = ("password", "passwd", "pwd", "secret", "token", "api_key", "apikey")
FIRST_CLASS_EVIDENCE = ("source_code", "run_metadata", "logs", "csv_artifacts", "json_artifacts")
PROTECTED_OVERRIDE_KEYS = frozenset(
    {"strategy.module", "backtest.start_time", "backtest.end_time", "panel.path", "panel.source"}
)
PROTECTED_OVERRIDE_PREFIXES = ("paths.", "mysql.", "tushare.")
DRAFT_STATIC_CHECK_PROFILE = "draft"
PROMOTION_STATIC_CHECK_PROFILE = "promotion"
SKIPPED_STATIC_CHECK_PROFILE = "skipped"


def _json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if not isinstance(value, type) and is_dataclass(value):
        return _json_safe(asdict(cast(Any, value)))
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "item") and callable(getattr(value, "item")):
        try:
            return value.item()
        except Exception:
            return str(value)
    return value


def _write_json(path: Path, payload: Mapping[str, Any]) -> Path:
    if path.name == "summary.json" and isinstance(payload, dict):
        from strategies.authoring.run_validity import attach_run_validity

        attach_run_validity(payload)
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


_TARGET_WEIGHT_EXECUTION_OVERRIDES: dict[str, Any] = {
    "portfolio.engine": "target_weight",
    "portfolio.force_close_mode": "mark_to_market",
    "portfolio.position_size_method": "equal",
    "portfolio.enable_group_diversify": False,
    "run.signal_available_at": "after_close",
    "run.exec_buy_timing": "next_open",
    "run.exec_sell_timing": "next_open",
    "run.exec_shift_t1": True,
    "run.exec_allow_intraday": False,
    "run.exec_allow_after_hours_fixed_price_sell": False,
    # Daily participation is not observable at the next official open.
    "trade_constraints.enable_volume_limit": False,
}


def target_weight_execution_overrides(*, run_mode: str, overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Merge a supported dynamic execution contract without silent conflicts."""
    mode = str(run_mode or "").strip().casefold()
    if mode not in {"curve", "assess"}:
        raise ValueError(f"target_weight run_mode must be curve or assess: {run_mode!r}")
    expected_overrides = {**_TARGET_WEIGHT_EXECUTION_OVERRIDES, "run.run_mode": mode}
    supplied = dict(overrides or {})
    conflicts = sorted(
        (key for key, expected in expected_overrides.items() if key in supplied and supplied[key] != expected),
        key=str.casefold,
    )
    if conflicts:
        raise ValueError(f"--target-weight-{mode} conflicts with --override values: {conflicts}")
    return {**expected_overrides, **supplied}


def target_weight_curve_overrides(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return target_weight_execution_overrides(run_mode="curve", overrides=overrides)


def target_weight_assess_overrides(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return target_weight_execution_overrides(run_mode="assess", overrides=overrides)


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


def _resolve_prepared_target(raw: str | Path, descriptor: object | None) -> tuple[str, Path]:
    if descriptor is None:
        return resolve_strategy_target(raw)
    from strategies.descriptor import LoadedStrategyDescriptor

    if (
        type(descriptor) is not LoadedStrategyDescriptor
        or type(descriptor.strategy).__module__ != "strategies.isolation.adapter"
    ):
        raise ValueError("prepared authoring descriptor must be owned by the isolation adapter")
    if str(raw) != descriptor.module_path or descriptor.source_path is None:
        raise ValueError("prepared candidate identity does not match authoring request")
    path = Path(descriptor.source_path).resolve()
    if path.suffix != ".py" or not path.is_file():
        raise ValueError("prepared candidate source is unavailable")
    import hashlib

    if hashlib.sha256(path.read_bytes()).hexdigest() != getattr(descriptor.strategy, "_isolated_source_sha256", None):
        raise ValueError("prepared candidate source changed after sandbox loading")
    return descriptor.module_path, path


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


def build_precheck(module: str, path: Path, *, allow_outside_generated: bool) -> dict[str, Any]:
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


def run_static_check(path: Path, *, profile: str = DRAFT_STATIC_CHECK_PROFILE) -> dict[str, Any]:
    from strategies.authoring.checks import check_strategy_path

    return check_strategy_path(path, profile=profile)


def _resolve_static_check_profile(*, skip_static_check: bool, promotion_check: bool = False) -> str:
    selected = sum(bool(value) for value in (skip_static_check, promotion_check))
    if selected > 1:
        raise ValueError("--promotion and --skip-static-check are mutually exclusive")
    if skip_static_check:
        return SKIPPED_STATIC_CHECK_PROFILE
    if promotion_check:
        return PROMOTION_STATIC_CHECK_PROFILE
    return DRAFT_STATIC_CHECK_PROFILE


def build_backtest_overrides(
    *,
    module: str,
    start_time: str,
    end_time: str,
    output_dir: Path,
    panel_source: str,
    panel_path: str,
    profile_timing: bool,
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
        "run.quiet": True,
        "run.profile_timing": bool(profile_timing),
    }
    if str(panel_path or "").strip():
        overrides["panel.path"] = str(panel_path).strip()
    if extra_overrides:
        for key, value in extra_overrides.items():
            if _is_sensitive_key(str(key)):
                raise ValueError(f"sensitive override is not allowed in agent runner: {key!r}")
            if str(key) in PROTECTED_OVERRIDE_KEYS or str(key).startswith(PROTECTED_OVERRIDE_PREFIXES):
                raise ValueError(f"identity or storage override is not allowed in agent runner: {key!r}")
            overrides[str(key)] = value
    return overrides


def _load_runtime_deps():
    from app.backtest_session_service import run_backtest_session
    from config import get_config

    return get_config, run_backtest_session


def _load_runtime_host():
    from app.runtime_service import get_runtime_host

    return get_runtime_host()


def _dynamic_execution_artifact_policy(overrides: Mapping[str, Any]) -> str | None:
    engine = str(overrides.get("portfolio.engine", "") or "").strip().casefold()
    return "full" if engine == "target_weight" else None


def _metrics_from_result(result: Any) -> dict[str, Any]:
    if result is None:
        return {}
    payload = getattr(result, "payload", None)
    from backtest.result import SinglePayload, compute_curve_metrics

    if isinstance(payload, SinglePayload):
        metrics = compute_curve_metrics(payload.frame)
        final_net_value = getattr(metrics, "final_net_value", None)
        return {
            "mode": "single",
            "cum_return": None if final_net_value is None else final_net_value - 1,
            "final_net_value": final_net_value,
            "max_drawdown": getattr(metrics, "max_drawdown", None),
            "duration_sec": getattr(result, "duration_sec", None),
        }
    payload_metrics = getattr(payload, "metrics", None)
    if payload_metrics is not None:
        request = getattr(result, "request", None)
        final_net_value = getattr(payload_metrics, "final_net_value", None)
        base_metrics = {
            "mode": getattr(request, "mode", ""),
            "final_net_value": final_net_value,
            "cum_return": (None if final_net_value is None else float(final_net_value) - 1.0),
            "max_drawdown": getattr(payload_metrics, "max_drawdown", None),
            "signal_stock_count": getattr(request, "signal_stock_count", 0),
            "duration_sec": getattr(result, "duration_sec", None),
            "actual_segment_trade_count": getattr(payload_metrics, "actual_segment_trade_count", 0),
            "actual_segment_avg_trade_return": getattr(payload_metrics, "actual_segment_avg_trade_return", 0.0),
            "actual_segment_win_rate": getattr(payload_metrics, "actual_segment_win_rate", 0.0),
            "stage_timings_sec": dict(getattr(result, "timings_sec", {}) or {}),
        }
        try:
            from tools.eswa_experiments.objectives import summarize_metrics, turnover_from_execution

            derived = summarize_metrics(
                getattr(payload, "equity_curve", None),
                base_metrics=base_metrics,
                turnover=turnover_from_execution(
                    getattr(payload, "execution", None), getattr(payload, "equity_curve", None)
                ),
            )
            for key in ("annualized_return", "sharpe", "sortino", "calmar", "turnover"):
                base_metrics[key] = derived.get(key)
        except Exception:
            for key in ("annualized_return", "sharpe", "sortino", "calmar", "turnover"):
                base_metrics[key] = None
        return base_metrics
    summary_df = getattr(payload, "summary_df", None)
    if summary_df is not None and not bool(getattr(summary_df, "empty", True)):
        request = getattr(result, "request", None)
        row = summary_df.iloc[0]

        def summary_number(name: str, default: float = 0.0) -> float:
            try:
                value = float(row.get(name, default))
            except (AttributeError, TypeError, ValueError):
                return float(default)
            return value if value == value else float(default)

        curve_metrics = None
        try:
            from backtest.result import compute_curve_metrics

            curve_metrics = compute_curve_metrics(getattr(getattr(payload, "execution", None), "equity_curve", None))
        except Exception:
            curve_metrics = None
        final_net_value = getattr(curve_metrics, "final_net_value", None) if curve_metrics is not None else None
        return {
            "mode": getattr(request, "mode", ""),
            "final_net_value": final_net_value,
            "cum_return": (None if final_net_value is None else float(final_net_value) - 1.0),
            "max_drawdown": getattr(curve_metrics, "max_drawdown", None),
            "signal_stock_count": getattr(request, "signal_stock_count", 0),
            "duration_sec": getattr(result, "duration_sec", None),
            "actual_segment_trade_count": int(summary_number("交易笔数")),
            "actual_segment_avg_trade_return": summary_number("单笔平均收益率"),
            "actual_segment_win_rate": summary_number("胜率"),
            "stage_timings_sec": dict(getattr(result, "timings_sec", {}) or {}),
            "annualized_return": None,
            "sharpe": None,
            "sortino": None,
            "calmar": None,
            "turnover": None,
        }
    final_net_value = getattr(result, "final_net_value", None)
    cum_return = None if final_net_value is None else float(final_net_value) - 1.0
    stage_timings = {}
    if callable(getattr(result, "stage_timings_or_empty", None)):
        stage_timings = result.stage_timings_or_empty()
    return {
        "mode": getattr(result, "mode", ""),
        "final_net_value": final_net_value,
        "cum_return": cum_return,
        "max_drawdown": getattr(result, "max_drawdown", None),
        "signal_stock_count": getattr(result, "signal_stock_count", 0),
        "duration_sec": getattr(result, "duration_sec", None),
        "actual_segment_trade_count": getattr(result, "actual_segment_trade_count", 0),
        "actual_segment_avg_trade_return": getattr(result, "actual_segment_avg_trade_return", 0.0),
        "actual_segment_win_rate": getattr(result, "actual_segment_win_rate", 0.0),
        "stage_timings_sec": stage_timings,
    }


def _strategy_spec_from_descriptor(descriptor: Any) -> dict[str, Any]:
    if descriptor is None:
        return {}
    try:
        spec = descriptor.spec
        risk_cfg = descriptor.risk_control
        payload = spec.to_dict() if callable(getattr(spec, "to_dict", None)) else _json_safe(spec)
        payload["risk_control"] = (
            risk_cfg.to_dict() if callable(getattr(risk_cfg, "to_dict", None)) else _json_safe(risk_cfg)
        )
        declarations = getattr(getattr(descriptor, "advanced", None), "cross_section_specs", None)
        payload["cross_section_specs"] = None if declarations is None else [item.to_dict() for item in declarations]
        return payload
    except Exception as exc:
        return {"error": str(exc)}


def _contract_check_from_descriptor(descriptor: Any, *, strict: bool) -> dict[str, Any]:
    if descriptor is None:
        return {
            "ok": False,
            "status": "fail",
            "strict": bool(strict),
            "issues": [
                {
                    "severity": "error",
                    "code": "strategy_descriptor_unavailable",
                    "message": "Strategy descriptor is unavailable; contract cannot be validated.",
                }
            ],
        }
    try:
        from strategies.api import validate_strategy_contract

        return validate_strategy_contract(descriptor.spec, strict=bool(strict))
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


def _execution_contract_from_context(ctx: Any) -> dict[str, Any]:
    """Publish effective settings resolved by the real session."""
    fields = {
        "run": (
            "run_mode",
            "signal_available_at",
            "exec_buy_timing",
            "exec_sell_timing",
            "exec_shift_t1",
            "exec_allow_intraday",
            "exec_allow_after_hours_fixed_price_sell",
        ),
        "portfolio": (
            "engine",
            "force_close_mode",
            "position_size_method",
            "enable_group_diversify",
            "max_positions",
            "max_gross_exposure",
            "max_single_position_pct",
        ),
        "backtest": ("exclude_bj", "exclude_st", "default_stock_code"),
        "transaction_cost": ("enable",),
        "trade_constraints": ("enable_volume_limit",),
        "fixed_rebalance": (
            "target_weights",
            "symbol_type",
            "rebalance_frequency",
            "normalize_weights",
            "rebalance_dates",
            "buy_price_col",
            "sell_price_col",
            "mark_price_col",
        ),
    }
    config = getattr(ctx, "cfg", None)
    return {
        f"{section}.{field}": _json_safe(getattr(owner, field))
        for section, names in fields.items()
        if (owner := getattr(config, section, None)) is not None
        for field in names
        if hasattr(owner, field)
    }


def _fixed_allocation_contract(result: Any, *, strict: bool) -> dict[str, Any]:
    """Validate the configuration decision consumed by the fixed allocation engine."""
    from backtest.result import CurvePayload, RebalanceExecutionArtifacts
    from strategies.api import validate_target_weights

    try:
        payload = result.payload
        if strict or not isinstance(payload, CurvePayload) or payload.engine_id != "fixed_rebalance":
            raise ValueError("fixed allocation requires curve; promotion requires a strategy descriptor")
        if not isinstance(payload.execution, RebalanceExecutionArtifacts):
            raise ValueError("fixed allocation execution artifacts are unavailable")
        weights = dict(payload.decision_artifacts.target_weights)
        validate_target_weights(weights, construction={"mode": "fixed_weight", "normalize_weights": False})
        if weights != dict(payload.execution.diagnostics["target_weights"]):
            raise ValueError("fixed allocation decision and execution weights differ")
        return {
            "ok": True,
            "status": "pass",
            "strict": False,
            "source": "config.fixed_rebalance",
            "target_weights": weights,
            "issues": [],
        }
    except Exception as exc:
        return {
            "ok": False,
            "status": "fail",
            "strict": strict,
            "issues": [{"severity": "error", "code": "fixed_allocation_contract_invalid", "message": str(exc)}],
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


def _iteration_diagnostics_from_result(
    result: Any, metrics: dict[str, Any], strategy_spec: dict[str, Any]
) -> dict[str, Any]:
    from core.iteration_diagnostics import build_iteration_diagnostics

    return build_iteration_diagnostics(
        metrics=metrics,
        strategy_spec=strategy_spec,
        run_diagnostics=getattr(getattr(result, "diagnostics", None), "values", None),
    )


def _compact_issues(raw_issues: Any, *, max_items: int = 50) -> list[dict[str, Any]]:
    if not isinstance(raw_issues, list):
        return []
    compact: list[dict[str, Any]] = []
    for issue in raw_issues[:max_items]:
        if not isinstance(issue, dict):
            continue
        item = {
            key: issue.get(key) for key in ("severity", "code", "message", "phase", "source", "path") if key in issue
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

    raw_artifacts = meta.get("artifacts")
    artifacts = raw_artifacts if isinstance(raw_artifacts, dict) else {}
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

    raw_experiment_registry = meta.get("experiment_registry")
    experiment_registry = raw_experiment_registry if isinstance(raw_experiment_registry, dict) else {}
    return {
        "universe": universe if isinstance(universe, dict) else {},
        "audit": _compact_audit(audit_source if isinstance(audit_source, Mapping) else None),
        "robustness": _compact_robustness(robustness_source if isinstance(robustness_source, Mapping) else None),
        "artifacts": dict(artifacts),
        "experiment_registry": dict(experiment_registry),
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
    return isinstance(issues, list) and any(
        str(item.get("severity") or "").casefold() == "error" for item in issues if isinstance(item, dict)
    )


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
        "promotion_profile_scope": "promotion_or_release",
    }
    return out


def _failure_iteration_suggestion(*, status: str, reason: str) -> dict[str, Any]:
    suggested_next_action = "fix_request"
    if status in {
        "backtest_failed",
        "compile_failed",
        "framework_import_failed",
        "import_failed",
        "loader_failed",
        "runtime_exception",
        "static_check_failed",
        "failed",
    }:
        suggested_next_action = "fix_strategy_and_retry"
    elif status in {"promotion_check_failed", "promotion_contract_failed"}:
        suggested_next_action = "complete_promotion_requirements"
    elif status == "security_check_failed":
        suggested_next_action = "remove_unsafe_source_constructs"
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
        checks.append({"name": name, "actual": actual, "operator": op, "threshold": threshold, "passed": bool(passed)})

    if min_return is not None:
        actual = metrics.get("cum_return")
        _add("cum_return", actual, ">=", min_return, actual is not None and float(actual) >= float(min_return))
    if max_drawdown is not None:
        actual = metrics.get("max_drawdown")
        _add("max_drawdown", actual, "<=", max_drawdown, actual is not None and float(actual) <= float(max_drawdown))
    if min_win_rate is not None:
        actual = metrics.get("actual_segment_win_rate")
        _add(
            "actual_segment_win_rate",
            actual,
            ">=",
            min_win_rate,
            actual is not None and float(actual) >= float(min_win_rate),
        )
    if min_slots is not None:
        min_j, min_i = min_slots
        actual_j = strategy_spec.get("portfolio_num_j")
        actual_i = strategy_spec.get("portfolio_num_i")
        passed = actual_j is not None and actual_i is not None and int(actual_j) >= min_j and int(actual_i) >= min_i
        _add(
            "portfolio_slots",
            {"portfolio_num_j": actual_j, "portfolio_num_i": actual_i},
            ">=",
            {"portfolio_num_j": min_j, "portfolio_num_i": min_i},
            passed,
        )

    requested = {
        "min_return": min_return,
        "max_drawdown": max_drawdown,
        "min_win_rate": min_win_rate,
        "min_slots": None if min_slots is None else {"portfolio_num_j": min_slots[0], "portfolio_num_i": min_slots[1]},
    }
    requested = {key: value for key, value in requested.items() if value is not None}
    unmet = [item["name"] for item in checks if not item["passed"]]
    return {"requested": requested, "checks": checks, "passed": None if not checks else not unmet, "unmet": unmet}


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
    failure_stage: str = "",
    error_type: str = "",
    stages: Mapping[str, Any] | None = None,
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
        "failure_stage": str(failure_stage or status),
        "failure_code": str(status),
        "error_type": str(error_type or ""),
        "stages": dict(stages or {}),
        "promotion_ready": False,
    }
    payload.update(_with_advisory_suggestion_fields(_failure_iteration_suggestion(status=status, reason=reason)))
    return payload


def _initial_stage_status() -> dict[str, dict[str, Any]]:
    return {
        "precheck": {"status": "not_run"},
        "security": {"status": "not_run"},
        "compile": {"status": "not_run"},
        "static_diagnostics": {"status": "not_run", "blocking": False},
        "framework": {"status": "not_run"},
    }


def _finish_failure(*, output_dir: Path, stages: Mapping[str, Any], **kwargs: Any) -> dict[str, Any]:
    payload = _failure_payload(output_dir=output_dir, stages=stages, **kwargs)
    _write_json(output_dir / "execution_stages.json", stages)
    _write_json(output_dir / "summary.json", payload)
    return payload


def _runtime_failure_details(meta: Mapping[str, Any] | None, *, fallback: Exception | None = None) -> dict[str, str]:
    extra = meta.get("extra") if isinstance(meta, Mapping) else None
    reason = str(extra.get("reason") or "") if isinstance(extra, Mapping) else ""
    prefix = reason.partition(":")[0].strip().casefold()
    if prefix == "load_strategy.import":
        status, stage = "import_failed", "import"
    elif prefix in {"load_strategy.loader", "load_strategy"}:
        status, stage = "loader_failed", "loader"
    elif prefix == "config_validation":
        status, stage = "config_failed", "config"
    elif prefix == "run_backtest":
        status, stage = "backtest_failed", "backtest"
    else:
        status, stage = "runtime_exception", "framework"
    if not reason and fallback is not None:
        reason = str(fallback)
    return {
        "status": status,
        "stage": stage,
        "reason": reason or "backtest session failed",
        "error_type": "" if fallback is None else type(fallback).__name__,
    }


def _latest_runtime_meta(output_dir: Path) -> dict[str, Any]:
    run_meta_dir = output_dir / "runtime" / "run_meta"
    if not run_meta_dir.is_dir():
        return {}
    candidates = sorted(
        (path for path in run_meta_dir.glob("*.json") if path.is_file()), key=lambda path: str(path).casefold()
    )
    return _read_json_file(candidates[-1]) if candidates else {}


def _run_agent_strategy_backtest_once(
    *,
    module_or_path: str,
    start_time: str,
    end_time: str,
    output_dir: Path | None = None,
    panel_source: str = "parquet",
    panel_path: str = "",
    profile_timing: bool = False,
    panel_debug_stock: str = "",
    allow_outside_generated: bool = False,
    skip_static_check: bool = False,
    promotion_check: bool = False,
    extra_overrides: Mapping[str, Any] | None = None,
    min_return: float | None = None,
    max_drawdown: float | None = None,
    min_win_rate: float | None = None,
    min_slots: tuple[int, int] | None = None,
    stock_code_list: Sequence[str] | None = None,
    prepared_strategy_descriptor: object | None = None,
) -> dict[str, Any]:
    import re

    panel_debug_stock = str(panel_debug_stock or "").strip().upper()
    if panel_debug_stock:
        if not re.fullmatch(r"\d{6}\.(SH|SZ)", panel_debug_stock):
            raise ValueError("panel_debug_stock requires a six-digit .SH/.SZ stock code")
        extra_overrides = dict(extra_overrides or {})
        if (
            extra_overrides.get("run.run_mode", "curve") == "single"
            or extra_overrides.get("portfolio.engine") == "fixed_rebalance"
        ):
            raise ValueError("panel_debug_stock requires a panel strategy in curve/assess mode")
        extra_overrides["run.panel_debug_stock"] = panel_debug_stock
    module, path = _resolve_prepared_target(module_or_path, prepared_strategy_descriptor)
    static_check_profile = _resolve_static_check_profile(
        skip_static_check=bool(skip_static_check), promotion_check=bool(promotion_check)
    )
    out_dir = Path(output_dir) if output_dir is not None else default_output_dir(module)
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    stages = _initial_stage_status()

    request_payload = {
        "module": module,
        "path": str(path),
        "start_time": str(start_time),
        "end_time": str(end_time),
        "panel_source": str(panel_source),
        "panel_path": str(panel_path or ""),
        "stock_code_list": list(stock_code_list or ()),
        "profile_timing": bool(profile_timing),
        "panel_debug_stock": panel_debug_stock,
        "allow_outside_generated": bool(allow_outside_generated),
        "skip_static_check": bool(skip_static_check),
        "promotion_check": static_check_profile == PROMOTION_STATIC_CHECK_PROFILE,
        "static_check_profile": static_check_profile,
        "objective": {
            "min_return": min_return,
            "max_drawdown": max_drawdown,
            "min_win_rate": min_win_rate,
            "min_slots": None
            if min_slots is None
            else {"portfolio_num_j": min_slots[0], "portfolio_num_i": min_slots[1]},
        },
    }
    _write_json(out_dir / "request.json", request_payload)

    precheck = build_precheck(
        module, path, allow_outside_generated=allow_outside_generated or prepared_strategy_descriptor is not None
    )
    stages["precheck"] = {"status": "pass" if precheck["ok"] else "fail"}
    _write_json(out_dir / "precheck.json", precheck)
    if not precheck["ok"]:
        reason = "; ".join(item["message"] for item in precheck["issues"]) or "precheck failed"
        static_check: dict[str, Any] = {
            "ok": False,
            "blocking_ok": False,
            "diagnostics_ok": None,
            "profile": static_check_profile,
            "strict_authoring": static_check_profile == PROMOTION_STATIC_CHECK_PROFILE,
            "skipped": False,
            "status": "not_run",
            "reports": [],
            "compile": {"ok": None, "status": "not_run"},
            "security": {"ok": None, "status": "not_run"},
            "blocking_issues": [],
            "promotion_ready": False,
        }
        _write_json(out_dir / "static_check.json", static_check)
        return _finish_failure(
            status="precheck_failed",
            reason=reason,
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            static_check=static_check,
            request=request_payload,
            failure_stage="precheck",
            stages=stages,
        )

    static_check = run_static_check(path, profile=static_check_profile)
    security_check = static_check.get("security") or {}
    compile_check = static_check.get("compile") or {}
    stages["security"] = dict(security_check)
    stages["compile"] = dict(compile_check)
    stages["static_diagnostics"] = {
        "status": (
            "skipped"
            if static_check.get("skipped")
            else "pass"
            if static_check.get("diagnostics_ok")
            else "diagnostic_fail"
        ),
        "blocking": bool(static_check.get("static_diagnostics_blocking")),
    }
    _write_json(out_dir / "static_check.json", static_check)
    if security_check.get("ok") is False:
        return _finish_failure(
            status="security_check_failed",
            reason=str(security_check.get("error") or "strategy source security failed"),
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            static_check=static_check,
            request=request_payload,
            failure_stage="security",
            error_type=str(security_check.get("error_type") or ""),
            stages=stages,
        )
    if compile_check.get("ok") is False:
        return _finish_failure(
            status="compile_failed",
            reason=str(compile_check.get("error") or "strategy source did not compile"),
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            static_check=static_check,
            request=request_payload,
            failure_stage="compile",
            error_type=str(compile_check.get("error_type") or ""),
            stages=stages,
        )
    if not static_check.get("ok"):
        status = (
            "promotion_check_failed"
            if static_check_profile == PROMOTION_STATIC_CHECK_PROFILE
            else "static_check_failed"
        )
        return _finish_failure(
            status=status,
            reason=f"strategy {static_check_profile} check failed",
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            static_check=static_check,
            request=request_payload,
            failure_stage="promotion_check" if status == "promotion_check_failed" else "static_check",
            stages=stages,
        )

    try:
        overrides = build_backtest_overrides(
            module=module,
            start_time=start_time,
            end_time=end_time,
            output_dir=out_dir,
            panel_source=panel_source,
            panel_path=panel_path,
            profile_timing=profile_timing,
            extra_overrides=extra_overrides,
        )
    except Exception as exc:
        stages["framework"] = {"status": "not_run", "reason": "override_failed"}
        return _finish_failure(
            status="override_failed",
            reason=str(exc),
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            static_check=static_check,
            request=request_payload,
            failure_stage="config_override",
            error_type=type(exc).__name__,
            stages=stages,
        )
    _write_json(out_dir / "overrides.json", overrides)

    try:
        get_config, run_backtest_session = _load_runtime_deps()
    except Exception as exc:
        stages["framework"] = {"status": "fail", "failure_stage": "framework_import"}
        payload = _finish_failure(
            status="framework_import_failed",
            reason=str(exc),
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            static_check=static_check,
            request=request_payload,
            failure_stage="framework_import",
            error_type=type(exc).__name__,
            stages=stages,
        )
        payload["overrides"] = overrides
        _write_json(out_dir / "summary.json", payload)
        return payload

    try:
        from app.runtime_request import SessionRequest
        from config import apply_config_overrides

        cfg = apply_config_overrides(get_config(reload=True), overrides)
        request = SessionRequest.from_config(
            cfg,
            stock_code_list=stock_code_list,
            descriptor=prepared_strategy_descriptor,
            artifact_policy=_dynamic_execution_artifact_policy(overrides) or "none",
        )
        outcome = run_backtest_session(
            request, raw_print=lambda *args, **kwargs: None, print_summary=False, runtime_host=_load_runtime_host()
        )
    except Exception as exc:
        failure = _runtime_failure_details(_latest_runtime_meta(out_dir), fallback=exc)
        stages["framework"] = {
            "status": "fail",
            "failure_stage": failure["stage"],
            "error_type": failure["error_type"],
            "error": failure["reason"],
        }
        payload = _finish_failure(
            status=failure["status"],
            reason=failure["reason"],
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            static_check=static_check,
            request=request_payload,
            failure_stage=failure["stage"],
            error_type=failure["error_type"],
            stages=stages,
        )
        payload["overrides"] = overrides
        _write_json(out_dir / "summary.json", payload)
        return payload

    result = getattr(outcome, "result", None)
    ctx = getattr(outcome, "ctx", None)
    descriptor = getattr(ctx, "strategy_descriptor", None)
    metrics = _metrics_from_result(result)
    strategy_spec = _strategy_spec_from_descriptor(descriptor)
    iteration_diagnostics = _iteration_diagnostics_from_result(result, metrics, strategy_spec)
    promotion_mode = static_check_profile == PROMOTION_STATIC_CHECK_PROFILE
    contract_check = _contract_check_from_descriptor(descriptor, strict=bool(promotion_mode))
    execution_contract = _execution_contract_from_context(ctx)
    if execution_contract.get("portfolio.engine") == "fixed_rebalance":
        contract_check = _fixed_allocation_contract(result, strict=bool(promotion_mode))
    runtime_meta = _runtime_meta_from_ctx(ctx)
    runtime_protocol = _runtime_protocol_from_meta(runtime_meta)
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
    if not ok:
        failure = _runtime_failure_details(runtime_meta)
        stages["framework"] = {"status": "fail", "failure_stage": failure["stage"], "error": failure["reason"]}
        payload = _finish_failure(
            status=failure["status"],
            reason=failure["reason"],
            module=module,
            path=path,
            output_dir=out_dir,
            precheck=precheck,
            static_check=static_check,
            request=request_payload,
            failure_stage=failure["stage"],
            stages=stages,
        )
        payload.update(
            {
                "run_id": "" if ctx is None else str(getattr(ctx, "run_id", "")),
                "log_path": "" if ctx is None else str(getattr(ctx, "tag_log_path", "")),
                "run_meta_dir": "" if ctx is None else str(getattr(ctx, "run_meta_dir", "")),
                "overrides": overrides,
                "metrics": metrics,
                "strategy_spec": strategy_spec,
                "contract_check": contract_check,
                "objective": objective,
            }
        )
        _write_json(out_dir / "summary.json", payload)
        return payload

    stages["framework"] = {"status": "pass"}
    promotion_contract_failed = bool(promotion_mode and contract_check.get("ok") is False)
    if promotion_mode:
        stages["promotion_contract"] = {"status": "fail" if promotion_contract_failed else "pass"}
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
        "ok": not promotion_contract_failed,
        "status": "promotion_contract_failed" if promotion_contract_failed else "completed",
        "reason": ("runtime strategy contract failed promotion checks" if promotion_contract_failed else ""),
        "failure_stage": "promotion_contract" if promotion_contract_failed else "",
        "failure_code": "promotion_contract_failed" if promotion_contract_failed else "",
        "error_type": "",
        "module": module,
        "path": str(path),
        "output_dir": str(out_dir),
        "run_id": "" if ctx is None else str(getattr(ctx, "run_id", "")),
        "log_path": "" if ctx is None else str(getattr(ctx, "tag_log_path", "")),
        "run_meta_dir": "" if ctx is None else str(getattr(ctx, "run_meta_dir", "")),
        "precheck": precheck,
        "static_check": static_check,
        "metrics": metrics,
        "strategy_spec": strategy_spec,
        "contract_check": contract_check,
        "execution_contract": execution_contract,
        "diagnostics_summary": iteration_diagnostics,
        "portfolio_construction": _json_safe(descriptor.advanced.portfolio_construction.to_dict())
        if descriptor is not None and hasattr(descriptor, "advanced")
        else {},
        "universe": runtime_protocol.get("universe", {}),
        "audit": runtime_protocol.get("audit", {}),
        "robustness": runtime_protocol.get("robustness", {}),
        "artifacts": runtime_protocol.get("artifacts", {}),
        "compiled_plan": runtime_protocol.get("compiled_plan", {}),
        "experiment_registry": runtime_protocol.get("experiment_registry", {}),
        "objective": objective,
        "request": request_payload,
        "stages": stages,
        "promotion_ready": bool(
            promotion_mode
            and not promotion_contract_failed
            and contract_check.get("ok") is not False
            and static_check.get("promotion_ready")
            and suggestion_payload.get("promotable")
        ),
    }
    from backtest.reporting.panel_debug import write_panel_debug

    payload["panel_debug"] = write_panel_debug(result, panel_debug_stock, out_dir)
    cross_section_specs = getattr(getattr(descriptor, "advanced", None), "cross_section_specs", None)
    payload["cross_section_specs"] = (
        None if cross_section_specs is None else [item.to_dict() for item in cross_section_specs]
    )
    payload.update(suggestion_payload)
    if ctx is not None and descriptor is not None:
        from app.authoring_inputs import inspect_task_inputs

        universe = getattr(ctx, "universe_resolution", None)
        payload["data_inventory"] = inspect_task_inputs(
            cfg=cfg,
            request={**request_payload, "run_mode": execution_contract.get("run.run_mode", "curve")},
            stock_codes=getattr(universe, "stock_code_list", stock_code_list),
            price_columns=getattr(descriptor.spec, "price_columns", ()),
        )
    _write_json(out_dir / "execution_stages.json", stages)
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
    profile_timing: bool = False,
    panel_debug_stock: str = "",
    allow_outside_generated: bool = False,
    skip_static_check: bool = False,
    promotion_check: bool = False,
    extra_overrides: Mapping[str, Any] | None = None,
    min_return: float | None = None,
    max_drawdown: float | None = None,
    min_win_rate: float | None = None,
    min_slots: tuple[int, int] | None = None,
    stock_code_list: Sequence[str] | None = None,
    campaign_id: str = "",
    candidate_id: str = "",
    campaign_db: str | Path | None = None,
    prepared_strategy_descriptor: object | None = None,
) -> dict[str, Any]:
    static_check_profile = _resolve_static_check_profile(
        skip_static_check=bool(skip_static_check), promotion_check=bool(promotion_check)
    )
    campaign_id = str(campaign_id or "").strip()
    candidate_id = str(candidate_id or "").strip()
    db_path = Path(campaign_db or "output/codex_campaigns/campaigns.sqlite3")
    if not db_path.is_absolute():
        db_path = ROOT / db_path
    module, path = _resolve_prepared_target(module_or_path, prepared_strategy_descriptor)
    effective_output_dir = (Path(output_dir) if output_dir is not None else default_output_dir(module)).resolve()

    def _campaign_precheck_failure(reason: str) -> dict[str, Any]:
        effective_output_dir.mkdir(parents=True, exist_ok=True)
        stages = _initial_stage_status()
        stages["precheck"] = {"status": "fail", "failure_stage": "campaign"}
        static_check: dict[str, Any] = {
            "ok": False,
            "blocking_ok": False,
            "diagnostics_ok": None,
            "profile": static_check_profile,
            "strict_authoring": static_check_profile == PROMOTION_STATIC_CHECK_PROFILE,
            "skipped": False,
            "status": "not_run",
            "reports": [],
            "compile": {"ok": None, "status": "not_run"},
            "security": {"ok": None, "status": "not_run"},
            "blocking_issues": [],
            "promotion_ready": False,
        }
        request = {
            "module": module,
            "path": str(path),
            "campaign_id": campaign_id,
            "candidate_id": candidate_id,
            "static_check_profile": static_check_profile,
        }
        _write_json(effective_output_dir / "static_check.json", static_check)
        _write_json(effective_output_dir / "request.json", request)
        return _finish_failure(
            status="campaign_precheck_failed",
            reason=reason,
            module=module,
            path=path,
            output_dir=effective_output_dir,
            static_check=static_check,
            request=request,
            failure_stage="campaign",
            stages=stages,
        )

    source_hash = ""
    if path.is_file():
        from core.research_identity import sha256_file

        source_hash = sha256_file(path)
    if campaign_id:
        if not candidate_id:
            return _campaign_precheck_failure("candidate_id is required when campaign_id is set")
        if not source_hash:
            return _campaign_precheck_failure("candidate source must exist before campaign registration")
        try:
            from core.research_campaign import register_candidate

            register_candidate(
                db_path, campaign_id=campaign_id, candidate_id=candidate_id, source_sha256=source_hash, module=module
            )
        except Exception as exc:
            return _campaign_precheck_failure(str(exc))

    payload = _run_agent_strategy_backtest_once(
        module_or_path=module_or_path,
        start_time=start_time,
        end_time=end_time,
        output_dir=effective_output_dir,
        panel_source=panel_source,
        panel_path=panel_path,
        profile_timing=profile_timing,
        panel_debug_stock=panel_debug_stock,
        allow_outside_generated=allow_outside_generated,
        skip_static_check=skip_static_check,
        promotion_check=promotion_check,
        extra_overrides=extra_overrides,
        min_return=min_return,
        max_drawdown=max_drawdown,
        min_win_rate=min_win_rate,
        min_slots=min_slots,
        stock_code_list=stock_code_list,
        prepared_strategy_descriptor=prepared_strategy_descriptor,
    )
    payload["identity"] = {"strategy_source_sha256": source_hash, "strategy_module": module}
    payload["research_governance"] = {
        "role": "discovery",
        "campaign_id": campaign_id,
        "candidate_id": candidate_id,
        "campaign_db": str(db_path) if campaign_id else "",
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
            },
        )
    out_dir = str(payload.get("output_dir") or "").strip()
    if out_dir:
        _write_json(Path(out_dir) / "summary.json", payload)
    return payload


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run one strategy through draft diagnostics and the V1 backtest chain; "
            "use --promotion for strict promotion preflight."
        ),
        allow_abbrev=False,
    )
    parser.add_argument("--module", required=True, help="Strategy module or repo-relative .py path.")
    parser.add_argument("--start-time", required=True, help="Backtest start date, YYYYMMDD.")
    parser.add_argument("--end-time", required=True, help="Backtest end date, YYYYMMDD.")
    parser.add_argument(
        "--output-dir", default="", help="Artifact directory; defaults under output/agent_strategy_runs/."
    )
    parser.add_argument("--panel-source", default="parquet", choices=["parquet"])
    parser.add_argument("--panel-path", default="", help="Optional panel.path override.")
    parser.add_argument(
        "--panel-debug-stock",
        default="",
        help="Inspect one stock after full-panel computation; never narrows the universe.",
    )
    parser.add_argument("--profile-timing", action="store_true", help="Enable stage timing in run config.")
    target_weight_mode = parser.add_mutually_exclusive_group()
    target_weight_mode.add_argument(
        "--target-weight-curve",
        action="store_true",
        help=(
            "Use the supported target_weight curve execution contract: after-close decisions, "
            "next-open buy/sell, T+1, mark-to-market, and no daily-volume participation limit."
        ),
    )
    target_weight_mode.add_argument(
        "--target-weight-assess",
        action="store_true",
        help=(
            "Use the supported target_weight assess contract with the same after-close, "
            "next-open, T+1 execution and actual-ledger assessment."
        ),
    )
    parser.add_argument("--allow-outside-generated", action="store_true", help="Allow non-generated strategy paths.")
    static_profile = parser.add_mutually_exclusive_group()
    static_profile.add_argument(
        "--promotion",
        action="store_true",
        help="Enforce promotion authoring and research-contract checks before the backtest.",
    )
    static_profile.add_argument(
        "--skip-static-check",
        action="store_true",
        help="Skip AST diagnostics only; compile and source-security checks still run.",
    )
    parser.add_argument(
        "--override", action="append", default=[], help="Extra config override key=value. Sensitive keys are rejected."
    )
    parser.add_argument(
        "--min-return", type=float, default=None, help="Optional minimum cumulative return, e.g. 4.0 for +400%%."
    )
    parser.add_argument("--max-drawdown", type=float, default=None, help="Optional maximum drawdown, e.g. 0.35.")
    parser.add_argument(
        "--min-win-rate", type=float, default=None, help="Optional minimum actual segment win rate, e.g. 0.55."
    )
    parser.add_argument("--min-slots", default="", help="Optional minimum portfolio slots as JxI, e.g. 2x2.")
    parser.add_argument("--campaign-id", default="", help="Pre-registered Codex search campaign id.")
    parser.add_argument("--candidate-id", default="", help="Candidate id, immutable within the campaign.")
    parser.add_argument("--campaign-db", default="", help="Optional campaign SQLite path.")
    parser.add_argument("--json-out", default="", help="Optional copy of summary JSON.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = None
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
        extra_overrides = parse_override_items(list(args.override or []))
        if bool(args.target_weight_curve):
            extra_overrides = target_weight_curve_overrides(extra_overrides)
        elif bool(args.target_weight_assess):
            extra_overrides = target_weight_assess_overrides(extra_overrides)
        min_slots = parse_min_slots(args.min_slots)
        output_dir = Path(args.output_dir) if str(args.output_dir or "").strip() else None
        payload = run_agent_strategy_backtest(
            module_or_path=args.module,
            start_time=args.start_time,
            end_time=args.end_time,
            output_dir=output_dir,
            panel_source=args.panel_source,
            panel_path=args.panel_path,
            profile_timing=bool(args.profile_timing),
            panel_debug_stock=args.panel_debug_stock,
            allow_outside_generated=bool(args.allow_outside_generated),
            skip_static_check=bool(args.skip_static_check),
            promotion_check=bool(args.promotion),
            extra_overrides=extra_overrides,
            min_return=args.min_return,
            max_drawdown=args.max_drawdown,
            min_win_rate=args.min_win_rate,
            min_slots=min_slots,
            campaign_id=str(args.campaign_id or "").strip(),
            candidate_id=str(args.candidate_id or "").strip(),
            campaign_db=(Path(args.campaign_db) if str(args.campaign_db).strip() else None),
        )
    except Exception as exc:
        payload = {"ok": False, "status": "argument_failed", "reason": str(exc)}
        payload.update(
            _with_advisory_suggestion_fields(_failure_iteration_suggestion(status="argument_failed", reason=str(exc)))
        )
    if args is not None and str(getattr(args, "json_out", "") or "").strip():
        _write_json(Path(args.json_out), payload)
    print(json.dumps(_json_safe(payload), ensure_ascii=True, sort_keys=True))
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
