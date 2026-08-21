from __future__ import annotations

"""Build a curated, path-scrubbed research snapshot for the SoftwareX paper."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
ROOT_NATIVE = str(ROOT)
ROOT_POSIX = ROOT.as_posix()
SNAPSHOT_SCHEMA_VERSION = 1
SNAPSHOT_DATE = "2026-08-17"
SOURCE_BASE_COMMIT = "32853ad1b383aff927ab5335473770a9aefb3dce"
SOURCE_BASE_TREE = "e59a9e46584d951862710575678ab6fa4dfa63a7"
REPRODUCTION_PROTOCOL = "docs/paper_submission/independent_reproduction_protocol.md"

RUNTIME_DIRS = (
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "runtime_lifecycle",
    "strategies",
    "trading",
)
ROOT_FILES = (
    ".env.example",
    ".gitignore",
    "AGENTS.md",
    "CITATION.cff",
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
    "tools/benchmark_v1_financial_digest.py",
    "tools/codex_strategy.py",
)
REPRODUCTION_TOOL_FILES = (
    "tools/run_paper_experiments.py",
)
PAPER_TOOL_SUFFIXES = {".py", ".json", ".txt"}
PAPER_TOOL_EXTRA = {"Dockerfile.replay"}
PAPER_TOOL_EXCLUDED = {
    "build_chinese_journal_docx.py",
    "release_manifest_agent_study.json",
    "release_manifest_v1.json",
    "render_chinese_journal_figures.py",
}
TREE_EXCLUDED_NAMES = {
    "config.ini.bak",
    "config.local.ini",
    "ths_index_member_dict.json",
    "users.json",
}
TEST_FILES = (
    "tests/test_offline_smoke.py",
    "tests/test_paper_experiments.py",
)
TEST_SUPPORT_DIR = "tests_support"
STRATEGY_DIRS = (
    "strategy_library/builtin",
)
STRATEGY_FILES = (
    "strategy_library/__init__.py",
    "strategy_library/generated/__init__.py",
    "strategy_library/generated/codex_paper_2021_2025_target_search.py",
)
PROSPECTIVE_TASK_IDS = (
    "momentum_persistence",
    "short_reversal",
    "low_volatility_trend",
    "volume_breakout",
    "moving_average_pullback",
    "volatility_adjusted_momentum",
)
PROSPECTIVE_STRATEGY_FILES = tuple(
    f"strategy_library/generated/codex_prospective_{task_id}_20260814.py"
    for task_id in PROSPECTIVE_TASK_IDS
)
PROSPECTIVE_EVIDENCE_SOURCE = (
    "output/paper_experiments/prospective_multitask_workflow_20260814"
)
PROSPECTIVE_EVIDENCE_TARGET = "evidence/prospective_multitask_workflow"
EVALUATED_RUNTIME_PATHS = (
    *RUNTIME_DIRS,
    *TOOL_FILES,
    *STRATEGY_DIRS,
    *STRATEGY_FILES,
)
DOC_FILES = (
    "docs/README.md",
    "docs/handbook.md",
    "docs/validation/pydantic.md",
    "docs/paper_submission/README.md",
    "docs/paper_submission/author_metadata_and_declarations.md",
    "docs/paper_submission/cover_letter.md",
    "docs/paper_submission/highlights.txt",
    REPRODUCTION_PROTOCOL,
    "docs/paper_submission/jshs_softwarex_manuscript.docx",
    "docs/paper_submission/research_snapshot_release.md",
    "docs/paper_submission/softwarex_manuscript.md",
    "docs/paper_submission/supplementary_material.md",
)
OUTPUT_EXCEPTIONS = (
    "output/paper_experiments/softwarex_official_template.docx",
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
    "evidence/workflow/workflow_trace_audit_report.json": "output/paper_experiments/workflow_trace_audit_20260814/report.json",
    "evidence/workflow/workflow_comparison_exclusion.json": "tools/paper_experiments/workflow_comparison_exclusion_20260813.json",
}
WORKFLOW_TASK_SOURCES = {
    "evidence/workflow/task_sources/iteration_0005_strategy.py": "output/paper_experiments/codex_longitudinal_search_20260812/iterations/iteration_0005/strategy.py",
    "evidence/workflow/task_sources/iteration_0011_strategy.py": "output/paper_experiments/codex_longitudinal_search_20260812/iterations/iteration_0011/strategy.py",
    "evidence/workflow/task_sources/iteration_0013_strategy.py": "output/paper_experiments/codex_longitudinal_search_20260812/iterations/iteration_0013/strategy.py",
    "evidence/workflow/task_sources/iteration_0016_strategy.py": "output/paper_experiments/codex_longitudinal_search_20260812/iterations/iteration_0016/strategy.py",
    "evidence/workflow/task_sources/iteration_0021_strategy.py": "output/paper_experiments/codex_longitudinal_search_20260812/iterations/iteration_0021/strategy.py",
}
WORKFLOW_PROTOCOL = "tools/paper_experiments/protocol_workflow_comparison_20260813.json"
PROTOCOL_PATCHES = {
    "reproduction/protocol_codex_system_validation_v2.json": "tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json",
    "reproduction/protocol_clean_snapshot_replay_v2.json": "tools/paper_experiments/protocol_clean_snapshot_replay_v2_20260813.json",
    "reproduction/protocol_workflow_comparison.json": "tools/paper_experiments/protocol_workflow_comparison_20260813.json",
    "reproduction/protocol_real_workflow_scaling.json": "tools/paper_experiments/protocol_real_workflow_scaling_20260812.json",
}
PANEL_MANIFEST = "data/panel_cache/stock_daily.manifest.json"
PANEL_MANIFEST_SOURCE = "data/panel_cache/stock_daily.manifest.json"

ABSOLUTE_PATH_RE = re.compile(
    r"(?:\b[A-Za-z]:[\\/](?![\\/])[^\"']+|/(?:Users|home|mnt|tmp)/[^\"']+)"
)
WINDOWS_ABSOLUTE_PATH_HINT_RE = re.compile(r"\b[A-Za-z]:[\\/](?![\\/])")
POSIX_ABSOLUTE_PATH_HINTS = ("/Users/", "/home/", "/mnt/", "/tmp/")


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


def _run_git(*arguments: str) -> list[str]:
    completed = subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        capture_output=True,
        check=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return [line.strip() for line in completed.stdout.splitlines() if line.strip()]


def _verify_evaluated_runtime_identity() -> dict[str, Any]:
    tree_lines = _run_git("rev-parse", f"{SOURCE_BASE_COMMIT}^{{tree}}")
    actual_tree = tree_lines[0] if tree_lines else ""
    if actual_tree != SOURCE_BASE_TREE:
        raise RuntimeError(
            f"evaluated source tree mismatch: expected {SOURCE_BASE_TREE}, got {actual_tree}"
        )
    changed = _run_git(
        "diff",
        "--name-only",
        SOURCE_BASE_COMMIT,
        "--",
        *EVALUATED_RUNTIME_PATHS,
    )
    untracked = _run_git(
        "ls-files",
        "--others",
        "--exclude-standard",
        "--",
        *EVALUATED_RUNTIME_PATHS,
    )
    if changed or untracked:
        details = sorted({*changed, *untracked}, key=str.casefold)
        raise RuntimeError(
            "evaluated runtime differs from the declared base commit: "
            + ", ".join(details)
        )
    return {
        "base_commit": SOURCE_BASE_COMMIT,
        "base_tree": SOURCE_BASE_TREE,
        "declared_runtime_paths_match_base": True,
        "verified_paths": list(EVALUATED_RUNTIME_PATHS),
    }


def _copy_tree(source: Path, target: Path) -> None:
    if not source.is_dir():
        raise FileNotFoundError(source)
    for path in sorted(source.rglob("*"), key=lambda item: item.relative_to(source).as_posix().casefold()):
        relative = path.relative_to(source)
        if any(part in {"__pycache__", ".claude", ".codex"} for part in relative.parts):
            continue
        if path.is_dir():
            continue
        if path.name in TREE_EXCLUDED_NAMES:
            continue
        if path.suffix.casefold() in {".parquet", ".db", ".sqlite", ".sqlite3", ".xlsx", ".xls"}:
            continue
        _copy(path, target / relative)


def _scrub_string(value: str) -> str:
    text = value.replace(ROOT_NATIVE, "<WORKSPACE>")
    text = text.replace(ROOT_POSIX, "<WORKSPACE>")
    if not WINDOWS_ABSOLUTE_PATH_HINT_RE.search(text) and not any(
        prefix in text for prefix in POSIX_ABSOLUTE_PATH_HINTS
    ):
        return text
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
    design = value.get("design")
    if isinstance(design, dict):
        for phase in ("pilot_tasks", "formal_tasks"):
            tasks = design.get(phase)
            if not isinstance(tasks, list):
                continue
            for item in tasks:
                if not isinstance(item, dict) or "source_round" not in item:
                    continue
                source_round = int(item["source_round"])
                item["source_path"] = (
                    f"evidence/workflow/task_sources/iteration_{source_round:04d}_strategy.py"
                )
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


def _copy_workflow_audit_bundle(target: Path) -> dict[str, Any]:
    evidence_root = (
        ROOT / "output" / "paper_experiments" / "codex_longitudinal_search_20260812"
    )
    source_trace = _read_json(evidence_root / "trace.json")
    records = source_trace.get("records")
    if not isinstance(records, list) or len(records) != 22:
        raise ValueError("workflow audit bundle requires the complete 22-candidate trace")

    bundle_root = "evidence/longitudinal/audit_iterations"
    patched_records: list[dict[str, Any]] = []
    source_hashes: dict[str, str] = {}
    summary_original_hashes: dict[str, str] = {}
    for expected_iteration, raw_record in enumerate(records, start=1):
        if not isinstance(raw_record, dict) or int(raw_record.get("iteration", 0)) != expected_iteration:
            raise ValueError("workflow audit trace iterations are not contiguous")
        source_dir = evidence_root / "iterations" / f"iteration_{expected_iteration:04d}"
        source_path = source_dir / "strategy.py"
        summary_path = source_dir / "run_output" / "summary.json"
        relative_dir = f"{bundle_root}/iteration_{expected_iteration:04d}"
        source_target = target / relative_dir / "strategy.py"
        summary_target = target / relative_dir / "run_output" / "summary.json"
        _copy(source_path, source_target)
        scrubbed_summary = _scrub_json(_read_json(summary_path))
        _write_json(summary_target, scrubbed_summary)

        patched_record = _scrub_json(raw_record)
        if not isinstance(patched_record, dict):
            raise ValueError("scrubbed workflow trace record is not an object")
        patched_record["summary"] = scrubbed_summary
        patched_record["summary_sha256"] = sha256_file(summary_target)
        patched_records.append(patched_record)
        source_hashes[f"iteration_{expected_iteration:04d}"] = sha256_file(source_target)
        summary_original_hashes[f"iteration_{expected_iteration:04d}"] = sha256_file(summary_path)

    trace_value = {
        "schema_version": int(source_trace.get("schema_version", 1)),
        "iteration_count": len(patched_records),
        "records": patched_records,
    }
    trace_target = target / "evidence" / "longitudinal" / "auditable_trace.json"
    _write_json(trace_target, trace_value)

    longitudinal_source = ROOT / "tools" / "paper_experiments" / "protocol_longitudinal_search_20260812.json"
    longitudinal_target = target / "reproduction" / "protocol_longitudinal_search.json"
    _copy(longitudinal_source, longitudinal_target)

    audit_source = ROOT / "tools" / "paper_experiments" / "protocol_workflow_trace_audit_20260814.json"
    audit_value = _scrub_json(_read_json(audit_source))
    if not isinstance(audit_value, dict):
        raise ValueError("workflow trace audit protocol is not an object")
    inputs = audit_value.get("inputs")
    if not isinstance(inputs, dict):
        raise ValueError("workflow trace audit protocol has no inputs")
    longitudinal_spec = inputs.get("longitudinal_protocol")
    trace_spec = inputs.get("trace")
    if not isinstance(longitudinal_spec, dict) or not isinstance(trace_spec, dict):
        raise ValueError("workflow trace audit input specifications are malformed")
    longitudinal_spec["path"] = "reproduction/protocol_longitudinal_search.json"
    longitudinal_spec["sha256"] = sha256_file(longitudinal_target)
    trace_spec["path"] = "evidence/longitudinal/auditable_trace.json"
    trace_spec["sha256"] = sha256_file(trace_target)
    inputs["iteration_root"] = bundle_root
    audit_target = target / "reproduction" / "protocol_workflow_trace_audit.json"
    _write_json(audit_target, audit_value)
    return {
        "source_audit_protocol_sha256": sha256_file(audit_source),
        "snapshot_audit_protocol_sha256": sha256_file(audit_target),
        "source_trace_sha256": sha256_file(evidence_root / "trace.json"),
        "snapshot_trace_sha256": sha256_file(trace_target),
        "source_strategy_sha256": source_hashes,
        "source_summary_original_sha256": summary_original_hashes,
    }


def _copy_prospective_bundle(target: Path) -> dict[str, Any]:
    source_root = ROOT / PROSPECTIVE_EVIDENCE_SOURCE
    bundle_root = target / PROSPECTIVE_EVIDENCE_TARGET
    for name in (
        "frozen_protocol.json",
        "freeze.json",
        "frozen_amendment.json",
        "amendment_freeze.json",
    ):
        _copy(source_root / name, bundle_root / name)

    source_report = source_root / "report.json"
    snapshot_report = bundle_root / "report.json"
    _write_json(snapshot_report, _scrub_json(_read_json(source_report)))

    task_metadata: dict[str, Any] = {}
    for task_id in PROSPECTIVE_TASK_IDS:
        source_task = source_root / "tasks" / task_id
        target_task = bundle_root / "tasks" / task_id
        trace = _read_json(source_task / "trace.json")
        records = trace.get("records")
        if not isinstance(records, list) or not records:
            raise ValueError(f"prospective task has no candidates: {task_id}")
        patched_records: list[dict[str, Any]] = []
        record_hashes: dict[int, str] = {}
        for expected_candidate, raw_record in enumerate(records, start=1):
            if (
                not isinstance(raw_record, dict)
                or int(raw_record.get("candidate", 0)) != expected_candidate
            ):
                raise ValueError(
                    f"prospective candidates are not contiguous: {task_id}"
                )
            source_iteration = (
                source_task / "iterations" / f"candidate_{expected_candidate:04d}"
            )
            target_iteration = (
                target_task / "iterations" / f"candidate_{expected_candidate:04d}"
            )
            _copy(
                source_iteration / "strategy.py",
                target_iteration / "strategy.py",
            )
            summary = _scrub_json(
                _read_json(source_iteration / "run_output" / "summary.json")
            )
            summary_target = target_iteration / "run_output" / "summary.json"
            _write_json(summary_target, summary)
            record = _scrub_json(raw_record)
            if not isinstance(record, dict):
                raise ValueError(f"prospective record is not an object: {task_id}")
            record["summary"] = summary
            record["summary_sha256"] = sha256_file(summary_target)
            record_target = target_iteration / "record.json"
            _write_json(record_target, record)
            patched_records.append(record)
            record_hashes[expected_candidate] = sha256_file(record_target)

        _write_json(
            target_task / "trace.json",
            {
                "schema_version": int(trace.get("schema_version", 1)),
                "candidate_count": len(patched_records),
                "records": patched_records,
            },
        )
        terminal = _scrub_json(_read_json(source_task / "terminal.json"))
        if not isinstance(terminal, dict):
            raise ValueError(f"prospective terminal is not an object: {task_id}")
        terminal_candidate = int(terminal["terminal_candidate"])
        terminal["record_path"] = (
            f"{PROSPECTIVE_EVIDENCE_TARGET}/tasks/{task_id}/iterations/"
            f"candidate_{terminal_candidate:04d}/record.json"
        )
        terminal["record_sha256"] = record_hashes[terminal_candidate]
        _write_json(target_task / "terminal.json", terminal)
        _copy(
            source_task / "terminal_strategy.py",
            target_task / "terminal_strategy.py",
        )
        for optional_name in ("terminal_pre_amendment.json", "reopened.json"):
            optional_source = source_task / optional_name
            if optional_source.is_file():
                _write_json(
                    target_task / optional_name,
                    _scrub_json(_read_json(optional_source)),
                )

        sealed_source = source_task / "sealed"
        sealed_target = target_task / "sealed"
        _copy(sealed_source / "strategy.py", sealed_target / "strategy.py")
        sealed_summary = _scrub_json(
            _read_json(sealed_source / "run_output" / "summary.json")
        )
        sealed_summary_target = sealed_target / "run_output" / "summary.json"
        _write_json(sealed_summary_target, sealed_summary)
        sealed_record = _scrub_json(_read_json(sealed_source / "record.json"))
        if not isinstance(sealed_record, dict):
            raise ValueError(f"prospective sealed record is not an object: {task_id}")
        sealed_record["summary"] = sealed_summary
        sealed_record["summary_sha256"] = sha256_file(sealed_summary_target)
        _write_json(sealed_target / "record.json", sealed_record)
        task_metadata[task_id] = {
            "candidate_count": len(records),
            "terminal_candidate": terminal_candidate,
            "terminal_source_sha256": terminal["source_sha256"],
            "sealed_source_sha256": sealed_record["source_sha256"],
        }

    source_audit = source_root / "audit.json"
    audit = _scrub_json(_read_json(source_audit))
    if not isinstance(audit, dict):
        raise ValueError("prospective audit is not an object")
    audit["source_report_sha256"] = sha256_file(source_report)
    audit["source_audit_sha256"] = sha256_file(source_audit)
    audit["report_sha256"] = sha256_file(snapshot_report)
    snapshot_audit = bundle_root / "audit.json"
    _write_json(snapshot_audit, audit)
    return {
        "source_protocol_sha256": sha256_file(source_root / "frozen_protocol.json"),
        "source_amendment_sha256": sha256_file(source_root / "frozen_amendment.json"),
        "source_report_sha256": sha256_file(source_report),
        "snapshot_report_sha256": sha256_file(snapshot_report),
        "source_audit_sha256": sha256_file(source_audit),
        "snapshot_audit_sha256": sha256_file(snapshot_audit),
        "tasks": task_metadata,
    }


def _write_snapshot_readme(target: Path) -> None:
    text = """# JSHS V1 Research Snapshot (candidate)

