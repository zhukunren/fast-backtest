from __future__ import annotations

"""Build a curated, path-scrubbed research snapshot for the SoftwareX paper."""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TARGET = ROOT / "output" / "paper_experiments" / "research_snapshot_v1_candidate"
SNAPSHOT_SCHEMA_VERSION = 1
SNAPSHOT_DATE = "2026-08-14"

RUNTIME_DIRS = (
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "integrations",
    "runtime_lifecycle",
    "strategies",
    "trading",
)
ROOT_FILES = (
    ".env.example",
    ".gitignore",
    "AGENTS.md",
    "CHANGELOG.md",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "MANIFEST.in",
    "OPEN_SOURCE_RELEASE.md",
    "README.md",
    "ROADMAP.md",
    "SECURITY.md",
    "constraints-ci.txt",
    "conftest.py",
    "pyproject.toml",
    "pytest.ini",
    "python-dependency-audit-policy.json",
    "requirements.txt",
)
TOOL_FILES = (
    "tools/agent_strategy_backtest.py",
    "tools/codex_strategy.py",
)
PAPER_TOOL_SUFFIXES = {".py", ".json", ".txt"}
PAPER_TOOL_EXTRA = {"Dockerfile.replay"}
TEST_FILES = (
    "tests/test_offline_smoke.py",
    "tests/test_paper_experiments.py",
    "tests_support/__init__.py",
    "tests_support/env.py",
    "tests_support/offline_smoke_support.py",
    "tests_support/fixtures/offline_smoke/stock_basic.csv",
    "tests_support/fixtures/offline_smoke/trade_calendar.csv",
    "tests_support/fixtures/offline_smoke/prices/300001.SZ.csv",
)
STRATEGY_FILES = (
    "strategy_library/__init__.py",
    "strategy_library/generated/__init__.py",
    "strategy_library/generated/codex_paper_2021_2025_target_search.py",
)
DOC_FILES = (
    "docs/README.md",
    "docs/handbook.md",
    "docs/validation/pydantic.md",
    "docs/paper_submission/README.md",
    "docs/paper_submission/author_metadata_and_declarations.md",
    "docs/paper_submission/cover_letter.md",
    "docs/paper_submission/highlights.txt",
    "docs/paper_submission/research_snapshot_release.md",
    "docs/paper_submission/softwarex_manuscript.md",
    "docs/paper_submission/supplementary_material.md",
)
FIGURE_DIR = "docs/paper_submission/figures"
REPORT_SOURCES = {
    "evidence/longitudinal/trace.json": "output/paper_experiments/codex_longitudinal_search_20260812/trace.json",
    "evidence/longitudinal/iteration_0022_record.json": "output/paper_experiments/codex_longitudinal_search_20260812/iterations/iteration_0022/record.json",
    "evidence/replay/final_strategy_replay_v2_report.json": "output/paper_experiments/codex_system_validation_20260812/final_strategy_replay_v2/report.json",
    "evidence/replay/clean_snapshot_replay_v2_report.json": "output/paper_experiments/clean_snapshot_replay_v2_20260813/report.json",
    "evidence/sensitivity/trading_sensitivity_report.json": "output/paper_experiments/trading_sensitivity_20260813/report.json",
    "evidence/contracts/contracts_v3_report.json": "output/paper_experiments/codex_system_validation_20260812/contracts_v3/report.json",
    "evidence/performance/performance_v2_report.json": "output/paper_experiments/codex_system_validation_20260812/performance_v2/report.json",
    "evidence/scaling/real_workflow_scaling_report.json": "output/paper_experiments/codex_system_validation_20260812/real_workflow_scaling/report.json",
    "evidence/workflow/workflow_comparison_exclusion.json": "tools/paper_experiments/workflow_comparison_exclusion_20260813.json",
}
PROTOCOL_PATCHES = {
    "reproduction/protocol_codex_system_validation_v2.json": "tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json",
    "reproduction/protocol_clean_snapshot_replay_v2.json": "tools/paper_experiments/protocol_clean_snapshot_replay_v2_20260813.json",
    "reproduction/protocol_workflow_comparison.json": "tools/paper_experiments/protocol_workflow_comparison_20260813.json",
    "reproduction/protocol_real_workflow_scaling.json": "tools/paper_experiments/protocol_real_workflow_scaling_20260812.json",
    "reproduction/protocol_trading_sensitivity.json": "tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json",
}
PANEL_MANIFEST = "data/panel_cache/stock_daily.manifest.json"
PANEL_MANIFEST_SOURCE = "data/panel_cache/stock_daily.manifest.json"

ABSOLUTE_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/][^\"']+|/(?:Users|home|mnt|tmp)/[^\"']+)"
)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_relative(path: str) -> Path:
    candidate = Path(path)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"unsafe snapshot path: {path}")
    return candidate


