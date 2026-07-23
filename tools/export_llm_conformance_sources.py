"""Export the frozen Q2 LLM conformance source corpus for paper review."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.export_paper_review_bundle import scan_text_for_sensitive_content


DEFAULT_RAW_ROOT = Path("output/paper_control_plane/llm_conformance")
DEFAULT_ANALYSIS_PATH = Path("paper/control_plane/evidence/llm_conformance_analysis.json")
DEFAULT_OUTPUT_DIR = Path("paper/control_plane/generated_sources")
MANIFEST_NAME = "manifest.json"
EXPECTED_CELL_COUNT = 120
_PUBLISH_RETRY_DELAYS_SEC = (0.02, 0.05, 0.1, 0.2)

_NAME_RE = re.compile(r"[a-z0-9][a-z0-9_]*\Z")
_TASK_RE = re.compile(r"t[0-9]{2}\Z")
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


class ConformanceSourceExportError(ValueError):
    """Raised when the frozen corpus cannot be exported without ambiguity."""


@dataclass(frozen=True)
class SourceCell:
    cell_id: str
    category: str
    condition: str
    task_id: str
    replicate: int
    result_sha256: str
    source_sha256: str
    raw_relative_path: Path
    output_relative_path: Path
    source: bytes


def _sort_key(value: Path | str) -> tuple[str, str]:
    text = value.as_posix() if isinstance(value, Path) else str(value).replace("\\", "/")
    return text.casefold(), text


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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
    if not _is_relative_to(path, root):
        raise ConformanceSourceExportError(f"{label} escapes repository root: {path}")
    current = root
    if _is_link_like(current):
        raise ConformanceSourceExportError(f"linked paths are not allowed for {label}: {current}")
    for part in path.relative_to(root).parts:
        current = current / part
        if _is_link_like(current):
            raise ConformanceSourceExportError(f"linked paths are not allowed for {label}: {current}")


def _repo_path(root: Path, raw_path: str | Path, *, label: str) -> Path:
    raw = Path(raw_path).expanduser()
    candidate = raw if raw.is_absolute() else root / raw
    candidate = _absolute(candidate)
    _reject_link_components(root, candidate, label=label)
    return candidate


def _repo_relative(path: Path, root: Path) -> Path:
    return path.relative_to(root)


def _strict_json_bytes(data: bytes, *, label: str) -> Mapping[str, Any]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ConformanceSourceExportError(f"{label} is not valid UTF-8") from exc

    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ConformanceSourceExportError(f"{label} contains duplicate JSON key: {key}")
            result[key] = value
        return result

    try:
        payload = json.loads(text, object_pairs_hook=reject_duplicate_keys)
    except ConformanceSourceExportError:
        raise
    except (json.JSONDecodeError, TypeError) as exc:
        raise ConformanceSourceExportError(f"{label} is not valid JSON") from exc
    if not isinstance(payload, Mapping):
        raise ConformanceSourceExportError(f"{label} must contain a JSON object")
    return payload


def _read_json_file(path: Path, *, label: str) -> tuple[Mapping[str, Any], bytes]:
    if not path.is_file():
        raise ConformanceSourceExportError(f"required {label} is missing or not a regular file")
    data = path.read_bytes()
    return _strict_json_bytes(data, label=label), data


def _require_sha256(value: object, *, label: str) -> str:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise ConformanceSourceExportError(f"{label} must be a lowercase SHA-256 digest")
    return value


def _cell_identity(row: Mapping[str, Any], *, label: str) -> tuple[str, str, int, str]:
    condition = row.get("condition")
    task_id = row.get("task_id")
    replicate = row.get("replicate")
    cell_id = row.get("cell_id")
    if not isinstance(condition, str) or _NAME_RE.fullmatch(condition) is None:
        raise ConformanceSourceExportError(f"{label} has an invalid condition")
    if not isinstance(task_id, str) or _TASK_RE.fullmatch(task_id) is None:
        raise ConformanceSourceExportError(f"{label} has an invalid task_id")
    if type(replicate) is not int or not 1 <= replicate <= 99:
        raise ConformanceSourceExportError(f"{label} has an invalid replicate")
    expected_cell_id = f"{task_id}|{condition}|r{replicate:02d}"
    if cell_id != expected_cell_id:
        raise ConformanceSourceExportError(
            f"{label} cell_id does not match condition/task/replicate identity"
        )
    return condition, task_id, replicate, expected_cell_id


def _analysis_cells(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    if payload.get("artifact_type") != "codex_conformance_analysis":
        raise ConformanceSourceExportError("unexpected analysis artifact_type")
    if payload.get("schema_version") != 1 or payload.get("status") != "complete":
        raise ConformanceSourceExportError("analysis evidence is not a complete schema-v1 artifact")
    rows = payload.get("cell_manifest")
    if not isinstance(rows, list) or len(rows) != EXPECTED_CELL_COUNT:
        raise ConformanceSourceExportError(
            f"analysis cell_manifest must contain exactly {EXPECTED_CELL_COUNT} cells"
        )
    if payload.get("analyzed_cell_count") != EXPECTED_CELL_COUNT:
        raise ConformanceSourceExportError("analysis analyzed_cell_count is not 120")
    if payload.get("planned_cell_count") != EXPECTED_CELL_COUNT:
        raise ConformanceSourceExportError("analysis planned_cell_count is not 120")

    by_id: dict[str, Mapping[str, Any]] = {}
    by_identity: set[tuple[str, str, int]] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ConformanceSourceExportError(f"analysis cell {index} must be an object")
        condition, task_id, replicate, cell_id = _cell_identity(
            row, label=f"analysis cell {index}"
        )
        identity = (condition, task_id, replicate)
        if cell_id in by_id or identity in by_identity:
            raise ConformanceSourceExportError(f"analysis contains duplicate cell: {cell_id}")
        _require_sha256(row.get("result_sha256"), label=f"analysis {cell_id} result_sha256")
        by_id[cell_id] = row
        by_identity.add(identity)

    conditions = payload.get("conditions")
    if not isinstance(conditions, list) or not all(isinstance(item, str) for item in conditions):
        raise ConformanceSourceExportError("analysis conditions must be a string array")
    if len({item.casefold() for item in conditions}) != len(conditions):
        raise ConformanceSourceExportError("analysis conditions contains duplicates")
    observed_conditions = {str(row["condition"]) for row in by_id.values()}
    if set(conditions) != observed_conditions:
        raise ConformanceSourceExportError("analysis conditions do not match the cell manifest")
    return by_id


def _sorted_directory_names(directory: Path) -> list[str]:
    try:
        names = sorted(os.listdir(directory), key=str.casefold)
    except OSError as exc:
        raise ConformanceSourceExportError(f"cannot enumerate corpus directory: {directory}") from exc
    folded: dict[str, str] = {}
    for name in names:
        previous = folded.get(name.casefold())
        if previous is not None:
            raise ConformanceSourceExportError(
                f"case-insensitive path collision in corpus: {previous} and {name}"
            )
        folded[name.casefold()] = name
    return names


def _enumerate_named_files(raw_root: Path, file_name: str) -> list[Path]:
    if not raw_root.is_dir():
        raise ConformanceSourceExportError("raw LLM conformance root is missing or not a directory")
    found: list[Path] = []

    def visit(directory: Path) -> None:
        for name in _sorted_directory_names(directory):
            child = directory / name
            if _is_link_like(child):
                raise ConformanceSourceExportError(f"linked paths are not allowed in corpus: {child}")
            if child.is_dir():
                visit(child)
            elif child.is_file():
                if name == file_name:
                    found.append(child.relative_to(raw_root))
            else:
                raise ConformanceSourceExportError(f"corpus contains a non-regular path: {child}")

    visit(raw_root)
    return sorted(found, key=_sort_key)


def _collect_cells(
    *,
    raw_root: Path,
    analysis_by_id: Mapping[str, Mapping[str, Any]],
) -> list[SourceCell]:
    actual_messages = [
        path.as_posix() for path in _enumerate_named_files(raw_root, "last_message.json")
    ]
    actual_results = [
        path.as_posix() for path in _enumerate_named_files(raw_root, "result.json")
    ]
    expected_messages: dict[str, str] = {}
    expected_results: dict[str, str] = {}
    expected_output: dict[str, str] = {}
    cells: list[SourceCell] = []
    for cell_id in sorted(analysis_by_id, key=lambda value: (value.casefold(), value)):
        analysis_row = analysis_by_id[cell_id]
        condition = str(analysis_row["condition"])
        task_id = str(analysis_row["task_id"])
        replicate = int(analysis_row["replicate"])
        cell_root = Path(condition) / task_id / f"r{replicate:02d}"
        raw_relative = cell_root / "last_message.json"
        result_relative = cell_root / "result.json"
        output_relative = Path(condition) / task_id / f"r{replicate:02d}.py"
        for relative, seen, label in (
            (raw_relative, expected_messages, "last-message"),
            (result_relative, expected_results, "result"),
            (output_relative, expected_output, "output"),
        ):
            key = relative.as_posix().casefold()
            previous = seen.get(key)
            if previous is not None:
                raise ConformanceSourceExportError(
                    f"case-insensitive {label} path collision: {previous} and {relative.as_posix()}"
                )
            seen[key] = relative.as_posix()

        message_path = raw_root / raw_relative
        result_path = raw_root / result_relative
        for source_path in (message_path, result_path):
            if _is_link_like(source_path):
                raise ConformanceSourceExportError(
                    f"linked paths are not allowed in corpus: "
                    f"{source_path.relative_to(raw_root).as_posix()}"
                )

        result, result_data = _read_json_file(result_path, label=result_relative.as_posix())
        expected_result_sha256 = str(analysis_row["result_sha256"])
        if _sha256(result_data) != expected_result_sha256:
            raise ConformanceSourceExportError(f"result hash mismatch for cell: {cell_id}")
        for field, expected in (
            ("condition", condition),
            ("task_id", task_id),
            ("replicate", replicate),
            ("category", analysis_row.get("category")),
        ):
            if result.get(field) != expected:
                raise ConformanceSourceExportError(
                    f"result {field} mismatch for cell: {cell_id}"
                )
        response = result.get("response")
        if not isinstance(response, Mapping):
            raise ConformanceSourceExportError(f"result response must be an object: {cell_id}")
        message, _message_data = _read_json_file(message_path, label=raw_relative.as_posix())
        if message != response:
            raise ConformanceSourceExportError(
                f"last_message.json differs from result.response: {cell_id}"
            )
        source_text = response.get("code")
        if not isinstance(source_text, str) or not source_text:
            raise ConformanceSourceExportError(f"code must be a non-empty string: {raw_relative.as_posix()}")
        source = source_text.encode("utf-8")
        source_sha256 = _sha256(source)
        findings = scan_text_for_sensitive_content(source_text, relative_path=output_relative)
        if findings:
            raise ConformanceSourceExportError(
                f"sensitive content detected for cell {cell_id}: {'; '.join(findings)}"
            )

        category = analysis_row.get("category")
        if not isinstance(category, str):
            raise ConformanceSourceExportError(f"analysis category must be a string: {cell_id}")
        cells.append(
            SourceCell(
                cell_id=cell_id,
                category=category,
                condition=condition,
                task_id=task_id,
                replicate=replicate,
                result_sha256=str(analysis_row["result_sha256"]),
                source_sha256=source_sha256,
                raw_relative_path=raw_relative,
                output_relative_path=output_relative,
                source=source,
            )
        )

    for observed, expected, label in (
        (actual_messages, expected_messages, "last_message.json"),
        (actual_results, expected_results, "result.json"),
    ):
        expected_paths = sorted(expected.values(), key=lambda value: (value.casefold(), value))
        if observed != expected_paths:
            actual_set = set(observed)
            expected_set = set(expected_paths)
            missing = sorted(expected_set - actual_set, key=lambda value: (value.casefold(), value))
            extra = sorted(actual_set - expected_set, key=lambda value: (value.casefold(), value))
            raise ConformanceSourceExportError(
                f"{label} set mismatch: missing={missing}, extra={extra}"
            )
    return sorted(cells, key=lambda cell: _sort_key(cell.output_relative_path))


def _manifest_bytes(
    *,
    cells: list[SourceCell],
    raw_root_relative: Path,
    analysis_relative: Path,
    analysis_sha256: str,
) -> bytes:
    files = [
        {
            "bytes": len(cell.source),
            "category": cell.category,
            "cell_id": cell.cell_id,
            "condition": cell.condition,
            "path": cell.output_relative_path.as_posix(),
            "replicate": cell.replicate,
            "result_sha256": cell.result_sha256,
            "sha256": cell.source_sha256,
            "source_path": (raw_root_relative / cell.raw_relative_path).as_posix(),
            "task_id": cell.task_id,
        }
        for cell in sorted(cells, key=lambda item: _sort_key(item.output_relative_path))
    ]
    payload = {
        "analysis": {"path": analysis_relative.as_posix(), "sha256": analysis_sha256},
        "artifact_type": "llm_conformance_generated_source_manifest",
        "cell_count": len(cells),
        "files": files,
        "manifest_scope": "generated Python source files excluding this manifest",
        "schema_version": 1,
        "source_root": raw_root_relative.as_posix(),
    }
    return (json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_staging_tree(staging: Path, cells: list[SourceCell], manifest_data: bytes) -> None:
    for cell in cells:
        target = staging / cell.output_relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(cell.source)
    (staging / MANIFEST_NAME).write_bytes(manifest_data)


def _verify_staging_tree(staging: Path, cells: list[SourceCell], manifest_data: bytes) -> None:
    expected = {cell.output_relative_path.as_posix(): cell.source for cell in cells}
    expected[MANIFEST_NAME] = manifest_data
    observed: dict[str, bytes] = {}

    def visit(directory: Path) -> None:
        for name in _sorted_directory_names(directory):
            child = directory / name
            if _is_link_like(child):
                raise ConformanceSourceExportError(f"staging tree contains a linked path: {child}")
            if child.is_dir():
                visit(child)
            elif child.is_file():
                observed[child.relative_to(staging).as_posix()] = child.read_bytes()
            else:
                raise ConformanceSourceExportError(f"staging tree contains a non-regular path: {child}")

    visit(staging)
    if sorted(observed, key=lambda value: (value.casefold(), value)) != sorted(
        expected, key=lambda value: (value.casefold(), value)
    ):
        raise ConformanceSourceExportError("staging tree file set mismatch")
    for path, data in expected.items():
        if observed[path] != data:
            raise ConformanceSourceExportError(f"staging tree content mismatch: {path}")


def _unique_sibling(parent: Path, prefix: str) -> Path:
    for _attempt in range(100):
        candidate = parent / f".{prefix}-{os.getpid()}-{secrets.token_hex(6)}"
        if not candidate.exists() and not _is_link_like(candidate):
            return candidate
    raise ConformanceSourceExportError(f"could not allocate temporary path below: {parent}")


def _publish_tree(staging: Path, target: Path) -> None:
    if not target.exists():
        for attempt in range(len(_PUBLISH_RETRY_DELAYS_SEC) + 1):
            if target.exists() or _is_link_like(target):
                raise ConformanceSourceExportError(
                    "output target appeared during atomic publish"
                )
            try:
                os.replace(staging, target)
                break
            except PermissionError:
                if attempt == len(_PUBLISH_RETRY_DELAYS_SEC):
                    raise
                time.sleep(_PUBLISH_RETRY_DELAYS_SEC[attempt])
        return
    if _is_link_like(target) or not target.is_dir():
        raise ConformanceSourceExportError("output target must be a link-free directory")

    backup = _unique_sibling(target.parent, "generated-sources-backup")
    os.replace(target, backup)
    try:
        os.replace(staging, target)
    except BaseException as publish_error:
        try:
            os.replace(backup, target)
        except BaseException as rollback_error:
            raise ConformanceSourceExportError(
                "atomic publish failed and the previous output could not be restored"
            ) from rollback_error
        raise ConformanceSourceExportError("atomic publish failed; previous output was restored") from publish_error
    shutil.rmtree(backup)


def _paths_overlap(left: Path, right: Path) -> bool:
    return left == right or _is_relative_to(left, right) or _is_relative_to(right, left)


def _reject_existing_output_links(target: Path) -> None:
    if not target.exists():
        return
    if _is_link_like(target) or not target.is_dir():
        raise ConformanceSourceExportError("output target must be a link-free directory")

    def visit(directory: Path) -> None:
        for name in _sorted_directory_names(directory):
            child = directory / name
            if _is_link_like(child):
                raise ConformanceSourceExportError(f"linked paths are not allowed in output: {child}")
            if child.is_dir():
                visit(child)
            elif not child.is_file():
                raise ConformanceSourceExportError(f"output contains a non-regular path: {child}")

    visit(target)


def export_llm_conformance_sources(
    *,
    repo_root: str | Path = ROOT,
    raw_root: str | Path = DEFAULT_RAW_ROOT,
    analysis_path: str | Path = DEFAULT_ANALYSIS_PATH,
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
) -> dict[str, object]:
    """Validate and atomically export the complete 120-cell frozen source corpus."""

    root = _absolute(Path(repo_root).expanduser())
    if _is_link_like(root) or not root.is_dir():
        raise ConformanceSourceExportError("repository root must be an existing link-free directory")
    raw_root_path = _repo_path(root, raw_root, label="raw corpus root")
    analysis_file = _repo_path(root, analysis_path, label="analysis evidence")
    target = _repo_path(root, output_dir, label="generated source output")
    if target == root:
        raise ConformanceSourceExportError("generated source output cannot be the repository root")
    for input_path in (raw_root_path, analysis_file):
        if _paths_overlap(target, input_path):
            raise ConformanceSourceExportError("generated source output must not overlap an input path")

    analysis_payload, analysis_data = _read_json_file(analysis_file, label="analysis evidence")
    analysis_sha256 = _sha256(analysis_data)
    analysis_by_id = _analysis_cells(analysis_payload)
    cells = _collect_cells(
        raw_root=raw_root_path,
        analysis_by_id=analysis_by_id,
    )
    if len(cells) != EXPECTED_CELL_COUNT:
        raise ConformanceSourceExportError("validated source corpus does not contain 120 cells")

    manifest_data = _manifest_bytes(
        cells=cells,
        raw_root_relative=_repo_relative(raw_root_path, root),
        analysis_relative=_repo_relative(analysis_file, root),
        analysis_sha256=analysis_sha256,
    )
    manifest_findings = scan_text_for_sensitive_content(
        manifest_data.decode("utf-8"), relative_path=Path(MANIFEST_NAME)
    )
    if manifest_findings:
        raise ConformanceSourceExportError("generated manifest failed sensitive-content scan")

    parent = target.parent
    _reject_link_components(root, parent, label="generated source output parent")
    parent.mkdir(parents=True, exist_ok=True)
    _reject_link_components(root, parent, label="generated source output parent")
    _reject_link_components(root, target, label="generated source output")
    _reject_existing_output_links(target)
    staging = _unique_sibling(parent, "generated-sources-staging")
    staging.mkdir()
    try:
        _write_staging_tree(staging, cells, manifest_data)
        _verify_staging_tree(staging, cells, manifest_data)
        _reject_link_components(root, target, label="generated source output")
        _reject_existing_output_links(target)
        _publish_tree(staging, target)
    finally:
        if staging.exists():
            shutil.rmtree(staging)

    manifest_path = target / MANIFEST_NAME
    return {
        "cell_count": len(cells),
        "manifest_path": str(manifest_path),
        "manifest_sha256": _sha256(manifest_data),
        "output_dir": str(target),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", default=str(ROOT))
    parser.add_argument("--raw-root", default=str(DEFAULT_RAW_ROOT))
    parser.add_argument("--analysis", default=str(DEFAULT_ANALYSIS_PATH))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    args = parser.parse_args(argv)
    result = export_llm_conformance_sources(
        repo_root=args.repo_root,
        raw_root=args.raw_root,
        analysis_path=args.analysis,
        output_dir=args.output_dir,
    )
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
