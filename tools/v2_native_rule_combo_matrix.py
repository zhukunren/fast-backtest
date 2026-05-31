"""Run V2-native signal strategy against multiple RuleProfile templates."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.v2_acceptance_support import (  # noqa: E402
    iso_now,
    parse_engines,
    parse_windows,
    write_json,
)
from tools.v2_real_acceptance_matrix import (  # noqa: E402
    matrix_exit_code,
    run_matrix as run_real_matrix,
)


DEFAULT_STRATEGY = "strategies.templates.v2_panel_strategy_template"
DEFAULT_RULE_MODULES = (
    "strategies.templates.v2_rule_topn_equal_weight_template",
    "strategies.templates.v2_rule_score_weighted_topn_template",
    "strategies.templates.v2_rule_sequential_entry_template",
    "strategies.templates.v2_rule_grid_rebalance_template",
    "strategies.templates.v2_rule_pyramid_add_template",
    "strategies.templates.v2_rule_rebalance_to_target_template",
    "strategies.templates.v2_rule_risk_overlay_reduce_template",
)
DEFAULT_WINDOWS = (("20250401", "20250430"),)
DEFAULT_OUTPUT_DIR = ROOT / "output" / "tools" / "v2_native_rule_combo_matrix"
DEFAULT_JSON_OUT = DEFAULT_OUTPUT_DIR / "matrix.json"


def run_combo_matrix(
    *,
    strategy: str = DEFAULT_STRATEGY,
    rule_modules: tuple[str, ...] = DEFAULT_RULE_MODULES,
    windows: tuple[tuple[str, str], ...] = DEFAULT_WINDOWS,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    engines: tuple[str, ...] = ("v2",),
    verbose: bool = False,
) -> dict[str, Any]:
    output_dir = Path(output_dir)
    rule_results: list[dict[str, Any]] = []
    for rule_module in rule_modules:
        rule_output_dir = output_dir / _safe_name(rule_module)
        payload = run_real_matrix(
            strategy=strategy,
            windows=windows,
            engines=engines,
            output_dir=rule_output_dir,
            verbose=verbose,
            net_value_tolerance=1e-6,
            max_drawdown_tolerance=1e-6,
            trade_count_tolerance=0.0,
            v2_rule_module=rule_module,
        )
        rule_results.append(
            {
                "rule_module": rule_module,
                "output_dir": str(rule_output_dir),
                "summary": payload["summary"],
                "cases": [_case_summary(case) for case in payload["cases"]],
                "payload": payload,
            }
        )

    summary = _summarize_rule_results(rule_results)
    return {
        "artifact_type": "v2_native_rule_combo_matrix",
        "schema_version": 1,
        "generated_at": iso_now(),
        "strategy": strategy,
        "engines": list(engines),
        "windows": [{"start_time": start, "end_time": end} for start, end in windows],
        "rule_modules": list(rule_modules),
        "summary": summary,
        "rules": rule_results,
    }


def matrix_exit_code_for_combo(summary: Mapping[str, Any]) -> int:
    return 0 if int(summary.get("failed_rule_count", 0)) == 0 else 1


def _case_summary(case: Mapping[str, Any]) -> dict[str, Any]:
    runs = case.get("runs", {})
    v2 = runs.get("v2", {}) if isinstance(runs, Mapping) else {}
    stage = v2.get("stage_diagnostics", {}) if isinstance(v2, Mapping) else {}
    timing = stage.get("stage_timings_sec", {}) if isinstance(stage, Mapping) else {}
    audit = stage.get("compiled_rule_audit_manifest", {}) if isinstance(stage, Mapping) else {}
    portfolio = audit.get("portfolio_policy", {}) if isinstance(audit, Mapping) else {}
    comparison = case.get("comparison", {})
    return {
        "case_id": case.get("case_id", ""),
        "start_time": case.get("start_time", ""),
        "end_time": case.get("end_time", ""),
        "classification": comparison.get("classification", "") if isinstance(comparison, Mapping) else "",
        "v2_status": v2.get("status", "") if isinstance(v2, Mapping) else "",
        "portfolio_policy": portfolio.get("policy", "") if isinstance(portfolio, Mapping) else "",
        "intent_count": _int(stage.get("intent_count", 0)) if isinstance(stage, Mapping) else 0,
        "order_count": _int(stage.get("order_count", 0)) if isinstance(stage, Mapping) else 0,
        "fill_count": _int(stage.get("fill_count", 0)) if isinstance(stage, Mapping) else 0,
        "rejection_count": _int(stage.get("rejection_count", 0)) if isinstance(stage, Mapping) else 0,
        "v2_native_total_sec": _float(timing.get("v2_native_total_sec", 0.0)) if isinstance(timing, Mapping) else 0.0,
        "v2_native_run_engine_sec": _float(timing.get("v2_native_run_engine_sec", 0.0))
        if isinstance(timing, Mapping)
        else 0.0,
        "price_frame_source": stage.get("v2_native_price_frame_source", "") if isinstance(stage, Mapping) else "",
        "price_frame_loaded_count": _int(stage.get("v2_native_price_frame_loaded_count", 0))
        if isinstance(stage, Mapping)
        else 0,
        "price_frame_skipped_count": _int(stage.get("v2_native_price_frame_skipped_count", 0))
        if isinstance(stage, Mapping)
        else 0,
        "price_frame_panel_rows": _int(stage.get("v2_native_price_frame_panel_rows", 0))
        if isinstance(stage, Mapping)
        else 0,
    }


def _summarize_rule_results(rule_results: list[dict[str, Any]]) -> dict[str, Any]:
    failed = 0
    completed = 0
    case_count = 0
    total_orders = 0
    total_fills = 0
    total_rejections = 0
    for item in rule_results:
        summary = item["summary"]
        case_count += int(summary.get("case_count", 0))
        total_orders += sum(int(case.get("order_count", 0)) for case in item["cases"])
        total_fills += sum(int(case.get("fill_count", 0)) for case in item["cases"])
        total_rejections += sum(int(case.get("rejection_count", 0)) for case in item["cases"])
        if matrix_exit_code(summary) == 0:
            completed += 1
        else:
            failed += 1
    return {
        "rule_count": len(rule_results),
        "completed_rule_count": completed,
        "failed_rule_count": failed,
        "case_count": case_count,
        "total_orders": total_orders,
        "total_fills": total_fills,
        "total_rejections": total_rejections,
    }


def _parse_rule_modules(values: list[str]) -> tuple[str, ...]:
    if not values:
        return DEFAULT_RULE_MODULES
    modules: list[str] = []
    for raw in values:
        for item in str(raw).split(","):
            module = item.strip()
            if module:
                modules.append(module)
    if not modules:
        raise ValueError("At least one --rule-module value is required.")
    return tuple(modules)


def _safe_name(value: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in str(value)).strip("._-")
    return safe or "rule"


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run V2-native strategy plus multiple V2 rule templates.")
    parser.add_argument("--strategy", default=DEFAULT_STRATEGY, help="V2-native signal strategy module/path.")
    parser.add_argument(
        "--rule-module",
        action="append",
        default=[],
        help="Repeatable or comma-separated V2 rule module. Defaults to tracked production-family templates.",
    )
    parser.add_argument(
        "--window",
        action="append",
        default=[],
        help="Repeatable window in YYYYMMDD:YYYYMMDD form. Defaults to 20250401:20250430.",
    )
    parser.add_argument("--engines", default="v2", help="Comma-separated engines. Default is v2.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Output directory for run artifacts.")
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT, help="JSON report path.")
    parser.add_argument("--verbose", action="store_true", help="Allow underlying session console output.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    windows = tuple(parse_windows(args.window)) if args.window else DEFAULT_WINDOWS
    engines = parse_engines(args.engines)
    payload = run_combo_matrix(
        strategy=str(args.strategy),
        rule_modules=_parse_rule_modules(args.rule_module),
        windows=windows,
        output_dir=Path(args.output_dir),
        engines=engines,
        verbose=bool(args.verbose),
    )
    write_json(Path(args.json_out), payload)
    print(f"[v2-native-rule-combo] report={args.json_out}")
    print(json.dumps(payload["summary"], ensure_ascii=True, sort_keys=True))
    return matrix_exit_code_for_combo(payload["summary"])


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["run_combo_matrix", "matrix_exit_code_for_combo"]
