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
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

GENERATED_DIR = ROOT / "strategy_library" / "generated"
DEFAULT_OUTPUT_ROOT = ROOT / "output" / "agent_strategy_runs"
SENSITIVE_KEY_PARTS = ("password", "passwd", "pwd", "secret", "token", "api_key", "apikey")


def _json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if is_dataclass(value):
        return _json_safe(asdict(value))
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
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return DEFAULT_OUTPUT_ROOT / f"{_module_slug(module)}_{timestamp}"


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

    return check_strategy_files([path])


def _coerce_n_jobs(raw: str) -> int:
    text = str(raw or "auto").strip().casefold()
    if text == "auto":
        return max(1, os.cpu_count() or 1)
    value = int(text)
    if value < 1:
        raise ValueError("--n-jobs must be >= 1 or auto")
    return value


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
    if extra_overrides:
        for key, value in extra_overrides.items():
            if _is_sensitive_key(str(key)):
                raise ValueError(f"sensitive override is not allowed in agent runner: {key!r}")
            overrides[str(key)] = value
    return overrides


def _load_runtime_deps():
    from app.backtest_session_service import run_backtest_session_with_overrides
    from config import get_config

    return get_config, run_backtest_session_with_overrides


def _metrics_from_result(result: Any) -> dict[str, Any]:
    if result is None:
        return {}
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
    return {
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
    allow_outside_generated: bool = False,
    skip_static_check: bool = False,
    extra_overrides: Mapping[str, Any] | None = None,
    min_return: float | None = None,
    max_drawdown: float | None = None,
    min_win_rate: float | None = None,
    min_slots: tuple[int, int] | None = None,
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
        "allow_outside_generated": bool(allow_outside_generated),
        "skip_static_check": bool(skip_static_check),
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
    _write_json(out_dir / "objective.json", objective)

    ok = result is not None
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
        "precheck": precheck,
        "static_check": static_check,
        "metrics": metrics,
        "strategy_spec": strategy_spec,
        "objective": objective,
        "request": request_payload,
    }
    _write_json(out_dir / "summary.json", payload)
    return payload


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run one generated strategy through static checks and the V1 backtest chain.",
    )
    parser.add_argument("--module", required=True, help="Strategy module or repo-relative .py path.")
    parser.add_argument("--start-time", required=True, help="Backtest start date, YYYYMMDD.")
    parser.add_argument("--end-time", required=True, help="Backtest end date, YYYYMMDD.")
    parser.add_argument("--output-dir", default="", help="Artifact directory; defaults under output/agent_strategy_runs/.")
    parser.add_argument("--panel-source", default="parquet", choices=["off", "summary_table", "parquet", "auto"])
    parser.add_argument("--panel-path", default="", help="Optional panel.path override.")
    parser.add_argument("--n-jobs", default="auto", help="Worker count or auto.")
    parser.add_argument("--profile-timing", action="store_true", help="Enable stage timing in run config.")
    parser.add_argument("--allow-outside-generated", action="store_true", help="Allow non-generated strategy paths.")
    parser.add_argument("--skip-static-check", action="store_true", help="Skip strategy_static_check; intended only for debugging.")
    parser.add_argument("--override", action="append", default=[], help="Extra config override key=value. Sensitive keys are rejected.")
    parser.add_argument("--min-return", type=float, default=None, help="Optional minimum cumulative return, e.g. 4.0 for +400%%.")
    parser.add_argument("--max-drawdown", type=float, default=None, help="Optional maximum drawdown, e.g. 0.35.")
    parser.add_argument("--min-win-rate", type=float, default=None, help="Optional minimum actual segment win rate, e.g. 0.55.")
    parser.add_argument("--min-slots", default="", help="Optional minimum portfolio slots as JxI, e.g. 2x2.")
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
        payload = run_agent_strategy_backtest(
            module_or_path=args.module,
            start_time=args.start_time,
            end_time=args.end_time,
            output_dir=output_dir,
            panel_source=args.panel_source,
            panel_path=args.panel_path,
            n_jobs=args.n_jobs,
            profile_timing=bool(args.profile_timing),
            allow_outside_generated=bool(args.allow_outside_generated),
            skip_static_check=bool(args.skip_static_check),
            extra_overrides=extra_overrides,
            min_return=args.min_return,
            max_drawdown=args.max_drawdown,
            min_win_rate=args.min_win_rate,
            min_slots=min_slots,
        )
    except Exception as exc:
        payload = {
            "ok": False,
            "status": "argument_failed",
            "reason": str(exc),
        }
    if args is not None and str(getattr(args, "json_out", "") or "").strip():
        _write_json(Path(args.json_out), payload)
    print(json.dumps(_json_safe(payload), ensure_ascii=True, sort_keys=True))
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
