"""Export a deterministic, redacted review bundle for the control-plane paper."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = Path("output/paper_review_bundle")
DEFAULT_ZIP_PATH = Path("output/paper_review_bundle.zip")
MANIFEST_PATH = Path("manifest.json")
ARTIFACT_MANIFEST_PATH = Path("paper/control_plane/evidence/artifact_manifest.json")
ARTIFACT_MANIFEST_TYPE = "control_plane_paper_artifact_manifest"
ARTIFACT_MANIFEST_SCHEMA_VERSION = 3
ARTIFACT_MANIFEST_SCOPE = "anonymous review payload files excluding this artifact manifest"
LEGACY_ARTIFACT_MANIFEST_SCOPE = (
    "anonymous review payload files excluding this artifact manifest and the generated root manifest"
)
GENERATED_SOURCE_ROOT = Path("paper/control_plane/generated_sources")
GENERATED_SOURCE_MANIFEST_PATH = GENERATED_SOURCE_ROOT / "manifest.json"
EXPECTED_GENERATED_SOURCE_COUNT = 120
GENERATED_SOURCE_CONDITIONS = ("control_plane_contract", "minimal_interface")
GENERATED_SOURCE_TASK_IDS = tuple(f"t{number:02d}" for number in range(1, 21))
GENERATED_SOURCE_REPLICATES = (1, 2, 3)
GENERATED_RAW_SOURCE_ROOT = PurePosixPath("output/paper_control_plane/llm_conformance")
LLM_ANALYSIS_EVIDENCE_PATH = Path("paper/control_plane/evidence/llm_conformance_analysis.json")
NATURAL_AUDIT_EVIDENCE_PATH = Path(
    "paper/control_plane/evidence/natural_corpus_runtime_audit.json"
)
FIXED_ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)

PAPER_REQUIRED_FILES = (
    Path("paper/control_plane/README.md"),
    Path("paper/control_plane/manuscript.tex"),
    Path("paper/control_plane/references.bib"),
    Path("paper/control_plane/experiment_protocol.json"),
    Path("paper/control_plane/tasks.json"),
    Path("paper/control_plane/codex_output_schema.json"),
    Path("paper/control_plane/natural_corpus_audit_protocol.json"),
)
PAPER_OPTIONAL_FILES = (
    Path("paper/control_plane/enhancement_protocol.json"),
    Path("output/pdf/control_plane_manuscript.pdf"),
)
PAPER_TOOL_FILES = (
    Path("tools/export_llm_conformance_sources.py"),
    Path("tools/paper_codex_conformance.py"),
    Path("tools/paper_codex_analysis.py"),
    Path("tools/paper_codex_statistics.py"),
    Path("tools/paper_control_plane_benchmark.py"),
    Path("tools/paper_natural_corpus_audit.py"),
    Path("tools/paper_research_governance_simulation.py"),
    Path("tools/paper_runtime_oracle.py"),
    Path("tools/export_paper_review_bundle.py"),
    Path("tools/strategy_backtest_smoke.py"),
    Path("tools/agent_strategy_result_adapter.py"),
    Path("tools/agent_strategy_evidence.py"),
)
PAPER_NATURAL_CONTROL_FILES = (
    Path("strategy_library/builtin/breakout_20.py"),
    Path("strategy_library/builtin/codex_focus_medium_frontier_ge2.py"),
    Path("strategy_library/builtin/offline_smoke.py"),
    Path("strategy_library/custom/ai_iterative_momentum_clustered.py"),
    Path("strategy_library/custom/focus_medium_frontier_i6_clustered.py"),
    Path("strategy_library/custom/global_etf_monthly_rebalance.py"),
    Path("strategy_library/custom/hs300_rsi_index_single.py"),
    Path("strategy_library/custom/limitup_gene_pullback_board_top2.py"),
    Path("strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py"),
    Path("strategy_library/generated/codex_2024_now_ret400_win55_2x2.py"),
    Path("strategy_library/generated/codex_chase_dd_control_breakout.py"),
    Path("strategy_library/generated/codex_chase_momentum_breakout.py"),
    Path("strategy_library/generated/codex_fresh_accel_chase_breakout.py"),
    Path("strategy_library/generated/codex_net_mf_amount_pulse.py"),
    Path("strategy_library/generated/codex_post_burst_quiet_reclaim.py"),
    Path("strategy_library/generated/codex_weekly_2024_win65.py"),
    Path("strategy_library/validated/codex_volatility_squeeze_reversal_2x2.py"),
)
PAPER_NATURAL_CONTROL_DIRECTORIES = (
    Path("strategy_library/builtin"),
    Path("strategy_library/custom"),
    Path("strategy_library/generated"),
    Path("strategy_library/validated"),
)
PAPER_NATURAL_CONTROL_EXCLUDES = {"__init__.py", "common.py"}
PAPER_IMPLEMENTATION_FILES = (
    Path("core/research_campaign.py"),
    Path("core/research_identity.py"),
    Path("core/strategy_spec.py"),
    Path("strategies/code_security.py"),
    Path("strategies/static_check.py"),
    Path("strategies/strategy_loader.py"),
    *PAPER_NATURAL_CONTROL_FILES,
    Path("tests_support/fixtures/offline_smoke/prices/300001.SZ.csv"),
    Path("tests_support/fixtures/offline_smoke/stock_basic.csv"),
    Path("tests_support/fixtures/offline_smoke/trade_calendar.csv"),
)
PAPER_TEST_FILES = (
    Path("tests/test_export_llm_conformance_sources.py"),
    Path("tests/test_paper_codex_conformance.py"),
    Path("tests/test_paper_codex_analysis.py"),
    Path("tests/test_paper_control_plane_benchmark.py"),
    Path("tests/test_paper_natural_corpus_audit.py"),
    Path("tests/test_paper_research_governance_simulation.py"),
    Path("tests/test_paper_runtime_oracle.py"),
    Path("tests/test_export_paper_review_bundle.py"),
    Path("tests/test_strategy_backtest_smoke_tool.py"),
)
PAPER_TEST_SUPPORT_FILES = (
    Path("tests_support/paper_runtime_oracles.py"),
)
PAPER_EVIDENCE_FILES = (
    Path("paper/control_plane/evidence/control_plane_benchmark.json"),
    Path("paper/control_plane/evidence/execution_deviations.json"),
    LLM_ANALYSIS_EVIDENCE_PATH,
    NATURAL_AUDIT_EVIDENCE_PATH,
    Path("paper/control_plane/evidence/research_governance_simulation.json"),
)
REQUIRED_FILE_PATHS = (
    *PAPER_REQUIRED_FILES,
    *PAPER_TOOL_FILES,
    *PAPER_IMPLEMENTATION_FILES,
    *PAPER_TEST_FILES,
    *PAPER_TEST_SUPPORT_FILES,
)
EVIDENCE_ROOT = Path("paper/control_plane/evidence")

TEXT_SUFFIXES = {".bib", ".csv", ".json", ".md", ".py", ".tex"}
PUBLIC_URL_HOSTS = {
    "arxiv.org",
    "crossref.org",
    "datacite.org",
    "doi.org",
    "jmlr.org",
    "json-schema.org",
    "jstor.org",
    "openreview.net",
    "w3.org",
}
_URL_RE = re.compile(r"https?://[^\s<>{}\[\]\"']+", re.IGNORECASE)
_WINDOWS_DRIVE_RE = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/]")
_SENSITIVE_ASSIGNMENT_RE = re.compile(
    r"(?ix)"
    r"[\"']?"
    r"(?P<key>api[_-]?key|password|passwd|pwd|secret|access[_-]?token|"
    r"refresh[_-]?token|provider[_-]?(?:url|endpoint)|base[_-]?url)"
    r"[\"']?\s*[:=]\s*[\"']?(?P<value>[^\s,\"'}\]]+)"
)
_BEARER_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{12,}")
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
_TOKEN_RES = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{16,}\b"),
)
_REDACTED_VALUES = {
    "<redacted>",
    "<withheld>",
    "none",
    "null",
    "redacted",
    "tbd",
    "withheld",
}


class ReviewBundleError(ValueError):
    """Raised when review-bundle inputs or outputs violate the export contract."""


@dataclass(frozen=True)
class BundleFile:
    relative_path: Path
    source_path: Path
    data: bytes


def _sort_key(path: Path | str) -> tuple[str, str]:
    value = path.as_posix() if isinstance(path, Path) else str(path).replace("\\", "/")
    return value.casefold(), value


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _is_link_like(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    return bool(is_junction is not None and is_junction())


def _public_url_host(hostname: str) -> bool:
    host = str(hostname or "").strip().casefold().rstrip(".")
    return any(host == allowed or host.endswith(f".{allowed}") for allowed in PUBLIC_URL_HOSTS)


def scan_text_for_sensitive_content(text: str, *, relative_path: Path) -> list[str]:
    """Return non-secret-bearing descriptions of sensitive content findings."""

    findings: list[str] = []
    for match in _WINDOWS_DRIVE_RE.finditer(text):
        findings.append(
            f"{relative_path.as_posix()}: Windows absolute path at line {_line_number(text, match.start())}"
        )

    unc_pattern = re.compile(re.escape(chr(92) * 2) + r"[A-Za-z0-9.$_-]+" + re.escape(chr(92)))
    for match in unc_pattern.finditer(text):
        findings.append(f"{relative_path.as_posix()}: UNC path at line {_line_number(text, match.start())}")

    normalized_urls = text.replace("\\/", "/")
    for match in _URL_RE.finditer(normalized_urls):
        parsed_url = urlsplit(match.group(0))
        if parsed_url.username is not None or parsed_url.password is not None:
            findings.append(
                f"{relative_path.as_posix()}: credential-bearing URL at line "
                f"{_line_number(normalized_urls, match.start())}"
            )
        elif not _public_url_host(parsed_url.hostname or ""):
            findings.append(
                f"{relative_path.as_posix()}: non-public/provider URL at line "
                f"{_line_number(normalized_urls, match.start())}"
            )

    for match in _SENSITIVE_ASSIGNMENT_RE.finditer(text):
        value = str(match.group("value") or "").strip().casefold()
        if value not in _REDACTED_VALUES and value not in {'""', "''"}:
            findings.append(
                f"{relative_path.as_posix()}: credential or private endpoint assignment "
                f"for {match.group('key')} at line {_line_number(text, match.start())}"
            )

    for token_re in _TOKEN_RES:
        for match in token_re.finditer(text):
            findings.append(
                f"{relative_path.as_posix()}: credential-like token at line {_line_number(text, match.start())}"
            )
    for match in _BEARER_RE.finditer(text):
        findings.append(
            f"{relative_path.as_posix()}: bearer credential at line {_line_number(text, match.start())}"
        )

    upper = text.upper()
    private_key_start = "-" * 5 + "BEGIN "
    private_key_end = "PRIVATE KEY" + "-" * 5
    start = upper.find(private_key_start)
    if start >= 0 and private_key_end in upper[start:]:
        findings.append(
            f"{relative_path.as_posix()}: private key material at line {_line_number(text, start)}"
        )
    return sorted(set(findings), key=str.casefold)


def _raw_repo_root(repo_root: str | Path) -> Path:
    raw = Path(repo_root).expanduser()
    raw = raw if raw.is_absolute() else Path.cwd() / raw
    if _is_link_like(raw):
        raise ReviewBundleError(f"repository root must not be a symbolic link: {raw}")
    try:
        resolved = raw.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ReviewBundleError(f"repository root does not exist: {raw}") from exc
    if not resolved.is_dir():
        raise ReviewBundleError(f"repository root is not a directory: {resolved}")
    return resolved


def _validate_relative_path(relative_path: Path) -> None:
    if relative_path.is_absolute() or not relative_path.parts or ".." in relative_path.parts:
        raise ReviewBundleError(f"allowlisted path escapes repository root: {relative_path}")


def _reject_symlink_components(root: Path, path: Path) -> None:
    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise ReviewBundleError(f"path escapes repository root: {path}") from exc
    current = root
    for part in relative.parts:
        current = current / part
        if _is_link_like(current):
            raise ReviewBundleError(f"symbolic links are not allowed in review inputs: {current}")


def _resolve_source_file(root: Path, relative_path: Path, *, required: bool) -> Path | None:
    _validate_relative_path(relative_path)
    candidate = root / relative_path
    _reject_symlink_components(root, candidate)
    if not candidate.exists():
        if required:
            raise ReviewBundleError(f"required review artifact is missing: {relative_path.as_posix()}")
        return None
    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ReviewBundleError(f"review artifact cannot be resolved: {relative_path.as_posix()}") from exc
    if not _is_relative_to(resolved, root):
        raise ReviewBundleError(f"review artifact escapes repository root: {relative_path.as_posix()}")
    if not resolved.is_file():
        raise ReviewBundleError(f"review artifact is not a file: {relative_path.as_posix()}")
    return resolved


def _resolve_evidence_files(root: Path) -> list[tuple[Path, Path]]:
    files: list[tuple[Path, Path]] = []
    for relative in PAPER_EVIDENCE_FILES:
        resolved = _resolve_source_file(root, relative, required=True)
        assert resolved is not None
        files.append((relative, resolved))

    manifest = _resolve_source_file(root, ARTIFACT_MANIFEST_PATH, required=False)
    if manifest is not None:
        files.append((ARTIFACT_MANIFEST_PATH, manifest))
    return files


def _load_json_object(source: Path, *, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReviewBundleError(f"{label} is not valid UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise ReviewBundleError(f"{label} must contain a JSON object")
    return payload


def _require_sha256(value: object, *, label: str) -> str:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise ReviewBundleError(f"{label} must be a lowercase SHA-256 digest")
    return value


def _normalized_posix_relative_path(value: object, *, label: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or "\\" in value:
        raise ReviewBundleError(f"{label} must be a non-empty POSIX relative path")
    relative = PurePosixPath(value)
    if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts):
        raise ReviewBundleError(f"{label} must remain within its declared root")
    if relative.as_posix() != value:
        raise ReviewBundleError(f"{label} is not a normalized POSIX path")
    return relative


def _generated_cell_identity(
    row: Mapping[str, Any],
    *,
    label: str,
) -> tuple[str, str, int, str]:
    condition = row.get("condition")
    task_id = row.get("task_id")
    replicate = row.get("replicate")
    cell_id = row.get("cell_id")
    if condition not in GENERATED_SOURCE_CONDITIONS:
        raise ReviewBundleError(f"{label} has an unexpected condition")
    if task_id not in GENERATED_SOURCE_TASK_IDS:
        raise ReviewBundleError(f"{label} has an unexpected task_id")
    if type(replicate) is not int or replicate not in GENERATED_SOURCE_REPLICATES:
        raise ReviewBundleError(f"{label} has an unexpected replicate")
    expected_cell_id = f"{task_id}|{condition}|r{replicate:02d}"
    if cell_id != expected_cell_id:
        raise ReviewBundleError(f"{label} cell_id does not match its cell identity")
    return str(condition), str(task_id), replicate, expected_cell_id


def _index_generated_cells(
    rows: object,
    *,
    label: str,
    source_hash_field: str | None = None,
) -> dict[str, Mapping[str, Any]]:
    if not isinstance(rows, list) or len(rows) != EXPECTED_GENERATED_SOURCE_COUNT:
        raise ReviewBundleError(
            f"{label} must contain exactly {EXPECTED_GENERATED_SOURCE_COUNT} cell rows"
        )
    indexed: dict[str, Mapping[str, Any]] = {}
    folded_ids: set[str] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ReviewBundleError(f"{label} row {index} must be an object")
        _condition, _task_id, _replicate, cell_id = _generated_cell_identity(
            row, label=f"{label} row {index}"
        )
        folded = cell_id.casefold()
        if cell_id in indexed or folded in folded_ids:
            raise ReviewBundleError(f"{label} contains duplicate cell: {cell_id}")
        category = row.get("category")
        if not isinstance(category, str) or not category:
            raise ReviewBundleError(f"{label} {cell_id} category must be a non-empty string")
        _require_sha256(row.get("result_sha256"), label=f"{label} {cell_id} result_sha256")
        if source_hash_field is not None:
            _require_sha256(
                row.get(source_hash_field),
                label=f"{label} {cell_id} {source_hash_field}",
            )
        indexed[cell_id] = row
        folded_ids.add(folded)

    expected_ids = {
        f"{task_id}|{condition}|r{replicate:02d}"
        for condition in GENERATED_SOURCE_CONDITIONS
        for task_id in GENERATED_SOURCE_TASK_IDS
        for replicate in GENERATED_SOURCE_REPLICATES
    }
    if set(indexed) != expected_ids:
        missing = sorted(expected_ids - set(indexed), key=str.casefold)
        extra = sorted(set(indexed) - expected_ids, key=str.casefold)
        raise ReviewBundleError(f"{label} cell grid mismatch: missing={missing}, extra={extra}")
    return indexed


def _validate_generated_evidence_binding(
    manifest: Mapping[str, Any],
    *,
    key: str,
    expected_path: Path,
    source: Path,
) -> None:
    binding = manifest.get(key)
    if not isinstance(binding, Mapping):
        raise ReviewBundleError(f"generated source manifest {key} binding must be an object")
    if binding.get("path") != expected_path.as_posix():
        raise ReviewBundleError(f"generated source manifest {key} path mismatch")
    expected_hash = _require_sha256(
        binding.get("sha256"), label=f"generated source manifest {key}.sha256"
    )
    if _sha256(source.read_bytes()) != expected_hash:
        raise ReviewBundleError(f"generated source manifest {key} hash mismatch")


def _resolve_generated_source_files(root: Path) -> list[tuple[Path, Path]]:
    manifest_source = _resolve_source_file(root, GENERATED_SOURCE_MANIFEST_PATH, required=True)
    assert manifest_source is not None
    payload = _load_json_object(manifest_source, label="generated source manifest")
    if payload.get("artifact_type") != "llm_conformance_generated_source_manifest":
        raise ReviewBundleError("unexpected generated source manifest type")
    if payload.get("schema_version") != 1:
        raise ReviewBundleError("unexpected generated source manifest schema")
    if payload.get("cell_count") != EXPECTED_GENERATED_SOURCE_COUNT:
        raise ReviewBundleError("generated source manifest cell_count must be 120")
    if payload.get("manifest_scope") != "generated Python source files excluding this manifest":
        raise ReviewBundleError("unexpected generated source manifest scope")
    if payload.get("source_root") != GENERATED_RAW_SOURCE_ROOT.as_posix():
        raise ReviewBundleError("unexpected generated source manifest source_root")

    analysis_source = _resolve_source_file(root, LLM_ANALYSIS_EVIDENCE_PATH, required=True)
    audit_source = _resolve_source_file(root, NATURAL_AUDIT_EVIDENCE_PATH, required=True)
    assert analysis_source is not None and audit_source is not None
    _validate_generated_evidence_binding(
        payload,
        key="analysis",
        expected_path=LLM_ANALYSIS_EVIDENCE_PATH,
        source=analysis_source,
    )
    analysis_payload = _load_json_object(analysis_source, label="LLM conformance analysis")
    audit_payload = _load_json_object(audit_source, label="natural-corpus runtime audit")
    analysis_cells = _index_generated_cells(
        analysis_payload.get("cell_manifest"),
        label="LLM conformance analysis cell_manifest",
    )
    audit_cells = _index_generated_cells(
        audit_payload.get("rows"),
        label="natural-corpus runtime audit rows",
        source_hash_field="source_sha256",
    )

    rows = payload.get("files")
    manifest_cells = _index_generated_cells(
        rows,
        label="generated source manifest files",
        source_hash_field="sha256",
    )
    assert isinstance(rows, list)

    resolved: list[tuple[Path, Path]] = [(GENERATED_SOURCE_MANIFEST_PATH, manifest_source)]
    expected_paths: list[str] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        assert isinstance(row, Mapping)
        condition, task_id, replicate, cell_id = _generated_cell_identity(
            row, label=f"generated source manifest file {index}"
        )
        raw_path = row.get("path")
        size = row.get("bytes")
        sha256 = _require_sha256(
            row.get("sha256"), label=f"generated source manifest {cell_id} sha256"
        )
        if type(size) is not int or size <= 0:
            raise ReviewBundleError(f"generated source manifest {cell_id} bytes must be positive")
        relative_source = _normalized_posix_relative_path(
            raw_path, label=f"generated source manifest {cell_id} path"
        )
        expected_relative = PurePosixPath(condition) / task_id / f"r{replicate:02d}.py"
        if relative_source != expected_relative:
            raise ReviewBundleError(f"generated source path does not match cell: {cell_id}")
        expected_raw_source = (
            GENERATED_RAW_SOURCE_ROOT / condition / task_id / f"r{replicate:02d}" / "last_message.json"
        )
        if row.get("source_path") != expected_raw_source.as_posix():
            raise ReviewBundleError(f"generated raw source path does not match cell: {cell_id}")

        for evidence_label, evidence_row in (
            ("analysis", analysis_cells[cell_id]),
            ("runtime audit", audit_cells[cell_id]),
        ):
            for field in ("condition", "task_id", "replicate", "category", "result_sha256"):
                if row.get(field) != evidence_row.get(field):
                    raise ReviewBundleError(
                        f"generated source {field} mismatch against {evidence_label}: {cell_id}"
                    )
        if sha256 != audit_cells[cell_id].get("source_sha256"):
            raise ReviewBundleError(f"generated source hash mismatch against runtime audit: {cell_id}")
        if manifest_cells[cell_id] is not row:
            raise ReviewBundleError(f"generated source manifest cell indexing mismatch: {cell_id}")

        relative_path = Path(*relative_source.parts)
        key = relative_source.as_posix().casefold()
        if key in seen:
            raise ReviewBundleError(f"duplicate generated source path: {raw_path}")
        seen.add(key)
        expected_paths.append(relative_source.as_posix())
        bundle_relative = GENERATED_SOURCE_ROOT / relative_path
        source = _resolve_source_file(root, bundle_relative, required=True)
        assert source is not None
        data = source.read_bytes()
        if len(data) != size or _sha256(data) != sha256:
            raise ReviewBundleError(f"generated source identity mismatch: {raw_path}")
        resolved.append((bundle_relative, source))

    if expected_paths != sorted(expected_paths, key=lambda value: (value.casefold(), value)):
        raise ReviewBundleError("generated source manifest rows are not deterministically sorted")
    source_root = root / GENERATED_SOURCE_ROOT
    observed_paths: list[str] = []
    for candidate in sorted(source_root.rglob("*"), key=_sort_key):
        _reject_symlink_components(root, candidate)
        if candidate.is_file() and candidate != manifest_source:
            relative = candidate.relative_to(source_root)
            if relative.suffix.casefold() != ".py":
                raise ReviewBundleError(
                    f"unexpected generated source artifact: {relative.as_posix()}"
                )
            observed_paths.append(relative.as_posix())
    if observed_paths != expected_paths:
        missing = sorted(set(expected_paths) - set(observed_paths), key=str.casefold)
        extra = sorted(set(observed_paths) - set(expected_paths), key=str.casefold)
        raise ReviewBundleError(
            f"generated source file set mismatch: missing={missing}, extra={extra}"
        )
    return resolved


def _validate_natural_control_files(root: Path, files: list[BundleFile]) -> None:
    by_path = {item.relative_path.as_posix(): item for item in files}
    audit_item = by_path.get(NATURAL_AUDIT_EVIDENCE_PATH.as_posix())
    if audit_item is None:
        raise ReviewBundleError("natural-corpus runtime audit is missing from the review payload")
    audit = json.loads(audit_item.data.decode("utf-8"))
    controls = audit.get("repository_controls")
    if not isinstance(controls, Mapping):
        raise ReviewBundleError("natural-corpus audit repository_controls must be an object")
    expected_paths = [path.as_posix() for path in PAPER_NATURAL_CONTROL_FILES]
    if controls.get("module_count") != len(expected_paths):
        raise ReviewBundleError(
            f"natural-corpus audit repository control count must be {len(expected_paths)}"
        )
    rows = controls.get("rows")
    if not isinstance(rows, list) or len(rows) != len(expected_paths):
        raise ReviewBundleError(
            f"natural-corpus audit must contain exactly {len(expected_paths)} repository controls"
        )

    observed_paths: list[str] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ReviewBundleError(f"natural-corpus repository control row {index} must be an object")
        relative = _normalized_posix_relative_path(
            row.get("source_path"),
            label=f"natural-corpus repository control row {index} source_path",
        )
        path = relative.as_posix()
        folded = path.casefold()
        if folded in seen:
            raise ReviewBundleError(f"duplicate natural-corpus repository control: {path}")
        seen.add(folded)
        expected_hash = _require_sha256(
            row.get("source_sha256"),
            label=f"natural-corpus repository control {path} source_sha256",
        )
        item = by_path.get(path)
        if item is None:
            raise ReviewBundleError(f"natural-corpus repository control is not bundled: {path}")
        # The audit reads controls in text mode, which applies universal-newline
        # normalization. The artifact manifest separately binds the raw bytes.
        normalized_source = item.data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        if _sha256(normalized_source.encode("utf-8")) != expected_hash:
            raise ReviewBundleError(f"natural-corpus repository control hash mismatch: {path}")
        observed_paths.append(path)
    if observed_paths != expected_paths:
        missing = sorted(set(expected_paths) - set(observed_paths), key=str.casefold)
        extra = sorted(set(observed_paths) - set(expected_paths), key=str.casefold)
        raise ReviewBundleError(
            f"natural-corpus repository control set mismatch: missing={missing}, extra={extra}"
        )

    selected_paths: list[str] = []
    for relative_directory in PAPER_NATURAL_CONTROL_DIRECTORIES:
        directory = root / relative_directory
        _reject_symlink_components(root, directory)
        if not directory.is_dir():
            raise ReviewBundleError(
                f"natural-corpus control directory is missing: {relative_directory.as_posix()}"
            )
        for candidate in sorted(directory.glob("*.py"), key=_sort_key):
            _reject_symlink_components(root, candidate)
            if candidate.name in PAPER_NATURAL_CONTROL_EXCLUDES or candidate.name.startswith("_"):
                continue
            if not candidate.is_file():
                raise ReviewBundleError(f"natural-corpus control is not a regular file: {candidate}")
            selected_paths.append(candidate.relative_to(root).as_posix())
    selected_paths = sorted(selected_paths, key=lambda value: (value.casefold(), value))
    if selected_paths != expected_paths:
        missing = sorted(set(expected_paths) - set(selected_paths), key=str.casefold)
        extra = sorted(set(selected_paths) - set(expected_paths), key=str.casefold)
        raise ReviewBundleError(
            f"current repository control selection mismatch: missing={missing}, extra={extra}"
        )


def _read_bundle_file(relative_path: Path, source_path: Path) -> BundleFile:
    data = source_path.read_bytes()
    suffix = relative_path.suffix.casefold()
    if suffix in TEXT_SUFFIXES:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ReviewBundleError(f"text artifact is not UTF-8: {relative_path.as_posix()}") from exc
        if suffix == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                raise ReviewBundleError(f"JSON artifact is invalid: {relative_path.as_posix()}: {exc}") from exc
        findings = scan_text_for_sensitive_content(text, relative_path=relative_path)
        if findings:
            raise ReviewBundleError("sensitive content blocked:\n" + "\n".join(findings))
    elif relative_path == Path("output/pdf/control_plane_manuscript.pdf") and not data.startswith(b"%PDF-"):
        raise ReviewBundleError("optional manuscript PDF does not have a PDF signature")
    return BundleFile(relative_path=relative_path, source_path=source_path, data=data)


def collect_review_files(
    repo_root: str | Path,
    *,
    validate_artifact_manifest: bool = True,
) -> list[BundleFile]:
    """Collect and validate the explicit review-bundle allowlist."""

    root = _raw_repo_root(repo_root)
    resolved: list[tuple[Path, Path]] = []
    for relative in REQUIRED_FILE_PATHS:
        source = _resolve_source_file(root, relative, required=True)
        assert source is not None
        resolved.append((relative, source))
    for relative in PAPER_OPTIONAL_FILES:
        source = _resolve_source_file(root, relative, required=False)
        if source is not None:
            resolved.append((relative, source))
    resolved.extend(_resolve_evidence_files(root))
    resolved.extend(_resolve_generated_source_files(root))

    by_casefold: dict[str, Path] = {}
    for relative, _source in resolved:
        key = relative.as_posix().casefold()
        previous = by_casefold.get(key)
        if previous is not None and previous != relative:
            raise ReviewBundleError(
                f"case-insensitive review path collision: {previous.as_posix()} and {relative.as_posix()}"
            )
        by_casefold[key] = relative
    unique = {relative.as_posix(): (relative, source) for relative, source in resolved}
    files = [
        _read_bundle_file(relative, source)
        for relative, source in sorted(unique.values(), key=lambda item: _sort_key(item[0]))
    ]
    _validate_natural_control_files(root, files)
    if validate_artifact_manifest:
        _validate_artifact_manifest(files)
    return files


def _validate_artifact_manifest(files: list[BundleFile]) -> None:
    manifest_item = next(
        (item for item in files if item.relative_path == ARTIFACT_MANIFEST_PATH),
        None,
    )
    if manifest_item is None:
        raise ReviewBundleError(
            f"artifact manifest is required for ordinary exports: "
            f"{ARTIFACT_MANIFEST_PATH.as_posix()}"
        )

    payload = json.loads(manifest_item.data.decode("utf-8"))
    _validate_artifact_manifest_header(payload)
    rows = payload.get("files")
    if not isinstance(rows, list):
        raise ReviewBundleError("artifact manifest must contain a files array")

    expected = {
        item.relative_path.as_posix(): {
            "bytes": len(item.data),
            "sha256": _sha256(item.data),
        }
        for item in files
        if item.relative_path != ARTIFACT_MANIFEST_PATH
    }
    if payload.get("file_count_excluding_this_manifest") != len(expected):
        raise ReviewBundleError("artifact manifest file count does not match review payload")
    observed: dict[str, dict[str, object]] = {}
    observed_casefold: set[str] = set()
    row_paths: list[str] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ReviewBundleError("artifact manifest file rows must be objects")
        path = row.get("path")
        size = row.get("bytes")
        normalized = _normalized_posix_relative_path(
            path, label=f"artifact manifest file row {index} path"
        ).as_posix()
        if type(size) is not int or size < 0:
            raise ReviewBundleError("artifact manifest file row bytes must be non-negative integers")
        sha256 = _require_sha256(
            row.get("sha256"), label=f"artifact manifest file row {index} sha256"
        )
        folded = normalized.casefold()
        if normalized in observed or folded in observed_casefold:
            raise ReviewBundleError(f"artifact manifest contains duplicate path: {path}")
        observed[normalized] = {"bytes": size, "sha256": sha256}
        observed_casefold.add(folded)
        row_paths.append(normalized)

    if row_paths != sorted(row_paths, key=lambda value: (value.casefold(), value)):
        raise ReviewBundleError("artifact manifest file rows are not deterministically sorted")
    if set(observed) != set(expected):
        missing = sorted(set(expected) - set(observed), key=str.casefold)
        extra = sorted(set(observed) - set(expected), key=str.casefold)
        raise ReviewBundleError(
            "artifact manifest file set does not match review payload: "
            f"missing={missing}, extra={extra}"
        )
    for path, identity in expected.items():
        if observed[path] != identity:
            raise ReviewBundleError(f"artifact manifest identity mismatch: {path}")


def _validate_artifact_manifest_header(
    payload: Mapping[str, Any],
    *,
    allow_legacy_scope: bool = False,
) -> None:
    if payload.get("artifact_type") != ARTIFACT_MANIFEST_TYPE:
        raise ReviewBundleError("unexpected artifact manifest type")
    if payload.get("schema_version") != ARTIFACT_MANIFEST_SCHEMA_VERSION:
        raise ReviewBundleError("unexpected artifact manifest schema")
    valid_scopes = {ARTIFACT_MANIFEST_SCOPE}
    if allow_legacy_scope:
        valid_scopes.add(LEGACY_ARTIFACT_MANIFEST_SCOPE)
    if payload.get("manifest_scope") not in valid_scopes:
        raise ReviewBundleError("unexpected artifact manifest scope")


def _natural_audit_manifest_metadata(
    files: list[BundleFile],
) -> tuple[dict[str, Any], dict[str, Any]]:
    audit_item = next(
        (item for item in files if item.relative_path == NATURAL_AUDIT_EVIDENCE_PATH),
        None,
    )
    if audit_item is None:
        raise ReviewBundleError("natural-corpus runtime audit is missing from the review payload")
    audit = json.loads(audit_item.data.decode("utf-8"))
    if audit.get("artifact_type") != "natural_llm_corpus_runtime_audit":
        raise ReviewBundleError("unexpected natural-corpus runtime audit type")
    if audit.get("schema_version") != 2 or audit.get("status") != "complete":
        raise ReviewBundleError("natural-corpus runtime audit must be complete schema version 2")
    if audit.get("raw_cell_count") != EXPECTED_GENERATED_SOURCE_COUNT:
        raise ReviewBundleError("natural-corpus runtime audit must contain exactly 120 cells")

    runtime_environment = audit.get("runtime_environment")
    repository_identity = audit.get("repository_identity")
    if not isinstance(runtime_environment, Mapping):
        raise ReviewBundleError("natural-corpus runtime_environment must be an object")
    if not isinstance(repository_identity, Mapping):
        raise ReviewBundleError("natural-corpus repository_identity must be an object")
    identity = {
        "analysis_sha256": _require_sha256(
            audit.get("analysis_sha256"), label="natural-corpus analysis_sha256"
        ),
        "audit_protocol_sha256": _require_sha256(
            audit.get("audit_protocol_sha256"), label="natural-corpus audit_protocol_sha256"
        ),
        "deterministic_results_sha256": _require_sha256(
            audit.get("deterministic_results_sha256"),
            label="natural-corpus deterministic_results_sha256",
        ),
        "raw_cell_count": EXPECTED_GENERATED_SOURCE_COUNT,
        "runtime_environment": dict(runtime_environment),
        "schema_version": 2,
        "status": "complete",
    }
    return identity, dict(repository_identity)


def refresh_artifact_manifest(repo_root: str | Path) -> dict[str, object]:
    """Explicitly refresh the content identities for the review allowlist."""

    root = _raw_repo_root(repo_root)
    files = collect_review_files(root, validate_artifact_manifest=False)
    manifest_item = next(
        (item for item in files if item.relative_path == ARTIFACT_MANIFEST_PATH),
        None,
    )
    if manifest_item is None:
        payload: dict[str, Any] = {
            "artifact_type": ARTIFACT_MANIFEST_TYPE,
            "manifest_scope": ARTIFACT_MANIFEST_SCOPE,
            "schema_version": ARTIFACT_MANIFEST_SCHEMA_VERSION,
        }
    else:
        payload = json.loads(manifest_item.data.decode("utf-8"))
        _validate_artifact_manifest_header(payload, allow_legacy_scope=True)
    natural_identity, repository_identity = _natural_audit_manifest_metadata(files)

    payload_files = sorted(
        (item for item in files if item.relative_path != ARTIFACT_MANIFEST_PATH),
        key=lambda item: _sort_key(item.relative_path),
    )
    payload["generated_date"] = date.today().isoformat()
    payload["manifest_scope"] = ARTIFACT_MANIFEST_SCOPE
    payload["natural_corpus_audit_identity"] = natural_identity
    payload["repository_identity"] = repository_identity
    payload["file_count_excluding_this_manifest"] = len(payload_files)
    payload["files"] = [
        {
            "bytes": len(item.data),
            "path": item.relative_path.as_posix(),
            "sha256": _sha256(item.data),
        }
        for item in payload_files
    ]
    manifest_data = (json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    findings = scan_text_for_sensitive_content(
        manifest_data.decode("utf-8"),
        relative_path=ARTIFACT_MANIFEST_PATH,
    )
    if findings:
        raise ReviewBundleError("refreshed artifact manifest failed sensitive-content scan")

    target = root / ARTIFACT_MANIFEST_PATH
    handle, raw_temp = tempfile.mkstemp(prefix=".artifact-manifest-", suffix=".json", dir=target.parent)
    os.close(handle)
    temp_path = Path(raw_temp)
    try:
        temp_path.write_bytes(manifest_data)
        os.replace(temp_path, target)
    finally:
        if temp_path.exists():
            temp_path.unlink()

    collect_review_files(root)
    return {
        "file_count": len(payload_files),
        "manifest_path": str(target),
        "manifest_sha256": _sha256(manifest_data),
    }


def _resolve_output_target(root: Path, raw_path: str | Path, *, label: str) -> Path:
    raw = Path(raw_path).expanduser()
    candidate = raw if raw.is_absolute() else root / raw
    output_root = (root / "output").resolve(strict=False)
    target = candidate.resolve(strict=False)
    if not _is_relative_to(target, output_root) or target == output_root:
        raise ReviewBundleError(f"{label} must stay below the repository output directory: {target}")
    _reject_symlink_components(root, candidate)
    return target


def _manifest_bytes(files: Iterable[BundleFile]) -> bytes:
    rows = [
        {
            "bytes": len(item.data),
            "path": item.relative_path.as_posix(),
            "sha256": _sha256(item.data),
        }
        for item in sorted(files, key=lambda item: _sort_key(item.relative_path))
    ]
    payload = {
        "artifact_type": "anonymous_paper_review_bundle_manifest",
        "files": rows,
        "manifest_scope": "payload_files_excluding_this_manifest",
        "schema_version": 1,
    }
    return (json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_staging_tree(staging: Path, files: list[BundleFile], manifest_data: bytes) -> None:
    for item in files:
        destination = staging / item.relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(item.data)
    manifest_target = staging / MANIFEST_PATH
    manifest_target.write_bytes(manifest_data)


def _create_staging_directory(parent: Path) -> Path:
    for _attempt in range(100):
        candidate = parent / f".paper-review-bundle-{os.getpid()}-{secrets.token_hex(6)}"
        try:
            candidate.mkdir()
        except FileExistsError:
            continue
        return candidate
    raise ReviewBundleError(f"could not allocate a staging directory below: {parent}")


def _zip_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIMESTAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = (0o100644 & 0xFFFF) << 16
    info.flag_bits |= 0x800
    return info


def _write_deterministic_zip(staging: Path, zip_path: Path) -> None:
    members = sorted(
        [path for path in staging.rglob("*") if path.is_file()],
        key=lambda path: _sort_key(path.relative_to(staging)),
    )
    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for member in members:
            relative = member.relative_to(staging).as_posix()
            archive.writestr(_zip_info(relative), member.read_bytes(), compresslevel=9)


def export_paper_review_bundle(
    *,
    repo_root: str | Path,
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
    zip_path: str | Path = DEFAULT_ZIP_PATH,
) -> dict[str, object]:
    """Create a validated directory bundle and byte-stable ZIP archive."""

    root = _raw_repo_root(repo_root)
    files = collect_review_files(root)
    target_dir = _resolve_output_target(root, output_dir, label="output directory")
    target_zip = _resolve_output_target(root, zip_path, label="ZIP path")
    if target_zip.suffix.casefold() != ".zip":
        raise ReviewBundleError(f"ZIP path must end in .zip: {target_zip}")
    if _is_relative_to(target_zip, target_dir):
        raise ReviewBundleError("ZIP path must not be inside the exported directory")
    if target_dir.exists() and not target_dir.is_dir():
        raise ReviewBundleError(f"output directory path is not a directory: {target_dir}")
    if target_zip.exists() and not target_zip.is_file():
        raise ReviewBundleError(f"ZIP path is not a regular file: {target_zip}")
    for item in files:
        if _is_relative_to(item.source_path, target_dir) or item.source_path == target_zip:
            raise ReviewBundleError("output targets must not contain or replace an allowlisted source artifact")

    manifest_data = _manifest_bytes(files)
    manifest_findings = scan_text_for_sensitive_content(
        manifest_data.decode("utf-8"),
        relative_path=MANIFEST_PATH,
    )
    if manifest_findings:
        raise ReviewBundleError("generated manifest failed sensitive-content scan")

    target_dir.parent.mkdir(parents=True, exist_ok=True)
    target_zip.parent.mkdir(parents=True, exist_ok=True)
    # tempfile.mkdtemp uses restrictive 0700-style ACLs on Windows. A normal
    # mkdir keeps the output parent's inherited read permissions after rename.
    staging = _create_staging_directory(target_dir.parent)
    zip_handle, raw_temp_zip = tempfile.mkstemp(prefix=".paper-review-bundle-", suffix=".zip", dir=target_zip.parent)
    os.close(zip_handle)
    temp_zip = Path(raw_temp_zip)
    try:
        _write_staging_tree(staging, files, manifest_data)
        _write_deterministic_zip(staging, temp_zip)
        zip_sha256 = _sha256(temp_zip.read_bytes())

        if target_dir.exists():
            shutil.rmtree(target_dir)
        staging.replace(target_dir)
        os.replace(temp_zip, target_zip)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
        if temp_zip.exists():
            temp_zip.unlink()

    return {
        "file_count": len(files),
        "manifest_sha256": _sha256(manifest_data),
        "output_dir": str(target_dir),
        "zip_path": str(target_zip),
        "zip_sha256": zip_sha256,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--zip-path", type=Path, default=DEFAULT_ZIP_PATH)
    parser.add_argument(
        "--refresh-artifact-manifest",
        action="store_true",
        help="explicitly refresh allowlisted file identities before export",
    )
    args = parser.parse_args(argv)
    try:
        refresh_result = None
        if args.refresh_artifact_manifest:
            refresh_result = refresh_artifact_manifest(args.repo_root)
        result = export_paper_review_bundle(
            repo_root=args.repo_root,
            output_dir=args.output_dir,
            zip_path=args.zip_path,
        )
    except ReviewBundleError as exc:
        print(f"[FAIL] {exc}")
        return 1
    if refresh_result is not None:
        result["artifact_manifest_refresh"] = refresh_result
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
