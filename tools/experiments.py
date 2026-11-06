"""List or compare standardized experiment registry records."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

DEFAULT_MEMORY_ROOT = Path("output") / "agent_memory"


def experiments_path_from_args(
    *, memory_root: str | Path | None = None, experiments_path: str | Path | None = None
) -> Path:
    if experiments_path is not None and str(experiments_path).strip():
        return Path(str(experiments_path))
    root = Path(memory_root) if memory_root is not None and str(memory_root).strip() else DEFAULT_MEMORY_ROOT
    return root / "experiments.jsonl"


def load_experiments(path: str | Path) -> list[dict[str, Any]]:
    path = Path(path)
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        text = line.strip()
        if not text:
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            records.append(
                {
                    "experiment_id": f"parse_error:{line_no}",
                    "status": "parse_error",
                    "reason": f"invalid JSON on line {line_no}",
                }
            )
            continue
        if isinstance(payload, dict):
            records.append(payload)
    return records


def _metric(record: dict[str, Any], name: str) -> Any:
    metrics = record.get("metrics")
    return metrics.get(name) if isinstance(metrics, dict) else None


def summarize_experiment(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "experiment_id": record.get("experiment_id", ""),
        "run_id": record.get("run_id", ""),
        "module": record.get("strategy_module") or record.get("module", ""),
        "status": record.get("status", ""),
        "decision": record.get("decision", ""),
        "audit_status": record.get("audit_status", ""),
        "robustness_status": record.get("robustness_status", ""),
        "final_net_value": _metric(record, "final_net_value"),
        "max_drawdown": _metric(record, "max_drawdown"),
        "strategy_spec_hash": record.get("strategy_spec_hash", ""),
        "compiled_plan_hash": record.get("compiled_plan_hash", ""),
        "ts": record.get("ts", ""),
    }


def list_experiments(
    *,
    memory_root: str | Path | None = None,
    experiments_path: str | Path | None = None,
    module: str = "",
    decision: str = "",
    limit: int = 50,
) -> dict[str, Any]:
    path = experiments_path_from_args(memory_root=memory_root, experiments_path=experiments_path)
    records = load_experiments(path)
    module_filter = str(module or "").strip()
    decision_filter = str(decision or "").strip().casefold()
    filtered: list[dict[str, Any]] = []
    for record in records:
        if module_filter and module_filter not in str(record.get("strategy_module") or record.get("module") or ""):
            continue
        if decision_filter and decision_filter != str(record.get("decision") or "").casefold():
            continue
        filtered.append(record)
    filtered = sorted(filtered, key=lambda item: str(item.get("ts") or ""), reverse=True)
    limit = max(1, int(limit))
    rows = [summarize_experiment(record) for record in filtered[:limit]]
    return {
        "ok": True,
        "experiments_path": str(path),
        "total_count": len(records),
        "filtered_count": len(filtered),
        "returned_count": len(rows),
        "rows": rows,
    }


def _numeric_metric(record: dict[str, Any], name: str) -> float | None:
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
        if needle in {str(record.get("experiment_id") or ""), str(record.get("run_id") or "")}:
            return record
    return None


def _delta(candidate: float | None, baseline: float | None) -> float | None:
    if candidate is None or baseline is None:
        return None
    return float(candidate) - float(baseline)


def _winner(baseline: dict[str, Any], candidate: dict[str, Any]) -> str:
    baseline_nv = _numeric_metric(baseline, "final_net_value")
    candidate_nv = _numeric_metric(candidate, "final_net_value")
    baseline_dd = _numeric_metric(baseline, "max_drawdown")
    candidate_dd = _numeric_metric(candidate, "max_drawdown")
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

    baseline_nv = _numeric_metric(baseline, "final_net_value")
    candidate_nv = _numeric_metric(candidate, "final_net_value")
    baseline_dd = _numeric_metric(baseline, "max_drawdown")
    candidate_dd = _numeric_metric(candidate, "max_drawdown")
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
    parser = argparse.ArgumentParser(description="List or compare recorded experiments.")
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--memory-root", default="", help="Directory containing experiments.jsonl.")
    shared.add_argument("--experiments-path", default="", help="Explicit experiments.jsonl path.")
    shared.add_argument("--json-out", default="", help="Optional output JSON path.")
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", parents=[shared], help="List and filter recorded experiments.")
    listing.add_argument("--module", default="", help="Substring filter for strategy module.")
    listing.add_argument("--decision", default="", help="Filter by recorded decision.")
    listing.add_argument("--limit", type=int, default=50, help="Maximum rows to return.")
    compare = commands.add_parser("compare", parents=[shared], help="Compare two recorded runs.")
    compare.add_argument("baseline_ref", help="Baseline run_id or experiment_id.")
    compare.add_argument("candidate_ref", help="Candidate run_id or experiment_id.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    paths = {"memory_root": args.memory_root or None, "experiments_path": args.experiments_path or None}
    if args.command == "list":
        payload = list_experiments(**paths, module=args.module, decision=args.decision, limit=args.limit)
    else:
        payload = compare_experiments(args.baseline_ref, args.candidate_ref, **paths)
    text = json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True)
    if str(args.json_out or "").strip():
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
