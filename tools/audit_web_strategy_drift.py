"""Report differences between independent Web strategy owners and references."""
from __future__ import annotations

import argparse
import ast
import configparser
import difflib
import hashlib
import json
import subprocess
from pathlib import Path
from statistics import median
from typing import Any, Mapping

from strategies.independence import (
    STRATEGY_CLUSTER_SIMILARITY_LIMIT,
    normalized_signal_logic_tokens,
)


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASELINE = ROOT / "config" / "web_strategy_drift_baseline.json"
DEFAULT_DISPOSITIONS = ROOT / "config" / "web_strategy_drift_dispositions.json"
CANONICAL_ROOTS = (
    "strategy_library/validated",
    "strategy_library/generated",
    "strategy_library/builtin",
    "strategy_library/custom",
)


def _repo_files(root: Path, pattern: str) -> list[str]:
    try:
        completed = subprocess.run(
            ["git", "ls-files", pattern],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=True,
        )
        return sorted((line.strip().replace("\\", "/") for line in completed.stdout.splitlines() if line.strip()), key=str.casefold)
    except (OSError, subprocess.SubprocessError):
        return []


def _strategy_identity(relative: str) -> str:
    path = Path(relative)
    return path.parent.name if path.name.casefold() == "strategy.py" else path.stem


def _source_metrics(path: Path, relative: str) -> dict[str, Any]:
    raw = path.read_bytes()
    source = raw.decode("utf-8")
    tree = ast.parse(source, filename=relative)
    logic = normalized_signal_logic_tokens(tree)
    return {
        "path": relative,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "lines": len(source.splitlines()),
        "logic_tokens": len(logic),
        "logic_sha256": hashlib.sha256(json.dumps(logic, ensure_ascii=True).encode("utf-8")).hexdigest(),
        "logic": logic,
    }


def _canonical_candidates(root: Path) -> dict[str, list[str]]:
    candidates: dict[str, list[str]] = {}
    for directory in CANONICAL_ROOTS:
        for relative in _repo_files(root, f"{directory}/*.py"):
            identity = _strategy_identity(relative)
            if identity == "__init__":
                continue
            candidates.setdefault(identity, []).append(relative)
    for identity in candidates:
        candidates[identity] = sorted(candidates[identity], key=lambda item: (CANONICAL_ROOTS.index(str(Path(item).parent).replace("\\", "/")), item.casefold()))
    return candidates


def _row(root: Path, web_path: str, candidates: dict[str, list[str]], threshold: float) -> dict[str, Any]:
    identity = _strategy_identity(web_path)
    web = _source_metrics(root / web_path, web_path)
    canonical_paths = candidates.get(identity, [])
    if not canonical_paths:
        return {
            "name": identity,
            "web": {key: value for key, value in web.items() if key != "logic"},
            "canonical": None,
            "canonical_candidates": [],
            "source_equal": False,
            "logic_similarity": None,
            "status": "canonical_missing",
        }
    canonical_path = canonical_paths[0]
    canonical = _source_metrics(root / canonical_path, canonical_path)
    similarity = difflib.SequenceMatcher(
        None,
        web["logic"],
        canonical["logic"],
        autojunk=False,
    ).ratio()
    source_equal = web["sha256"] == canonical["sha256"]
    status = "in_sync" if source_equal else "source_drift" if similarity >= threshold else "logic_drift"
    return {
        "name": identity,
        "web": {key: value for key, value in web.items() if key != "logic"},
        "canonical": {key: value for key, value in canonical.items() if key != "logic"},
        "canonical_candidates": canonical_paths,
        "source_equal": source_equal,
        "logic_similarity": round(similarity, 6),
        "status": status,
    }


def _is_signal_web_owner(root: Path, web_path: str) -> bool:
    """Keep the signal-source drift baseline separate from target-weight owners."""
    config_path = root / Path(web_path).parent / "config.ini"
    parser = configparser.ConfigParser(
        interpolation=None,
        inline_comment_prefixes=("#", ";"),
    )
    try:
        parser.read(config_path, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeError):
        return True
    engine = parser.get("portfolio", "engine", fallback="slot_broker")
    return str(engine or "").strip().casefold() != "target_weight"


def build_drift_report(root: Path = ROOT, *, threshold: float = STRATEGY_CLUSTER_SIMILARITY_LIMIT) -> dict[str, Any]:
    web_paths = [
        path
        for path in _repo_files(root, "web/strategy_library/*/strategy.py")
        if _is_signal_web_owner(root, path)
    ]
    candidates = _canonical_candidates(root)
    rows = [_row(root, path, candidates, threshold) for path in web_paths]
    similarities = [float(row["logic_similarity"]) for row in rows if row["logic_similarity"] is not None]
    counts = {
        "web_owners": len(rows),
        "canonical_missing": sum(row["status"] == "canonical_missing" for row in rows),
        "in_sync": sum(row["status"] == "in_sync" for row in rows),
        "source_drift": sum(row["status"] == "source_drift" for row in rows),
        "logic_drift": sum(row["status"] == "logic_drift" for row in rows),
        "drift": sum(row["status"] != "in_sync" for row in rows),
    }
    report = {
        "schema_version": 1,
        "status": "ok" if counts["canonical_missing"] == 0 else "blocked",
        "threshold": threshold,
        "counts": counts,
        "similarity": {
            "min": min(similarities) if similarities else None,
            "median": median(similarities) if similarities else None,
            "max": max(similarities) if similarities else None,
        },
        "rows": rows,
    }
    return report


