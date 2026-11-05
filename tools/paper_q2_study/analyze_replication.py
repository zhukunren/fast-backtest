"""Lock, audit, and recompute the prospectively specified independent replication."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import content_hash, read_json, sha256_file, utc_now, write_json_new
from tools.paper_q2_study.replication_collect import collect
from tools.paper_q2_study.replication_replay import replay
from tools.paper_q2_study.replication_statistics import analyze_screening

DEFAULT_STUDY = ROOT / "output/paper_q2_20261028/replication_20261030"
ANALYSIS_FILES = (
    "analyze_formal.py",
    "analyze_replication.py",
    "common.py",
    "replication_collect.py",
    "replication_replay.py",
    "replication_statistics.py",
)


def implementation_hashes():
    return {f"tools/paper_q2_study/{name}": sha256_file(Path(__file__).with_name(name)) for name in ANALYSIS_FILES}


def audit_frozen_environment(protocol):
    """Check runtime and sidecars independently of the uncommitted working tree."""
    core = Path(protocol["source"]["source_root"])
    archive = core.with_suffix(".zip")
    if sha256_file(archive) != protocol["source"]["archive_sha256"]:
        raise ValueError("frozen source archive changed")
    count = 0
    with zipfile.ZipFile(archive) as saved:
        for name in sorted(saved.namelist(), key=str.casefold):
            if name.endswith("/"):
                continue
            if hashlib.sha256(saved.read(name)).hexdigest() != sha256_file(core / name):
                raise ValueError(f"frozen runtime changed: {name}")
            count += 1
    entry = protocol["inputs"]["primary"]
    directory = Path(entry["directory"])
    for filename, identity in (
        ("stock_daily.parquet", "price_sha256"),
        ("stock_daily.manifest.json", "manifest_sha256"),
    ):
        if sha256_file(directory / filename) != entry[identity]:
            raise ValueError(f"frozen input changed: {filename}")
    sidecars = read_json(directory / "stock_daily.manifest.json")["sidecars"]
    for sidecar in sidecars.values():
        if sha256_file(directory / sidecar["file"]) != sidecar["file_sha256"]:
            raise ValueError("frozen input sidecar changed")
    return {
        "runtime_files_verified": count,
        "archive_sha256": protocol["source"]["archive_sha256"],
        "price_sha256": entry["price_sha256"],
        "sidecars_verified": len(sidecars),
    }


def lock_analysis(root):
    protocol = read_json(root / "formal/protocol.json")
    if content_hash(protocol) != (root / "formal/protocol.sha256").read_text().strip():
        raise ValueError("protocol changed")
    path = root / "formal/analysis_lock.json"
    if path.exists():
        lock = read_json(path)
        if lock["protocol_sha256"] != content_hash(protocol) or lock["code_sha256"] != implementation_hashes():
            raise ValueError("analysis implementation changed after lock")
        return lock
    if (root / "formal/outcomes").exists() or (root / "formal/outcome_plan.json").exists():
        raise ValueError("analysis implementation cannot be first locked after outcomes were scheduled")
    audit = audit_frozen_environment(protocol)
    lock = {
        "role": "pre_outcome_replication_analysis_implementation_lock",
        "locked_at_utc": utc_now(),
        "protocol_sha256": content_hash(protocol),
        "new_cohort_financial_outcomes_observed": False,
        "code_sha256": implementation_hashes(),
        "primary_repetitions": 10000,
        "frozen_environment_audit": audit,
        "analysis_details": {
            "primary": "Astra global top ceil(n/4) among valid programs in each window, fractional boundary ties, mean precision lift equally averaged over windows",
            "paired_blocks": "10000 complete-block resamples with both generator pairs and both windows together; seed from protocol",
            "family_sensitivity": "10000 full-theme resamples retaining all three blocks per theme; seed=primary+1; fixed-theme dependence sensitivity",
            "paired_judge_difference": "Astra minus Sol from the same bootstrap draw, not comparison of separate significance decisions",
            "generator_subsets": "rank within each generator after the same paired group resampling; both windows retained",
            "activity_sensitivity": "same original probabilities, joint task plus at least 12 reported cycles; interval and budget replay",
            "undefined_resamples": "retain counts; conditional finite percentile interval explicitly labeled; no positive replication declaration when primary draws are undefined",
            "replay_pool": "assembled source candidates including invalid programs; generation failures absent from ready pool and retained in construction/funnel costs",
            "replay_order": "frozen protocol block order or joint uniform whole-block permutation; same random candidate keys for direct order and score ties",
            "replay_costs": "all outcome process attempts and all model process attempts; separate successful-model-call-only sensitivity; no overlap/resident-service claim",
            "interrupted_generation_cost": "an interrupted call without a process measurement has null duration; total construction time is not estimable, observed sum is a lower bound; never impute zero or subtract this from the ready-pool budget",
            "cost_map": "protocol relative scoring/evaluation multiplier ratios crossed with normalized budgets; observed labels and cost shape held fixed",
            "calibration": "descriptive Brier scores and fixed five-bin summaries; empirical base-rate Brier is descriptive, not an independently fitted predictor",
            "nonfinancial_validation": "toy schedules, ties, exact label thresholds, undefined bootstrap draws, paired identity, and old fixed-cohort numerical reproduction; new outcomes not used for debugging",
        },
    }
    write_json_new(path, lock)
    return lock


def cohort_funnel(frame):
    result = []
    for (window, generator), data in frame.groupby(["window", "generator_id"], sort=True):
        valid = data.loc[data.valid]
        segment_counts = valid.segments.dropna().to_numpy(dtype=float)
        result.append(
            {
                "window": window,
                "generator": generator,
                "requested_proposals": len(data),
                "assembled": int((data.assembly_status == "completed").sum()),
                "status_counts": dict(Counter(data.status)),
                "valid": len(valid),
                "return_unavailable_n": int(data["return"].isna().sum()),
                "valid_return_unavailable_n": int(valid["return"].isna().sum()),
                "positive_return_n": int((valid["return"] > 0).sum()),
                "achieved_n": int(data.achieved.sum()),
                "active_achieved_n": int(data.active_achieved.sum()),
                "zero_cycle_valid_n": int((valid.segments == 0).sum()),
                "at_least_12_cycles_n": int((valid.segments >= 12).sum()),
                "cycle_count_quantiles": np.quantile(segment_counts, [0, 0.25, 0.5, 0.75, 1]).tolist()
                if len(segment_counts)
                else None,
                "outcome_process_total_sec": float(data.wall_sec.sum()),
                "outcome_attempts": int(data.attempts.sum()),
            }
        )
    return result


def analyze_inputs(inputs, repetitions=10000):
    frame = pd.DataFrame(inputs["candidate_records"])
    evidence = inputs["evidence"]
    protocol = evidence["protocol"]
    print("[ANALYSIS] paired block and family estimates", flush=True)
    screening = analyze_screening(frame, protocol, repetitions)
    print("[ANALYSIS] paired budget replay and relative-cost map", flush=True)
    budget = replay(frame, evidence["model_costs"], protocol, repetitions)
    fingerprints = evidence["fingerprints"]
    generation = evidence["model_costs"]["generation"]
    generation_complete = all(row["wall_sec"] is not None for row in generation)
    duplicate_groups = {}
    for row in fingerprints:
        duplicate_groups.setdefault(row["function_ast_hash"], []).append(row["id"])
    return {
        "schema_version": 1,
        "role": "independent_semantically_aligned_candidate_replication",
        "protocol_sha256": content_hash(protocol),
        "analysis_input_sha256": content_hash(inputs),
        "analysis_implementation_sha256": implementation_hashes(),
        "bootstrap_repetitions": repetitions,
        "cohort_funnel": cohort_funnel(frame),
        "screening": screening,
        "replay": budget,
        "generation_cost_sec": sum(row["wall_sec"] for row in generation) if generation_complete else None,
        "generation_cost_measurement_complete": generation_complete,
        "generation_observed_cost_lower_bound_sec": sum(row["observed_wall_sec_lower_bound"] for row in generation),
        "generation_unmeasured_attempts": sum(row["unmeasured_attempt_count"] for row in generation),
        "scoring_costs_sec": {
            model["id"]: {
                timing: sum(
                    row[timing] for row in evidence["model_costs"]["judgments"] if row["model_id"] == model["id"]
                )
                for timing in ("wall_sec", "successful_wall_sec")
            }
            for model in protocol["models"]
        },
        "exact_function_ast_duplicate_groups": [ids for _, ids in sorted(duplicate_groups.items()) if len(ids) > 1],
        "duplicate_rule": "all prespecified proposals retained; no post-outcome deduplication or replacement",
        "measurement_hashes": evidence["measurement_hashes"],
        "limitations": protocol["limitations"],
        "comparison_to_prior_cohort": "new programs and fresh calls, but shared fixed themes/securities/history; changed brief, grouping and transport prevent a causal wording-effect claim",
    }


def export_analysis(root, result, inputs):
    directory = root / "formal/analysis"
    write_json_new(directory / "input_data.json", inputs)
    write_json_new(directory / "results.json", result)
    pd.DataFrame(inputs["candidate_records"]).to_csv(directory / "candidate_records.csv", index=False)
    pd.DataFrame(result["cohort_funnel"]).to_csv(directory / "cohort_funnel.csv", index=False)
    pd.DataFrame(result["replay"]["observed"]).to_csv(directory / "budget_replay.csv", index=False)
    pd.DataFrame(result["replay"]["relative_cost_budget_map"]).to_csv(
        directory / "relative_cost_budget_map.csv", index=False
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "audit", "analyze", "recompute"))
    parser.add_argument("--study-root", type=Path, default=DEFAULT_STUDY)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.study_root.resolve()
    if args.phase == "lock":
        lock = lock_analysis(root)
        print(
            json.dumps(
                {
                    "phase": "analysis_locked",
                    "protocol_sha256": lock["protocol_sha256"],
                    "locked_at_utc": lock["locked_at_utc"],
                }
            ),
            flush=True,
        )
        return 0
    if args.phase == "recompute":
        if args.input is None or args.output is None:
            parser.error("recompute requires --input and --output")
        inputs = read_json(args.input)
        result = analyze_inputs(inputs)
        write_json_new(args.output, result)
        print(json.dumps({"phase": "recomputed", "result_sha256": content_hash(result)}), flush=True)
        return 0
    lock = lock_analysis(root)
    protocol = read_json(root / "formal/protocol.json")
    environment = audit_frozen_environment(protocol)
    if args.phase == "audit":
        print(json.dumps({"phase": "frozen_environment_valid", **environment}), flush=True)
        return 0
    if lock["primary_repetitions"] != 10000:
        raise ValueError("analysis repetitions differ from the frozen implementation")
    frame, evidence = collect(root)
    inputs = {
        "candidate_records": frame.astype(object).where(frame.notna(), None).to_dict(orient="records"),
        "evidence": evidence,
    }
    result = analyze_inputs(inputs)
    export_analysis(root, result, inputs)
    print(
        json.dumps(
            {
                "phase": "complete",
                "positive_replication_criterion_met": result["screening"]["positive_replication_criterion_met"],
                "result_sha256": content_hash(result),
            }
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
