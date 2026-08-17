from __future__ import annotations

"""Audit a curated SoftwareX research snapshot before public release."""

import argparse
import hashlib
import json
import re
import tomllib
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
MANIFEST_NAME = "snapshot_manifest.json"
PROSPECTIVE_TASK_IDS = (
    "momentum_persistence",
    "short_reversal",
    "low_volatility_trend",
    "volume_breakout",
    "moving_average_pullback",
    "volatility_adjusted_momentum",
)

REQUIRED_FILES = {
    ".env.example",
    ".github/workflows/research-snapshot-offline.yml",
    "CITATION.cff",
    "LICENSE",
    "Licence.txt",
    "README.md",
    "REPRODUCING.md",
    "THIRD_PARTY_NOTICES.md",
    "data/panel_cache/stock_daily.manifest.json",
    "docs/paper_submission/independent_reproduction_protocol.md",
    "docs/paper_submission/jshs_softwarex_manuscript.docx",
    "docs/paper_submission/softwarex_manuscript.md",
    "evidence/longitudinal/trace.json",
    "evidence/replay/final_strategy_replay_v2_report.json",
    "evidence/prospective_multitask_workflow/audit.json",
    "evidence/prospective_multitask_workflow/frozen_amendment.json",
    "evidence/prospective_multitask_workflow/frozen_protocol.json",
    "evidence/prospective_multitask_workflow/report.json",
    "output/paper_experiments/softwarex_official_template.docx",
    "pyproject.toml",
    "requirements.txt",
    "strategy_library/generated/codex_paper_2021_2025_target_search.py",
    "strategy_library/generated/codex_prospective_low_volatility_trend_20260814.py",
    "strategy_library/generated/codex_prospective_momentum_persistence_20260814.py",
    "strategy_library/generated/codex_prospective_moving_average_pullback_20260814.py",
    "strategy_library/generated/codex_prospective_short_reversal_20260814.py",
    "strategy_library/generated/codex_prospective_volatility_adjusted_momentum_20260814.py",
    "strategy_library/generated/codex_prospective_volume_breakout_20260814.py",
    "tests/test_offline_smoke.py",
    "tests/test_paper_experiments.py",
    "tools/run_paper_experiments.py",
    "tools/paper_experiments/build_research_snapshot.py",
    "tools/paper_experiments/audit_research_snapshot.py",
    "tools/paper_experiments/amendment_prospective_multitask_open_ended_20260814.json",
    "tools/paper_experiments/prospective_multitask_workflow.py",
    "tools/paper_experiments/protocol_prospective_multitask_workflow_20260814.json",
}
ALLOWED_OUTPUT_FILES = {
    "output/paper_experiments/softwarex_official_template.docx",
}
FORBIDDEN_PATHS = {
    "config/config.local.ini",
    "config/users.json",
    "data/ths_index_member_dict.json",
    "data/panel_cache/stock_daily.parquet",
}
FORBIDDEN_PARTS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "node_modules",
}
FORBIDDEN_SUFFIXES = {
    ".db",
    ".key",
    ".parquet",
    ".pem",
    ".pfx",
    ".p12",
    ".pyc",
    ".pyo",
    ".sqlite",
    ".sqlite3",
    ".xls",
    ".xlsx",
}
TEXT_SUFFIXES = {
    "",
    ".cfg",
    ".cff",
    ".csv",
    ".in",
    ".ini",
    ".json",
    ".md",
    ".ps1",
    ".py",
    ".sh",
    ".toml",
    ".tsv",
    ".txt",
    ".yaml",
    ".yml",
}
STATIC_PATTERNS = (
    (
        "private key block",
        re.compile(r"-----BEGIN (?:RSA |DSA |EC |OPENSSH )?PRIVATE KEY-----"),
    ),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{30,}\b")),
    (
        "service API key",
        re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b"),
    ),
    (
        "database URL with credentials",
        re.compile(
            r"(?i)\b(?:mysql|mariadb|postgres|postgresql)://"
            r"[^:\s/@]+:[^@\s]+@"
        ),
    ),
    (
        "Windows user path",
        re.compile(r"\b[A-Za-z]:[\\/]Users[\\/][^\\/\s\"']+"),
    ),
    (
        "Windows absolute path",
        re.compile(
            r"\b[A-Za-z]:[\\/](?:[^\\/\s\"']+[\\/])+[^\\/\s\"']+"
        ),
    ),
    (
        "Unix user path",
        re.compile(r"\b/(?:Users|home|mnt)/[A-Za-z0-9._-]+"),
    ),
)
QUOTED_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(?:api[_-]?key|access[_-]?token|secret|token|password|passwd|pwd)\b"
    r"[\"']?\s*[:=]\s*[\"'](?P<value>[^\"']+)[\"']"
)
UNQUOTED_CONFIG_SECRET_RE = re.compile(
    r"(?i)^\s*(?:api[_-]?key|access[_-]?token|secret|token|password|passwd|pwd)\b"
    r"\s*[:=]\s*(?P<value>[^\s,;#]+)"
)
PLACEHOLDER_PREFIXES = (
    "<",
    "$",
    "%",
    "...",
    "changeme",
    "dummy",
    "example",
    "fake",
    "loader-",
    "missing",
    "none",
    "not-",
    "not_",
    "null",
    "placeholder",
    "redacted",
    "set-",
    "test-",
    "unused",
    "xxx",
    "your-",
    "your_",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_manifest_path(value: str) -> bool:
    path = PurePosixPath(value)
    return bool(value) and not path.is_absolute() and ".." not in path.parts and "\\" not in value


def _actual_files(root: Path) -> list[Path]:
    return sorted(
        (path for path in root.rglob("*") if path.is_file()),
        key=lambda path: path.relative_to(root).as_posix().casefold(),
    )


def _manifest_records(value: Any, failures: list[str]) -> dict[str, dict[str, Any]]:
    if not isinstance(value, list):
        failures.append("manifest files field is not a list")
        return {}
    records: dict[str, dict[str, Any]] = {}
    declared_order: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            failures.append(f"manifest file record {index} is invalid")
            continue
        relative = str(item["path"])
        if not _safe_manifest_path(relative):
            failures.append(f"unsafe manifest path: {relative!r}")
            continue
        if relative in records:
            failures.append(f"duplicate manifest path: {relative}")
            continue
        records[relative] = item
        declared_order.append(relative)
    if declared_order != sorted(declared_order, key=str.casefold):
        failures.append("manifest file records are not case-insensitively sorted")
    return records


def _check_manifest(root: Path, manifest: dict[str, Any], failures: list[str]) -> list[Path]:
    records = _manifest_records(manifest.get("files"), failures)
    actual_files = _actual_files(root)
    actual_paths = {
        path.relative_to(root).as_posix()
        for path in actual_files
        if path.relative_to(root).as_posix() != MANIFEST_NAME
    }
    declared_paths = set(records)
    for relative in sorted(declared_paths - actual_paths, key=str.casefold):
        failures.append(f"manifested file is missing: {relative}")
    for relative in sorted(actual_paths - declared_paths, key=str.casefold):
        failures.append(f"unmanifested file: {relative}")
    for relative in sorted(actual_paths & declared_paths, key=str.casefold):
        path = root / PurePosixPath(relative)
        record = records[relative]
        expected_size = record.get("bytes")
        if not isinstance(expected_size, int) or path.stat().st_size != expected_size:
            failures.append(f"size mismatch: {relative}")
        expected_hash = str(record.get("sha256", "")).lower()
        if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
            failures.append(f"invalid declared SHA-256: {relative}")
        elif sha256_file(path) != expected_hash:
            failures.append(f"SHA-256 mismatch: {relative}")
    for required in sorted(REQUIRED_FILES, key=str.casefold):
        if required not in actual_paths:
            failures.append(f"required snapshot file is missing: {required}")
    return actual_files


def _check_boundary(root: Path, manifest: dict[str, Any], files: list[Path], failures: list[str]) -> None:
    runtime_identity = manifest.get("evaluated_runtime_identity")
    if not isinstance(runtime_identity, dict):
        failures.append("evaluated runtime identity is missing")
    else:
        if runtime_identity.get("base_commit") != manifest.get("source_base_commit"):
            failures.append("evaluated runtime base commit is inconsistent")
        if runtime_identity.get("base_tree") != manifest.get("source_base_tree"):
            failures.append("evaluated runtime base tree is inconsistent")
        if runtime_identity.get("declared_runtime_paths_match_base") is not True:
            failures.append("evaluated runtime was not verified against its base tree")
    candidate_identity = manifest.get("candidate_release_identity")
    if not isinstance(candidate_identity, dict) or candidate_identity.get("identity_source") != "snapshot_manifest.files":
        failures.append("candidate release identity is not bound to the file manifest")

    for path in files:
        relative = path.relative_to(root).as_posix()
        parts = set(PurePosixPath(relative).parts)
        if path.is_symlink():
            failures.append(f"symbolic link is not allowed: {relative}")
        if parts & FORBIDDEN_PARTS:
            failures.append(f"transient or private path is present: {relative}")
        if path.suffix.casefold() in FORBIDDEN_SUFFIXES:
            failures.append(f"forbidden file type is present: {relative}")
        if relative in FORBIDDEN_PATHS:
            failures.append(f"forbidden workspace artifact is present: {relative}")
        if relative.startswith("output/") and relative not in ALLOWED_OUTPUT_FILES:
            failures.append(f"undeclared output artifact is present: {relative}")
        if path.name == ".env" or path.name.endswith(".env.local"):
            failures.append(f"local environment file is present: {relative}")

    licensed = manifest.get("licensed_data")
    if not isinstance(licensed, dict) or licensed.get("redistributed") is not False:
        failures.append("licensed_data.redistributed must be false")
        return
    panel_path = root / "data/panel_cache/stock_daily.parquet"
    if panel_path.exists():
        failures.append("licensed market panel was redistributed")
    panel_manifest_path = root / str(licensed.get("panel_manifest", ""))
    if not panel_manifest_path.is_file():
        failures.append("licensed panel manifest is missing")
        return
    try:
        panel_manifest = json.loads(panel_manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        failures.append(f"panel manifest is unreadable: {type(exc).__name__}")
        return
    if panel_manifest.get("file_sha256") != licensed.get("panel_sha256"):
        failures.append("panel SHA-256 differs between panel manifest and snapshot manifest")
    output_value = str(panel_manifest.get("output", "")).replace("\\", "/")
    if output_value not in {"<WORKSPACE>", "<WORKSPACE>/data/panel_cache/stock_daily.parquet"}:
        failures.append("panel manifest output path is not scrubbed")


def _check_text(
    text: str,
    label: str,
    failures: list[str],
    *,
    scan_unquoted_config: bool = False,
) -> None:
    for line_number, line in enumerate(text.splitlines(), start=1):
        normalized = line.replace("\\\\", "\\")
        for pattern_label, pattern in STATIC_PATTERNS:
            if pattern.search(line) or pattern.search(normalized):
                failures.append(f"{label}:{line_number}: possible {pattern_label}")
        matches = list(QUOTED_SECRET_ASSIGNMENT_RE.finditer(line))
        if scan_unquoted_config:
            config_match = UNQUOTED_CONFIG_SECRET_RE.search(line)
            if config_match is not None:
                matches.append(config_match)
        for match in matches:
            value = match.group("value").strip().lower()
            if len(value) < 12 or value.startswith(PLACEHOLDER_PREFIXES):
                continue
            failures.append(f"{label}:{line_number}: possible secret assignment")


def _check_text_hygiene(root: Path, files: list[Path], failures: list[str]) -> None:
    for path in files:
        relative = path.relative_to(root).as_posix()
        if path.suffix.casefold() in TEXT_SUFFIXES:
            text = path.read_text(encoding="utf-8", errors="replace")
            _check_text(
                text,
                relative,
                failures,
                scan_unquoted_config=(
                    path.suffix.casefold() in {".cfg", ".env", ".ini"}
                    or path.name.casefold().startswith(".env")
                ),
            )
        if path.suffix.casefold() != ".docx" or not zipfile.is_zipfile(path):
            continue
        with zipfile.ZipFile(path) as package:
            for member in sorted(package.namelist(), key=str.casefold):
                if not member.casefold().endswith((".xml", ".rels", ".txt")):
                    continue
                text = package.read(member).decode("utf-8", errors="replace")
                _check_text(text, f"{relative}!{member}", failures)


def _check_license(root: Path, manifest: dict[str, Any], failures: list[str]) -> None:
    license_path = root / "LICENSE"
    alias_path = root / "Licence.txt"
    notice_path = root / "THIRD_PARTY_NOTICES.md"
    if license_path.is_file():
        license_text = license_path.read_text(encoding="utf-8")
        if "MIT License" not in license_text or "Permission is hereby granted" not in license_text:
            failures.append("LICENSE is not recognizable as the MIT License")
        if alias_path.is_file():
            alias_text = alias_path.read_text(encoding="utf-8")
            if alias_text.replace("\r\n", "\n") != license_text.replace("\r\n", "\n"):
                failures.append("Licence.txt content differs from LICENSE")
    pyproject_path = root / "pyproject.toml"
    if pyproject_path.is_file():
        project = tomllib.loads(pyproject_path.read_text(encoding="utf-8")).get("project", {})
        if project.get("license") != "MIT":
            failures.append("pyproject.toml project.license is not MIT")
        if project.get("license-files") != ["LICENSE"]:
            failures.append("pyproject.toml does not declare LICENSE as its license file")
    if notice_path.is_file():
        notice = notice_path.read_text(encoding="utf-8")
        template_hash = str(
            manifest.get("source_artifacts", {}).get("official_softwarex_template_sha256", "")
        )
        if "softwarex_official_template.docx" not in notice or template_hash not in notice:
            failures.append("third-party notice does not identify the official template and hash")


def _check_prospective_bundle(
    root: Path, manifest: dict[str, Any], failures: list[str]
) -> None:
    bundle = root / "evidence" / "prospective_multitask_workflow"
    try:
        report = json.loads((bundle / "report.json").read_text(encoding="utf-8"))
        audit = json.loads((bundle / "audit.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        failures.append(f"prospective campaign bundle is unreadable: {type(exc).__name__}")
        return
    aggregate = report.get("aggregate")
    design = report.get("design")
    if not report.get("valid") or not isinstance(aggregate, dict):
        failures.append("prospective campaign report is not valid")
        return
    expected_aggregate = {
        "task_count": 6,
        "terminal_task_count": 6,
        "development_pass_count": 6,
        "candidate_count": 28,
        "valid_candidate_count": 28,
        "sealed_task_count": 6,
    }
    for name, expected in expected_aggregate.items():
        if int(aggregate.get(name, -1)) != expected:
            failures.append(f"prospective campaign aggregate mismatch: {name}")
    if not isinstance(design, dict) or design.get("maximum_candidates_per_task") is not None:
        failures.append("prospective campaign does not expose the open-ended design")
    if not isinstance(design, dict) or design.get("maximum_search_wall_time_sec") is not None:
        failures.append("prospective campaign still declares a search-time ceiling")
    if audit.get("valid") is not True or audit.get("failures") != []:
        failures.append("prospective campaign audit is not clean")
    if str(audit.get("report_sha256", "")) != sha256_file(bundle / "report.json"):
        failures.append("prospective campaign audit does not bind the snapshot report")

    task_rows = report.get("task_results")
    sealed_rows = report.get("sealed_results")
    if not isinstance(task_rows, list) or not isinstance(sealed_rows, list):
        failures.append("prospective campaign rows are missing")
        return
    task_by_id = {
        str(item.get("task_id")): item for item in task_rows if isinstance(item, dict)
    }
    sealed_by_id = {
        str(item.get("task_id")): item for item in sealed_rows if isinstance(item, dict)
    }
    manifest_bundle = manifest.get("source_artifacts", {}).get(
        "prospective_campaign_bundle"
    )
    manifest_tasks = (
        manifest_bundle.get("tasks", {}) if isinstance(manifest_bundle, dict) else {}
    )
    if not isinstance(manifest_tasks, dict):
        failures.append("prospective campaign manifest metadata is missing")
        manifest_tasks = {}
    for task_id in PROSPECTIVE_TASK_IDS:
        task_root = bundle / "tasks" / task_id
        try:
            trace = json.loads((task_root / "trace.json").read_text(encoding="utf-8"))
            terminal = json.loads(
                (task_root / "terminal.json").read_text(encoding="utf-8")
            )
            sealed = json.loads(
                (task_root / "sealed" / "record.json").read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            failures.append(
                f"prospective task evidence is unreadable: {task_id}/{type(exc).__name__}"
            )
            continue
        row = task_by_id.get(task_id)
        sealed_row = sealed_by_id.get(task_id)
        if not isinstance(row, dict) or not isinstance(sealed_row, dict):
            failures.append(f"prospective report omits task: {task_id}")
            continue
        candidate_count = int(row.get("candidate_count", -1))
        if int(trace.get("candidate_count", -2)) != candidate_count:
            failures.append(f"prospective trace count mismatch: {task_id}")
        if terminal.get("terminal_reason") != "first_passage":
            failures.append(f"prospective task is not first-passage terminal: {task_id}")
        if int(terminal.get("terminal_candidate", -1)) != int(
            row.get("first_passage_candidate", -2)
        ):
            failures.append(f"prospective terminal candidate mismatch: {task_id}")
        generated = (
            root
            / "strategy_library"
            / "generated"
            / f"codex_prospective_{task_id}_20260814.py"
        )
        terminal_source = task_root / "terminal_strategy.py"
        sealed_source = task_root / "sealed" / "strategy.py"
        declared_hash = str(terminal.get("source_sha256", ""))
        if any(
            not path.is_file() or sha256_file(path) != declared_hash
            for path in (generated, terminal_source, sealed_source)
        ):
            failures.append(f"prospective terminal source mismatch: {task_id}")
        if sealed.get("classification_against_development_thresholds") != "Unmet":
            failures.append(f"prospective sealed classification changed: {task_id}")
        metadata = manifest_tasks.get(task_id)
        if not isinstance(metadata, dict) or metadata.get(
            "terminal_source_sha256"
        ) != declared_hash:
            failures.append(f"prospective manifest task identity mismatch: {task_id}")


def audit_snapshot(root: Path = ROOT) -> dict[str, Any]:
    root = root.resolve()
    failures: list[str] = []
    manifest_path = root / MANIFEST_NAME
    if not manifest_path.is_file():
        return {"ok": False, "root": str(root), "files_checked": 0, "failures": ["snapshot manifest is missing"]}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "root": str(root),
            "files_checked": 0,
            "failures": [f"snapshot manifest is unreadable: {type(exc).__name__}"],
        }
    if not isinstance(manifest, dict):
        return {"ok": False, "root": str(root), "files_checked": 0, "failures": ["snapshot manifest is not an object"]}
    files = _check_manifest(root, manifest, failures)
    _check_boundary(root, manifest, files, failures)
    _check_text_hygiene(root, files, failures)
    _check_license(root, manifest, failures)
    _check_prospective_bundle(root, manifest, failures)
    return {
        "ok": not failures,
        "root": str(root),
        "files_checked": len(files),
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)
    result = audit_snapshot(args.root)
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    if not result["ok"]:
        for failure in result["failures"]:
            print(f"[FAIL] {failure}")
        return 1
    print(f"[OK] research snapshot audit: files={result['files_checked']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
