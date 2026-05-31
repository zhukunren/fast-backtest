"""Run a reproducible V1/V2 real-data acceptance matrix.

The tool intentionally stays above the engine boundary: it builds root-session
configs, runs the shared session entrypoint for V1 and V2, collects metrics, and
classifies the pair. It must not duplicate trading-engine logic.
"""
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
    DEFAULT_ENGINES,
    DEFAULT_STRATEGY,
    DEFAULT_WINDOWS,
    AcceptanceCase,
    iso_now,
    parse_engines,
    parse_windows,
    run_case_engine,
    to_float,
    to_json_number,
    write_json,
)


SCHEMA_VERSION = 1


def _default_output_dir() -> Path:
    return ROOT / "output" / "tools" / "v2_real_acceptance"


def _metric_delta(v2: Mapping[str, Any], v1: Mapping[str, Any], key: str) -> float | None:
    left = to_float(v2.get("metrics", {}).get(key) if isinstance(v2.get("metrics"), Mapping) else None)
    right = to_float(v1.get("metrics", {}).get(key) if isinstance(v1.get("metrics"), Mapping) else None)
    if left is None or right is None:
        return None
    return left - right


def _trade_count(record: Mapping[str, Any]) -> float | None:
    metrics = record.get("metrics")
    if isinstance(metrics, Mapping):
        for key in ("diagnostic_trade_count", "actual_segment_trade_count", "diagnostic_fill_count"):
            value = to_float(metrics.get(key))
            if value is not None:
                return value
    trade = record.get("trade_diagnostics")
    if isinstance(trade, Mapping):
        for key in ("trade_count", "fill_count"):
            value = to_float(trade.get(key))
            if value is not None:
                return value
    stage = record.get("stage_diagnostics")
    if isinstance(stage, Mapping):
        value = to_float(stage.get("fill_count"))
        if value is not None:
            return value
    return None


def _fill_count(record: Mapping[str, Any]) -> float | None:
    metrics = record.get("metrics")
    if isinstance(metrics, Mapping):
        value = to_float(metrics.get("diagnostic_fill_count"))
        if value is not None:
            return value
    trade = record.get("trade_diagnostics")
    if isinstance(trade, Mapping):
        value = to_float(trade.get("fill_count"))
        if value is not None:
            return value
    stage = record.get("stage_diagnostics")
    if isinstance(stage, Mapping):
        value = to_float(stage.get("fill_count"))
        if value is not None:
            return value
    return None


def _price_skip_count(v2: Mapping[str, Any]) -> int:
    stage = v2.get("stage_diagnostics")
    if not isinstance(stage, Mapping):
        return 0
    for key in ("v2_native_price_frame_skipped_count", "v2_price_frame_skipped_count"):
        value = to_float(stage.get(key))
        if value is not None:
            return int(value)
    return 0


