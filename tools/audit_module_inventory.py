"""Validate declared ownership and report automatically measured workspace counts."""

from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping

try:
    from module_inventory import DEFAULT_INVENTORY, render_tools_index, tool_entries, tool_paths_for_category
    from public_surface_metrics import collect_public_surface_metrics
except ModuleNotFoundError:
    from tools.module_inventory import DEFAULT_INVENTORY, render_tools_index, tool_entries, tool_paths_for_category
    from tools.public_surface_metrics import collect_public_surface_metrics


ROOT = Path(__file__).resolve().parents[1]
STATUS_VALUES = frozenset({"core", "optional", "experimental", "retired"})
MAIN_GUARD_RE = re.compile(r"if __name__\s*==\s*[\"']__main__[\"']")
INVENTORY_SOURCE_ROOTS = frozenset(
    {
        "app",
        "backtest",
        "config",
        "core",
        "data",
        "factor_library",
        "factor_runtime",
        "plugins",
        "quant_runtime",
        "runtime_lifecycle",
        "strategies",
        "strategy_library",
        "tests",
        "tests_support",
        "tools",
        "trading",
        "web",
    }
)
V1_CORE_IMPORT_ROOTS = frozenset(
    {"app", "backtest", "config", "core", "data", "runtime_lifecycle", "strategies", "strategy_library", "trading"}
)
EXPERIMENTAL_IMPORT_PREFIXES = (
    "factor_library",
    "factor_runtime",
    "tools.eswa_experiments",
    "tools.eswa_experiment_runner",
    "tools.eswa_freeze",
    "tools.eswa_protocol_audit",
    "tools.eswa_result_extract",
    "tools.paper_q2_study",
)


def _normalize(path: str | Path) -> str:
    return PurePosixPath(str(path).replace("\\", "/").strip()).as_posix().removeprefix("./")


def _matches(path: str, pattern: str) -> bool:
    path = _normalize(path)
    pattern = _normalize(pattern)
    if fnmatch.fnmatchcase(path, pattern):
        return True
    if pattern.endswith("/**") and path.startswith(pattern[:-3] + "/"):
        return True
    if "/**/" in pattern:
        prefix, suffix = pattern.split("/**/", 1)
        if fnmatch.fnmatchcase(path, f"{prefix}/{suffix}"):
            return True
    return False


def _git_python_paths(root: Path) -> list[str]:
    try:
        completed = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=str(root),
            capture_output=True,
            check=True,
        )
        values = completed.stdout.split(b"\0")
        return sorted(
            {
                _normalize(value.decode("utf-8", errors="surrogateescape"))
                for value in values
                if value
                and value.lower().endswith(b".py")
                and (root / _normalize(value.decode("utf-8", errors="surrogateescape"))).is_file()
            },
            key=str.casefold,
        )
    except (OSError, subprocess.SubprocessError):
        return sorted(
            {path.relative_to(root).as_posix() for path in root.rglob("*.py") if path.is_file()}, key=str.casefold
        )


def _is_audited_python_path(path: str) -> bool:
    parts = tuple(_normalize(path).casefold().split("/"))
    if not parts or not parts[-1].endswith(".py"):
        return False
    if parts[0] not in INVENTORY_SOURCE_ROOTS and path not in {"main.py", "conftest.py"}:
        return False
    return not any(part in {"__pycache__", "node_modules", "web_cache"} for part in parts)


def _read_inventory(path: Path) -> Mapping[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"failed to read inventory {path}: {exc}") from exc
    if not isinstance(payload, Mapping):
        raise ValueError("module inventory must be an object")
    return payload


def _validate_family_schema(payload: Mapping[str, Any], root: Path) -> list[str]:
    failures: list[str] = []
    if payload.get("schema_version") != 1:
        failures.append("schema_version must be 1")
    families = payload.get("module_families")
    if not isinstance(families, list) or not families:
        return ["module_families must be a non-empty list"]
    seen_ids: set[str] = set()
    for index, family in enumerate(families):
        label = f"module_families[{index}]"
        if not isinstance(family, Mapping):
            failures.append(f"{label} must be an object")
            continue
        family_id = str(family.get("id") or "").strip()
        if not family_id or family_id in seen_ids:
            failures.append(f"{label}.id must be unique and non-empty")
        seen_ids.add(family_id)
        status = str(family.get("status") or "").strip()
        if status not in STATUS_VALUES:
            failures.append(f"{label}.status is invalid: {status!r}")
        if not str(family.get("owner") or "").strip():
            failures.append(f"{label}.owner must be non-empty")
        for field_name in ("paths", "consumers", "tests"):
            values = family.get(field_name)
            if not isinstance(values, list) or not values or any(not str(item).strip() for item in values):
                failures.append(f"{label}.{field_name} must be a non-empty list")
        for item in family.get("tests", []):
            if not (root / str(item)).is_file():
                failures.append(f"{label}.tests references missing file: {item}")
    return failures


