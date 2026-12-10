"""Bounded post hoc selection and cost diagnostics; never collects new model/outcome data."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import content_hash, read_json, sha256_file, write_json_new
from tools.paper_q2_study.replication_replay import compare_counts, schedules

STUDY = ROOT / "output/paper_q2_20261028"
REPLICATION = STUDY / "replication_20261030"
OUTPUT = STUDY / "presubmission_20261031"


def top_weights(scores, keep):
    """Exact expected inclusion under uniform ties for an integer selection count."""
    scores = np.asarray(scores, dtype=float)
    if not 1 <= keep <= len(scores) or not np.isfinite(scores).all():
        raise ValueError("invalid finite ranking or retention count")
    threshold = np.sort(scores)[-keep]
    above, tied = scores > threshold, scores == threshold
    weights = above.astype(float)
    weights[tied] = (keep - int(above.sum())) / int(tied.sum())
    return weights


def selection_metrics(labels, weights):
    labels, weights = np.asarray(labels, dtype=float), np.asarray(weights, dtype=float)
    if len(labels) != len(weights) or not np.isin(labels, (0, 1)).all():
        raise ValueError("unaligned binary selection labels")
    if not np.isfinite(weights).all() or np.any((weights < 0) | (weights > 1)):
        raise ValueError("selection weights must be probabilities")
    selected, positive = float(weights.sum()), int(labels.sum())
    if not selected:
        raise ValueError("selection is empty")
    successes = float(np.dot(labels, weights))
    return {
        "pool_n": len(labels),
        "qualified_n": positive,
        "selected_n": int(round(selected)),
        "retained_fraction": selected / len(labels),
        "expected_selected_qualified": successes,
        "expected_precision": successes / selected,
        "expected_recall": successes / positive if positive else None,
    }


def selection_diagnostics(frame, repetitions=10000, seed=20261031):
    rows, block_values = [], {}
    ready = frame.loc[frame.assembly_status == "completed"].copy()
    if not ready.valid.all():
        raise ValueError("this diagnostic requires the observed fully valid assembled pool")
    block_names = sorted(ready.block_id.unique(), key=str.casefold)
    for window, data in ready.groupby("window", sort=True):
        data = data.sort_values("id", kind="mergesort").reset_index(drop=True)
        if data.id.duplicated().any():
            raise ValueError("duplicate candidate in a scenario")
        labels = data.achieved.to_numpy(dtype=float)
        for judge in ("astra", "sol"):
            scores = data[f"{judge}_joint"].to_numpy(dtype=float)
            local_top, local_random, differences = np.zeros(len(data)), np.zeros(len(data)), []
            for block in block_names:
                ix = np.flatnonzero(data.block_id.to_numpy() == block)
                if not len(ix):
                    raise ValueError("missing assembled block in a scenario")
                weights = top_weights(scores[ix], 1)
                local_top[ix], local_random[ix] = weights, 1 / len(ix)
                differences.append(float(np.dot(weights, labels[ix]) - labels[ix].mean()))
            block_values[(judge, window)] = np.asarray(differences)
            for policy, weights in (
                ("global_quarter", top_weights(scores, math.ceil(len(data) / 4))),
                ("one_best_per_block", local_top),
                ("one_random_per_block", local_random),
                ("global_equal_to_blocks", top_weights(scores, len(block_names))),
            ):
                rows.append(
                    {"window": window, "judge": judge, "selection": policy, **selection_metrics(labels, weights)}
                )
    rng = np.random.default_rng(seed)
    sampled = rng.integers(0, len(block_names), size=(repetitions, len(block_names)))
    intervals = []
    for judge in ("astra", "sol"):
        paired = np.mean([values for (model, _), values in block_values.items() if model == judge], axis=0)
        draws = paired[sampled].mean(axis=1)
        intervals.append(
            {
                "judge": judge,
                "mean_precision_gain_over_block_random": float(paired.mean()),
                "paired_block_percentile_95_interval": np.quantile(draws, [0.025, 0.975]).tolist(),
                "groups": len(block_names),
                "repetitions": repetitions,
                "seed": seed,
            }
        )
    return {
        "role": "post_hoc_selection_quality_not_a_charged_deployment_policy",
        "tie_rule": "uniform expected inclusion at every score boundary",
        "rows": rows,
        "within_block_gain": intervals,
        "interpretation": "The random comparator selects one member per observed block without assigning a scoring cost. Global/within-block gaps can involve allocation constraints and different retained counts; matched-count global results are supplementary.",
    }


def stationary_threshold(p, q, a, fraction):
    if p <= 0:
        return {"kind": "no_positive_examples", "seconds": None, "ratio_bound": None}
    bound = fraction * (q / p - 1)
    if bound <= 0:
        return {"kind": "no_finite_positive_crossover", "seconds": None, "ratio_bound": bound}
    return {"kind": "finite", "seconds": a / bound, "ratio_bound": bound}


def crossover_rows(inputs):
    rows = []
    for cohort in ("original", "replication"):
        for judge in ("astra", "sol"):
            points = inputs[f"{cohort}_points"][judge]
            costs = inputs[f"{cohort}_score_costs"][judge]
            for point in points:
                count = point["valid_n"]
                fraction = point["selected_n"] / count
                for timing in ("wall_sec", "successful_wall_sec"):
                    a = costs[timing] / count
                    rows.append(
                        {
                            "cohort": cohort,
                            "judge": judge,
                            "window": point["window"],
                            "timing": timing,
                            "n": count,
                            "p": point["base_rate"],
                            "q": point["precision"],
                            "fraction": fraction,
                            "mean_evaluation_sec": inputs[f"{cohort}_evaluation_costs"][point["window"]] / count,
                            "mean_scoring_sec": a,
                            **stationary_threshold(point["base_rate"], point["precision"], a, fraction),
                        }
                    )
    return rows


def timing_parts(process_sec, wrapper_sec, server_sec, call_sec, thread_sec, turn_sec):
    values = np.asarray([process_sec, wrapper_sec, server_sec, call_sec, thread_sec, turn_sec], dtype=float)
    if not np.isfinite(values).all() or np.any(values < 0):
        raise ValueError("missing/nonfinite timing component")
    parts = {
        "server_initialization_sec": float(server_sec),
        "thread_setup_sec": float(thread_sec),
        "recorded_turn_elapsed_sec": float(turn_sec),
        "other_measured_call_sec": float(call_sec - thread_sec - turn_sec),
        "other_worker_and_cleanup_sec": float(wrapper_sec - server_sec - call_sec),
        "interpreter_finalization_and_poll_sec": float(process_sec - wrapper_sec),
    }
    if any(value < -1e-6 for value in parts.values()):
        raise ValueError("timing intervals overlap or violate their measured containment")
    if not math.isclose(sum(parts.values()), process_sec, abs_tol=1e-6):
        raise ValueError("timing decomposition does not close")
    return parts


def timing_summary(inputs):
    totals = []
    for model in ("astra", "sol"):
        calls = [row for row in inputs["timing_calls"] if row["model"] == model]
        keys = list(calls[0]["parts"])
        totals.append(
            {
                "model": model,
                "calls": len(calls),
                "process_sec": sum(row["process_sec"] for row in calls),
                **{key: sum(row["parts"][key] for row in calls) for key in keys},
            }
        )
    score = sum(row["process_sec"] for row in totals)
    evaluation = sum(inputs["replication_evaluation_costs"].values())
    stages = []
    for name, charged in (("judge", score), ("outcomes", evaluation)):
        elapsed = inputs["stage_times"][name]["stage_elapsed_sec_including_waits"]
        if elapsed < charged:
            raise ValueError("stage elapsed time is below its serial process sum")
        stages.append(
            {
                "stage": name,
                "charged_process_sec": charged,
                "elapsed_stage_sec": elapsed,
                "outside_charged_boundary_sec": elapsed - charged,
            }
        )
    return {
        "by_model": totals,
        "stages": stages,
        "interpretation": "Disjoint recorded intervals close to full process time. Turn elapsed includes transport/queue/client effects and is not server-only inference. Residual process time is not identified as fully removable startup. Stage gaps include resource waiting and supervision.",
    }


def blocked_global_audit(inputs):
    cells = [
        row for row in inputs["observed_replay"] if row["policy"] in ("global_top_quarter", "streaming_top_quarter")
    ]
    keys = [(row["judge"], row["window"], row["policy"], row["normalized_budget"]) for row in cells]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicated budget cell")
    global_cells = [row for row in cells if row["policy"] == "global_top_quarter"]
    for row in global_cells:
        score = inputs["replication_score_costs"][row["judge"]]["wall_sec"]
        if not row["budget_sec"] < row["direct_pool_sec"] < score or row["mean_achievements"] != 0:
            raise ValueError("global zero does not follow the claimed upfront-cost bound")
    streaming = [row for row in cells if row["policy"] == "streaming_top_quarter"]
    return {
        "grid_cells": len(cells),
        "global_upfront_blocked_cells": len(global_cells),
        "streaming_cells": len(streaming),
        "streaming_positive_paired_yield_cells": sum(row["paired_yield_difference"] > 0 for row in streaming),
        "construction": "2 judges x 2 scenarios x 2 screening policies x 8 pre-exhaustion normalized budgets",
        "independent_experiments": False,
        "interpretation": "Global zeros follow B < T_D < S without using outcome labels; streaming deficits are empirical paired conditional-pool comparisons. The grid shares candidates, scores and labels.",
    }


def turn_only_sensitivity(inputs, repetitions=10000):
    frame = pd.DataFrame(inputs["replication_records"])
    frame = frame.loc[frame.assembly_status == "completed"]
    protocol = inputs["replay_protocol"]
    order = {name: index for index, name in enumerate(protocol["streaming_batch_order"])}
    turn = {row["job_id"]: row["parts"]["recorded_turn_elapsed_sec"] for row in inputs["timing_calls"]}
    rows = []
    for judge in ("astra", "sol"):
        jobs = sorted(
            [
                dict(job, recorded_turn_sec=turn[job["job_id"]])
                for job in inputs["judging_jobs"]
                if job["model_id"] == judge
            ],
            key=lambda row: order[row["block_id"]],
        )
        for window, data in frame.groupby("window", sort=True):
            data = data.sort_values("id", kind="mergesort").reset_index(drop=True)
            data = data.assign(score=data[f"{judge}_joint"])
            budget = 0.5 * float(data.wall_sec.sum())
            plans = schedules(data, jobs, "recorded_turn_sec", repetitions, protocol["budget_replay"]["seed"], True)
            reference = plans["paired_batch_random_direct"].counts(data.achieved, [budget])[:, 0]
            for policy in ("paired_batch_random_direct", "streaming_top_quarter", "global_top_quarter"):
                counts = plans[policy].counts(data.achieved, [budget])[:, 0]
                rows.append(
                    {
                        "judge": judge,
                        "window": window,
                        "policy": policy,
                        "normalized_budget": 0.5,
                        "budget_sec": budget,
                        **compare_counts(counts, reference),
                    }
                )
    return {
        "role": "post_hoc_recorded_turn_only_cost_sensitivity",
        "rows": rows,
        "note": "All costs outside recorded turn intervals are hypothetically removed; this is not a measured persistent service or pure-inference comparison.",
    }


def collect_inputs():
    data = read_json(REPLICATION / "formal/analysis/input_data.json")
    result = read_json(REPLICATION / "formal/analysis/results.json")
    original = read_json(STUDY / "formal/analysis/results.json")
    hashes = {}
    timing = []
    for job in sorted(data["evidence"]["model_costs"]["judgments"], key=lambda row: row["job_id"].casefold()):
        if len(job["attempts"]) != 1 or job["status"] != "completed":
            raise ValueError("recorded-turn diagnostic expects the observed one-successful-attempt jobs")
        directory = REPLICATION / "formal/judgments" / job["job_id"] / "attempt_01"
        paths = {
            "process": directory / "process/attempt.json",
            "worker": directory / "model/measurement.json",
            "response": directory / "model/response/result.json",
        }
        records = {key: read_json(path) for key, path in paths.items()}
        for path in paths.values():
            hashes[path.relative_to(STUDY).as_posix()] = sha256_file(path)
        process, worker, response = (records[key] for key in ("process", "worker", "response"))
        parts = timing_parts(
            process["wall_sec"],
            worker["wrapper_wall_sec"],
            worker["server_startup_sec"],
            response["elapsed_sec"],
            response["thread_start_sec"],
            response["turn_wall_sec"],
        )
        timing.append(
            {"job_id": job["job_id"], "model": job["model_id"], "process_sec": process["wall_sec"], "parts": parts}
        )
    frame = pd.DataFrame(data["candidate_records"])
    old_frame = pd.DataFrame(original["candidate_records"])
    old_frame = old_frame.loc[old_frame.input == "primary"]
    original_points = {
        model: next(
            row["windows"]
            for row in original["screening"]
            if row["input"] == "primary" and row["judgment"] == "original" and row["model"] == model
        )
        for model in ("astra", "sol")
    }
    replication_points = {
        model: next(
            row["windows"]
            for row in result["screening"]["points"]
            if row["judge"] == model and row["endpoint"] == "achieved" and row["generator_subset"] == "all"
        )
        for model in ("astra", "sol")
    }
    original_costs = {
        model: {
            kind: sum(job[kind] for job in original["model_costs"]["judgments"] if job["model_id"] == model)
            for kind in ("wall_sec", "successful_wall_sec")
        }
        for model in ("astra", "sol")
    }
    source_paths = [
        REPLICATION / "formal/analysis/input_data.json",
        REPLICATION / "formal/analysis/results.json",
        STUDY / "formal/analysis/results.json",
    ]
    hashes.update({path.relative_to(STUDY).as_posix(): sha256_file(path) for path in source_paths})
    return {
        "role": "portable_inputs_for_post_hoc_presubmission_diagnostics",
        "replication_records": data["candidate_records"],
        "replication_points": replication_points,
        "original_points": original_points,
        "original_score_costs": original_costs,
        "replication_score_costs": result["scoring_costs_sec"],
        "original_evaluation_costs": {
            window: float(group.wall_sec.sum()) for window, group in old_frame.groupby("window", sort=True)
        },
        "replication_evaluation_costs": {
            window: float(group.wall_sec.sum()) for window, group in frame.groupby("window", sort=True)
        },
        "timing_calls": timing,
        "stage_times": {
            name: read_json(REPLICATION / "execution_control" / f"{name}_stage.json") for name in ("judge", "outcomes")
        },
        "observed_replay": [
            row
            for row in result["replay"]["observed"]
            if row["endpoint"] == "achieved"
            and row["timing"] == "wall_sec"
            and row["block_order"] == "permuted"
            and row["budget_kind"] == "normalized"
            and row["normalized_budget"] < 1
        ],
        "replay_protocol": data["evidence"]["protocol"],
        "judging_jobs": data["evidence"]["model_costs"]["judgments"],
        "source_hashes": hashes,
        "unchanged_primary_result_content_sha256": content_hash(result),
    }


def analyze_inputs(inputs, repetitions=10000):
    frame = pd.DataFrame(inputs["replication_records"])
    return {
        "role": "post_hoc_bounded_presubmission_analysis",
        "input_content_sha256": content_hash(inputs),
        "implementation_sha256": sha256_file(Path(__file__)),
        "primary_analysis_changed": False,
        "new_model_calls": 0,
        "new_financial_evaluations": 0,
        "selection_quality": selection_diagnostics(frame, repetitions),
        "stationary_crossovers": crossover_rows(inputs),
        "cost_accounting": timing_summary(inputs),
        "budget_cell_interpretation": blocked_global_audit(inputs),
        "turn_only_sensitivity": turn_only_sensitivity(inputs, repetitions),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT / "results.json")
    args = parser.parse_args()
    inputs = read_json(args.input) if args.input else collect_inputs()
    result = analyze_inputs(inputs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.input is None:
        write_json_new(OUTPUT / "input_data.json", inputs)
        pd.DataFrame(result["selection_quality"]["rows"]).to_csv(OUTPUT / "selection_quality.csv", index=False)
        pd.DataFrame(result["stationary_crossovers"]).to_csv(OUTPUT / "stationary_crossovers.csv", index=False)
        pd.DataFrame(result["cost_accounting"]["by_model"]).to_csv(OUTPUT / "scoring_time_components.csv", index=False)
    write_json_new(args.output, result)
    print(
        {
            "selection_rows": len(result["selection_quality"]["rows"]),
            "block_gain": result["selection_quality"]["within_block_gain"],
            "budget_cells": result["budget_cell_interpretation"],
            "result_sha256": content_hash(result),
        },
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
