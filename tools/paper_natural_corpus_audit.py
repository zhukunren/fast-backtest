"""Audit the frozen 120-cell LLM corpus against executable V1 interfaces."""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from collections import Counter
from importlib import metadata
from pathlib import Path, PurePosixPath
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
ANALYSIS_PATH = ROOT / "paper" / "control_plane" / "evidence" / "llm_conformance_analysis.json"
AUDIT_PROTOCOL_PATH = ROOT / "paper" / "control_plane" / "natural_corpus_audit_protocol.json"
SOURCE_MANIFEST_PATH = ROOT / "paper" / "control_plane" / "generated_sources" / "manifest.json"
DEFAULT_RAW_ROOT = ROOT / "output" / "paper_control_plane" / "llm_conformance"
DEFAULT_WORK_ROOT = ROOT / "output" / "paper_control_plane" / "natural_corpus_audit"
DEFAULT_OUTPUT = ROOT / "paper" / "control_plane" / "evidence" / "natural_corpus_runtime_audit.json"
EXPECTED_ANALYSIS_SHA256 = "6e5ecca98d5897989f8f746b4789badcaf74ba6eee54441754154bdcd2ada55b"
EXPECTED_CELL_COUNT = 120
RUFF_SELECT = "E9,F63,F7,F82"
CONDITIONS = ("minimal_interface", "control_plane_contract")
_CONDITION_RE = re.compile(r"[a-z0-9][a-z0-9_]*\Z")
_TASK_RE = re.compile(r"t[0-9]{2}\Z")
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
REPOSITORY_STRATEGY_DIRECTORIES = (
    ROOT / "strategy_library" / "builtin",
    ROOT / "strategy_library" / "custom",
    ROOT / "strategy_library" / "generated",
    ROOT / "strategy_library" / "validated",
)
REPOSITORY_STRATEGY_EXCLUDES = {"__init__.py", "common.py"}
EVALUATOR_FILES = (
    AUDIT_PROTOCOL_PATH,
    Path(__file__).resolve(),
    ROOT / "tools" / "paper_runtime_oracle.py",
    ROOT / "tests_support" / "paper_runtime_oracles.py",
    ROOT / "strategies" / "strategy_loader.py",
    ROOT / "strategies" / "static_check.py",
    ROOT / "strategies" / "code_security.py",
    ROOT / "core" / "strategy_spec.py",
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(Path(path).read_bytes())


def _stable_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str)
    return _sha256_bytes(payload.encode("utf-8"))


def _load_json(path: Path) -> dict[str, Any]:
    source = Path(path)
    try:
        text = source.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"JSON must be UTF-8: {path}") from exc

    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key in {path}: {key}")
            result[key] = value
        return result

    payload = json.loads(text, object_pairs_hook=reject_duplicate_keys)
    if not isinstance(payload, dict):
        raise ValueError(f"JSON object required: {path}")
    return payload


def _sort_key(value: str | Path) -> tuple[str, str]:
    text = value.as_posix() if isinstance(value, Path) else str(value).replace("\\", "/")
    return text.casefold(), text