def _family_for_path(path: str, family: Mapping[str, Any]) -> bool:
    if not any(_matches(path, str(pattern)) for pattern in family.get("paths", [])):
        return False
    return not any(_matches(path, str(pattern)) for pattern in family.get("exclude_paths", []))


def _validate_path_ownership(payload: Mapping[str, Any], paths: Iterable[str]) -> list[str]:
    families = [item for item in payload.get("module_families", []) if isinstance(item, Mapping)]
    failures: list[str] = []
    for path in paths:
        owners = [str(family.get("id")) for family in families if _family_for_path(path, family)]
        if len(owners) != 1:
            failures.append(f"{path}: expected one module family, got {owners}")
    for family in families:
        for pattern in family.get("paths", []):
            if not any(_matches(path, str(pattern)) for path in paths):
                failures.append(f"{family.get('id')}: path pattern has no files: {pattern}")
    return failures


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module)
    return modules


def _validate_experimental_import_boundaries(paths: Iterable[str], root: Path) -> list[str]:
    failures: list[str] = []
    for relative in paths:
        first = relative.split("/", 1)[0]
        if first not in V1_CORE_IMPORT_ROOTS:
            continue
        try:
            imported = _imported_modules(root / relative)
        except (OSError, SyntaxError, UnicodeError) as exc:
            failures.append(f"{relative}: cannot inspect imports: {exc}")
            continue
        forbidden = sorted(
            module
            for module in imported
            if any(module == prefix or module.startswith(f"{prefix}.") for prefix in EXPERIMENTAL_IMPORT_PREFIXES)
        )
        if forbidden:
            failures.append(f"{relative}: V1 core imports experimental surface {forbidden}")
    return failures


def _strategy_contract(path: str, root: Path) -> tuple[str, tuple[str, ...]] | None:
    try:
        tree = ast.parse((root / path).read_text(encoding="utf-8"), filename=path)
    except (OSError, SyntaxError):
        return None
    if not any(isinstance(node, ast.ClassDef) and node.name == "Strategy" for node in tree.body):
        return None
    module_name = ".".join(PurePosixPath(path).with_suffix("").parts)
    try:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from strategies.api import load_strategy_descriptor

        descriptor = load_strategy_descriptor(module_name, reload_module=True)
    except Exception:
        return "unknown", ()
    mode = str(descriptor.strategy.STRATEGY_META.get("execution_mode", "panel")).strip().casefold()
    return mode, tuple(descriptor.requirements.capabilities)


def _workspace_counts(paths: list[str], root: Path, *, tool_entrypoints: list[str]) -> dict[str, Any]:
    tool_paths = [path for path in paths if path == "tools" or path.startswith("tools/")]
    direct = len(tool_entrypoints)
    strategy_paths = [
        path for path in paths if path.startswith("strategy_library/") or path.startswith("web/strategy_library/")
    ]
    strategy_contracts = [
        (path, contract) for path in strategy_paths if (contract := _strategy_contract(path, root)) is not None
    ]
    modes = [contract[0] for _, contract in strategy_contracts]
    capabilities = Counter(capability for _, contract in strategy_contracts for capability in contract[1])
    test_paths = [path for path in paths if path.startswith("tests/") or path.startswith("web/tests/")]
    return {
        "tools": {
            "python_files": len(tool_paths),
            "direct_entrypoints": direct,
            "internal_modules": len(tool_paths) - direct,
        },
        "strategies": {
            "loaded_owners": len(modes),
            "panel": modes.count("panel"),
            "single": modes.count("single"),
            "fixed_rebalance": modes.count("fixed_rebalance"),
            "web_owners": sum(path.startswith("web/strategy_library/") for path, _ in strategy_contracts),
            "capabilities": dict(sorted(capabilities.items(), key=lambda item: item[0].casefold())),
        },
        "tests": {
            "python_files": len(test_paths),
            "root_tests": sum(path.startswith("tests/") for path in test_paths),
            "web_tests": sum(path.startswith("web/tests/") for path in test_paths),
        },
    }


def _tool_entrypoints(paths: Iterable[str], root: Path) -> list[str]:
    direct: list[str] = []
    for path in paths:
        try:
            if MAIN_GUARD_RE.search((root / path).read_text(encoding="utf-8-sig")):
                direct.append(path)
        except OSError:
            continue
    return sorted(direct, key=str.casefold)


def _validate_tool_entrypoint_policy(payload: Mapping[str, Any], *, tool_entrypoints: list[str]) -> list[str]:
    try:
        entries = tool_entries(payload)
    except ValueError as exc:
        return [str(exc)]
    actual = set(tool_entrypoints)
    classified = {path for path, entry in entries.items() if entry["category"] != "internal"}
    failures: list[str] = []
    missing = sorted(actual - classified, key=str.casefold)
    stale = sorted(classified - actual, key=str.casefold)
    if missing:
        failures.append(f"tool entrypoints missing category: {missing}")
    if stale:
        failures.append(f"tool entrypoint policy references non-entrypoint: {stale}")
    return failures