def classify_engine_pair(
    *,
    v2: Mapping[str, Any] | None,
    v1: Mapping[str, Any] | None,
    net_value_tolerance: float = 1e-6,
    max_drawdown_tolerance: float = 1e-6,
    trade_count_tolerance: float = 0.0,
) -> dict[str, Any]:
    if v2 is None or v1 is None:
        return {"classification": "incomplete_matrix", "reason": "missing_v1_or_v2_record"}

    v2_status = str(v2.get("status") or "")
    v1_status = str(v1.get("status") or "")
    comparison: dict[str, Any] = {
        "classification": "pending",
        "v2_status": v2_status,
        "v1_status": v1_status,
        "final_net_value_delta": to_json_number(_metric_delta(v2, v1, "final_net_value")),
        "max_drawdown_delta": to_json_number(_metric_delta(v2, v1, "max_drawdown")),
        "trade_count_delta": None,
        "fill_count_delta": None,
        "v2_price_frame_skipped_count": _price_skip_count(v2),
        "flags": [],
    }

    v2_trade_count = _trade_count(v2)
    v1_trade_count = _trade_count(v1)
    if v2_trade_count is not None and v1_trade_count is not None:
        comparison["trade_count_delta"] = to_json_number(v2_trade_count - v1_trade_count)
    v2_fill_count = _fill_count(v2)
    v1_fill_count = _fill_count(v1)
    if v2_fill_count is not None and v1_fill_count is not None:
        comparison["fill_count_delta"] = to_json_number(v2_fill_count - v1_fill_count)

    if v2_status != "completed" or v1_status != "completed":
        if v2_status == "failed" and v1_status == "completed":
            comparison["classification"] = "v2_blocker"
        elif v2_status == "completed" and v1_status == "failed":
            comparison["classification"] = "v1_control_blocker"
        else:
            comparison["classification"] = "engine_failure"
        return comparison

    if comparison["v2_price_frame_skipped_count"]:
        comparison["flags"].append("v2_io_skip_diagnostics")

    final_delta = to_float(comparison["final_net_value_delta"])
    drawdown_delta = to_float(comparison["max_drawdown_delta"])
    trade_delta = to_float(comparison["trade_count_delta"])
    fill_delta = to_float(comparison["fill_count_delta"])
    gap_flags: list[str] = []
    if final_delta is not None and abs(final_delta) > float(net_value_tolerance):
        gap_flags.append("final_net_value_gap")
    if drawdown_delta is not None and abs(drawdown_delta) > float(max_drawdown_tolerance):
        gap_flags.append("max_drawdown_gap")
    if trade_delta is not None and abs(trade_delta) > float(trade_count_tolerance):
        gap_flags.append("trade_count_gap")
    if fill_delta is not None and abs(fill_delta) > float(trade_count_tolerance):
        gap_flags.append("fill_count_gap")

    comparison["flags"].extend(gap_flags)
    comparison["classification"] = (
        "completed_with_semantic_gap" if gap_flags else "completed_within_tolerance"
    )
    return comparison


def classify_engine_runs(
    *,
    runs: Mapping[str, Mapping[str, Any]],
    engines: tuple[str, ...],
    net_value_tolerance: float = 1e-6,
    max_drawdown_tolerance: float = 1e-6,
    trade_count_tolerance: float = 0.0,
) -> dict[str, Any]:
    """Classify either a V1/V2 pair or a deliberate V2-only matrix case."""

    engine_set = {str(engine).lower() for engine in engines}
    if engine_set == {"v2"}:
        v2 = runs.get("v2")
        if v2 is None:
            return {"classification": "incomplete_matrix", "reason": "missing_v2_record"}
        status = str(v2.get("status") or "")
        comparison: dict[str, Any] = {
            "classification": "pending",
            "v2_status": status,
            "v1_status": "not_requested",
            "v2_price_frame_skipped_count": _price_skip_count(v2),
            "flags": [],
        }
        if status != "completed":
            comparison["classification"] = "v2_blocker" if status == "failed" else "engine_failure"
            return comparison
        if comparison["v2_price_frame_skipped_count"]:
            comparison["flags"].append("v2_io_skip_diagnostics")
        comparison["classification"] = "v2_only_completed"
        return comparison

    return classify_engine_pair(
        v2=runs.get("v2"),
        v1=runs.get("v1"),
        net_value_tolerance=net_value_tolerance,
        max_drawdown_tolerance=max_drawdown_tolerance,
        trade_count_tolerance=trade_count_tolerance,
    )


def _summarize_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    classifications = [str(case.get("comparison", {}).get("classification") or "unknown") for case in cases]
    return {
        "case_count": len(cases),
        "completed_pairs": sum(1 for item in classifications if item.startswith("completed_")),
        "v2_only_completed": classifications.count("v2_only_completed"),
        "within_tolerance": classifications.count("completed_within_tolerance"),
        "semantic_gaps": classifications.count("completed_with_semantic_gap"),
        "v2_blockers": classifications.count("v2_blocker"),
        "v1_control_blockers": classifications.count("v1_control_blocker"),
        "engine_failures": classifications.count("engine_failure"),
        "incomplete_matrix": classifications.count("incomplete_matrix"),
    }


def matrix_exit_code(summary: Mapping[str, Any]) -> int:
    blocking_keys = (
        "v2_blockers",
        "v1_control_blockers",
        "engine_failures",
        "incomplete_matrix",
    )
    return 1 if any(int(summary.get(key, 0) or 0) > 0 for key in blocking_keys) else 0


