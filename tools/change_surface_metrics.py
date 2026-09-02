"""Build structured metrics for one validation change surface."""
from __future__ import annotations

from typing import Any, Iterable, Mapping


def build_change_surface_metrics(
    *,
    changed_paths: Iterable[str],
    matched_rules: Mapping[str, Iterable[str]],
    local_gates: Iterable[str],
    authority_docs: Iterable[str],
    unknown_paths: Iterable[str],
    python_module_paths: Iterable[str],
    test_file_paths: Iterable[str],
) -> dict[str, Any]:
    changed = tuple(changed_paths)
    modules = sorted(set(python_module_paths), key=str.casefold)
    tests = sorted(set(test_file_paths), key=str.casefold)
    owners = sorted(
        {
            rule_id
            for rule_ids in matched_rules.values()
            for rule_id in rule_ids
            if rule_id != "unknown"
        },
        key=str.casefold,
    )
    paths_by_owner = {
        owner: sorted(
            (path for path, rule_ids in matched_rules.items() if owner in rule_ids),
            key=str.casefold,
        )
        for owner in owners
    }
    unknown = tuple(unknown_paths)
    return {
        "changed_path_count": len(changed),
        "python_module_count": len(modules),
        "python_module_paths": modules,
        "test_file_count": len(tests),
        "test_file_paths": tests,
        "owner_count": len(owners),
        "owner_ids": owners,
        "paths_by_owner": paths_by_owner,
        "local_gate_count": len(tuple(local_gates)),
        "authority_doc_count": len(tuple(authority_docs)),
        "unknown_path_count": len(unknown),
    }


__all__ = ["build_change_surface_metrics"]