def _is_link_like(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    return bool(is_junction is not None and is_junction())


def _absolute(path: Path) -> Path:
    return Path(os.path.abspath(os.fspath(path)))


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _reject_link_components(root: Path, path: Path, *, label: str) -> None:
    root = _absolute(root)
    path = _absolute(path)
    if not _is_relative_to(path, root):
        raise ValueError(f"{label} escapes its source root: {path}")
    current = Path(root.anchor)
    for part in root.parts[1:]:
        current = current / part
        if _is_link_like(current):
            raise ValueError(f"linked paths are not allowed for {label}: {current}")
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        if _is_link_like(current):
            raise ValueError(f"linked paths are not allowed for {label}: {current}")


def _require_sha256(value: object, *, label: str) -> str:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{label} must be a lowercase SHA-256 digest")
    return value


def _cell_identity(row: Mapping[str, Any], *, label: str) -> tuple[str, str, int, str]:
    condition = row.get("condition")
    task_id = row.get("task_id")
    replicate = row.get("replicate")
    cell_id = row.get("cell_id")
    if not isinstance(condition, str) or _CONDITION_RE.fullmatch(condition) is None:
        raise ValueError(f"{label} has an invalid condition")
    if not isinstance(task_id, str) or _TASK_RE.fullmatch(task_id) is None:
        raise ValueError(f"{label} has an invalid task_id")
    if type(replicate) is not int or not 1 <= replicate <= 99:
        raise ValueError(f"{label} has an invalid replicate")
    expected_cell_id = f"{task_id}|{condition}|r{replicate:02d}"
    if cell_id != expected_cell_id:
        raise ValueError(f"{label} cell_id does not match condition/task/replicate")
    return condition, task_id, replicate, expected_cell_id


def _analysis_cells(analysis_path: Path) -> tuple[dict[str, Mapping[str, Any]], str]:
    analysis_hash = _sha256_file(analysis_path)
    if analysis_hash != EXPECTED_ANALYSIS_SHA256:
        raise ValueError("the frozen LLM analysis hash does not match the Q3 protocol binding")
    analysis = _load_json(analysis_path)
    manifest = analysis.get("cell_manifest")
    if not isinstance(manifest, list) or len(manifest) != EXPECTED_CELL_COUNT:
        raise ValueError(f"the frozen cell manifest must contain exactly {EXPECTED_CELL_COUNT} cells")

    by_id: dict[str, Mapping[str, Any]] = {}
    identities: set[tuple[str, str, int]] = set()
    folded_ids: dict[str, str] = {}
    for index, item in enumerate(manifest):
        if not isinstance(item, Mapping):
            raise ValueError("cell manifest entries must be objects")
        condition, task_id, replicate, cell_id = _cell_identity(
            item, label=f"analysis cell {index}"
        )
        identity = (condition, task_id, replicate)
        previous = folded_ids.get(cell_id.casefold())
        if cell_id in by_id or identity in identities or previous is not None:
            raise ValueError(f"analysis contains duplicate cell: {cell_id}")
        _require_sha256(item.get("result_sha256"), label=f"analysis {cell_id} result_sha256")
        evaluation = item.get("evaluation", {})
        if not isinstance(evaluation, Mapping):
            raise ValueError(f"analysis {cell_id} evaluation must be an object")
        category = item.get("category")
        if not isinstance(category, str):
            raise ValueError(f"analysis {cell_id} category must be a string")
        by_id[cell_id] = item
        identities.add(identity)
        folded_ids[cell_id.casefold()] = cell_id
    return by_id, analysis_hash


def _source_relative_path(value: object, *, label: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or "\\" in value:
        raise ValueError(f"{label} must be a non-empty POSIX relative path")
    relative = PurePosixPath(value)
    if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts):
        raise ValueError(f"{label} must remain within the generated source root")
    if relative.as_posix() != value:
        raise ValueError(f"{label} is not a normalized POSIX path")
    return relative


def _enumerate_python_sources(source_root: Path) -> list[str]:
    source_root = _absolute(source_root)
    if _is_link_like(source_root) or not source_root.is_dir():
        raise ValueError("generated source root must be a link-free directory")
    found: list[str] = []

    def visit(directory: Path) -> None:
        try:
            names = sorted(os.listdir(directory), key=str.casefold)
        except OSError as exc:
            raise ValueError(f"cannot enumerate generated source directory: {directory}") from exc
        folded_names: dict[str, str] = {}
        for name in names:
            previous = folded_names.get(name.casefold())
            if previous is not None:
                raise ValueError(
                    f"case-insensitive path collision in generated sources: {previous} and {name}"
                )
            folded_names[name.casefold()] = name
            child = directory / name
            if _is_link_like(child):
                raise ValueError(f"linked paths are not allowed in generated sources: {child}")
            if child.is_dir():
                visit(child)
            elif child.is_file():
                if child.suffix.casefold() == ".py":
                    found.append(child.relative_to(source_root).as_posix())
            else:
                raise ValueError(f"generated source tree contains a non-regular path: {child}")

    visit(source_root)
    return sorted(found, key=_sort_key)


def _relative_repo_path(path: Path) -> str:
    return Path(path).resolve().relative_to(ROOT).as_posix()


def _portable_path(path: Path) -> str:
    absolute = _absolute(Path(path))
    try:
        return absolute.relative_to(ROOT).as_posix()
    except ValueError:
        return absolute.as_posix()


def _evaluator_identity() -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    for path in sorted(EVALUATOR_FILES, key=lambda value: _relative_repo_path(value).casefold()):
        if not path.is_file():
            raise FileNotFoundError(f"audit evaluator dependency is missing: {path}")
        files.append(
            {
                "bytes": path.stat().st_size,
                "path": _relative_repo_path(path),
                "sha256": _sha256_file(path),
            }
        )
    return {"files": files}


def _runtime_environment_identity() -> dict[str, Any]:
    dependency_versions: dict[str, str] = {}
    for distribution in ("numpy", "pandas"):
        try:
            dependency_versions[distribution] = metadata.version(distribution)
        except metadata.PackageNotFoundError:
            dependency_versions[distribution] = "not-installed"
    return {
        "dependencies": dependency_versions,
        "os": platform.platform(),
        "python_implementation": platform.python_implementation(),
        "python_version": platform.python_version(),
    }


def _git_bytes(*args: str) -> bytes:
    completed = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        check=False,
        timeout=60,
    )
    if completed.returncode != 0:
        message = completed.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git identity command failed: {' '.join(args)}: {message}")
    return bytes(completed.stdout)


