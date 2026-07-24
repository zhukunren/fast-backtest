"""Compare two standardized experiment registry records."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from tools.list_experiments import experiments_path_from_args, load_experiments, summarize_experiment


def _metric(record: dict[str, Any], name: str) -> float | None:
    metrics = record.get("metrics")
    if not isinstance(metrics, dict):
        return None
    value = metrics.get(name)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _find_record(records: list[dict[str, Any]], ref: str) -> dict[str, Any] | None:
    needle = str(ref or "").strip()
    if not needle:
        return None
    for record in records:
        if needle in {
            str(record.get("experiment_id") or ""),
            str(record.get("run_id") or ""),
        }:
            return record
    return None


def _delta(candidate: float | None, baseline: float | None) -> float | None:
    if candidate is None or baseline is None:
        return None
    return float(candidate) - float(baseline)


def _winner(baseline: dict[str, Any], candidate: dict[str, Any]) -> str:
    baseline_nv = _metric(baseline, "final_net_value")
    candidate_nv = _metric(candidate, "final_net_value")
    baseline_dd = _metric(baseline, "max_drawdown")
    candidate_dd = _metric(candidate, "max_drawdown")
    if baseline_nv is None or candidate_nv is None:
        return "unknown"
    if abs(candidate_nv - baseline_nv) > 1e-12:
        return "candidate" if candidate_nv > baseline_nv else "baseline"
    if baseline_dd is not None and candidate_dd is not None and abs(candidate_dd - baseline_dd) > 1e-12:
        return "candidate" if candidate_dd < baseline_dd else "baseline"
    return "tie"


def compare_experiments(
    baseline_ref: str,
    candidate_ref: str,
    *,
    memory_root: str | Path | None = None,
    experiments_path: str | Path | None = None,
) -> dict[str, Any]:
    path = experiments_path_from_args(memory_root=memory_root, experiments_path=experiments_path)
    records = load_experiments(path)
    baseline = _find_record(records, baseline_ref)
    candidate = _find_record(records, candidate_ref)
    if baseline is None or candidate is None:
        return {
            "ok": False,
            "experiments_path": str(path),
            "missing": {
                "baseline": baseline_ref if baseline is None else "",
                "candidate": candidate_ref if candidate is None else "",
            },
        }

    baseline_nv = _metric(baseline, "final_net_value")
    candidate_nv = _metric(candidate, "final_net_value")
    baseline_dd = _metric(baseline, "max_drawdown")
    candidate_dd = _metric(candidate, "max_drawdown")
    return {
        "ok": True,
        "experiments_path": str(path),
        "baseline": summarize_experiment(baseline),
        "candidate": summarize_experiment(candidate),
        "delta": {
            "final_net_value": _delta(candidate_nv, baseline_nv),
            "max_drawdown": _delta(candidate_dd, baseline_dd),
        },
        "same_strategy_spec": bool(
            baseline.get("strategy_spec_hash")
            and baseline.get("strategy_spec_hash") == candidate.get("strategy_spec_hash")
        ),
        "same_compiled_plan": bool(
            baseline.get("compiled_plan_hash")
            and baseline.get("compiled_plan_hash") == candidate.get("compiled_plan_hash")
        ),
        "winner": _winner(baseline, candidate),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Compare two standardized experiment registry records.")
    parser.add_argument("baseline_ref", help="Baseline run_id or experiment_id.")
    parser.add_argument("candidate_ref", help="Candidate run_id or experiment_id.")
    parser.add_argument("--memory-root", default="", help="Directory containing experiments.jsonl.")
    parser.add_argument("--experiments-path", default="", help="Explicit experiments.jsonl path.")
    parser.add_argument("--json-out", default="", help="Optional output JSON path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    payload = compare_experiments(
        args.baseline_ref,
        args.candidate_ref,
        memory_root=args.memory_root or None,
        experiments_path=args.experiments_path or None,
    )
    text = json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True)
    if str(args.json_out or "").strip():
        out = Path(str(args.json_out))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

