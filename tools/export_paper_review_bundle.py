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
from pathlib import Path
from typing import Iterable
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = Path("output/paper_review_bundle")
DEFAULT_ZIP_PATH = Path("output/paper_review_bundle.zip")
MANIFEST_PATH = Path("manifest.json")
ARTIFACT_MANIFEST_PATH = Path("paper/control_plane/evidence/artifact_manifest.json")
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
PAPER_IMPLEMENTATION_FILES = (
    Path("core/research_campaign.py"),
    Path("core/research_identity.py"),
    Path("core/strategy_spec.py"),
    Path("strategies/code_security.py"),
    Path("strategies/static_check.py"),
    Path("strategies/strategy_loader.py"),
    Path("strategy_library/builtin/offline_smoke.py"),
    Path("tests_support/fixtures/offline_smoke/prices/300001.SZ.csv"),
    Path("tests_support/fixtures/offline_smoke/stock_basic.csv"),
    Path("tests_support/fixtures/offline_smoke/trade_calendar.csv"),
)
PAPER_TEST_FILES = (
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
    evidence_dir = root / EVIDENCE_ROOT
    _reject_symlink_components(root, evidence_dir)
    if not evidence_dir.is_dir():
        raise ReviewBundleError(f"required evidence directory is missing: {EVIDENCE_ROOT.as_posix()}")

    files: list[tuple[Path, Path]] = []
    for candidate in sorted(evidence_dir.rglob("*"), key=_sort_key):
        _reject_symlink_components(root, candidate)
        if candidate.is_file() and candidate.suffix.casefold() == ".json":
            relative = candidate.relative_to(root)
            resolved = _resolve_source_file(root, relative, required=True)
            assert resolved is not None
            files.append((relative, resolved))
    if not files:
        raise ReviewBundleError(f"evidence directory contains no aggregate JSON: {EVIDENCE_ROOT.as_posix()}")
    return files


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


def collect_review_files(repo_root: str | Path) -> list[BundleFile]:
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
    _validate_artifact_manifest(files)
    return files


def _validate_artifact_manifest(files: list[BundleFile]) -> None:
    manifest_item = next(
        (item for item in files if item.relative_path == ARTIFACT_MANIFEST_PATH),
        None,
    )
    if manifest_item is None:
        return

    payload = json.loads(manifest_item.data.decode("utf-8"))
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
    observed: dict[str, dict[str, object]] = {}
    row_paths: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ReviewBundleError("artifact manifest file rows must be objects")
        path = row.get("path")
        size = row.get("bytes")
        sha256 = row.get("sha256")
        if not isinstance(path, str) or not isinstance(size, int) or not isinstance(sha256, str):
            raise ReviewBundleError("artifact manifest file rows require path, bytes, and sha256")
        if path in observed:
            raise ReviewBundleError(f"artifact manifest contains duplicate path: {path}")
        observed[path] = {"bytes": size, "sha256": sha256}
        row_paths.append(path)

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
    args = parser.parse_args(argv)
    try:
        result = export_paper_review_bundle(
            repo_root=args.repo_root,
            output_dir=args.output_dir,
            zip_path=args.zip_path,
        )
    except ReviewBundleError as exc:
        print(f"[FAIL] {exc}")
        return 1
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