def _validate_quality_sources(payload: Mapping[str, Any], root: Path) -> list[str]:
    quality = payload.get("quality_sources")
    if not isinstance(quality, Mapping):
        return ["quality_sources must be an object"]
    manifest_path = root / str(quality.get("coverage_manifest") or "")
    try:
        coverage = json.loads(manifest_path.read_text(encoding="utf-8"))
        actual_floors = coverage["overall"]["floors"]
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        return [f"coverage manifest is not readable: {exc}"]
    expected_floors = quality.get("coverage_floors")
    if not isinstance(expected_floors, Mapping):
        return ["quality_sources.coverage_floors must be an object"]
    failures = []
    for key in ("statement", "branch", "combined"):
        if expected_floors.get(key) != actual_floors.get(key):
            failures.append(
                f"coverage floor {key}: expected={expected_floors.get(key)!r} actual={actual_floors.get(key)!r}"
            )
    return failures


def _public_surface_metrics(payload: Mapping[str, Any], root: Path) -> dict[str, Any]:
    surface = payload.get("public_surface_metrics")
    if not isinstance(surface, Mapping):
        return {"failures": ["public_surface_metrics must be an object"]}
    try:
        public_cli = tool_paths_for_category(payload, "public")
    except ValueError:
        public_cli = []  # The policy validator reports the malformed registry.
    facades = surface.get("facade_modules")
    compatibility = surface.get("compatibility_entries")
    failures: list[str] = []
    if not isinstance(public_cli, list):
        public_cli = []
    if not isinstance(facades, list):
        failures.append("public_surface_metrics.facade_modules must be a list")
        facades = []
    if not isinstance(compatibility, list):
        failures.append("public_surface_metrics.compatibility_entries must be a list")
        compatibility = []
    actual = collect_public_surface_metrics(
        root=root, public_cli_paths=public_cli, facade_modules=facades, compatibility_entries=compatibility
    )
    actual["failures"].extend(failures)
    return actual


def audit_inventory(inventory_path: str | Path = DEFAULT_INVENTORY, *, root: Path = ROOT) -> dict[str, Any]:
    path = Path(inventory_path).expanduser().resolve()
    failures: list[str] = []
    try:
        payload = _read_inventory(path)
    except ValueError as exc:
        return {"ok": False, "inventory": str(path), "failures": [str(exc)]}
    failures.extend(_validate_family_schema(payload, root))
    python_paths = [path for path in _git_python_paths(root) if _is_audited_python_path(path)]
    failures.extend(_validate_path_ownership(payload, python_paths))
    failures.extend(_validate_experimental_import_boundaries(python_paths, root))
    tool_entrypoints = _tool_entrypoints([path for path in python_paths if path.startswith("tools/")], root)
    actual_counts = _workspace_counts(python_paths, root, tool_entrypoints=tool_entrypoints)
    failures.extend(_validate_tool_entrypoint_policy(payload, tool_entrypoints=tool_entrypoints))
    try:
        missing_modules = sorted(set(tool_entries(payload)) - set(python_paths), key=str.casefold)
        if missing_modules:
            failures.append(f"tool registry references missing modules: {missing_modules}")
    except ValueError:
        pass  # The policy validator already reports malformed records.
    failures.extend(_validate_quality_sources(payload, root))
    surface_metrics = _public_surface_metrics(payload, root)
    failures.extend(surface_metrics["failures"])
    return {
        "ok": not failures,
        "inventory": str(path),
        "python_files": len(python_paths),
        "module_family_count": len(payload.get("module_families", [])),
        "counts": actual_counts,
        "public_surface_metrics": surface_metrics,
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit the machine-readable module inventory.")
    parser.add_argument("--inventory", type=Path, default=DEFAULT_INVENTORY)
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument(
        "--write-index", action="store_true", help="Regenerate tools/INDEX.md from the registry and source."
    )
    args = parser.parse_args(argv)
    if args.write_index:
        (ROOT / "tools" / "INDEX.md").write_text(
            render_tools_index(ROOT, entries=tool_entries(_read_inventory(args.inventory))), encoding="utf-8"
        )
    payload = audit_inventory(args.inventory, root=ROOT)
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    if payload["failures"]:
        for failure in payload["failures"]:
            print(f"[FAIL] {failure}")
        return 1
    if not args.quiet:
        counts = payload["counts"]
        print(
            f"[OK] module inventory: families={payload['module_family_count']} "
            f"python={payload['python_files']} tools={counts['tools']['python_files']} "
            f"strategies={counts['strategies']['loaded_owners']} tests={counts['tests']['python_files']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
