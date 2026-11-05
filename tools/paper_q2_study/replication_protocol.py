"""Freeze a fresh candidate cohort after explicit task-semantic preflights."""

from __future__ import annotations

import argparse
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import content_hash, read_json, sha256_file, utc_now, write_json_new
from tools.paper_q2_study.formal_protocol import FAMILIES
from tools.paper_q2_study.replication_semantics import execution_contract

STUDY = ROOT / "output/paper_q2_20261028"
REPLICATION = STUDY / "replication_20261030"


def freeze():
    destination = REPLICATION / "formal/protocol.json"
    if destination.exists():
        protocol = read_json(destination)
        if content_hash(protocol) != destination.with_suffix(".sha256").read_text().strip():
            raise ValueError("replication protocol changed")
        return protocol
    prior = read_json(STUDY / "formal/protocol.json")
    execution = execution_contract(prior["execution"])
    semantic_hash = content_hash(execution)
    for model in prior["models"]:
        smoke = read_json(REPLICATION / "pilot_semantics" / model["id"] / "semantic_check.json")
        if not smoke["all_passed"] or smoke["contract_sha256"] != semantic_hash:
            raise ValueError("both semantic packet smokes must pass for the exact contract")
    reference = read_json(REPLICATION / "pilot_execution/reference_comparison.json")
    if not reference["all_financial_digests_equal"]:
        raise ValueError("new outcome worker does not reproduce the legacy reference")
    uncertainty = read_json(STUDY / "semantic_audit_20261030/uncertainty_and_cost.json")
    prior_sd = next(
        x["bootstrap_sd"]
        for x in uncertainty["uncertainty"]["screening"]
        if x["score"] == "original_astra_joint" and x["endpoint"] == "achieved"
    )
    target_half_width = 0.08
    required_blocks = math.ceil(16 * (1.96 * prior_sd / target_half_width) ** 2)
    repeats = math.ceil(required_blocks / len(FAMILIES))
    block_count = len(FAMILIES) * repeats
    count = block_count * 4
    rng = random.Random(20261030)
    identifiers = [f"r{i:03}" for i in range(1, count + 1)]
    rng.shuffle(identifiers)
    candidates, blocks, generation_jobs = [], [], []
    cursor = 0
    for repeat in range(1, repeats + 1):
        for family_index, family in enumerate(FAMILIES, start=1):
            block_id = f"block_{len(blocks) + 1:02}"
            members = []
            for model in prior["models"]:
                selected = identifiers[cursor : cursor + 2]
                cursor += 2
                members.extend(selected)
                job_id = f"generate_{model['id']}_{block_id}"
                generation_jobs.append({"id": job_id, "model": model, "block_id": block_id, "candidate_ids": selected})
                for index, identifier in enumerate(selected, start=1):
                    candidates.append(
                        {
                            "id": identifier,
                            "family_id": f"family_{family_index:02}",
                            "family": family,
                            "replicate_within_family": repeat,
                            "block_id": block_id,
                            "generator_id": model["id"],
                            "proposal_index": index,
                        }
                    )
            rng.shuffle(members)
            blocks.append(
                {
                    "id": block_id,
                    "family_id": f"family_{family_index:02}",
                    "replicate_within_family": repeat,
                    "candidate_ids": members,
                }
            )
    rng.shuffle(generation_jobs)
    scoring_jobs = []
    for block in blocks:
        for model in prior["models"]:
            ids = block["candidate_ids"] if model["id"] == "astra" else list(reversed(block["candidate_ids"]))
            scoring_jobs.append(
                {
                    "id": f"judge_{model['id']}_{block['id']}",
                    "model": model,
                    "block_id": block["id"],
                    "candidate_ids": ids,
                }
            )
    rng.shuffle(scoring_jobs)
    batch_order = [x["id"] for x in blocks]
    rng.shuffle(batch_order)
    primary = read_json(STUDY / "formal/amendments/warmup_coverage_01.json")["inputs"]["primary"]
    files = [
        "common.py",
        "formal_protocol.py",
        "formal_models.py",
        "prepare_pilot.py",
        "persistent_model.py",
        "run_model.py",
        "run_formal_outcomes.py",
        "replication_semantics.py",
        "replication_model_worker.py",
        "replication_model_calls.py",
        "replication_preflight.py",
        "replication_protocol.py",
        "replication_run.py",
        "replication_outcome_worker.py",
    ]
    protocol = {
        "schema_version": 1,
        "protocol_id": "jshs_semantic_alignment_replication_20261030_v1",
        "role": "prospective_new_candidate_and_scoring_cohort_after_prior_study",
        "frozen_at_utc": utc_now(),
        "prior_results_available_to_operator": True,
        "prior_results_or_candidates_supplied_to_model_participants": False,
        "new_cohort_financial_outcomes_observed": False,
        "source": prior["source"],
        "inputs": {
            "primary": primary,
            "symbols": prior["inputs"]["symbols"],
            "historically_unseen": False,
            "pit_membership": False,
        },
        "models": prior["models"],
        "semantic_contract_sha256": semantic_hash,
        "execution": execution,
        "candidate_count": count,
        "family_count": len(FAMILIES),
        "block_count": block_count,
        "candidates": sorted(candidates, key=lambda x: x["id"]),
        "blocks": blocks,
        "generation_jobs": generation_jobs,
        "scoring_jobs": scoring_jobs,
        "streaming_batch_order": batch_order,
        "judge_batch_size": 4,
        "sampling_plan": {
            "criterion": "target nominal 95% half-width 8 percentage points for mean precision lift",
            "prior_family_bootstrap_sd": prior_sd,
            "prior_groups": 16,
            "raw_required_groups": required_blocks,
            "balanced_blocks": block_count,
            "programs_per_block": 4,
            "nominal_half_width": 1.96 * prior_sd * math.sqrt(16 / block_count),
            "assumptions": "normal/inverse-square-root precision approximation using the old four-program family variation as a reference for new four-program blocks; this is not a guarantee of achieved width or significance",
            "dependence": "one block contains two fresh generator calls (two variants each) and each judge scores that block in its own fresh call; 16 themes remain fixed strata repeated across blocks, not 48 independently sampled mechanisms",
            "stopping": "finish the fixed requested cohort regardless of direction, significance, invalid fraction or attainment; no success-only cohort selection, no effect-based expansion, no replacement of failed proposals",
        },
        "analysis": {
            "primary_judge": "astra",
            "primary_score": "probability_joint_target",
            "primary_endpoint": "global top-quarter qualification precision minus full valid-cohort qualification rate, averaged equally over the two fixed historical scenarios",
            "selection_fraction": 0.25,
            "tie_rule": "fractional expected inclusion under uniform boundary ties",
            "primary_resampling": "10000 paired resamples of complete four-program blocks; both generators and both windows remain together",
            "family_sensitivity": "10000 paired resamples of the 16 fixed themes retaining all their replicate blocks; interpret as dependence sensitivity",
            "seed": 20261101,
            "positive_replication_criterion": "positive point estimate and lower primary block percentile bound >0; report family sensitivity and all limitations even when it crosses zero",
            "secondary": [
                "Sol paired comparison",
                "within-generator screening",
                ">=12-reported-cycle label under the same primary scores, with intervals and budget results",
                "plausibility-return correlation",
                "calibration",
                "complete validity and activity funnel",
            ],
            "invalid": "conditional financial accuracy uses valid completed runs; invalid runs are zero delivered achievement in end-to-end yield and are never reported as zero economic return; unresolved infrastructure leaves the replication incomplete",
            "implementation_lock": "analysis implementation hash must be locked before the first new-cohort financial outcome; this protocol fixes endpoints, clusters, grids and seeds beforehand",
        },
        "budget_replay": {
            "policies": [
                "paired batch-random direct",
                "same-packet-order direct",
                "globally random direct",
                "global top-quarter",
                "streaming top-quarter per block",
            ],
            "normalized_budgets": [0.05, 0.1, 0.2, 0.25, 0.4, 0.5, 0.6, 0.75, 1.0],
            "absolute_budgets_sec": [30, 60, 120, 300, 600, 1200, 2400],
            "cost_ratios": [0, 0.01, 0.025, 0.05, 0.1, 0.2, 0.25, 0.3333333333333333, 0.5, 0.75, 1, 1.5, 2, 4, 8],
            "randomizations": 10000,
            "seed": 20261102,
            "primary_cost": "all observed model worker process time including startup and cleanup plus all per-outcome process time; retries charged to their original block/candidate",
            "generation": "common ready-pool construction cost retained separately, including failed jobs",
            "sensitivities": [
                "successful-call-only conditional scenario, not a new failure-rate estimate",
                "relative scoring/evaluation cost against normalized budget; labels and batch cost shape held fixed",
            ],
            "ordering": "whole blocks permuted jointly between streaming and paired direct; common random keys within blocks and for score ties",
            "no_online_claim": True,
        },
        "measurement": {
            "minimum_available_memory_bytes": 1024**3,
            "model_timeout_sec": 360,
            "model_outer_timeout_sec": 600,
            "maximum_model_attempts": 2,
            "outcome_timeout_sec": 300,
            "maximum_infrastructure_retries": 1,
            "workers": 1,
            "model_transport": "fresh app-server process and fresh tool-disabled ephemeral thread for each attempt; entire outer time charged",
            "financial_cache": "shared observed on-disk core compilation cache after reference preflight; fresh account/runtime process per outcome; no cold-start or resident-service claim",
            "costs_not_constant_across_cohorts": True,
        },
        "code_sha256": {
            f"tools/paper_q2_study/{name}": sha256_file(Path(__file__).with_name(name))
            for name in sorted(files, key=str.casefold)
        },
        "prior_analysis_sha256": sha256_file(STUDY / "formal/analysis/results.json"),
        "label_audit_sha256": sha256_file(STUDY / "semantic_audit_20261030/label_impact.json"),
        "semantic_preflight_sha256": {
            model["id"]: sha256_file(REPLICATION / "pilot_semantics" / model["id"] / "semantic_check.json")
            for model in prior["models"]
        },
        "limitations": [
            "Same fixed securities and historical scenarios, not an unseen-market or future-profit validation",
            "Fresh calls and programs do not make the shared fixed themes or market histories independent populations",
            "Named serving profiles and medium effort, but no immutable model weights or sampling seed exposed",
            "Corrected task brief, batch structure and transport differ from the original cohort; changes between cohorts are not a causal estimate of wording alone",
        ],
    }
    write_json_new(destination, protocol)
    destination.with_suffix(".sha256").write_text(content_hash(protocol) + "\n", encoding="utf-8")
    return protocol


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    protocol = freeze()
    print(
        f"Frozen {protocol['candidate_count']} candidates in {protocol['block_count']} blocks; protocol={content_hash(protocol)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
