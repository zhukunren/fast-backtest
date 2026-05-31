"""Summarize Engine V2 stage timings from real acceptance matrix reports."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.v2_acceptance_support import iso_now, json_safe, write_json


DEFAULT_JSON_OUT = Path("output") / "tools" / "v2_stage_perf_report.json"


def build_stage_perf_report(*, matrix_report: Path) -> dict[str, Any]:
    payload = json.loads(Path(matrix_report).read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for rule_module, case in _iter_v2_cases(payload):
        runs = case.get("runs", {})
        v2 = runs.get("v2", {}) if isinstance(runs, Mapping) else {}
        stage = v2.get("stage_diagnostics", {}) if isinstance(v2, Mapping) else {}
        stage = stage if isinstance(stage, Mapping) else {}
        timings = stage.get("stage_timings_sec", {})
        timings = timings if isinstance(timings, Mapping) else {}
        row = {
            "case_id": case.get("case_id", ""),
            "rule_module": rule_module,
            "strategy": case.get("strategy", payload.get("strategy", "")),
            "start_time": case.get("start_time", ""),
            "end_time": case.get("end_time", ""),
            "v2_status": _pick(v2, case, key="status", fallback_key="v2_status"),
            "portfolio_policy": _pick({}, case, key="portfolio_policy", fallback_key="portfolio_policy"),
            "intent_count": _int(_pick(stage, case, key="intent_count", fallback_key="intent_count")),
            "order_count": _int(_pick(stage, case, key="order_count", fallback_key="order_count")),
            "fill_count": _int(_pick(stage, case, key="fill_count", fallback_key="fill_count")),
            "rejection_count": _int(_pick(stage, case, key="rejection_count", fallback_key="rejection_count")),
            "price_frame_source": _pick(
                stage,
                case,
                key="v2_native_price_frame_source",
                fallback_key="price_frame_source",
            ),
            "price_frame_loaded_count": _int(
                _pick(stage, case, key="v2_native_price_frame_loaded_count", fallback_key="price_frame_loaded_count")
            ),
            "price_frame_skipped_count": _int(
                _pick(stage, case, key="v2_native_price_frame_skipped_count", fallback_key="price_frame_skipped_count")
            ),
            "price_frame_panel_rows": _int(
                _pick(stage, case, key="v2_native_price_frame_panel_rows", fallback_key="price_frame_panel_rows")
            ),
        }
        for key, value in sorted(timings.items(), key=lambda item: str(item[0]).casefold()):
            row[str(key)] = _float(value)
        for compact_key in ("v2_native_total_sec", "v2_native_run_engine_sec"):
            if compact_key not in row and compact_key in case:
                row[compact_key] = _float(case.get(compact_key))
        rows.append(row)

    timing_keys = sorted(
        {
            key
            for row in rows
            for key in row
            if key.endswith("_sec") or key in {"v2_native_total_sec", "v2_native_run_engine_sec"}
        },
        key=str.casefold,
    )
    totals = {key: sum(_float(row.get(key, 0.0)) for row in rows) for key in timing_keys}
    return {
        "artifact_type": "v2_stage_perf_report",
        "schema_version": 1,
        "generated_at": iso_now(),
        "source_report": str(matrix_report),
        "summary": {
            "case_count": len(rows),
            "timing_keys": timing_keys,
            "timing_totals_sec": totals,
            "total_intents": sum(_int(row.get("intent_count", 0)) for row in rows),
            "total_orders": sum(_int(row.get("order_count", 0)) for row in rows),
            "total_fills": sum(_int(row.get("fill_count", 0)) for row in rows),
            "total_rejections": sum(_int(row.get("rejection_count", 0)) for row in rows),
        },
        "rows": rows,
    }


def _iter_v2_cases(payload: Mapping[str, Any]) -> list[tuple[str, Mapping[str, Any]]]:
    direct = payload.get("cases")
    if isinstance(direct, list):
        return [
            (str(payload.get("v2_rule_module", "")), case)
            for case in direct
            if isinstance(case, Mapping)
        ]

    collected: list[tuple[str, Mapping[str, Any]]] = []
    rules = payload.get("rules")
    if not isinstance(rules, list):
        return collected
    for rule in rules:
        if not isinstance(rule, Mapping):
            continue
        rule_module = str(rule.get("rule_module", ""))
        nested_payload = rule.get("payload")
        nested_cases = nested_payload.get("cases", []) if isinstance(nested_payload, Mapping) else []
        if isinstance(nested_cases, list) and nested_cases:
            collected.extend((rule_module, case) for case in nested_cases if isinstance(case, Mapping))
            continue
        compact_cases = rule.get("cases", [])
        if isinstance(compact_cases, list):
            collected.extend((rule_module, case) for case in compact_cases if isinstance(case, Mapping))
    return collected


def _pick(primary: Mapping[str, Any], fallback: Mapping[str, Any], *, key: str, fallback_key: str) -> Any:
    if key in primary:
        return primary.get(key)
    return fallback.get(fallback_key, "")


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
    parser = argparse.ArgumentParser(description="Summarize V2 stage timings from a real acceptance matrix JSON.")
    parser.add_argument("matrix_report", type=Path, help="Path to v2_real_acceptance_matrix JSON.")
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT, help="Output report path.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = build_stage_perf_report(matrix_report=Path(args.matrix_report))
    write_json(Path(args.json_out), json_safe(payload))
    print(f"[v2-stage-perf] report={args.json_out}")
    print(json.dumps(payload["summary"], ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["build_stage_perf_report"]
