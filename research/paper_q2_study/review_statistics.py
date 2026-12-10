"""Recompute the JSS study's principal estimates from reviewer-facing observations."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# When delivered as reproduce.py, the frozen numerical modules are beside this script.
if (Path(__file__).parent / "tools").is_dir():
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from tools.paper_q2_study.analyze_formal import fractional_top_weights
from tools.paper_q2_study.common import content_hash, read_json, sha256_file, write_json_new
from tools.paper_q2_study.presubmission_analysis import selection_diagnostics
from tools.paper_q2_study.replication_replay import Schedule
from tools.paper_q2_study.review_tables import render_figures, render_tables
from tools.paper_q2_study.semantic_statistics import crossover, summarize_crossovers

JUDGES = ("astra", "sol")
TARGETS = ("achieved", "active_achieved")
COMPONENTS = ("return_pass", "drawdown_pass", "win_pass", "cycles12", *TARGETS)


def order_summary(frame, score_column):
    weights = fractional_top_weights(frame[score_column])
    rows = {}
    for component in COMPONENTS:
        flags = frame[component].to_numpy(dtype=float)
        selected = float(np.dot(weights, flags) / weights.sum())
        rows[component] = {"pool": float(flags.mean()), "selected": selected, "lift": selected - float(flags.mean())}
    return rows


def clustered_intervals(frame, cluster, seed, draws, seconds_per_program=None):
    names = sorted(frame[cluster].unique(), key=str.casefold)
    windows = {}
    for window, data in frame.groupby("window", sort=True):
        groups = [np.flatnonzero(data[cluster].to_numpy() == group) for group in names]
        scores = np.array([data[f"{judge}_joint"] for judge in JUDGES], dtype=float)
        labels = data[list(TARGETS)].to_numpy(dtype=float)
        windows[window] = (groups, scores, labels)
    random = np.random.default_rng(seed)
    lifts = np.zeros((draws, len(JUDGES), len(TARGETS)))
    thresholds = {window: [] for window in windows}
    for iteration in range(draws):
        sampled = random.integers(0, len(names), len(names))
        for window, (groups, scores, labels) in windows.items():
            indices = np.concatenate([groups[i] for i in sampled])
            flags = labels[indices]
            base = flags.mean(axis=0)
            for j, rank in enumerate(scores):
                weights = fractional_top_weights(rank[indices])
                precision = weights @ flags / weights.sum()
                lifts[iteration, j] += (precision - base) / len(windows)
                if seconds_per_program is not None and j == 0:
                    fraction = weights.sum() / len(weights)
                    thresholds[window].append(crossover(base[0], precision[0], seconds_per_program, fraction))
    return {
        "lift_95": {
            judge: {target: np.quantile(lifts[:, j, k], [0.025, 0.975]).tolist() for k, target in enumerate(TARGETS)}
            for j, judge in enumerate(JUDGES)
        },
        "crossover": {window: summarize_crossovers(values) for window, values in thresholds.items() if values},
    }


def paired_paths(data, jobs, draws, seed):
    """Recreate the fixed paired orders in small batches on a reviewer laptop."""
    n = len(data)
    lookup = {name: i for i, name in enumerate(data.id)}
    members = [[lookup[name] for name in job["candidate_ids"]] for job in jobs]
    if sorted(i for group in members for i in group) != list(range(n)) or any(not 1 <= len(g) <= 4 for g in members):
        raise ValueError("the replication uses one retained program per nonempty block of at most four")
    blocks = np.full((len(jobs), max(map(len, members))), n)
    for i, group in enumerate(members):
        blocks[i, : len(group)] = group
    duration = np.append(data.wall_sec.to_numpy(), 0.0)
    score = np.append(data.score.to_numpy(), -np.inf)
    charges = np.array([job["wall_sec"] for job in jobs])
    rng = np.random.default_rng(seed)
    keys = rng.random((draws, n))
    order = np.argsort(rng.random((draws, len(jobs))), axis=1, kind="stable")
    for begin in range(0, draws, 128):
        k = keys[begin : begin + 128]
        b = order[begin : begin + 128]
        member_keys = np.column_stack((k, np.full(len(k), 2.0)))[:, blocks]
        shuffled = np.take_along_axis(blocks[None, :, :], member_keys.argsort(axis=2, kind="stable"), axis=2)
        direct = np.take_along_axis(shuffled, b[:, :, None], axis=1).reshape(len(k), -1)
        local_rank = np.lexsort((member_keys, -np.broadcast_to(score[blocks], member_keys.shape)), axis=2)
        best = np.take_along_axis(blocks[None, :, :], local_rank[:, :, :1], axis=2)[:, :, 0]
        stream = np.take_along_axis(best, b, axis=1)
        global_rank = np.lexsort((k, -np.broadcast_to(score[:n], k.shape)), axis=1)[:, : math.ceil(n / 4)]
        yield {
            "paired_batch_random_direct": Schedule(np.cumsum(duration[direct], axis=1), 0.0, direct),
            "streaming_top_quarter": Schedule(
                np.cumsum(duration[stream], axis=1), np.cumsum(charges[b], axis=1), stream
            ),
            "global_top_quarter": Schedule(np.cumsum(duration[global_rank], axis=1), float(charges.sum()), global_rank),
        }


def policy_grid(frame, calls, protocol):
    spec = protocol["budget_replay"]
    block_rank = {name: i for i, name in enumerate(protocol["streaming_batch_order"])}
    rows = {}
    for judge in JUDGES:
        jobs = sorted((j for j in calls if j["model_id"] == judge), key=lambda j: block_rank[j["block_id"]])
        for window, data in frame.groupby("window", sort=True):
            data = data.sort_values("id", kind="stable").assign(score=lambda x: x[f"{judge}_joint"])
            budgets = np.asarray(spec["normalized_budgets"]) * float(data.wall_sec.sum())
            budget_values = np.append(budgets, 120.0)
            labels = data.achieved.to_numpy(dtype=float)
            totals = {}
            for paths in paired_paths(data, jobs, spec["randomizations"], spec["seed"]):
                for ratio in spec["cost_ratios"] if judge == "astra" else [1]:
                    for policy, path in paths.items():
                        counts = path.counts(labels, budget_values, ratio)
                        sums = np.column_stack((counts.sum(axis=0), (counts > 0).sum(axis=0)))
                        if (ratio, policy) in totals:
                            totals[ratio, policy] += sums
                        else:
                            totals[ratio, policy] = sums
            for (ratio, policy), sums in totals.items():
                for i, budget in enumerate([*spec["normalized_budgets"], "120s"]):
                    key = f"{judge}/{window}/{ratio:g}/{budget}/{policy}"
                    rows[key] = (sums[i] / spec["randomizations"]).tolist()
    return rows


def wall_results(trials):
    rows = []
    for run in trials:
        eligible = [e for e in run["events"] if e["valid"] and e["end"] <= run["deadline"]]
        evaluated = [e for e in eligible if e["kind"] == "evaluation"]
        successes = [e["end"] for e in evaluated if e["qualified"]]
        calls = [e for e in run["events"] if e["kind"] == "judgment"]
        account_intervals = [e for e in run["events"] if e["kind"] == "evaluation"]
        promoted = {e["promoted"] for e in calls if "promoted" in e and e["end"] <= run["deadline"]}
        overlap = sum(
            max(0.0, min(call["end"], outcome["end"], run["deadline"]) - max(call["start"], outcome["start"]))
            for call in calls
            for outcome in account_intervals
        )
        if len({e["id"] for e in evaluated}) != len(evaluated):
            raise ValueError("repeated evaluation in one deadline arm")
        rows.append(
            {
                "window": run["window"],
                "seed": run["seed"],
                "policy": run["policy"],
                "completed": len(evaluated),
                "qualified": len(successes),
                "first_success_s": min(successes, default=None),
                "judge_calls": len(calls),
                "timely_scores": sum(e["kind"] == "judgment" for e in eligible),
                "policy_setup_s": run["policy_setup_s"],
                "start_available_mib": run["start_available_mib"],
                "account_gate_wait_s": run["account_gate_wait_s"],
                "promoted_evaluations_started": run["promoted_evaluations_started"],
                "promoted_evaluations_completed": sum(e["id"] in promoted for e in evaluated),
                "overlap_s": overlap,
            }
        )
    return rows


def compute(data, original_protocol, replication_protocol, trials):
    original = pd.DataFrame(data["original"])
    ready = pd.DataFrame(data["replication"]).query("valid").sort_values(["window", "id"], kind="stable")
    for frame in (original, ready):
        joint = frame.return_pass & frame.drawdown_pass & frame.win_pass
        if not (joint == frame.achieved).all() or not ((joint & frame.cycles12) == frame.active_achieved).all():
            raise ValueError("threshold indicators do not reconstruct the qualification outcomes")
    scoring_seconds = sum(j["wall_sec"] for j in data["score_calls"] if j["model_id"] == "astra")
    charge = scoring_seconds / ready.id.nunique()
    original_plan, new_plan = original_protocol["analysis"], replication_protocol["analysis"]
    draws = replication_protocol["budget_replay"]["randomizations"]
    conditional = clustered_intervals(ready, "block_id", new_plan["seed"], draws, charge)
    # The cheap policy can use only the earlier cohort's labels for training.
    for window, previous in original.groupby("window", sort=True):
        stats = previous.groupby("family_id").achieved.agg(["sum", "count"])
        rates = (stats["sum"] + 4 * previous.achieved.mean()) / (stats["count"] + 4)
        subset = ready.window == window
        ready.loc[subset, "theme_rate"] = ready.loc[subset, "family_id"].map(rates)
    point = {}
    for cohort, frame in (("original", original), ("replication", ready)):
        point[cohort] = {
            window: {
                score: order_summary(group, score)
                for score in (
                    ["astra_joint", "sol_joint", "theme_rate"]
                    if cohort == "replication"
                    else ["astra_joint", "sol_joint"]
                )
            }
            for window, group in frame.groupby("window", sort=True)
        }
    cross_points = {}
    for window, group in ready.groupby("window", sort=True):
        selection = point["replication"][window]["astra_joint"]["achieved"]
        cross_points[window] = crossover(selection["pool"], selection["selected"], charge)[1]
    return {
        "points": point,
        "old_theme": clustered_intervals(original, "family_id", original_plan["analysis_seed"], draws),
        "new_block": conditional,
        "new_theme": clustered_intervals(ready, "family_id", new_plan["seed"] + 1, draws, charge),
        "stationary_crossover_s": cross_points,
        "local_selection": selection_diagnostics(ready),
        "scoring_s": {
            j: sum(call["wall_sec"] for call in data["score_calls"] if call["model_id"] == j) for j in JUDGES
        },
        "evaluation_s": ready.groupby("window", sort=True).wall_sec.sum().to_dict(),
        "funnel": {
            w: {
                "valid": len(g),
                "qualified": int(g.achieved.sum()),
                "active_qualified": int(g.active_achieved.sum()),
                "zero_cycle": int(g.zero_cycle.sum()),
            }
            for w, g in ready.groupby("window", sort=True)
        },
        "grid": policy_grid(ready, data["score_calls"], replication_protocol),
        "deadline_trials": wall_results(trials),
    }


def check_anchors(result, anchors):
    for path, expected in anchors:
        actual = result
        for key in path:
            actual = actual[key]
        if isinstance(expected, list):
            agrees = np.allclose(expected, actual, atol=1e-10, rtol=0)
        elif isinstance(expected, (int, float)):
            agrees = math.isclose(expected, actual, abs_tol=1e-10, rel_tol=0)
        else:
            agrees = actual == expected
        if not agrees:
            raise ValueError(f"reference mismatch at {path}: expected {expected!r}, obtained {actual!r}")


def reproduce(directory):
    hashes = read_json(directory / "SHA256SUMS.json")
    for name, digest in hashes.items():
        if sha256_file(directory / name) != digest:
            raise ValueError(f"changed supplied file: {name}")
    data = read_json(directory / "observations.json")
    original = read_json(directory / "protocols/original.json")
    new = read_json(directory / "protocols/replication.json")
    for name, protocol in (("original", original), ("replication", new)):
        if content_hash(protocol) != data["protocol_hashes"][name]:
            raise ValueError(f"incorrect frozen protocol: {name}")
    trials = read_json(directory / "deadline_events.json")
    result = compute(data, original, new, trials)
    anchors = read_json(directory / "reference_checks.json")
    check_anchors(result, anchors)
    write_json_new(directory / "recomputed.json", result)
    render_tables(result, directory / "tables")
    print(f"Verified {len(hashes)} file hashes and {len(anchors)} numerical references. Results in recomputed.json.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument(
        "--figures-only", action="store_true", help="Use an existing recomputed.json to redraw Figures 2 and 3"
    )
    args = parser.parse_args()
    directory = args.directory.resolve()
    if args.figures_only:
        render_figures(
            read_json(directory / "recomputed.json"), read_json(directory / "protocols/replication.json"), directory
        )
    else:
        reproduce(directory)
