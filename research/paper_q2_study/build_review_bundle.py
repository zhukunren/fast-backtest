"""Prepare a review attachment with complete statistical inputs and frozen runtime source."""

from __future__ import annotations

import configparser
import hashlib
import importlib.metadata
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import read_json, sha256_file

STUDY = ROOT / "output/paper_q2_20261028"
REVISION = STUDY / "revision01"


def dependency_list(path=None):
    distributions = importlib.metadata.distributions(path=path) if path else importlib.metadata.distributions()
    values = {d.metadata["Name"].lower().replace("_", "-"): d.version for d in distributions if d.metadata.get("Name")}
    return "\n".join(f"{name}=={version}" for name, version in sorted(values.items())) + "\n"


def timeline():
    events = []
    for name in ("protocol.json", "judgments_locked.json", "judgments_clarified_locked.json", "outcome_plan.json"):
        value = read_json(STUDY / "formal" / name)
        events.append(
            {
                "record": "formal/" + name,
                "timestamps": {k: v for k, v in value.items() if k.endswith("_utc")},
                "sha256": sha256_file(STUDY / "formal" / name),
            }
        )
    for path in sorted((STUDY / "formal/amendments").glob("*.json"), key=lambda p: p.name.casefold()):
        value = read_json(path)
        events.append(
            {
                "record": path.relative_to(STUDY).as_posix(),
                "timestamps": {k: v for k, v in value.items() if k.endswith("_utc")},
                "sha256": sha256_file(path),
            }
        )
    for category in ("generation", "judgments", "judgments_clarified"):
        values = [
            read_json(p)
            for p in sorted(
                (STUDY / "formal" / category).glob("*/attempt_*/result.json"), key=lambda p: str(p).casefold()
            )
        ]
        events.append(
            {
                "record": "formal/" + category,
                "first_start_utc": min(x["started_at_utc"] for x in values),
                "last_end_utc": max(x["ended_at_utc"] for x in values),
                "attempts": len(values),
            }
        )
    outcomes = [
        read_json(p)
        for p in sorted(
            (STUDY / "formal/outcomes").glob("*/*/*/run_*/measurement.json"), key=lambda p: str(p).casefold()
        )
    ]
    completed = [x for x in outcomes if x["status"] == "completed"]
    events.append(
        {
            "record": "formal/outcomes",
            "first_start_utc": min(x["started_at_utc"] for x in completed),
            "last_end_utc": max(x["finished_at_utc"] for x in completed),
            "completed": len(completed),
            "all_measurements": len(outcomes),
        }
    )
    for name in (
        "benchmarks/protocol_v2.json",
        "revision01/benchmarks/plan.json",
        "revision01/backtrader_probe/plan.json",
    ):
        value = read_json(STUDY / name)
        events.append(
            {
                "record": name,
                "timestamps": {k: v for k, v in value.items() if k.endswith("_utc")},
                "sha256": sha256_file(STUDY / name),
            }
        )
    return {
        "role": "local_record_chronology_not_independent_timestamping",
        "events": events,
        "revision_status": "all new paired, cost, influence, semantic and timing diagnostics are post hoc",
    }


def check_configuration(name, blob):
    if not name.endswith(".ini"):
        return
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.read_string(blob.decode("utf-8-sig"))
    for section in cfg.sections():
        for key, value in cfg.items(section):
            if "_env" in key:
                continue
            if re.search(r"(^|_)(token|password|secret|api_key|access_key)($|_)", key) and value.strip():
                raise ValueError(f"nonempty credential field must not be packaged: {name}:{section}:{key}")


