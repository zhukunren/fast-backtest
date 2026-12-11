"""Verify published source bindings, or compare sources in a historical dual-library checkout."""

from __future__ import annotations

import argparse
import ast
import configparser
import difflib
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from statistics import median
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engines.registry import default_engine_catalog
from strategies.independence import STRATEGY_CLUSTER_SIMILARITY_LIMIT, normalized_signal_logic_tokens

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
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", pattern],
            cwd=str(root),
            capture_output=True,
            check=True,
        )
        return sorted(
            {
                name
                for value in completed.stdout.split(b"\0")
                if value
                if (root / (name := value.decode("utf-8").replace("\\", "/"))).is_file()
            },
            key=str.casefold,
        )
    except (OSError, subprocess.SubprocessError):
        return sorted(
            (path.relative_to(root).as_posix() for path in root.glob(pattern) if path.is_file()), key=str.casefold
        )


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
        candidates[identity] = sorted(
            candidates[identity],
            key=lambda item: (CANONICAL_ROOTS.index(str(Path(item).parent).replace("\\", "/")), item.casefold()),
        )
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
    try:
        canonical = _source_metrics(root / canonical_path, canonical_path)
    except (OSError, UnicodeError, SyntaxError) as exc:
        return {
            "name": identity,
            "web": {key: value for key, value in web.items() if key != "logic"},
            "canonical": None,
            "canonical_candidates": canonical_paths,
            "canonical_error": type(exc).__name__,
            "source_equal": False,
            "logic_similarity": None,
            "status": "canonical_missing",
        }
    similarity = difflib.SequenceMatcher(None, web["logic"], canonical["logic"], autojunk=False).ratio()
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


def _is_signal_web_owner(root: Path, web_path: str, *, engine_catalog=None) -> bool:
    """Keep the signal-source drift baseline separate from target-weight owners."""
    config_path = root / Path(web_path).parent / "config.ini"
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    try:
        parser.read(config_path, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeError):
        return True
    engine = parser.get("portfolio", "engine", fallback="slot_broker")
    catalog = default_engine_catalog() if engine_catalog is None else engine_catalog
    return not catalog.resolve(engine, "curve").uses_strategy_weights


def _published_report(root: Path, threshold: float, engine_catalog) -> dict[str, Any]:
    from core.strategy_catalog import original_generated_source, publication_directories, resolve_profile_source
    from web.library.metadata_contract import read_strategy_description_manifest

    library = root / "strategy_library"
    catalog = default_engine_catalog() if engine_catalog is None else engine_catalog
    rows, failures = [], []
    for owner in publication_directories(library / "published"):
        try:
            config = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
            with (owner / "config.ini").open(encoding="utf-8-sig") as stream:
                config.read_file(stream)
            module = config.get("strategy", "module").strip()
            engine = config.get("portfolio", "engine", fallback="").strip().casefold()
            if not engine:
                from config import get_config

                engine = str(get_config().portfolio.engine).strip().casefold()
            if engine not in catalog.definitions:
                raise ValueError(f"unsupported portfolio engine: {engine}")
            source = resolve_profile_source(owner, module, library=library)
            if source is None:
                raise ValueError("unresolved strategy module")
            if module.startswith("strategy_library.") and (owner / "strategy.py").exists():
                raise ValueError("duplicate strategy.py beside a shared source binding")
            tree = ast.parse(source.read_bytes(), filename=str(source))
            if not any(isinstance(node, ast.ClassDef) and node.name == "Strategy" for node in tree.body):
                raise ValueError("active strategy source must declare Strategy")
            description = read_strategy_description_manifest(owner, source)
            if description["status"] != "verified":
                raise ValueError(f"source-bound description: {description['status']}")
            original = original_generated_source(owner, source, library=library)
            if original is not None:
                raise ValueError(f"migration copy must bind to shared source {original.relative_to(root).as_posix()}")
            rows.append(
                {
                    "name": owner.name,
                    "module": module,
                    "source": source.relative_to(root).as_posix(),
                    "sha256": description["manifest"]["source"]["sha256"],
                    "status": "bound",
                }
            )
        except (OSError, SyntaxError, ValueError, configparser.Error) as exc:
            failures.append(f"{owner.name}: {exc}")
    return {
        "schema_version": 1,
        "validation_scope": "unified_catalog",
        "status": "blocked" if failures else "ok",
        "catalog_failures": failures,
        "threshold": threshold,
        "rows": rows,
        "counts": {
            "web_owners": len(rows) + len(failures),
            "in_sync": len(rows),
            "canonical_missing": len(failures),
            "source_drift": 0,
            "logic_drift": 0,
            "drift": len(failures),
        },
    }


