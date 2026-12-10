"""Build a data-minimized statistical artifact; sharing permission is not inferred."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import sys
import zipfile
from pathlib import Path, PurePosixPath

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study import recorded_source_path
from tools.paper_q2_study.common import content_hash, read_json, sha256_file
from tools.paper_q2_study.label_semantics import label_summary

STUDY = ROOT / "output/paper_q2_20261028"
REPLICATION = STUDY / "replication_20261030"
PRESUB = STUDY / "presubmission_20261031"


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def bool_value(value):
    if isinstance(value, str):
        if value not in ("True", "False"):
            raise ValueError("unexpected boolean text")
        return value == "True"
    return bool(value)


def derived_cycle_inputs():
    cycles_path = STUDY / "semantic_audit_20261030/cycle_returns.csv"
    labels_path = STUDY / "semantic_audit_20261030/labels.csv"
    cycles = pd.read_csv(cycles_path, float_precision="round_trip")
    labels = pd.read_csv(labels_path, float_precision="round_trip").set_index(["id", "window", "mode"])
    original = read_json(STUDY / "formal/analysis/results.json")
    outcomes = sorted(
        [row for row in original["candidate_records"] if row["input"] == "primary"],
        key=lambda row: (row["window"], row["id"]),
    )
    supplied, expected = [], []
    for outcome in outcomes:
        selected = cycles.loc[(cycles.id == outcome["id"]) & (cycles.window == outcome["window"])]
        minimal = [
            {
                "closed": bool_value(row["closed"]),
                "cost_projected_return": float(row["cost_projected_return"]),
                "market_marked_return": float(row["market_marked_return"]),
            }
            for row in selected.to_dict("records")
        ]
        supplied.append(
            {
                "id": outcome["id"],
                "window": outcome["window"],
                "portfolio_return": outcome["return"],
                "drawdown": outcome["drawdown"],
                "cycles": minimal,
            }
        )
        for mode in ("cost_projection", "market_mark", "closed_only"):
            actual = label_summary(minimal, outcome["return"], outcome["drawdown"], mode=mode)
            original_label = labels.loc[(outcome["id"], outcome["window"], mode)]
            for key in ("achieved", "active_achieved"):
                if actual[key] != bool_value(original_label[key]):
                    raise ValueError("derived cycle projection changes a frozen label")
            for key in ("segments", "winning_segments"):
                if actual[key] != int(original_label[key]):
                    raise ValueError("derived cycle projection changes a frozen count")
            if abs(actual["win_rate"] - original_label["win_rate"]) > 1e-15:
                raise ValueError("derived cycle projection changes a frozen win rate")
            expected.append({"id": outcome["id"], "window": outcome["window"], **actual})
    return {
        "role": "dimensionless_cycle_returns_for_label_recalculation",
        "outcomes": supplied,
        "included_cycle_fields": ["closed", "cost_projected_return", "market_marked_return"],
        "omitted_fields": [
            "security_code",
            "entry_date",
            "exit_date",
            "quantity",
            "prices",
            "cash_amounts",
            "market_values",
        ],
        "source_hashes": {path.relative_to(STUDY).as_posix(): sha256_file(path) for path in (cycles_path, labels_path)},
        "does_not_reconstruct_underlying_fills": True,
    }, expected


REPRODUCE = '''"""Offline statistical reproduction, with explicit limits on the supplied data layer."""
import hashlib
import json
import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
manifest = json.loads((root / "SHA256SUMS.json").read_text(encoding="utf-8"))
for name, expected in sorted(manifest.items(), key=lambda pair: pair[0].casefold()):
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
        raise ValueError("artifact changed: " + name)

# Dependency files may be read; original study/market paths outside this
# extracted directory may not. This is a Python I/O audit, not an OS sandbox.
allowed = [root.resolve(), Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()]
blocked = []
def boundary(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "subprocess.Popen"):
        blocked.append(event)
        raise RuntimeError("external access is outside statistical reproduction")
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).resolve()
        if not any(path.is_relative_to(base) for base in allowed):
            blocked.append(str(path))
            raise RuntimeError("file outside artifact/dependency boundary: " + str(path))
sys.addaudithook(boundary)

import pandas as pd
from tools.paper_q2_study import analyze_formal
from tools.paper_q2_study.analyze_replication import analyze_inputs as analyze_replication
from tools.paper_q2_study.common import content_hash, read_json, write_json_new
from tools.paper_q2_study.label_semantics import label_summary
from tools.paper_q2_study.presubmission_analysis import analyze_inputs as analyze_presubmission

data = root / "statistical_inputs"
original_input = read_json(data / "original_inputs.json")
saved_collector = analyze_formal.collect
try:
    # Only the observation-ingestion boundary is adapted; the frozen numerical
    # analysis is reused. No claim is made that this repeats ledger collection.
    analyze_formal.collect = lambda unused: (
        pd.DataFrame(original_input["candidate_records"]), original_input["evidence"])
    print("[REPRODUCE] original statistical analysis", flush=True)
    original = analyze_formal.analyze(root)
finally:
    analyze_formal.collect = saved_collector
if content_hash(original) != content_hash(read_json(data / "expected_original.json")):
    raise ValueError("original statistical output mismatch")
write_json_new(root / "recomputed_original_statistics.json", original)

print("[REPRODUCE] replication statistics", flush=True)
replication = analyze_replication(read_json(data / "replication_inputs.json"))
if content_hash(replication) != content_hash(read_json(data / "expected_replication.json")):
    raise ValueError("replication statistical output mismatch")
write_json_new(root / "recomputed_replication.json", replication)

print("[REPRODUCE] bounded post hoc diagnostics", flush=True)
presubmission = analyze_presubmission(read_json(data / "presubmission_inputs.json"))
if content_hash(presubmission) != content_hash(read_json(data / "expected_presubmission.json")):
    raise ValueError("post hoc diagnostic output mismatch")
write_json_new(root / "recomputed_presubmission.json", presubmission)

label_inputs = read_json(data / "derived_cycle_inputs.json")
labels = []
for outcome in label_inputs["outcomes"]:
    for mode in ("cost_projection", "market_mark", "closed_only"):
        labels.append({"id": outcome["id"], "window": outcome["window"], **label_summary(
            outcome["cycles"], outcome["portfolio_return"], outcome["drawdown"], mode=mode)})
if content_hash(labels) != content_hash(read_json(data / "expected_derived_labels.json")):
    raise ValueError("derived label-definition output mismatch")
write_json_new(root / "recomputed_derived_labels.json", labels)
if blocked:
    raise ValueError("unexpected external-access attempt")
report = {
    "files_verified": len(manifest), "original_statistics_exact": True,
    "replication_statistics_exact": True, "presubmission_diagnostics_exact": True,
    "derived_label_projections_exact": True, "original_primary_outcomes": 128,
    "label_mode_results": len(labels), "underlying_ledger_reconstruction_repeated": False,
    "new_financial_evaluations": 0, "network_or_model_calls": 0,
    "python_file_access_restricted_to_artifact_and_dependencies": True,
    "external_access_attempts": blocked, "redistribution_permission_verified": False,
    "replication_result_sha256": content_hash(replication),
    "presubmission_result_sha256": content_hash(presubmission),
}
write_json_new(root / "reproduction_report.json", report)
print(json.dumps(report), flush=True)
'''

README = """Statistical reproduction materials - authorization documentation pending