def compare_drift_baseline(
    report: Mapping[str, Any],
    baseline: Mapping[str, Any],
) -> list[str]:
    """Return stable, machine-readable differences from a frozen report."""

    comparable_keys = ("schema_version", "threshold", "status", "counts", "similarity", "rows")
    differences: list[str] = []
    for key in comparable_keys:
        if report.get(key) != baseline.get(key):
            differences.append(key)
    return differences


def _read_baseline(path: Path) -> Mapping[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read Web strategy drift baseline {path}: {exc}") from exc
    if not isinstance(payload, Mapping):
        raise ValueError("Web strategy drift baseline must be an object")
    return payload


def _validate_dispositions(report: Mapping[str, Any], path: Path) -> list[str]:
    try:
        payload = _read_baseline(path)
    except ValueError as exc:
        return [str(exc)]
    if payload.get("schema_version") != 1:
        return ["Web strategy drift dispositions schema_version must be 1"]
    rows = payload.get("rows")
    if not isinstance(rows, list):
        return ["Web strategy drift dispositions rows must be a list"]
    allowed = {str(item) for item in payload.get("allowed_dispositions", [])}
    by_name: dict[str, Mapping[str, Any]] = {}
    failures: list[str] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            failures.append(f"dispositions.rows[{index}] must be an object")
            continue
        name = str(row.get("name") or "").strip()
        if not name or name in by_name:
            failures.append(f"dispositions.rows[{index}].name must be unique and non-empty")
        by_name[name] = row
        if str(row.get("disposition") or "") not in allowed:
            failures.append(f"dispositions.rows[{index}] has an unsupported disposition")
        if not str(row.get("canonical_path") or "").strip():
            failures.append(f"dispositions.rows[{index}].canonical_path must be non-empty")
        if not str(row.get("rationale") or "").strip():
            failures.append(f"dispositions.rows[{index}].rationale must be non-empty")
        if not str(row.get("next_review") or "").strip():
            failures.append(f"dispositions.rows[{index}].next_review must be non-empty")
    logic_drift = {
        str(row.get("name") or "")
        for row in report.get("rows", [])
        if isinstance(row, Mapping) and row.get("status") == "logic_drift"
    }
    missing = sorted(logic_drift - set(by_name), key=str.casefold)
    stale = sorted(set(by_name) - logic_drift, key=str.casefold)
    if missing:
        failures.append(f"logic drift owners missing disposition: {missing}")
    if stale:
        failures.append(f"dispositions reference non-logic-drift owners: {stale}")
    for name in sorted(logic_drift & set(by_name), key=str.casefold):
        report_row = next(
            row for row in report["rows"] if isinstance(row, Mapping) and row.get("name") == name
        )
        expected = str(report_row.get("canonical", {}).get("path") or "")
        actual = str(by_name[name].get("canonical_path") or "")
        if expected != actual:
            failures.append(f"{name}: disposition canonical_path does not match drift report")
    return failures


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Web strategy source identity and canonical drift.")
    parser.add_argument("--threshold", type=float, default=STRATEGY_CLUSTER_SIMILARITY_LIMIT)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--dispositions", type=Path, default=DEFAULT_DISPOSITIONS)
    parser.add_argument("--check-baseline", action="store_true")
    parser.add_argument("--update-baseline", action="store_true")
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--fail-on-logic-drift", action="store_true")
    args = parser.parse_args(argv)
    report = build_drift_report(ROOT, threshold=args.threshold)
    baseline_differences: list[str] = []
    if args.update_baseline:
        if report["status"] != "ok":
            print("[FAIL] cannot update a baseline with missing canonical Web strategies")
            return 1
        _write_json(args.baseline, report)
    if args.check_baseline:
        try:
            baseline_differences = compare_drift_baseline(report, _read_baseline(args.baseline))
        except ValueError as exc:
            print(f"[FAIL] {exc}")
            return 1
        disposition_failures = _validate_dispositions(report, args.dispositions)
        if disposition_failures:
            for failure in disposition_failures:
                print(f"[FAIL] {failure}")
            return 1
    if args.json_out is not None:
        _write_json(args.json_out, report)
    counts = report["counts"]
    print(
        f"[{report['status'].upper()}] web strategy drift: owners={counts['web_owners']} "
        f"canonical_missing={counts['canonical_missing']} in_sync={counts['in_sync']} "
        f"source_drift={counts['source_drift']} logic_drift={counts['logic_drift']}"
    )
    if report["status"] != "ok":
        return 1
    if baseline_differences:
        print(f"[FAIL] Web strategy drift baseline changed: {baseline_differences}")
        return 1
    if args.fail_on_logic_drift and counts["logic_drift"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
