"""Promote exact Web typed-runtime paired evidence to equivalent status."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

try:
    from .strategy_migration_digest import MigrationDigestError, _read_json
    from .strategy_migration_matrix import _normalize_matrix, _write_json
except ImportError:
    from strategy_migration_digest import MigrationDigestError, _read_json
    from strategy_migration_matrix import _normalize_matrix, _write_json


WEB_SCOPE = "web_strategy_library"


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _pair_report(path: Path, owner_count: int) -> dict[str, Any]:
    report = _read_json(path)
    if report.get("kind") != "strategy_migration_web_runtime_pair":
        raise MigrationDigestError("unsupported Web runtime pair report")
    if report.get("scope") != WEB_SCOPE:
        raise MigrationDigestError("runtime pair report scope must be web_strategy_library")
    if report.get("owner_count") != owner_count:
        raise MigrationDigestError("runtime pair report owner_count does not match matrix")
    if (
        report.get("failed_count") != 0
        or report.get("runtime_equivalence") is not True
        or report.get("decision_program_equivalence") is not True
    ):
        raise MigrationDigestError("runtime pair report is not an exact all-owner equivalence")
    results = report.get("results")
    if not isinstance(results, list) or len(results) != owner_count:
        raise MigrationDigestError("runtime pair report results are incomplete")
    by_owner = {}
    for item in results:
        if not isinstance(item, dict) or not item.get("owner"):
            raise MigrationDigestError("runtime pair report has an invalid owner result")
        if item.get("stage_equal") is not True or item.get("financial_equal") is not True:
            raise MigrationDigestError(f"runtime pair owner is not equal: {item.get('owner')}")
        by_owner[str(item["owner"]).replace("\\", "/")] = item
    if len(by_owner) != owner_count:
        raise MigrationDigestError("runtime pair report contains duplicate or missing owners")
    return {"report": report, "by_owner": by_owner}


def promote_equivalence(
    baseline_path: Path,
    candidate_path: Path,
    pair_report_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    baseline = _normalize_matrix(_read_json(baseline_path), strict=True)
    candidate = _normalize_matrix(_read_json(candidate_path), strict=True)
    if baseline.get("scope") != WEB_SCOPE or candidate.get("scope") != WEB_SCOPE:
        raise MigrationDigestError("equivalence promotion requires Web strategy scope")
    baseline_by_owner = {item["owner"]: item for item in baseline["owners"]}
    candidate_by_owner = {item["owner"]: item for item in candidate["owners"]}
    if set(baseline_by_owner) != set(candidate_by_owner):
        raise MigrationDigestError("baseline and candidate owner sets differ")
    pair = _pair_report(pair_report_path, len(candidate_by_owner))
    differences: list[dict[str, Any]] = []
    for owner in sorted(candidate_by_owner, key=str.casefold):
        left = baseline_by_owner[owner]
        right = candidate_by_owner[owner]
        for field in ("config_sha256", "run_identity", "stage_digest", "financial_digest"):
            if left.get(field) != right.get(field):
                differences.append({"owner": owner, "field": field})
        report_item = pair["by_owner"].get(owner)
        if report_item is None:
            differences.append({"owner": owner, "field": "pair_report"})
    if differences:
        raise MigrationDigestError(f"exact equivalence differs: {differences[:3]}")
    owners = []
    for item in candidate["owners"]:
        owners.append({**item, "migration_status": "equivalent", "block_reason": None})
    promoted = {
        "schema_version": 1,
        "kind": "strategy_migration_matrix",
        "scope": WEB_SCOPE,
        "run_identity": {"scope": "per_owner"},
        "owners": owners,
        "evidence": {
            "equivalence": {
                "kind": "web_typed_runtime_exact_v1",
                "baseline_matrix_sha256": _hash_file(baseline_path),
                "candidate_matrix_sha256": _hash_file(candidate_path),
                "pair_report_sha256": _hash_file(pair_report_path),
                "owner_count": len(owners),
            }
        },
    }
    normalized = _normalize_matrix(promoted, strict=True)
    _write_json(output_path, normalized)
    return normalized


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Promote exact Web typed-runtime evidence to equivalent.")
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--pair-report", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        matrix = promote_equivalence(args.baseline, args.candidate, args.pair_report, args.output)
        print(json.dumps({"owner_count": matrix["owner_count"], "equivalent": matrix["owner_count"]}, ensure_ascii=True))
        return 0
    except (MigrationDigestError, OSError, TypeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["main", "promote_equivalence"]
