"""Package the paper's protocols, study outcomes and offline numerical verification."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from tools.paper_q2_study.common import content_hash, read_json, sha256_file
from tools.paper_q2_study.replication_protocol import REPLICATION, ROOT, STUDY
from tools.paper_q2_study.review_tables import render_tables

HERE = Path(__file__).resolve().parent
FOLLOWUP = STUDY / "jss_followup_20261201"
SOURCE = ROOT / "research/papers/paper_submission/current_q2/jss_submission"
PDF_ROOT = ROOT / "output/pdf"
DEFAULT = PDF_ROOT / "JSS_Ready_20261201/JSS_Review_Materials.zip"

README = """Review materials accompanying Backtesting Cost and Prescreening Value
for LLM-Generated Daily Rule Strategies

Extract the ZIP into an empty directory. With CPython 3.12, install the
dependencies once, then run the calculation from that directory.

    python -m pip install -r requirements.txt
    python reproduce.py

The second command works offline. It checks file hashes, writes recomputed.json,
and regenerates the follow-up manuscript tables in tables/. To redraw Figures 2
and 3 from that output, run the following commands.

    python -m pip install matplotlib==3.11.2
    python reproduce.py --figures-only

The two regenerated PDF figures appear in figures/.
Its reference checks use 10,000 resamples or paired permutations, as in the
paper. On the authors' software versions the program checks the original and
new-cohort screening effects and intervals, the allocation comparisons and
the principal serial replay curves, including both figures' numerical values.
It also reports individual target components, the inexpensive theme baseline,
the stationary crossover distribution and the measured deadline outcomes.
Each grid entry gives [mean qualifying count, probability of at least one].
For Figure 3 subtract the direct count from the policy count at the same grid
point. Multiply the relative cost multiplier by the mean per-program scoring
cost divided by mean per-program evaluation cost to obtain the horizontal axis.

observations.json contains research outputs for the 64 original programs and
the 192 replication requests in both periods. Each row has identifiers, validity,
categorical threshold indicators and model judgments. Replication evaluation
times and block-level scoring times supply the replay costs. A failed request
has no executable program. Thresholds on missing return or drawdown fail the
corresponding component. Historical prices, individual returns or trade records
are unnecessary for these calculations.

protocols/ provides the two frozen study protocols, their amendments and
the later elapsed-time protocol. The original metric-clarification amendment
contains the historically supplied prompt wording. The paper's alternate-prompt
analysis and corrected residual-cycle definition explain its interpretation. Historical
local paths in the frozen documents identify the original inputs. The offline
calculation reads only files in this package and installed Python libraries.
candidate_sources/ contains the 240 study programs. timing_source/ contains
the new scheduling implementation for inspection. Repeating those real calls
and backtests requires the runtime, market access and model service described
in the paper. deadline_events.json supplies validated elapsed-time events from
the measured runs, including work that missed its deadline. A null first-success
time means that no qualifying result was available within 120 seconds.

