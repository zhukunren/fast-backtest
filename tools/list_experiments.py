"""List standardized experiment registry records."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


DEFAULT_MEMORY_ROOT = Path("output") / "agent_memory"


def experiments_path_from_args(*, memory_root: str | Path | None = None, experiments_path: str | Path | None = None) -> Path:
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
    filtered = sorted(
        filtered,
        key=lambda item: str(item.get("ts") or ""),
        reverse=True,
    )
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


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="List standardized experiment registry records.")
    parser.add_argument("--memory-root", default="", help="Directory containing experiments.jsonl.")
    parser.add_argument("--experiments-path", default="", help="Explicit experiments.jsonl path.")
    parser.add_argument("--module", default="", help="Substring filter for strategy module.")
    parser.add_argument("--decision", default="", help="Filter by decision, e.g. watch or promote_candidate.")
    parser.add_argument("--limit", type=int, default=50, help="Maximum rows to return.")
    parser.add_argument("--json-out", default="", help="Optional output JSON path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    payload = list_experiments(
        memory_root=args.memory_root or None,
        experiments_path=args.experiments_path or None,
        module=args.module,
        decision=args.decision,
        limit=args.limit,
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