This package is prepared for the authors' verification. It does not establish
permission to distribute market-derived records. Confirm the permitted sharing
scope before uploading it to a journal or public repository.

On CPython 3.12, from this extracted directory:
  python -m pip install -r analysis_requirements.txt
  python reproduce_statistical.py

The second command recomputes:
1. The frozen original statistical analysis from supplied per-program observations.
2. The complete replication statistical analysis and cost/budget grid.
3. The post hoc global/block/random selection diagnostics, exact-data crossover
   points, timing decomposition and recorded-turn-only cost sensitivity.
4. All 128 original outcomes under three label definitions, using supplied
   dimensionless cycle returns (384 outcome/mode projections).

This is statistical reproduction from supplied derived observations. It does not
repeat financial evaluations, reconstruct fills, or recover market marks from
original prices. Full original ledger reconstruction was validated locally and
remains in the separate author audit materials, subject to sharing permission.

Vendor OHLCV panels and observed transaction-price/quantity/cash ledgers are
omitted. Retained empirical fields include program-level return, drawdown,
win-rate and activity, model scores, grouping, timing and dimensionless cycle
returns. Historical path strings and source hashes are identities, not locations
the reproduction script opens. Synthetic execution examples in protocol metadata
are retained as task definitions; they are not observed market-price records.

The script blocks Python-level external file access except its extracted tree
and installed Python dependencies, and blocks network/subprocess calls during
reproduction. This is an audit boundary, not a claim of an adversarial OS sandbox.
Dependency installation is a separate setup step.

