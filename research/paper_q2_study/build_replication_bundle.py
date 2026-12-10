"""Package semantic audits and the new cohort for credential-free statistical recomputation."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import sys
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study import recorded_source_path
from tools.paper_q2_study.common import content_hash, read_json, sha256_file

STUDY = ROOT / "output/paper_q2_20261028"
REPLICATION = STUDY / "replication_20261030"


def selected_files():
    selected = set(ROOT.glob("research/paper_q2_study/*.py"))
    selected.add(ROOT / "tools/paper_q2_study/__init__.py")
    for name in (
        "LICENSE",
        "tools/__init__.py",
        "research/papers/paper_submission/current_q2/README.md",
        "research/papers/paper_submission/current_q2/experiment_plan.md",
        "research/papers/paper_submission/current_q2/revision_response.md",
        "research/papers/paper_submission/current_q2/replication_addendum.tex",
    ):
        path = ROOT / name
        if path.is_file():
            selected.add(path)
    selected.update(ROOT.glob("tests/test_paper_q2_*.py"))
    for pattern in (
        "formal/*.json",
        "formal/*.sha256",
        "formal/amendments/*.json",
        "formal/candidates/*.py",
        "formal/analysis/*.json",
        "formal/analysis/*.csv",
        "pilot_execution/reference_comparison.json",
        "pilot_semantics/*/semantic_check.json",
        "analysis_validation_old_cohort.json",
        "cohort_assembly_audit.json",
        "blinding_audit.json",
        "summary.json",
        "cohort_assembly_audit.json",
        "*validation_plan.json",
        "*tests*.xml",
        "authoring_gate.json",
        "authoring_gate_full_access.json",
        "tooling_validation.json",
        "perf_smoke.json",
        "figures/*",
        "figure_code/*.py",
        "execution_control/*.py",
        "execution_control/*.json",
        "execution_control/*.jsonl",
        "formal/outcomes/primary/*/*/run_*/measurement.json",
        "formal/outcomes/primary/*/*/run_*/financial_payload.json",
        "formal/outcomes/primary/*/*/run_*/static_check.json",
        "formal/outcomes/primary/*/*/run_*/behavioral_check.json",
        "formal/outcomes/primary/*/*/run_*/*.csv",
        "formal/launcher/primary/*/*/run_*/attempt.json",
    ):
        selected.update(path for path in REPLICATION.glob(pattern) if path.is_file())
    for category in ("generation", "judgments"):
        for pattern in (
            "*/packet.json",
            "*/completion.json",
            "*/attempt_*/model/response/result.json",
            "*/attempt_*/model/response/prompt.txt",
            "*/attempt_*/process/attempt.json",
            "*/attempt_*/process/interruption_audit.json",
        ):
            selected.update(path for path in (REPLICATION / "formal" / category).glob(pattern) if path.is_file())
    # Sufficient inputs to reconstruct all old positive and negative labels.
    for pattern in (
        "formal/analysis/results.json",
        "revision01/results.json",
        "semantic_audit_20261030/*.json",
        "semantic_audit_20261030/*.csv",
        "formal/outcomes/primary/*/*/run_*/measurement.json",
        "formal/outcomes/primary/*/*/run_*/financial_payload.json",
    ):
        selected.update(path for path in STUDY.glob(pattern) if path.is_file())
    return sorted(selected, key=lambda path: path.relative_to(ROOT).as_posix().casefold())


def add_member(archive, name, blob, hashes):
    pure = PurePosixPath(name)
    if pure.is_absolute() or ".." in pure.parts or name in hashes:
        raise ValueError("unsafe or duplicate archive member")
    if pure.suffix.casefold() in (".parquet", ".feather", ".db", ".sqlite"):
        raise ValueError("raw data/database file is outside this statistical attachment")
    info = zipfile.ZipInfo(name, date_time=(2026, 10, 31, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    archive.writestr(info, blob)
    hashes[name] = hashlib.sha256(blob).hexdigest()


RECOMPUTE = '''"""Verify the supplied files and reproduce the replication and all old labels."""
import hashlib
import json
from pathlib import Path

from tools.paper_q2_study.analyze_replication import analyze_inputs
from tools.paper_q2_study.common import content_hash, read_json, write_json_new
from tools.paper_q2_study.semantic_audit import audit

root = Path(__file__).resolve().parent
hashes = read_json(root / "SHA256SUMS.json")
for name, digest in sorted(hashes.items()):
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
        raise ValueError("package file changed: " + name)
study = root / "output/paper_q2_20261028"
replication = study / "replication_20261030"
inputs = read_json(replication / "formal/analysis/input_data.json")
expected = read_json(replication / "formal/analysis/results.json")
actual = analyze_inputs(inputs)
if content_hash(actual) != content_hash(expected):
    raise ValueError("replication result differs from supplied result")
write_json_new(root / "recomputed_replication.json", actual)
labels, _, _, _ = audit(study)
original_labels = read_json(study / "semantic_audit_20261030/label_impact.json")
if content_hash(labels) != content_hash(original_labels):
    raise ValueError("old label audit differs from supplied audit")
write_json_new(root / "recomputed_label_audit.json", labels)
report = {"files_verified": len(hashes), "replication_result_exact": True,
          "all_128_old_labels_exact": True, "network_or_model_calls": False,
          "raw_market_panels_used": False, "result_sha256": content_hash(actual)}
write_json_new(root / "reproduction_report.json", report)
print(json.dumps(report), flush=True)
'''

README = """Independent candidate replication and label-definition audit

