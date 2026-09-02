"""Build structured metrics for one or more validation change surfaces."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Iterable, Mapping


SURFACE_METRIC_FIELDS = (
    "changed_path_count",
    "python_module_count",
    "test_file_count",
    "owner_count",
    "local_gate_count",
    "authority_doc_count",
    "unknown_path_count",
)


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


def _surface_sample(value: Mapping[str, Any], *, index: int) -> dict[str, int]:
    surface = value.get("change_surface") if "change_surface" in value else value
    if not isinstance(surface, Mapping):
        raise ValueError(f"change surface sample {index} must be an object")
    sample: dict[str, int] = {}
    for field in SURFACE_METRIC_FIELDS:
        number = surface.get(field)
        if type(number) is not int or number < 0:
            raise ValueError(
                f"change surface sample {index}.{field} must be a non-negative integer"
            )
        sample[field] = number
    return sample


def aggregate_change_surface_metrics(
    reports: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Aggregate plan payloads into deterministic cross-change trend metrics."""
    samples = [
        _surface_sample(report, index=index)
        for index, report in enumerate(reports)
    ]
    if not samples:
        raise ValueError("at least one change surface sample is required")
    first = samples[0]
    latest = samples[-1]
    averages = {
        field: round(sum(sample[field] for sample in samples) / len(samples), 3)
        for field in SURFACE_METRIC_FIELDS
    }
    delta = {
        field: latest[field] - first[field]
        for field in SURFACE_METRIC_FIELDS
    }
    return {
        "schema_version": 1,
        "sample_count": len(samples),
        "averages": averages,
        "first": first,
        "latest": latest,
        "delta_latest_minus_first": delta,
        "samples": samples,
    }


def _load_plan(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read plan {path.name}: {type(exc).__name__}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"plan {path.name} must be a JSON object")
    return payload


def aggregate_change_surface_history(paths: Iterable[str | Path]) -> dict[str, Any]:
    """Read verify_changed JSON plans in stable path order and aggregate them."""
    sources = sorted((Path(path) for path in paths), key=lambda path: str(path).casefold())
    if not sources:
        raise ValueError("at least one plan path is required")
    return aggregate_change_surface_metrics(_load_plan(path) for path in sources)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Aggregate cross-change metrics from verify_changed JSON plans."
    )
    parser.add_argument("--plan", nargs="+", type=Path, required=True)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        payload = aggregate_change_surface_history(args.plan)
    except ValueError as exc:
        print(f"[FAIL] change surface metrics: {exc}")
        return 2
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True),
            encoding="utf-8",
        )
    averages = payload["averages"]
    print(
        f"[OK] change surface metrics: samples={payload['sample_count']} "
        f"average_modules={averages['python_module_count']:.3f} "
        f"average_tests={averages['test_file_count']:.3f} "
        f"average_owners={averages['owner_count']:.3f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "SURFACE_METRIC_FIELDS",
    "aggregate_change_surface_history",
    "aggregate_change_surface_metrics",
    "build_change_surface_metrics",
    "main",
]