def _copy(source: Path, target: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def _copy_tree(source: Path, target: Path) -> None:
    if not source.is_dir():
        raise FileNotFoundError(source)
    for path in sorted(source.rglob("*"), key=lambda item: item.relative_to(source).as_posix().casefold()):
        relative = path.relative_to(source)
        if any(part in {"__pycache__", ".claude", ".codex"} for part in relative.parts):
            continue
        if path.is_dir():
            continue
        if path.name in {"config.local.ini", "config.ini.bak"}:
            continue
        if path.suffix.casefold() in {".parquet", ".db", ".sqlite", ".sqlite3", ".xlsx", ".xls"}:
            continue
        _copy(path, target / relative)


def _scrub_string(value: str) -> str:
    text = value.replace(str(ROOT.resolve()), "<WORKSPACE>")
    text = text.replace(str(ROOT.resolve()).replace("\\", "/"), "<WORKSPACE>")
    text = ABSOLUTE_PATH_RE.sub("<REDACTED_PATH>", text)
    return text


def _scrub_json(value: Any) -> Any:
    if isinstance(value, str):
        return _scrub_string(value)
    if isinstance(value, list):
        return [_scrub_json(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _scrub_json(item) for key, item in value.items()}
    return value


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def _copy_scrubbed_json(source: Path, target: Path) -> str:
    original_hash = sha256_file(source)
    _write_json(target, _scrub_json(_read_json(source)))
    return original_hash


def _patch_protocol(value: Any, *, snapshot_relative_universe: str) -> Any:
    value = _scrub_json(value)
    if not isinstance(value, dict):
        return value
    # The fixed-universe worker and validation replay originally pointed into
    # ignored output directories. Replace only those provenance pointers.
    measurement = value.get("measurement_contract")
    if isinstance(measurement, dict):
        universe = measurement.get("universe")
        if isinstance(universe, dict) and "path" in universe:
            universe["path"] = snapshot_relative_universe
    search = value.get("search_evidence")
    if isinstance(search, dict):
        if "first_passage_record" in search:
            search["first_passage_record"] = "evidence/longitudinal/iteration_0022_record.json"
        if "trace" in search:
            search["trace"] = "evidence/longitudinal/trace.json"
    source = value.get("source_snapshot")
    if isinstance(source, dict):
        overlays = source.get("overlay_files")
        if isinstance(overlays, list):
            for item in overlays:
                if isinstance(item, dict) and str(item.get("path", "")).endswith("summary.json"):
                    item["path"] = snapshot_relative_universe
    return value


def _copy_protocol(source: Path, target: Path, *, universe_path: str) -> str:
    original_hash = sha256_file(source)
    _write_json(target, _patch_protocol(_read_json(source), snapshot_relative_universe=universe_path))
    return original_hash


def _write_snapshot_readme(target: Path) -> None:
    text = """# JSHS V1 Research Snapshot (candidate)

This directory is a curated research snapshot for the SoftwareX manuscript. It
contains the V1 runtime surface used by the paper, the final first-passage rule
module, frozen protocols, focused tests, figures, and path-scrubbed supporting
reports. It is a release candidate, not yet an immutable public release: the
authors still need to publish it from a reviewed repository, assign a tag and
archival DOI, and complete the manuscript's author metadata.

## Run the offline checks

From this directory, install the declared Python dependencies and run:

```powershell
python -m pytest tests/test_paper_experiments.py -q
python tests/test_offline_smoke.py
```

The document-builder test additionally needs the official SoftwareX template.
That template is retained in the submission workspace and is intentionally not
copied into this candidate snapshot.

## Licensed market panel

The real panel is not redistributed. Obtain the authorized Parquet file and
place it at `data/panel_cache/stock_daily.parquet`. Verify its SHA-256 against
`data/panel_cache/stock_daily.manifest.json` before running the real replay.
The manifest records the schema, row/security counts, date span, and source
native price-adjustment declaration.

The original 22-step Codex conversation is not exactly reproducible: serving
identity, revision, seed, hidden state, and the continuing conversation were
not exposed. The included final evaluator evidence establishes same-host
repeatability and source reuse, not independent third-party reproduction.

## Reproduction entry points

- `reproduction/protocol_codex_system_validation_v2.json` binds the final
  strategy replay to the snapshot-local first-passage record.
- `reproduction/protocol_workflow_comparison.json` binds the fixed-universe
  worker to the snapshot-local universe artifact.
- `evidence/` contains selected, path-scrubbed reports. Each report's
  `source_report_sha256` is recorded in `snapshot_manifest.json`.
- `docs/paper_submission/` contains the manuscript source, supplement,
  figures, highlights, and submission checklist.

The `jshs` alpha wheel is not this artifact. The paper evaluates this larger V1
source surface and must cite the immutable release of this snapshot instead.
"""
    (target / "README.md").write_text(text, encoding="utf-8", newline="\n")


def _write_license_alias(target: Path) -> None:
    source = target / "LICENSE"
    (target / "Licence.txt").write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")


def build_snapshot(target: Path) -> dict[str, Any]:
    target = target.resolve()
    if target.exists():
        if target == ROOT or ROOT not in target.parents:
            raise ValueError(f"refusing to clean unsafe snapshot target: {target}")
        shutil.rmtree(target)
    target.mkdir(parents=True)

    for relative in ROOT_FILES:
        source = ROOT / relative
        if source.is_file():
            _copy(source, target / relative)
    for directory in RUNTIME_DIRS:
        _copy_tree(ROOT / directory, target / directory)
    for relative in TOOL_FILES + TEST_FILES + STRATEGY_FILES + DOC_FILES:
        source = ROOT / relative
        if source.is_file():
            _copy(source, target / relative)
    figure_source = ROOT / FIGURE_DIR
    if figure_source.is_dir():
        _copy_tree(figure_source, target / FIGURE_DIR)

    paper_tools = ROOT / "tools" / "paper_experiments"
    for source in sorted(paper_tools.iterdir(), key=lambda item: item.name.casefold()):
        if source.is_file() and (source.suffix.casefold() in PAPER_TOOL_SUFFIXES or source.name in PAPER_TOOL_EXTRA):
            _copy(source, target / "tools" / "paper_experiments" / source.name)

    universe_source = ROOT / "output" / "paper_experiments" / "codex_longitudinal_search_20260812" / "iterations" / "iteration_0022" / "run_output" / "summary.json"
    universe_target = target / "evidence" / "longitudinal" / "iteration_0022_summary.json"
    universe_hash = _copy_scrubbed_json(universe_source, universe_target)
    record_source = ROOT / "output" / "paper_experiments" / "codex_longitudinal_search_20260812" / "iterations" / "iteration_0022" / "record.json"
    record_hash = _copy_scrubbed_json(record_source, target / "evidence" / "longitudinal" / "iteration_0022_record.json")

    report_hashes: dict[str, str] = {}
    for relative, source_relative in REPORT_SOURCES.items():
        source = ROOT / source_relative
        report_hashes[relative] = _copy_scrubbed_json(source, target / relative)

    # The fixed-universe protocol consumes the summary artifact above. Keep a
    # second stable name for protocols and make the path explicit in the README.
    universe_protocol_path = "evidence/longitudinal/iteration_0022_summary.json"
    protocol_hashes: dict[str, str] = {}
    for relative, source_relative in PROTOCOL_PATCHES.items():
        source = ROOT / source_relative
        protocol_hashes[relative] = _copy_protocol(
            source,
            target / relative,
            universe_path=universe_protocol_path,
        )

    panel_source = ROOT / PANEL_MANIFEST_SOURCE
    panel_hash = _copy_scrubbed_json(panel_source, target / PANEL_MANIFEST)
    _write_snapshot_readme(target)
    _write_license_alias(target)

    files: list[dict[str, Any]] = []
    for path in sorted(target.rglob("*"), key=lambda item: item.relative_to(target).as_posix().casefold()):
        if not path.is_file() or path.name == "snapshot_manifest.json":
            continue
        relative = path.relative_to(target).as_posix()
        files.append({"path": relative, "bytes": path.stat().st_size, "sha256": sha256_file(path)})

    manifest = {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "snapshot_id": "jshs_softwarex_evaluated_v1_candidate",
        "snapshot_date": SNAPSHOT_DATE,
        "source_base_commit": "32853ad1b383aff927ab5335473770a9aefb3dce",
        "source_base_tree": "e59a9e46584d951862710575678ab6fa4dfa63a7",
        "software_artifact_boundary": "evaluated V1 runtime and paper evidence; not the jshs alpha wheel",
        "licensed_data": {
            "panel_manifest": PANEL_MANIFEST,
            "panel_sha256": "204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e",
            "manifest_source_sha256": panel_hash,
            "redistributed": False,
        },
        "source_artifacts": {
            "final_strategy_sha256": sha256_file(ROOT / "strategy_library/generated/codex_paper_2021_2025_target_search.py"),
            "first_passage_summary_sha256": universe_hash,
            "first_passage_record_sha256": record_hash,
            "reports_original_sha256": report_hashes,
            "protocols_original_sha256": protocol_hashes,
        },
        "excluded": [
            "credentials and local configuration overrides",
            "vendor-restricted Parquet market data",
            "the internal output directory and raw run caches",
            "private or unrelated generated strategies",
            "V2/V3/Web product surfaces",
            "host-specific paths and runtime executable names from reports",
        ],
        "files": files,
    }
    _write_json(target / "snapshot_manifest.json", manifest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    args = parser.parse_args()
    manifest = build_snapshot(args.target)
    target = args.target.resolve()
    print(json.dumps({"target": str(target), "file_count": len(manifest["files"]), "manifest": str(target / "snapshot_manifest.json")}, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