def main():
    protocol = read_json(STUDY / "formal/protocol.json")
    core_id = protocol["source"]["git_head"]
    for name, value in (
        ("chronology.json", timeline()),
        (
            "environment.json",
            {
                "python": sys.version,
                "core_revision": core_id,
                "baseline_environment": "isolated baseline_deps; see separate requirement list",
                "original_scores_preserved": True,
                "market_panels_included": False,
            },
        ),
    ):
        (REVISION / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    selected = {ROOT / "tools/paper_q2_study/__init__.py"}
    for pattern in (
        "research/paper_q2_study/*.py",
        "research/papers/paper_submission/current_q2/*.tex",
        "research/papers/paper_submission/current_q2/*.bib",
        "research/papers/paper_submission/current_q2/*.md",
    ):
        selected.update(ROOT.glob(pattern))
    for name in ("workflow", "revision_cost", "revision_paired", "revision_frontier"):
        selected.add(ROOT / "research/papers/paper_submission/current_q2/figures" / f"{name}.pdf")
    selected.update(
        ROOT / p
        for p in (
            "tests/research/test_paper_q2_evidence.py",
            "tests/research/test_paper_q2_revision.py",
            "output/pdf/current_q2_manuscript.pdf",
        )
    )
    for name in (
        "protocol.json",
        "protocol.sha256",
        "candidate_manifest.json",
        "outcome_plan.json",
        "data_plan.json",
        "judgments_locked.json",
        "judgments_clarified_locked.json",
        "resource_waits.jsonl",
    ):
        selected.add(STUDY / "formal" / name)
    patterns = (
        "formal/amendments/*.json",
        "formal/candidates/*.py",
        "formal/generation/*/packet.json",
        "formal/generation/*/attempt_*/*.json",
        "formal/generation/*/attempt_*/prompt.txt",
        "formal/judgments/*/packet.json",
        "formal/judgments/*/attempt_*/*.json",
        "formal/judgments/*/attempt_*/prompt.txt",
        "formal/judgments/*/attempt_*/events.jsonl",
        "formal/judgments_clarified/*/packet.json",
        "formal/judgments_clarified/*/attempt_*/*.json",
        "formal/judgments_clarified/*/attempt_*/prompt.txt",
        "formal/outcomes/*/*/*/run_*/measurement.json",
        "formal/launcher/*/*/*/run_*/attempt.json",
        "formal/analysis/*.json",
        "formal/outcomes/primary/*/*/run_*/*.csv",
        "benchmarks/fixtures/*/*",
        "benchmarks/formal_v2/*/*/*/worker/measurement.json",
        "benchmarks/formal_v2/*/*/*/process/attempt.json",
        "revision01/*.json",
        "revision01/*.csv",
        "revision01/account_checks/report.json",
        "revision01/account_checks/*/*.csv",
        "revision01/backtrader_probe/*.json",
        "revision01/benchmarks/plan.json",
        "revision01/benchmarks/resource_waits.jsonl",
        "revision01/benchmarks/*/*/*/worker/measurement.json",
        "revision01/benchmarks/*/*/*/process/attempt.json",
        "revision01/validation/*.json",
        "software/research_helpers_before_format/*.py",
    )
    for pattern in patterns:
        selected.update(p for p in STUDY.glob(pattern) if p.is_file())
    selected.update(STUDY / "benchmarks" / name for name in ("protocol_v2.json", "formal_v1_invalidation.json"))
    destination = ROOT / "output/pdf/current_q2_revised_review_package.zip"
    hashes, omissions = {}, []

    def add(archive, name, blob):
        key = PurePosixPath(name)
        if key.is_absolute() or ".." in key.parts or name in hashes:
            raise ValueError("unsafe or duplicate archive member")
        check_configuration(name, blob)
        archive.writestr(name, blob)
        hashes[name] = hashlib.sha256(blob).hexdigest()

    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for p in sorted(selected, key=lambda x: x.relative_to(ROOT).as_posix().casefold()):
            if not p.is_file() or not p.resolve().is_relative_to(ROOT):
                raise ValueError(f"missing/outside selected artifact: {p}")
            if p.suffix == ".parquet" and "benchmarks/fixtures" not in p.as_posix():
                raise ValueError("vendor price panel selected")
            add(archive, p.relative_to(ROOT).as_posix(), p.read_bytes())
        core_archive = STUDY / "software" / f"{core_id}.zip"
        with zipfile.ZipFile(core_archive) as frozen:
            for info in sorted(frozen.infolist(), key=lambda x: x.filename.casefold()):
                if info.is_dir():
                    continue
                name = info.filename
                suffix = PurePosixPath(name).suffix.lower()
                included = (
                    suffix == ".py"
                    or name.startswith("config/")
                    and suffix in (".ini", ".json")
                    or PurePosixPath(name).name
                    in ("LICENSE", "requirements.txt", "requirements-dev.txt", "constraints-ci.txt", "pyproject.toml")
                )
                if included:
                    add(archive, f"output/paper_q2_20261028/software/{core_id}/{name}", frozen.read(info))
                else:
                    omissions.append(name)
        add(
            archive,
            "core_source_scope.json",
            (
                json.dumps(
                    {
                        "original_archive_sha256": sha256_file(core_archive),
                        "source_commit": core_id,
                        "included": "all frozen Python files, runtime config, package metadata and license; bytes unchanged",
                        "omitted": omissions,
                    },
                    indent=2,
                )
                + "\n"
            ).encode(),
        )
        analysis = (
            "\n".join(
                f"{name}=={importlib.metadata.version(name)}" for name in ("numpy", "pandas", "matplotlib", "pytest")
            )
            + "\n"
        )
        add(archive, "analysis_requirements.txt", analysis.encode())
        add(archive, "runtime_environment.lock.txt", dependency_list().encode())
        add(archive, "baseline_environment.lock.txt", dependency_list([str(STUDY / "baseline_deps")]).encode())
        readme = """Revised manuscript and review evidence

Start with output/pdf/current_q2_manuscript.pdf and
research/papers/paper_submission/current_q2/revision_response.md.
All new analyses are post hoc. Original financial outcomes and scores are frozen.

On CPython 3.12, from this extracted directory:
  python -m pip install -r analysis_requirements.txt
  python research/paper_q2_study/analyze_formal.py --output recomputed_original.json
  python research/paper_q2_study/revise.py --output recomputed_revision
  python research/paper_q2_study/build_revision_assets.py

Compare recomputed_original.json to formal/analysis/results.json and
recomputed_revision/results.json to revision01/results.json beneath
output/paper_q2_20261028. No model account, network, database or raw prices are
needed for these analyses. Rendered figures are deterministic data summaries;
PDF metadata timestamps need not be byte-identical. LaTeX compilation needs
pdflatex, bibtex and Poppler, as used by render_manuscript.py.

The larger runtime_environment.lock.txt describes the original account/runtime
environment. With compatible dependencies, run:
  python research/paper_q2_study/revision_account_checks.py --output reproduced_account
It uses the included frozen Python source and runtime configuration, constructs
synthetic quotes, and verifies six human-checkable account cases. No original
market input is used. Core bytes are unchanged; core_source_scope.json records
the original archive identity and omitted nonruntime assets. Baseline packages
used a separate environment listed in baseline_environment.lock.txt.

Portable data are in revision01/candidate_results_and_scores.csv,
candidate_grouping.csv, candidate_activity.csv and call_costs.csv. Paired,
cost-grid and joint-task CSVs expose all evaluated scheduling cells. Protocol
chronology and per-attempt source hashes accompany full prompts/responses.
Original immutable records retain historical absolute paths. They bind the
original run and must not be edited to masquerade as a fresh run elsewhere.

Vendor OHLCV/factor panels are excluded. Derived financial ledgers contain
execution prices and account values; this attachment is not a declaration of
unrestricted vendor redistribution rights or a public archive deposit. Model
credentials, installed packages and caches are excluded. Synthetic benchmark
fixtures are included. New financial/timing runs require a separately recorded
series and explicit host-path setup; the commands above reproduce analysis.

SHA256SUMS.json binds every supplied file. It is an integrity list, not an
independent proof of creation time. The package reproduction report describes
same-host checks and does not claim independent third-party reproduction.
"""
        add(archive, "README_REVIEW.txt", readme.encode())
        archive.writestr("SHA256SUMS.json", json.dumps(hashes, ensure_ascii=False, indent=2) + "\n")
    with zipfile.ZipFile(destination) as archive:
        for name, digest in hashes.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError("archive hash verification failed")
    report = {
        "path": str(destination),
        "bytes": destination.stat().st_size,
        "files": len(hashes),
        "sha256": sha256_file(destination),
        "file_hashes_verified": True,
        "vendor_panels_included": False,
        "core_code_bytes_unchanged": True,
    }
    (STUDY / "revision_delivery.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