def run_matrix(
    *,
    strategy: str,
    windows: tuple[tuple[str, str], ...],
    engines: tuple[str, ...],
    output_dir: Path,
    verbose: bool,
    net_value_tolerance: float,
    max_drawdown_tolerance: float,
    trade_count_tolerance: float,
    v2_rule_module: str = "",
) -> dict[str, Any]:
    output_dir = Path(output_dir).resolve()
    v2_rule_module = str(v2_rule_module or "").strip()
    cases: list[dict[str, Any]] = []
    for start_time, end_time in windows:
        case = AcceptanceCase(strategy=strategy, start_time=start_time, end_time=end_time)
        runs: dict[str, Any] = {}
        print(f"[matrix] case={case.case_id}")
        for engine in engines:
            print(f"[matrix] running engine={engine} window={start_time}-{end_time}")
            session_run = run_case_engine(
                case=case,
                engine=engine,
                output_dir=output_dir,
                verbose=verbose,
                v2_rule_module=v2_rule_module,
            )
            runs[engine] = session_run.record
            print(f"[matrix] done engine={engine} status={runs[engine].get('status')}")
        comparison = classify_engine_runs(
            runs=runs,
            engines=engines,
            net_value_tolerance=net_value_tolerance,
            max_drawdown_tolerance=max_drawdown_tolerance,
            trade_count_tolerance=trade_count_tolerance,
        )
        cases.append(
            {
                "case_id": case.case_id,
                "strategy": case.strategy,
                "start_time": case.start_time,
                "end_time": case.end_time,
                "runs": runs,
                "comparison": comparison,
            }
        )
        print(f"[matrix] comparison={comparison.get('classification')}")

    return {
        "artifact_type": "v2_real_acceptance_matrix",
        "schema_version": SCHEMA_VERSION,
        "generated_at": iso_now(),
        "strategy": strategy,
        "engines": list(engines),
        "v2_rule_module": v2_rule_module,
        "windows": [{"start_time": start, "end_time": end} for start, end in windows],
        "summary": _summarize_cases(cases),
        "cases": cases,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a fixed V1/V2 real-data acceptance matrix through the shared root session entrypoint.",
    )
    parser.add_argument("--strategy", default=DEFAULT_STRATEGY, help="Strategy module/path to run.")
    parser.add_argument(
        "--window",
        action="append",
        default=[],
        help="Repeatable window in YYYYMMDD:YYYYMMDD form. Defaults to the documented 3-window matrix.",
    )
    parser.add_argument(
        "--engines",
        default=",".join(DEFAULT_ENGINES),
        help="Comma-separated engine list, usually v2,v1.",
    )
    parser.add_argument("--output-dir", default=str(_default_output_dir()), help="Root output directory for case artifacts.")
    parser.add_argument("--json-out", default=None, help="Optional JSON report path.")
    parser.add_argument("--verbose", action="store_true", help="Allow underlying session console output.")
    parser.add_argument("--net-value-tolerance", type=float, default=1e-6)
    parser.add_argument("--max-drawdown-tolerance", type=float, default=1e-6)
    parser.add_argument("--trade-count-tolerance", type=float, default=0.0)
    parser.add_argument(
        "--v2-rule-module",
        default="",
        help="Optional V2 RuleProfileSpec module/path applied only to V2 runs.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    windows = parse_windows(args.window)
    engines = parse_engines(args.engines)
    output_dir = Path(args.output_dir)
    payload = run_matrix(
        strategy=str(args.strategy),
        windows=windows,
        engines=engines,
        output_dir=output_dir,
        verbose=bool(args.verbose),
        net_value_tolerance=float(args.net_value_tolerance),
        max_drawdown_tolerance=float(args.max_drawdown_tolerance),
        trade_count_tolerance=float(args.trade_count_tolerance),
        v2_rule_module=str(args.v2_rule_module or ""),
    )
    json_out = Path(args.json_out) if args.json_out else output_dir / "v2_real_acceptance_matrix.json"
    write_json(json_out, payload)
    print(f"[matrix] report={json_out}")
    print(json.dumps(payload["summary"], ensure_ascii=True, sort_keys=True))
    return matrix_exit_code(payload["summary"])


if __name__ == "__main__":
    raise SystemExit(main())