This attachment contains derived observations, original model packets/responses,
attempt-level process records, candidate programs and frozen analysis source.
The current manuscript PDF is supplied separately. Statistical recomputation is
independent of its layout and does not require the manuscript build environment.

On CPython 3.12, from this extracted directory:
  python -m pip install -r analysis_requirements.txt
  python reproduce.py

The second command checks every supplied file, repeats all 10,000 paired block
and family resamples and the complete paired budget/cost-ratio grid, and checks
the numerical result exactly. It also reconstructs all 128 original primary
labels under cost projection, terminal market marking and closed-cycle-only
definitions. Recalculation requires no model credentials, network, database,
local absolute-path setup or vendor OHLCV panel. Installing dependencies is a
separate environment setup step.

The frozen primary protocol, analysis lock, score lock, amendments and outcomes
are under output/paper_q2_20261028/replication_20261030/formal/. The first cohort's
audit is under semantic_audit_20261030. The full statistical input is
formal/analysis/input_data.json; human-readable CSV files accompany it.

192 proposals were requested in 48 blocks across 16 fixed themes. Failed
generation proposals are retained and never replaced. Primary financial accuracy
conditions on valid completed programs; ready-pool replay includes invalid
assembled programs and their observed costs with zero delivered achievement,
while economic returns remain missing. One interrupted generation attempt lacks
an elapsed-time measurement: total construction time remains unknown and the
observed sum is only a lower bound. All observed retry costs are retained.

Generation cost is common ready-pool construction cost, outside the replayed
serial scoring/evaluation budget. Resource waiting is also outside that charged
budget. This is offline scheduling on the fixed observed candidate pool, not a
measurement of a concurrent online service or a forecast of future returns.
Conditional order-randomization ranges are not population confidence intervals.
Changed semantics, batch structure and transport prevent interpreting differences
between cohorts as a causal effect of corrected wording alone.

Historic absolute paths in immutable records identify original runs. They are
not used by reproduce.py and must not be rewritten as if they described a fresh
run. SHA256SUMS.json is an integrity list, not independent timestamp evidence.
The included account ledgers are derived research records containing execution
prices; this local attachment is not a public market-data redistribution license.
Raw market panels, caches, installed packages and credentials are excluded.

Successful same-host extraction/recomputation is not independent third-party
replication. New generation or financial experiments need a separately recorded
series, appropriate data access and the matching runtime environment.
"""


def build(destination):
    result = read_json(REPLICATION / "formal/analysis/results.json")
    lock = read_json(REPLICATION / "formal/analysis_lock.json")
    for name, digest in lock["code_sha256"].items():
        if sha256_file(recorded_source_path(ROOT, name)) != digest:
            raise ValueError("analysis code changed before packaging")
    financial_records = 0
    for path in sorted(
        (REPLICATION / "formal/outcomes").glob("primary/*/*/run_*/measurement.json"),
        key=lambda path: str(path).casefold(),
    ):
        record = read_json(path)
        if record["status"] == "completed":
            if content_hash(read_json(path.parent / "financial_payload.json")) != record["financial_digest"]:
                raise ValueError("financial payload differs from its measured digest")
            financial_records += 1
    hashes = {}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in selected_files():
            if not path.resolve().is_relative_to(ROOT):
                raise ValueError("selected artifact outside workspace")
            add_member(archive, path.relative_to(ROOT).as_posix(), path.read_bytes(), hashes)
        dependencies = (
            "\n".join(
                f"{name}=={importlib.metadata.version(name)}"
                for name in ("numpy", "pandas", "psutil", "matplotlib", "pytest")
            )
            + "\n"
        )
        add_member(archive, "analysis_requirements.txt", dependencies.encode(), hashes)
        add_member(archive, "reproduce.py", RECOMPUTE.encode(), hashes)
        add_member(archive, "README_REPLICATION.txt", README.encode(), hashes)
        archive.writestr("SHA256SUMS.json", json.dumps(hashes, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    with zipfile.ZipFile(destination) as archive:
        for name, digest in hashes.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError("archive bytes differ from selected evidence")
    report = {
        "archive": str(destination),
        "archive_sha256": sha256_file(destination),
        "files_verified": len(hashes),
        "bytes": destination.stat().st_size,
        "replication_result_sha256": content_hash(result),
        "raw_panels_included": False,
        "manuscript_pdf_included": False,
        "statistical_attachment_only": True,
        "new_financial_payload_digests_verified": financial_records,
    }
    (destination.parent / (destination.stem + ".manifest.json")).write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=STUDY / "replication_review_package.zip")
    args = parser.parse_args()
    print(json.dumps(build(args.output), ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