def build_drift_report(
    root: Path = ROOT,
    *,
    threshold: float = STRATEGY_CLUSTER_SIMILARITY_LIMIT,
    current_catalog: bool = False,
    engine_catalog=None,
) -> dict[str, Any]:
    if (root / "src/core/strategy_catalog.py").exists() or (root / "strategy_library/published").is_dir():
        return _published_report(root, threshold, engine_catalog)
    # Config owns catalog membership. A deleted tracked file or old trust hash
    # is not an active entry; a remaining config with no source is an error.
    web_paths: list[str] = []
    catalog = default_engine_catalog() if engine_catalog is None else engine_catalog
    failures: list[str] = []
    for config_path in _repo_files(root, "web/strategy_library/*/config.ini"):
        if Path(config_path).parent.name.startswith(("_", ".")):
            continue
        parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
        try:
            parser.read(root / config_path, encoding="utf-8")
            if parser.get("strategy", "module", fallback="").strip() != "strategy.py":
                raise ValueError("catalog source must be owned local strategy.py")
            engine = parser.get("portfolio", "engine", fallback="").strip()
            if not engine or engine.casefold() not in catalog.definitions:
                raise ValueError("catalog must declare a supported portfolio engine")
            source = Path(config_path).with_name("strategy.py")
            if not (root / source).is_file():
                raise ValueError("active strategy source missing")
            tree = ast.parse((root / source).read_text(encoding="utf-8"), filename=source.as_posix())
            if not any(isinstance(node, ast.ClassDef) and node.name == "Strategy" for node in tree.body):
                raise ValueError("active strategy source must declare Strategy")
            if _is_signal_web_owner(root, source.as_posix(), engine_catalog=catalog):
                web_paths.append(source.as_posix())
        except (ValueError, SyntaxError, configparser.Error, OSError, UnicodeError) as exc:
            failures.append(f"{config_path}: {exc}")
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
        "status": "ok" if not failures and (current_catalog or counts["canonical_missing"] == 0) else "blocked",
        "validation_scope": "current_catalog" if current_catalog else "frozen_reference",
        "catalog_failures": failures,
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


def compare_drift_baseline(report: Mapping[str, Any], baseline: Mapping[str, Any]) -> list[str]:
    """Return stable, machine-readable differences from a frozen report."""

    comparable_keys = ("schema_version", "threshold", "status", "counts", "similarity", "rows")
    differences: list[str] = []
    for key in comparable_keys:
        if report.get(key) != baseline.get(key):
            differences.append(key)
    return differences


def catalog_changes(report: Mapping[str, Any], baseline: Mapping[str, Any]) -> dict[str, list[str]]:
    """Describe normal catalog lifecycle changes without rewriting its history."""
    current = {row["name"]: row for row in report["rows"]}
    previous = {row["name"]: row for row in baseline["rows"]}

    def changed(name: str) -> bool:
        if report.get("validation_scope") == "unified_catalog" and "web" in previous[name]:
            return current[name]["sha256"] != previous[name]["web"]["sha256"]
        return current[name] != previous[name]

    return {
        "added": sorted(current.keys() - previous.keys(), key=str.casefold),
        "removed": sorted(previous.keys() - current.keys(), key=str.casefold),
        "changed": sorted((name for name in current.keys() & previous.keys() if changed(name)), key=str.casefold),
    }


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
        report_row = next(row for row in report["rows"] if isinstance(row, Mapping) and row.get("name") == name)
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
    parser.add_argument(
        "--current-catalog",
        action="store_true",
        help="Validate current config-owned entries; report source drift and lifecycle changes as diagnostics.",
    )
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--fail-on-logic-drift", action="store_true")
    args = parser.parse_args(argv)
    if args.current_catalog and (args.check_baseline or args.update_baseline):
        parser.error("--current-catalog cannot check or rewrite a frozen baseline")
    report = build_drift_report(ROOT, threshold=args.threshold, current_catalog=args.current_catalog)
    if report["validation_scope"] == "unified_catalog" and (args.update_baseline or args.check_baseline):
        parser.error("frozen dual-library baselines must be used with their historical checkout")
    if args.current_catalog and args.baseline.is_file():
        report["catalog_changes"] = catalog_changes(report, _read_baseline(args.baseline))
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
    for failure in report["catalog_failures"]:
        print(f"[FAIL] {failure}")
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
