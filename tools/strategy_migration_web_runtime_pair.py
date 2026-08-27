"""Compare pre-typed and typed Web runtime capture matrices."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

try:
    from .strategy_migration_matrix import _normalize_matrix, _write_json
    from .strategy_migration_digest import MigrationDigestError, _read_json
except ImportError:
    from strategy_migration_matrix import _normalize_matrix, _write_json
    from strategy_migration_digest import MigrationDigestError, _read_json


WEB_SCOPE = "web_strategy_library"


def build_runtime_pair_report(baseline_path: Path, candidate_path: Path, output_path: Path) -> dict[str, Any]:
    baseline = _normalize_matrix(_read_json(baseline_path), strict=True)
    candidate = _normalize_matrix(_read_json(candidate_path), strict=True)
    if baseline.get("scope") != WEB_SCOPE or candidate.get("scope") != WEB_SCOPE:
        raise MigrationDigestError("runtime pair requires web_strategy_library scope")
    left = {item["owner"]: item for item in baseline["owners"]}
    right = {item["owner"]: item for item in candidate["owners"]}
    if set(left) != set(right):
        raise MigrationDigestError("runtime pair owner sets differ")
    results: list[dict[str, Any]] = []
    for owner in sorted(left, key=str.casefold):
        baseline_owner = left[owner]
        candidate_owner = right[owner]
        stage_equal = baseline_owner.get("stage_digest") == candidate_owner.get("stage_digest")
        financial_equal = baseline_owner.get("financial_digest") == candidate_owner.get("financial_digest")
        results.append(
            {
                "owner": owner,
                "stage_equal": stage_equal,
                "financial_equal": financial_equal,
                "baseline_stage_digest": baseline_owner.get("stage_digest"),
                "candidate_stage_digest": candidate_owner.get("stage_digest"),
                "baseline_financial_digest": baseline_owner.get("financial_digest"),
                "candidate_financial_digest": candidate_owner.get("financial_digest"),
            }
        )
    passed = [item for item in results if item["stage_equal"] and item["financial_equal"]]
    report = {
        "schema_version": 1,
        "kind": "strategy_migration_web_runtime_pair",
        "scope": WEB_SCOPE,
        "baseline_kind": "pre_typed_web_runtime",
        "candidate_kind": "typed_web_runtime",
        "owner_count": len(results),
        "passed_count": len(passed),
        "failed_count": len(results) - len(passed),
        "runtime_equivalence": len(results) > 0 and len(passed) == len(results),
        "decision_program_equivalence": len(results) > 0 and len(passed) == len(results),
        "results": results,
    }
    _write_json(output_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare pre-typed and typed Web runtime matrix evidence.")
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        report = build_runtime_pair_report(args.baseline, args.candidate, args.output)
        print(json.dumps({"owner_count": report["owner_count"], "passed_count": report["passed_count"], "failed_count": report["failed_count"]}, ensure_ascii=True))
        return 0 if report["runtime_equivalence"] else 1
    except (MigrationDigestError, OSError, TypeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["build_runtime_pair_report", "main"]