def _repository_identity() -> dict[str, Any]:
    commit = _git_bytes("rev-parse", "HEAD").decode("ascii").strip()
    tree = _git_bytes("rev-parse", "HEAD^{tree}").decode("ascii").strip()
    tracked_diff = _git_bytes("-c", "core.quotepath=false", "diff", "--binary", "--no-ext-diff", "HEAD", "--")
    raw_status = _git_bytes("-c", "core.quotepath=false", "status", "--short", "--untracked-files=all")
    status_lines = sorted(
        (line for line in raw_status.decode("utf-8", errors="replace").splitlines() if line),
        key=str.casefold,
    )
    normalized_status = ("\n".join(status_lines) + ("\n" if status_lines else "")).encode("utf-8")
    return {
        "commit": commit,
        "dirty": bool(status_lines),
        "head_tree": tree,
        "status_entry_count": len(status_lines),
        "status_sha256": _sha256_bytes(normalized_status),
        "tracked_diff_sha256": _sha256_bytes(tracked_diff),
    }


def _result_path(raw_root: Path, cell: Mapping[str, Any]) -> Path:
    return (
        Path(raw_root)
        / str(cell["condition"])
        / str(cell["task_id"])
        / f"r{int(cell['replicate']):02d}"
        / "result.json"
    )