Code, candidate programs and the included deterministic tests can be inspected
separately from empirical inputs. Removing price levels is data minimization,
not an authorization to redistribute other derived records. No credentials are
included. SHA256SUMS.json is an integrity list, not independent timestamping;
same-host verification is not independent third-party replication.
"""


def build(destination):
    lock = read_json(REPLICATION / "formal/analysis_lock.json")
    for name, expected in lock["code_sha256"].items():
        if sha256_file(recorded_source_path(ROOT, name)) != expected:
            raise ValueError("frozen primary analysis changed")
    original = read_json(STUDY / "formal/analysis/results.json")
    original_inputs = {
        "candidate_records": original["candidate_records"],
        "evidence": {
            "protocol": read_json(STUDY / "formal/protocol.json"),
            "measurement_hashes": original["measurement_hashes"],
            "model_costs": original["model_costs"],
        },
    }
    cycle_inputs, expected_labels = derived_cycle_inputs()
    entries = {}
    for name in (
        "__init__.py",
        "common.py",
        "analyze_formal.py",
        "analyze_replication.py",
        "replication_collect.py",
        "replication_statistics.py",
        "replication_replay.py",
        "presubmission_analysis.py",
        "label_semantics.py",
    ):
        entries["tools/paper_q2_study/" + name] = (Path(__file__).with_name(name)).read_bytes()
    if (ROOT / "tools/__init__.py").exists():
        entries["tools/__init__.py"] = (ROOT / "tools/__init__.py").read_bytes()
    if (ROOT / "LICENSE").exists():
        entries["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    entries["tests/research/test_paper_q2_presubmission.py"] = (
        ROOT / "tests/research/test_paper_q2_presubmission.py"
    ).read_bytes()
    sources = {
        "replication_inputs.json": REPLICATION / "formal/analysis/input_data.json",
        "expected_replication.json": REPLICATION / "formal/analysis/results.json",
        "presubmission_inputs.json": PRESUB / "input_data.json",
        "expected_presubmission.json": PRESUB / "results.json",
        "expected_original.json": STUDY / "formal/analysis/results.json",
    }
    for name, path in sources.items():
        entries["statistical_inputs/" + name] = path.read_bytes()
    entries["statistical_inputs/original_inputs.json"] = encoded(original_inputs)
    entries["statistical_inputs/derived_cycle_inputs.json"] = encoded(cycle_inputs)
    entries["statistical_inputs/expected_derived_labels.json"] = encoded(expected_labels)
    for folder in (STUDY / "formal/candidates", REPLICATION / "formal/candidates"):
        for path in sorted(folder.glob("*.py"), key=lambda item: item.name.casefold()):
            entries["candidate_sources/" + path.name] = path.read_bytes()
    for path in sorted(PRESUB.glob("*.csv"), key=lambda item: item.name.casefold()):
        entries["diagnostic_tables/" + path.name] = path.read_bytes()
    entries["data_rights_status.json"] = (PRESUB / "data_rights_status_20261101.json").read_bytes()
    entries["README_STATISTICAL.txt"] = README.encode()
    entries["reproduce_statistical.py"] = REPRODUCE.encode()
    requirements = (
        "\n".join(f"{name}=={importlib.metadata.version(name)}" for name in ("numpy", "pandas", "pytest")) + "\n"
    )
    entries["analysis_requirements.txt"] = requirements.encode()
    excluded = [
        "vendor OHLCV/factor panels",
        "fills/orders/position snapshots",
        "observed trade prices and quantities",
        "cash/account-value time series",
        "raw financial_payload.json",
        "full raw-ledger audit inputs",
    ]
    entries["DATA_SCOPE.json"] = encoded(
        {
            "scope": "statistical layer with empirical derived observations",
            "observed_market_or_transaction_price_records_included": False,
            "dimensionless_cycle_fields": cycle_inputs["included_cycle_fields"],
            "excluded": excluded,
            "source_identity_metadata_and_synthetic_examples_retained": True,
            "redistribution_permission_verified": False,
        }
    )
    hashes = {}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name in sorted(entries, key=str.casefold):
            pure = PurePosixPath(name)
            if pure.is_absolute() or ".." in pure.parts:
                raise ValueError("invalid archive path")
            if any(
                value in name
                for value in ("financial_payload", "fills_df", "orders_df", "daily_state_df", "stock_daily.parquet")
            ):
                raise ValueError("price-containing artifact selected")
            archive.writestr(name, entries[name])
            hashes[name] = hashlib.sha256(entries[name]).hexdigest()
        archive.writestr("SHA256SUMS.json", encoded(hashes))
    with zipfile.ZipFile(destination) as archive:
        for name, expected in hashes.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != expected:
                raise ValueError("archive verification failed")
    report = {
        "archive": str(destination),
        "sha256": sha256_file(destination),
        "bytes": destination.stat().st_size,
        "files_verified": len(hashes),
        "observed_price_records_included": False,
        "redistribution_permission_verified": False,
        "derived_label_cases_verified_against_saved_audit": len(expected_labels),
        "frozen_replication_result_content_sha256": content_hash(read_json(sources["expected_replication.json"])),
    }
    destination.with_suffix(".manifest.json").write_bytes(encoded(report))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "output/pdf/current_q2_statistical_materials_20261101.zip"
    )
    args = parser.parse_args()
    print(json.dumps(build(args.output), ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