This directory is a curated research snapshot for the SoftwareX manuscript. It
contains the V1 runtime surface used by the paper, the original and six campaign
terminal rule modules, frozen protocols and amendment, focused tests, figures,
and path-scrubbed candidate, sealed, and supporting reports. It is a release
candidate, not yet an immutable public release: the authors still need to
publish it from the reviewed repository, assign the declared tag, archive that
exact release, and add its DOI to the citation metadata.

The evaluated runtime paths are verified during export to match Git commit
`32853ad1b383aff927ab5335473770a9aefb3dce` and tree
`e59a9e46584d951862710575678ab6fa4dfa63a7` exactly. Manuscript, evidence,
release tooling, and the synthetic local-price test support are
release-layer files whose exact identities are recorded by the file manifest;
they are not represented as part of that historical runtime tree.

## Run the local-price checks

From this directory, install the declared Python dependencies and run:

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:TUSHARE_TOKEN = "..."
python -B tools/paper_experiments/audit_research_snapshot.py
python -B -m pytest tests/test_paper_experiments.py -q -p no:cacheprovider
python -B tests/test_offline_smoke.py
python -B tools/paper_experiments/audit_research_snapshot.py
```

The release also includes `.github/workflows/research-snapshot-offline.yml`,
which runs the same bytecode- and pytest-cache-disabled boundary without a
dependency cache and receives its TuShare credential from the configured secret.
See root `REPRODUCING.md` for expected results, immutable output locations, the
synthetic contract comparator, and authorized-data replay.

The official SoftwareX template used by the deterministic document-builder test
is included at `output/paper_experiments/softwarex_official_template.docx`.
It is the snapshot's only retained `output/` file and is submission scaffolding,
not runtime evidence. The generated submission manuscript is included at
`docs/paper_submission/jshs_softwarex_manuscript.docx`.

## Licensed market panel

The real panel is not redistributed. Obtain the authorized Parquet file and
place it at `data/panel_cache/stock_daily.parquet`. Verify its SHA-256 against
`data/panel_cache/stock_daily.manifest.json` before running the real replay.
The manifest records the schema, row/security counts, date span, and source
native price-adjustment declaration.

The original human-supervised Codex decisions are not exactly reproducible:
serving identity, revision, seed, hidden state, and the continuing conversation
were not exposed. The raw mixed conversation is not distributed. The retained
candidate sources, summaries, states, and timing can nevertheless be re-audited
without that session log.

## Reproduction entry points

- `reproduction/protocol_codex_system_validation_v2.json` binds the final
  strategy replay to the snapshot-local first-passage record.
- `reproduction/protocol_workflow_trace_audit.json` binds a path-scrubbed,
  hash-consistent copy of all 22 candidate sources and summaries. Run it with
  `python -B -m tools.paper_experiments.workflow_trace_audit --protocol
  reproduction/protocol_workflow_trace_audit.json --output
  ../workflow_trace_audit_reproduction.json`.
- `reproduction/protocol_workflow_comparison.json` binds the fixed-universe
  worker to the snapshot-local universe artifact.
- `evidence/prospective_multitask_workflow/` contains the hash-consistent 28
  development candidates, six terminal identities, six sealed records, and the
  base and amended campaign design. Its audit command rewrites report and audit
  timestamps, so copy this directory outside the snapshot before invoking it;
  the exact command and expected aggregates are in `REPRODUCING.md`.
- `evidence/` contains selected, path-scrubbed reports. Each report's
  `source_report_sha256` is recorded in `snapshot_manifest.json`.
- `evidence/workflow/task_sources/` contains only the five frozen pilot/formal
  inputs needed to audit the excluded comparison protocol; it does not contain
  generated outputs from the failed external sessions.
- `docs/paper_submission/` contains the manuscript source, supplement,
  figures, highlights, submission checklist, and the source reproduction
  protocol exported as root `REPRODUCING.md`.

The former standalone alpha package has been retired. The paper evaluates this
complete V1 workspace, which is the sole software artifact and must be cited by
the immutable release of this snapshot.
"""
    (target / "README.md").write_text(text, encoding="utf-8", newline="\n")


def _write_reproduction_guide(target: Path) -> None:
    _copy(ROOT / REPRODUCTION_PROTOCOL, target / "REPRODUCING.md")


def _write_offline_workflow(target: Path) -> None:
    text = """name: Research snapshot local-price verification

on:
  workflow_dispatch:
  push:
    tags:
      - "v*"
  pull_request:

permissions:
  contents: read

jobs:
  local-price-verification:
    runs-on: windows-latest
    env:
      # The fixture supplies prices only; curve execution still needs the
      # configured official TuShare trading calendar.
      TUSHARE_TOKEN: ${{ secrets.TUSHARE_TOKEN }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Install declared dependencies
        run: |
          python -m pip install --upgrade pip
          python -m pip install -r requirements.txt
      - name: Verify manifest, tests, and local-price smoke without caches
        env:
          PYTHONDONTWRITEBYTECODE: "1"
        run: |
          python -B tools/paper_experiments/audit_research_snapshot.py
          python -B -m pytest tests/test_paper_experiments.py -q -p no:cacheprovider
          python -B tests/test_offline_smoke.py
          python -B tools/paper_experiments/audit_research_snapshot.py
"""
    workflow = target / ".github" / "workflows" / "research-snapshot-offline.yml"
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow.write_text(text, encoding="utf-8", newline="\n")


def _write_license_alias(target: Path) -> None:
    source = target / "LICENSE"
    (target / "Licence.txt").write_text(source.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")


def _write_third_party_notices(target: Path) -> None:
    template_hash = sha256_file(ROOT / OUTPUT_EXCEPTIONS[0])
    text = f"""# Third-Party Notices

## SoftwareX article template

`output/paper_experiments/softwarex_official_template.docx` is the unmodified
official SoftwareX Version 6 article template supplied by Elsevier through the
SoftwareX author guidance. It was retrieved on 2026-08-13 and has SHA-256
`{template_hash}`. Copyright and template rights remain with Elsevier and its
licensors. It is included only as submission scaffolding and as the fixed input
to the deterministic DOCX builder test; its inclusion does not change the MIT
license of the JSHS source code.
"""
    (target / "THIRD_PARTY_NOTICES.md").write_text(text, encoding="utf-8", newline="\n")


def build_snapshot(target: Path) -> dict[str, Any]:
    evaluated_runtime_identity = _verify_evaluated_runtime_identity()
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
    _copy_tree(ROOT / TEST_SUPPORT_DIR, target / TEST_SUPPORT_DIR)
    for directory in STRATEGY_DIRS:
        _copy_tree(ROOT / directory, target / directory)
    for relative in (
        TOOL_FILES
        + REPRODUCTION_TOOL_FILES
        + TEST_FILES
        + STRATEGY_FILES
        + PROSPECTIVE_STRATEGY_FILES
        + DOC_FILES
    ):
        source = ROOT / relative
        if source.is_file():
            _copy(source, target / relative)
    for relative in OUTPUT_EXCEPTIONS:
        _copy(ROOT / relative, target / relative)
    figure_source = ROOT / FIGURE_DIR
    if figure_source.is_dir():
        _copy_tree(figure_source, target / FIGURE_DIR)

    paper_tools = ROOT / "tools" / "paper_experiments"
    for source in sorted(paper_tools.iterdir(), key=lambda item: item.name.casefold()):
        if (
            source.is_file()
            and source.name not in PAPER_TOOL_EXCLUDED
            and (source.suffix.casefold() in PAPER_TOOL_SUFFIXES or source.name in PAPER_TOOL_EXTRA)
        ):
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

    workflow_audit_bundle = _copy_workflow_audit_bundle(target)
    prospective_bundle = _copy_prospective_bundle(target)

    workflow_task_hashes: dict[str, str] = {}
    for relative, source_relative in WORKFLOW_TASK_SOURCES.items():
        source = ROOT / source_relative
        workflow_task_hashes[relative] = sha256_file(source)
        _copy(source, target / relative)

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
    _copy_protocol(
        ROOT / WORKFLOW_PROTOCOL,
        target / WORKFLOW_PROTOCOL,
        universe_path=universe_protocol_path,
    )

    panel_source = ROOT / PANEL_MANIFEST_SOURCE
    panel_hash = _copy_scrubbed_json(panel_source, target / PANEL_MANIFEST)
    _write_snapshot_readme(target)
    _write_reproduction_guide(target)
    _write_offline_workflow(target)
    _write_license_alias(target)
    _write_third_party_notices(target)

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
        "source_base_commit": SOURCE_BASE_COMMIT,
        "source_base_tree": SOURCE_BASE_TREE,
        "evaluated_runtime_identity": evaluated_runtime_identity,
        "candidate_release_identity": {
            "status": "local_uncommitted_candidate",
            "identity_source": "snapshot_manifest.files",
            "publication_requirement": "commit reviewed candidate files, tag immutably, and archive the tagged snapshot",
            "publication_requirements": [
                "add the archival DOI to CITATION.cff once the deposit reserves it",
                "publish the reviewed snapshot under an immutable tag",
                "archive that exact tagged snapshot and cite its DOI",
            ],
        },
        "software_artifact_boundary": "evaluated V1 runtime and paper evidence; complete workspace only",
        "licensed_data": {
            "panel_manifest": PANEL_MANIFEST,
            "panel_sha256": "204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e",
            "manifest_source_sha256": panel_hash,
            "redistributed": False,
        },
        "source_artifacts": {
            "final_strategy_sha256": sha256_file(ROOT / "strategy_library/generated/codex_paper_2021_2025_target_search.py"),
            "official_softwarex_template_sha256": sha256_file(ROOT / OUTPUT_EXCEPTIONS[0]),
            "submission_docx_sha256": sha256_file(ROOT / "docs/paper_submission/jshs_softwarex_manuscript.docx"),
            "first_passage_summary_sha256": universe_hash,
            "first_passage_record_sha256": record_hash,
            "reports_original_sha256": report_hashes,
            "protocols_original_sha256": protocol_hashes,
            "workflow_task_sources_sha256": workflow_task_hashes,
            "workflow_audit_bundle": workflow_audit_bundle,
            "prospective_campaign_bundle": prospective_bundle,
        },
        "excluded": [
            "credentials and local configuration overrides",
            "vendor-restricted Parquet market data",
            "the internal output directory and raw run caches, except the official submission template",
            "private or unrelated generated strategies",
            "third-party THS index-membership caches and local user records",
            "non-SoftwareX submission builders and superseded release manifests",
            "V2/V3/Web product surfaces",
            "host-specific paths and runtime executable names from reports",
            "the raw mixed Codex session log used for privacy-preserving supervision counts",
        ],
        "files": files,
    }
    _write_json(target / "snapshot_manifest.json", manifest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        type=Path,
        required=True,
        help="Required snapshot directory; no implicit output/paper_experiments path is used.",
    )
    args = parser.parse_args()
    manifest = build_snapshot(args.target)
    target = args.target.resolve()
    print(json.dumps({"target": str(target), "file_count": len(manifest["files"]), "manifest": str(target / "snapshot_manifest.json")}, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