def _load_cells_from_source_manifest(
    *,
    analysis_path: Path,
    analysis_by_id: Mapping[str, Mapping[str, Any]],
    analysis_sha256: str,
    source_manifest_path: Path,
) -> list[dict[str, Any]]:
    manifest_path = _absolute(Path(source_manifest_path))
    source_root = manifest_path.parent
    _reject_link_components(source_root, manifest_path, label="generated source manifest")
    if not manifest_path.is_file():
        raise FileNotFoundError(f"generated source manifest is missing: {manifest_path}")
    manifest = _load_json(manifest_path)
    if manifest.get("artifact_type") != "llm_conformance_generated_source_manifest":
        raise ValueError("unexpected generated source manifest artifact_type")
    if manifest.get("schema_version") != 1:
        raise ValueError("generated source manifest must use schema version 1")
    if manifest.get("cell_count") != EXPECTED_CELL_COUNT:
        raise ValueError(f"generated source manifest cell_count must be {EXPECTED_CELL_COUNT}")

    analysis_binding = manifest.get("analysis")
    if not isinstance(analysis_binding, Mapping):
        raise ValueError("generated source manifest analysis binding must be an object")
    bound_analysis_hash = _require_sha256(
        analysis_binding.get("sha256"), label="generated source manifest analysis.sha256"
    )
    if bound_analysis_hash != analysis_sha256:
        raise ValueError("generated source manifest analysis hash mismatch")
    bound_analysis_path = analysis_binding.get("path")
    if not isinstance(bound_analysis_path, str) or not bound_analysis_path:
        raise ValueError("generated source manifest analysis.path must be a non-empty string")
    bound_path = Path(bound_analysis_path)
    bound_path = _absolute(bound_path if bound_path.is_absolute() else ROOT / bound_path)
    if bound_path != _absolute(Path(analysis_path)):
        raise ValueError("generated source manifest analysis path mismatch")

    rows = manifest.get("files")
    if not isinstance(rows, list) or len(rows) != EXPECTED_CELL_COUNT:
        raise ValueError(
            f"generated source manifest files must contain exactly {EXPECTED_CELL_COUNT} cells"
        )
    row_paths: list[str] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ValueError(f"generated source manifest file {index} must be an object")
        path_value = row.get("path")
        if not isinstance(path_value, str):
            raise ValueError(f"generated source manifest file {index} path must be a string")
        row_paths.append(path_value)
    if row_paths != sorted(row_paths, key=_sort_key):
        raise ValueError("generated source manifest files must be casefold sorted by path")
    folded_paths: dict[str, str] = {}
    for path_value in row_paths:
        previous = folded_paths.get(path_value.casefold())
        if previous is not None:
            raise ValueError(
                f"case-insensitive source manifest path collision: {previous} and {path_value}"
            )
        folded_paths[path_value.casefold()] = path_value

    manifest_by_id: dict[str, Mapping[str, Any]] = {}
    for index, item in enumerate(rows):
        assert isinstance(item, Mapping)
        _condition, _task_id, _replicate, cell_id = _cell_identity(
            item, label=f"generated source manifest file {index}"
        )
        if cell_id in manifest_by_id:
            raise ValueError(f"generated source manifest contains duplicate cell: {cell_id}")
        manifest_by_id[cell_id] = item

    analysis_ids = set(analysis_by_id)
    manifest_ids = set(manifest_by_id)
    if manifest_ids != analysis_ids:
        missing = sorted(analysis_ids - manifest_ids, key=_sort_key)
        extra = sorted(manifest_ids - analysis_ids, key=_sort_key)
        raise ValueError(f"source manifest cell set mismatch: missing={missing}, extra={extra}")

    cells: list[dict[str, Any]] = []
    for index, item in enumerate(rows):
        assert isinstance(item, Mapping)
        condition, task_id, replicate, cell_id = _cell_identity(
            item, label=f"generated source manifest file {index}"
        )
        analysis_item = analysis_by_id[cell_id]
        expected_result_hash = _require_sha256(
            item.get("result_sha256"), label=f"generated source {cell_id} result_sha256"
        )
        if expected_result_hash != analysis_item.get("result_sha256"):
            raise ValueError(f"result_sha256 mismatch for cell: {cell_id}")
        for field, observed in (
            ("condition", condition),
            ("task_id", task_id),
            ("replicate", replicate),
            ("category", item.get("category")),
        ):
            if observed != analysis_item.get(field):
                raise ValueError(f"generated source manifest {field} mismatch for cell: {cell_id}")

        relative = _source_relative_path(item.get("path"), label=f"generated source {cell_id} path")
        expected_relative = PurePosixPath(condition) / task_id / f"r{replicate:02d}.py"
        if relative != expected_relative:
            raise ValueError(f"generated source path does not match cell identity: {cell_id}")
        source_path = _absolute(source_root.joinpath(*relative.parts))
        _reject_link_components(source_root, source_path, label=f"generated source {cell_id}")
        if not source_path.is_file():
            raise FileNotFoundError(f"generated source is missing: {relative.as_posix()}")
        source_bytes = source_path.read_bytes()
        expected_bytes = item.get("bytes")
        if type(expected_bytes) is not int or expected_bytes < 0:
            raise ValueError(f"generated source {cell_id} bytes must be a non-negative integer")
        if len(source_bytes) != expected_bytes:
            raise ValueError(f"source byte length mismatch for cell: {cell_id}")
        expected_source_hash = _require_sha256(
            item.get("sha256"), label=f"generated source {cell_id} sha256"
        )
        if _sha256_bytes(source_bytes) != expected_source_hash:
            raise ValueError(f"source hash mismatch for cell: {cell_id}")
        try:
            source = source_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"generated source is not UTF-8: {cell_id}") from exc
        if not source:
            raise ValueError(f"generated source is empty: {cell_id}")
        evaluation = analysis_item.get("evaluation", {})
        assert isinstance(evaluation, Mapping)
        cells.append(
            {
                "cell_id": cell_id,
                "task_id": task_id,
                "category": str(item["category"]),
                "condition": condition,
                "replicate": replicate,
                "source_path": source_path,
                "result_sha256": expected_result_hash,
                "source": source,
                "source_bytes": source_bytes,
                "source_sha256": expected_source_hash,
                "original_evaluation": dict(evaluation),
            }
        )

    actual_paths = _enumerate_python_sources(source_root)
    if actual_paths != sorted(row_paths, key=_sort_key):
        expected_set = set(row_paths)
        actual_set = set(actual_paths)
        missing = sorted(expected_set - actual_set, key=_sort_key)
        extra = sorted(actual_set - expected_set, key=_sort_key)
        raise ValueError(f"generated Python source set mismatch: missing={missing}, extra={extra}")
    return sorted(
        cells,
        key=lambda row: (row["condition"].casefold(), row["task_id"], row["replicate"]),
    )