Vendor data are available separately through TuShare Pro. The paper's
supplement contains the authors' research observations and code. The authors
retain the market snapshots, adjustment factors, execution ledgers and raw
model transcripts locally. The original historical account reconstruction,
alternative ledger labels and synthetic engine timing benchmarks used those
separate materials. The SHA-256 list establishes file identity.
"""


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def put_zip(destination, entries):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as tmp:
        name = Path(tmp.name)
    try:
        with ZipFile(name, "w", ZIP_DEFLATED) as output:
            for key, value in sorted(entries.items(), key=lambda item: item[0].casefold()):
                info = ZipInfo(key, (2026, 12, 1, 0, 0, 0))
                output.writestr(info, value, compress_type=ZIP_DEFLATED, compresslevel=7)
        with ZipFile(name) as saved:
            if saved.testzip() or any(saved.read(key) != value for key, value in entries.items()):
                raise ValueError("archive content verification failed")
        os.replace(name, destination)
    finally:
        name.unlink(missing_ok=True)


def observation(row, original=False):
    available = row["valid"]
    result = {
        key: row[key] for key in ("id", "window", "family_id", "generator_id", "valid", "achieved", "active_achieved")
    }
    result.update(
        {
            "return_pass": bool(available and row["return"] is not None and row["return"] >= 0),
            "drawdown_pass": bool(available and row["drawdown"] is not None and row["drawdown"] <= 0.30),
            "win_pass": bool(available and row["win_rate"] is not None and row["win_rate"] >= 0.50),
            "cycles12": bool(available and row["segments"] >= 12),
            "zero_cycle": bool(available and row["segments"] == 0),
        }
    )
    prefix = "original_" if original else ""
    for judge in ("astra", "sol"):
        result[f"{judge}_joint"] = row[f"{prefix}{judge}_joint"]
    if not original:
        result.update({key: row[key] for key in ("block_id", "wall_sec", "assembly_status")})
    return result


def trial_observations(records, anchors):
    protocol = read_json(FOLLOWUP / "deadline_protocol.json")
    by_id = {(r["window"], r["id"]): r for r in records}
    runs = []
    verified = 0
    for entry in protocol["schedule"]:
        for policy in entry["policies"]:
            folder = FOLLOWUP / "trials" / f"{entry['window']}_{entry['seed']}_{policy}"
            attempts = sorted(folder.glob("attempt_*"), key=lambda p: p.name.casefold())
            if len(attempts) != 1 or not (attempts[0] / "result.json").is_file():
                raise ValueError(f"expected one finished attempt for {folder.name}")
            trial = read_json(attempts[0] / "result.json")
            if (trial["protocol_sha256"], trial["seed"], trial["window"], trial["policy"]) != (
                content_hash(protocol),
                entry["seed"],
                entry["window"],
                policy,
            ):
                raise ValueError("trial schedule binding mismatch")
            events = [
                json.loads(line) for line in (attempts[0] / "events.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            if events != trial["events"]:
                raise ValueError("event log differs from saved trial")
            for event in events:
                if event["kind"] == "evaluation" and event["valid"]:
                    expected = by_id[(trial["window"], event["id"])]
                    if event["digest"] != expected["financial_digest"] or event["qualified"] != expected["achieved"]:
                        raise ValueError(f"financial result changed in {folder.name}/{event['id']}")
                    verified += 1
            for key in ("completed", "qualified", "first_success_s", "timely_scores"):
                anchors.append([["deadline_trials", len(runs), key], trial[key]])
            runs.append(trial)
    return runs, verified


def published_checks(original, replication, protocol, presub):
    checks = []
    uncertainties = read_json(STUDY / "semantic_audit_20261030/uncertainty_and_cost.json")["uncertainty"]["screening"]
    for row in uncertainties:
        for judge in ("astra", "sol"):
            if row["score"] == f"original_{judge}_joint":
                checks.append(
                    [["old_theme", "lift_95", judge, row["endpoint"]], row["paired_family_percentile_interval"]]
                )
    for row in original["screening"]:
        if row["judgment"] == "original" and row["input"] == "primary":
            for window in row["windows"]:
                checks.append(
                    [
                        ["points", "original", window["window"], row["model"] + "_joint", "achieved", "lift"],
                        window["lift"],
                    ]
                )
    for key, source in (("new_block", "primary_block_bootstrap"), ("new_theme", "fixed_family_sensitivity")):
        for row in replication["screening"][source]["screening"]:
            if row["generator_subset"] == "all":
                checks.append([[key, "lift_95", row["judge"], row["endpoint"]], row["percentile_95_interval"]])
    for row in replication["screening"]["points"]:
        if row["generator_subset"] == "all":
            for window in row["windows"]:
                checks.append(
                    [
                        [
                            "points",
                            "replication",
                            window["window"],
                            row["judge"] + "_joint",
                            row["endpoint"],
                            "selected",
                        ],
                        window["precision"],
                    ]
                )
    for row in presub["stationary_crossovers"]:
        if (row["cohort"], row["judge"], row["timing"]) == ("replication", "astra", "wall_sec"):
            checks.append([["stationary_crossover_s", row["window"]], row["seconds"]])
    for i, row in enumerate(presub["selection_quality"]["rows"]):
        for key in ("expected_precision", "expected_recall"):
            checks.append([["local_selection", "rows", i, key], row[key]])
    spec = protocol["budget_replay"]
    for row in replication["replay"]["relative_cost_budget_map"]:
        ratio = row["relative_cost_multiplier_ratio"]
        if row["timing"] == "wall_sec" and row["endpoint"] == "achieved" and (row["judge"] == "astra" or ratio == 1):
            budget = min(spec["normalized_budgets"], key=lambda b: abs(b - row["normalized_budget"]))
            key = f"{row['judge']}/{row['window']}/{ratio:g}/{budget}/{row['policy']}"
            checks.append([["grid", key], [row["mean_achievements"], row["probability_any_achievement"]]])
    for row in replication["replay"]["observed"]:
        if (row["timing"], row["block_order"], row["endpoint"], row["budget_kind"], row["budget_sec"]) == (
            "wall_sec",
            "permuted",
            "achieved",
            "absolute",
            120,
        ) and row["policy"] in ("paired_batch_random_direct", "streaming_top_quarter", "global_top_quarter"):
            key = f"{row['judge']}/{row['window']}/1/120s/{row['policy']}"
            checks.append([["grid", key], [row["mean_achievements"], row["probability_any_achievement"]]])
    return checks


def build(destination):
    formal = REPLICATION / "formal"
    old = STUDY / "formal"
    inputs = read_json(formal / "analysis/input_data.json")
    original = read_json(old / "analysis/results.json")
    new_protocol = read_json(formal / "protocol.json")
    presub = read_json(STUDY / "presubmission_20261031/results.json")
    anchors = published_checks(original, read_json(formal / "analysis/results.json"), new_protocol, presub)
    trials, verified = trial_observations(inputs["candidate_records"], anchors)
    data = {
        "original": [observation(r, original=True) for r in original["candidate_records"] if r["input"] == "primary"],
        "replication": [observation(r) for r in inputs["candidate_records"]],
        "score_calls": [
            {k: r[k] for k in ("model_id", "block_id", "candidate_ids", "wall_sec")}
            for r in inputs["evidence"]["model_costs"]["judgments"]
        ],
        "protocol_hashes": {
            "original": (old / "protocol.sha256").read_text().strip(),
            "replication": (formal / "protocol.sha256").read_text().strip(),
        },
    }
    entries = {
        "README.txt": README.encode(),
        "LICENSE": (ROOT / "LICENSE").read_bytes(),
        "reproduce.py": (HERE / "review_statistics.py").read_bytes(),
        "requirements.txt": b"numpy==2.4.6\npandas==2.3.1\n",
        "observations.json": encode(data),
        "reference_checks.json": encode(anchors),
        "deadline_events.json": encode(trials),
        "protocols/original.json": (old / "protocol.json").read_bytes(),
        "protocols/replication.json": (formal / "protocol.json").read_bytes(),
        "protocols/deadline.json": (FOLLOWUP / "deadline_protocol.json").read_bytes(),
        "timing_source/deadline_trial.py": (HERE / "deadline_trial.py").read_bytes(),
    }
    if (
        sha256_file(HERE / "deadline_trial.py")
        != read_json(FOLLOWUP / "deadline_protocol.json")["implementation_sha256"]["deadline_trial.py"]
    ):
        raise ValueError("scheduling source differs from the timed experiment")
    for name, root in (("original", old), ("replication", formal)):
        for path in sorted((root / "amendments").glob("*.json"), key=lambda p: p.name.casefold()):
            entries[f"protocols/{name}_{path.name}"] = path.read_bytes()
        manifest = read_json(root / "candidate_manifest.json")
        for candidate in manifest["candidates"]:
            if candidate.get("assembly_status") == "completed":
                path = Path(candidate["source_path"])
                if sha256_file(path) != candidate["source_sha256"]:
                    raise ValueError("study source differs from candidate manifest")
                entries[f"candidate_sources/{path.name}"] = path.read_bytes()
    for name in (
        "__init__.py",
        "analyze_formal.py",
        "build_presubmission_assets.py",
        "build_replication_assets.py",
        "common.py",
        "presubmission_analysis.py",
        "replication_replay.py",
        "revision_replay.py",
        "review_tables.py",
        "semantic_statistics.py",
    ):
        entries["tools/paper_q2_study/" + name] = (HERE / name).read_bytes()
    entries["tools/__init__.py"] = b""
    entries["SHA256SUMS.json"] = encode({key: hashlib.sha256(value).hexdigest() for key, value in entries.items()})
    put_zip(destination, entries)
    print(f"Packaged {len(entries)} files, {len(anchors)} references and {verified} matched financial digests.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT)
    parser.add_argument("--tables-from", type=Path, help="Render manuscript tables from a verified recomputed.json")
    args = parser.parse_args()
    if args.tables_from:
        render_tables(read_json(args.tables_from), SOURCE)
    else:
        build(args.output.resolve())