def _load_cells_from_raw_results(
    *, raw_root: Path, analysis_by_id: Mapping[str, Mapping[str, Any]]
) -> list[dict[str, Any]]:
    raw_root = _absolute(Path(raw_root))
    if _is_link_like(raw_root) or not raw_root.is_dir():
        raise FileNotFoundError(f"raw result root is missing or linked: {raw_root}")
    cells: list[dict[str, Any]] = []
    for cell_id in sorted(analysis_by_id, key=_sort_key):
        item = analysis_by_id[cell_id]
        result_path = _absolute(_result_path(raw_root, item))
        _reject_link_components(raw_root, result_path, label=f"raw result {cell_id}")
        expected_hash = str(item["result_sha256"])
        if not result_path.is_file() or _sha256_file(result_path) != expected_hash:
            raise ValueError(f"raw result binding failed: {cell_id}")
        result = _load_json(result_path)
        response = result.get("response")
        if not isinstance(response, Mapping):
            raise ValueError(f"raw result has no response object: {cell_id}")
        source = response.get("code")
        if not isinstance(source, str) or not source:
            raise ValueError(f"raw result has no source: {cell_id}")
        source_bytes = source.encode("utf-8")
        evaluation = item.get("evaluation", {})
        assert isinstance(evaluation, Mapping)
        cells.append(
            {
                "cell_id": cell_id,
                "task_id": str(item["task_id"]),
                "category": str(item["category"]),
                "condition": str(item["condition"]),
                "replicate": int(item["replicate"]),
                "source_path": result_path,
                "result_sha256": expected_hash,
                "source": source,
                "source_bytes": source_bytes,
                "source_sha256": _sha256_bytes(source_bytes),
                "original_evaluation": dict(evaluation),
            }
        )
    return sorted(
        cells,
        key=lambda row: (row["condition"].casefold(), row["task_id"], row["replicate"]),
    )


def load_frozen_cells(
    *,
    analysis_path: Path,
    source_manifest_path: Path = SOURCE_MANIFEST_PATH,
    raw_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Load the frozen corpus from committed sources, or an explicitly selected raw root."""

    analysis_by_id, analysis_sha256 = _analysis_cells(Path(analysis_path))
    if raw_root is not None:
        return _load_cells_from_raw_results(raw_root=raw_root, analysis_by_id=analysis_by_id)
    return _load_cells_from_source_manifest(
        analysis_path=Path(analysis_path),
        analysis_by_id=analysis_by_id,
        analysis_sha256=analysis_sha256,
        source_manifest_path=Path(source_manifest_path),
    )


def _literal_strategy_sort_spec(tree: ast.AST) -> Any | None:
    bodies = [getattr(tree, "body", [])]
    bodies.extend(
        node.body
        for node in getattr(tree, "body", [])
        if isinstance(node, ast.ClassDef) and node.name == "Strategy"
    )
    for node in (item for body in bodies for item in body):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if not any(isinstance(target, ast.Name) and target.id == "STRATEGY_META" for target in targets):
            continue
        if not isinstance(node.value, ast.Dict):
            return None
        for key_node, value_node in zip(node.value.keys, node.value.values):
            if key_node is None:
                continue
            try:
                key = ast.literal_eval(key_node)
            except (TypeError, ValueError):
                continue
            if key != "sort_spec":
                continue
            try:
                return ast.literal_eval(value_node)
            except (TypeError, ValueError):
                return None
        return None
    return None


def inspect_v1_interface(source: str) -> dict[str, Any]:
    try:
        tree = ast.parse(source, filename="<natural_llm_candidate>")
    except SyntaxError as exc:
        return {
            "syntax_ok": False,
            "v1_strategy_binding_present": False,
            "sort_spec_shape_valid": False,
            "import_modules": [],
            "unresolved_import_modules": [],
            "interface_binding_gate": False,
            "error": str(exc),
        }
    binding_present = False
    modules: set[str] = set()
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.ClassDef) and node.name == "Strategy":
            binding_present = True
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(target, ast.Name) and target.id == "Strategy" for target in targets):
                binding_present = True
        elif isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.module != "__future__":
            modules.add(node.module)
    unresolved: list[str] = []
    for module in sorted(modules, key=str.casefold):
        try:
            found = importlib.util.find_spec(module) is not None
        except (ImportError, ModuleNotFoundError, AttributeError, ValueError):
            found = False
        if not found:
            unresolved.append(module)
    sort_spec = _literal_strategy_sort_spec(tree)
    sort_spec_valid = isinstance(sort_spec, str) or (
        isinstance(sort_spec, (list, tuple)) and bool(sort_spec)
    )
    return {
        "syntax_ok": True,
        "v1_strategy_binding_present": binding_present,
        "sort_spec_shape_valid": sort_spec_valid,
        "import_modules": sorted(modules, key=str.casefold),
        "unresolved_import_modules": unresolved,
        "interface_binding_gate": bool(binding_present and sort_spec_valid and not unresolved),
        "error": "",
    }


def _ruff_version(executable: str) -> str:
    completed = subprocess.run(
        [executable, "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=30,
    )
    return str(completed.stdout or "").strip()


def run_ruff(source_path: Path, *, executable: str) -> dict[str, Any]:
    completed = subprocess.run(
        [
            executable,
            "check",
            "--no-cache",
            "--select",
            RUFF_SELECT,
            "--output-format",
            "json",
            str(source_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=30,
    )
    diagnostics: list[dict[str, Any]] = []
    if completed.stdout.strip():
        loaded = json.loads(completed.stdout)
        if isinstance(loaded, list):
            diagnostics = [dict(item) for item in loaded if isinstance(item, Mapping)]
    codes = sorted({str(item.get("code") or "") for item in diagnostics if str(item.get("code") or "")}, key=str.casefold)
    return {
        "returncode": int(completed.returncode),
        "passed": int(completed.returncode) == 0,
        "diagnostic_count": len(diagnostics),
        "diagnostic_codes": codes,
    }


def run_runtime_oracle(
    source_path: Path,
    *,
    json_out: Path,
    timeout_sec: int,
) -> dict[str, Any]:
    command = [
        sys.executable,
        str(ROOT / "tools" / "paper_runtime_oracle.py"),
        str(source_path),
        "--json-out",
        str(json_out),
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=max(1, int(timeout_sec)),
        )
    except subprocess.TimeoutExpired:
        return {
            "all_passed": False,
            "checks": {},
            "issue_codes": ["runtime_oracle_timeout"],
            "process_returncode": 124,
        }
    if not json_out.is_file():
        error_tail = str(completed.stderr or completed.stdout or "").strip().splitlines()[-1:]
        return {
            "all_passed": False,
            "checks": {},
            "issue_codes": ["runtime_oracle_report_missing"],
            "process_returncode": int(completed.returncode),
            "process_error": error_tail[0][:500] if error_tail else "",
        }
    report = _load_json(json_out)
    report["process_returncode"] = int(completed.returncode)
    report.pop("source_path", None)
    return report


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_condition: dict[str, Any] = {}
    for condition in CONDITIONS:
        selected = [row for row in rows if row["condition"] == condition]
        interface_codes: Counter[str] = Counter()
        runtime_codes: Counter[str] = Counter()
        for row in selected:
            interface_codes.update(row["interface"]["unresolved_import_modules"])
            runtime_codes.update(row["runtime"].get("issue_codes", []))
        by_condition[condition] = {
            "run_count": len(selected),
            "original_static_security_full_conformance_count": sum(
                bool(row["original_evaluation"].get("full_conformance")) for row in selected
            ),
            "ruff_baseline_pass_count": sum(bool(row["ruff"]["passed"]) for row in selected),
            "v1_strategy_binding_present_count": sum(
                bool(row["interface"]["v1_strategy_binding_present"]) for row in selected
            ),
            "sort_spec_shape_valid_count": sum(bool(row["interface"]["sort_spec_shape_valid"]) for row in selected),
            "imports_resolved_count": sum(not row["interface"]["unresolved_import_modules"] for row in selected),
            "interface_binding_gate_pass_count": sum(
                bool(row["interface"]["interface_binding_gate"]) for row in selected
            ),
            "native_v1_load_count": sum(bool(row["runtime"].get("checks", {}).get("native_v1_load")) for row in selected),
            "runtime_oracle_all_passed_count": sum(bool(row["runtime"].get("all_passed")) for row in selected),
            "unresolved_import_module_counts": dict(sorted(interface_codes.items(), key=lambda item: item[0].casefold())),
            "runtime_issue_code_counts": dict(sorted(runtime_codes.items(), key=lambda item: item[0].casefold())),
        }
    return by_condition


def repository_strategy_paths() -> list[Path]:
    paths = [
        path.resolve()
        for directory in REPOSITORY_STRATEGY_DIRECTORIES
        for path in directory.glob("*.py")
        if path.name not in REPOSITORY_STRATEGY_EXCLUDES and not path.name.startswith("_")
    ]
    return sorted(paths, key=lambda path: str(path.relative_to(ROOT)).casefold())


def _audit_repository_controls(
    *,
    work_root: Path,
    ruff: str,
    timeout_sec: int,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for index, source_path in enumerate(repository_strategy_paths(), start=1):
        relative = source_path.relative_to(ROOT).as_posix()
        source = source_path.read_text(encoding="utf-8")
        control_dir = work_root / "repository_controls" / f"c{index:02d}"
        control_dir.mkdir(parents=True, exist_ok=True)
        copied_source = control_dir / "candidate.py"
        copied_source.write_text(source, encoding="utf-8")
        rows.append(
            {
                "source_path": relative,
                "source_sha256": _sha256_bytes(source.encode("utf-8")),
                "interface": inspect_v1_interface(source),
                "ruff": run_ruff(copied_source, executable=ruff),
                "runtime": run_runtime_oracle(
                    copied_source,
                    json_out=control_dir / "runtime.json",
                    timeout_sec=int(timeout_sec),
                ),
            }
        )
    return {
        "selection_rule": (
            "all non-private .py files below strategy_library/{builtin,custom,generated,validated}, "
            "excluding __init__.py and common.py"
        ),
        "module_count": len(rows),
        "ruff_baseline_pass_count": sum(bool(row["ruff"]["passed"]) for row in rows),
        "interface_binding_gate_pass_count": sum(
            bool(row["interface"]["interface_binding_gate"]) for row in rows
        ),
        "native_v1_load_count": sum(
            bool(row["runtime"].get("checks", {}).get("native_v1_load")) for row in rows
        ),
        "runtime_oracle_all_passed_count": sum(bool(row["runtime"].get("all_passed")) for row in rows),
        "rows": rows,
        "role": "same-repository natural strategy controls; not an external or independently labeled corpus",
    }


def run_audit(
    *,
    analysis_path: Path,
    work_root: Path,
    source_manifest_path: Path = SOURCE_MANIFEST_PATH,
    raw_root: Path | None = None,
    timeout_sec: int = 30,
    limit: int = 0,
) -> dict[str, Any]:
    audit_protocol = _load_json(AUDIT_PROTOCOL_PATH)
    if audit_protocol.get("artifact_type") != "retrospective_natural_corpus_audit_protocol":
        raise ValueError("unexpected natural-corpus audit protocol type")
    if audit_protocol.get("status") != "post_hoc_specification":
        raise ValueError("the natural-corpus audit protocol must remain explicitly post-hoc")
    protocol_analysis_hash = str(dict(audit_protocol.get("corpus") or {}).get("analysis_sha256") or "")
    if protocol_analysis_hash != EXPECTED_ANALYSIS_SHA256:
        raise ValueError("the natural-corpus audit protocol has an unexpected analysis binding")
    cells = load_frozen_cells(
        analysis_path=analysis_path,
        source_manifest_path=source_manifest_path,
        raw_root=raw_root,
    )
    if raw_root is None:
        source_corpus = {
            "mode": "generated_source_manifest",
            "manifest_path": _portable_path(source_manifest_path),
            "manifest_sha256": _sha256_file(source_manifest_path),
        }
    else:
        source_corpus = {
            "mode": "explicit_raw_result_fallback",
            "raw_root": _portable_path(raw_root),
        }
    if int(limit) > 0:
        cells = cells[: int(limit)]
    work_root = Path(work_root).resolve()
    if work_root.exists():
        shutil.rmtree(work_root)
    work_root.mkdir(parents=True, exist_ok=True)
    ruff = shutil.which("ruff")
    if not ruff:
        raise FileNotFoundError("ruff is required for the frozen baseline")
    rows: list[dict[str, Any]] = []
    for cell in cells:
        cell_dir = work_root / cell["condition"] / cell["task_id"] / f"r{cell['replicate']:02d}"
        cell_dir.mkdir(parents=True, exist_ok=True)
        source_path = cell_dir / "candidate.py"
        source_path.write_bytes(cell["source_bytes"])
        row = {
            key: cell[key]
            for key in (
                "cell_id",
                "task_id",
                "category",
                "condition",
                "replicate",
                "result_sha256",
                "source_sha256",
                "original_evaluation",
            )
        }
        row["interface"] = inspect_v1_interface(cell["source"])
        row["ruff"] = run_ruff(source_path, executable=ruff)
        row["runtime"] = run_runtime_oracle(
            source_path,
            json_out=cell_dir / "runtime.json",
            timeout_sec=int(timeout_sec),
        )
        rows.append(row)
    repository_controls = _audit_repository_controls(
        work_root=work_root,
        ruff=ruff,
        timeout_sec=int(timeout_sec),
    )
    evaluator_identity = _evaluator_identity()
    runtime_environment = _runtime_environment_identity()
    repository_identity = _repository_identity()
    deterministic_projection = {
        "analysis_sha256": _sha256_file(analysis_path),
        "audit_protocol_sha256": _sha256_file(AUDIT_PROTOCOL_PATH),
        "evaluator_identity": evaluator_identity,
        "repository_identity": repository_identity,
        "runtime_environment": runtime_environment,
        "source_corpus": source_corpus,
        "rows": rows,
        "repository_controls": repository_controls,
    }
    return {
        "artifact_type": "natural_llm_corpus_runtime_audit",
        "schema_version": 2,
        "status": "complete" if len(rows) == EXPECTED_CELL_COUNT else "partial",
        "audit_protocol_path": _relative_repo_path(AUDIT_PROTOCOL_PATH),
        "audit_protocol_sha256": _sha256_file(AUDIT_PROTOCOL_PATH),
        "analysis_path": str(Path(analysis_path).resolve().relative_to(ROOT).as_posix()),
        "analysis_sha256": _sha256_file(analysis_path),
        "source_corpus": source_corpus,
        "raw_cell_count": len(rows),
        "corpus_role": "post-hoc exploratory natural LLM output corpus; not Q3 confirmatory test data",
        "evaluator_identity": evaluator_identity,
        "repository_identity": repository_identity,
        "ruff": {"version": _ruff_version(ruff), "select": RUFF_SELECT},
        "runtime_environment": runtime_environment,
        "by_condition": _aggregate(rows),
        "repository_controls": repository_controls,
        "rows": rows,
        "deterministic_results_sha256": _stable_hash(deterministic_projection),
        "limitations": [
            "The same 120 sources were already used in the prompt-conformance analysis.",
            "The runtime oracle is a bounded contract test, not complete semantic correctness.",
            "Every source is from one custom-provider label and one repository interface.",
            "Repository controls come from the same evolving codebase and are not independent clean labels.",
            "Native execution occurs only after security preflight in a trusted local subprocess, not a sandbox.",
            "Local file and Git hashes identify this evaluator snapshot but are not external attestation or preregistration.",
        ],
    }


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(str(temporary), str(target))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, default=ANALYSIS_PATH)
    parser.add_argument("--source-manifest", type=Path, default=SOURCE_MANIFEST_PATH)
    parser.add_argument(
        "--raw-root",
        type=Path,
        default=None,
        help="explicitly fall back to ignored raw result.json files instead of committed sources",
    )
    parser.add_argument("--work-root", type=Path, default=DEFAULT_WORK_ROOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--timeout-sec", type=int, default=30)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)
    report = run_audit(
        analysis_path=args.analysis,
        source_manifest_path=args.source_manifest,
        raw_root=args.raw_root,
        work_root=args.work_root,
        timeout_sec=int(args.timeout_sec),
        limit=int(args.limit),
    )
    _write_json_atomic(args.output, report)
    print(
        json.dumps(
            {
                "output": str(args.output.resolve()),
                "raw_cell_count": report["raw_cell_count"],
                "status": report["status"],
                "deterministic_results_sha256": report["deterministic_results_sha256"],
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
