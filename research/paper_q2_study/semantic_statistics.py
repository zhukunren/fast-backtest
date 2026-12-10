"""Post hoc uncertainty and relative-cost audits without editing the manuscript."""

from __future__ import annotations

import argparse
import json
import math
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.analyze_formal import fractional_top_weights
from tools.paper_q2_study.common import read_json, sha256_file
from tools.paper_q2_study.revision_replay import schedules


def crossover(p: float, q: float, a: float, fraction=0.25):
    if p == 0:
        return "no_positive_examples", None
    if q <= p + 1e-12:
        return "no_finite_positive_crossover", None
    return "finite", a / (fraction * (q / p - 1))


def summarize_crossovers(values):
    counts = {
        key: sum(status == key for status, _ in values)
        for key in ("finite", "no_finite_positive_crossover", "no_positive_examples")
    }
    finite = np.asarray([value for status, value in values if status == "finite"], dtype=float)
    estimable = sorted(
        value if status == "finite" else math.inf for status, value in values if status != "no_positive_examples"
    )
    # Inverted empirical CDF retains the mass at infinity; no interpolation of
    # infinities and no silent restriction to successful/finite resamples.
    quantiles = []
    for probability in (0.025, 0.5, 0.975):
        if not estimable:
            quantiles.append({"quantile": probability, "kind": "not_estimable", "seconds": None})
            continue
        value = estimable[max(0, math.ceil(probability * len(estimable)) - 1)]
        quantiles.append(
            {
                "quantile": probability,
                "kind": "finite" if math.isfinite(value) else "infinity",
                "seconds": value if math.isfinite(value) else None,
            }
        )
    return {
        "draws": len(values),
        "counts": counts,
        "fractions": {key: value / len(values) for key, value in counts.items()},
        "quantiles_among_positive_example_draws_including_infinity": quantiles,
        "finite_subset_percentiles_conditional": np.quantile(finite, [0.025, 0.5, 0.975]).tolist()
        if len(finite)
        else None,
        "interpretation": "fixed observed scoring cost; no-positive resamples reported separately; q<=p retained at infinity among estimable draws; finite-only percentiles are conditional, not a full 95% interval",
    }


def uncertainty(frame, costs, repetitions, seed):
    groups = sorted(frame.family_id.unique())
    windows = []
    score_names = [f"{kind}_{judge}_joint" for kind in ("original", "clarified") for judge in ("astra", "sol")]
    for window, data in frame.groupby("window", sort=True):
        data = data.sort_values("id", kind="mergesort").reset_index(drop=True)
        windows.append((window, data, [np.flatnonzero(data.family_id.to_numpy() == group) for group in groups]))
    keys = [(score, endpoint) for score in score_names for endpoint in ("achieved", "active_achieved")]
    lifts = {key: [] for key in keys}
    thresholds = {
        (window, endpoint, timing): []
        for window, _, _ in windows
        for endpoint in ("achieved", "active_achieved")
        for timing in ("wall_sec", "successful_wall_sec")
    }
    astra = [x for x in costs["judgments"] if x["model_id"] == "astra"]
    rng = np.random.default_rng(seed)
    for _ in range(repetitions):
        draw = rng.integers(0, len(groups), len(groups))
        current = {key: [] for key in keys}
        for window, data, positions in windows:
            ix = np.concatenate([positions[x] for x in draw])
            for score in score_names:
                weights = fractional_top_weights(data[score].to_numpy()[ix])
                for endpoint in ("achieved", "active_achieved"):
                    yy = data[endpoint].to_numpy(dtype=float)[ix]
                    p, q = float(yy.mean()), float(np.dot(weights, yy) / weights.sum())
                    current[(score, endpoint)].append(q - p)
                    if score == "original_astra_joint":
                        for timing in ("wall_sec", "successful_wall_sec"):
                            a = sum(job[timing] for job in astra) / len(data)
                            thresholds[(window, endpoint, timing)].append(crossover(p, q, a))
        for key in keys:
            lifts[key].append(float(np.mean(current[key])))
    return {
        "repetitions": repetitions,
        "seed": seed,
        "cluster": "16 predefined families; both windows and generators retained together; crossed-group and fixed-theme limits unchanged",
        "screening": [
            {
                "score": score,
                "endpoint": endpoint,
                "paired_family_percentile_interval": np.quantile(lifts[(score, endpoint)], [0.025, 0.975]).tolist(),
                "bootstrap_sd": float(np.std(lifts[(score, endpoint)], ddof=1)),
            }
            for score, endpoint in keys
        ],
        "crossovers": [
            {"window": window, "endpoint": endpoint, "timing": timing, **summarize_crossovers(values)}
            for (window, endpoint, timing), values in thresholds.items()
        ],
    }


def relative_counts(plan, rewards, ratio, budgets):
    """Normalize to base evaluation seconds before comparing the budget."""
    finish = plan.evaluation + ratio * plan.scoring
    cumulative = np.cumsum(rewards, axis=1)
    out = []
    for budget in budgets:
        positions = (finish <= float(budget) + 1e-10).sum(axis=1)
        counts = cumulative[np.arange(len(positions)), np.maximum(positions - 1, 0)]
        out.append(np.where(positions > 0, counts, 0))
    return np.stack(out, axis=1)


def ratio_audit_and_map(frame, original, revision, repetitions=10000):
    grouped = {}
    for row in revision["replay"]["cost_grid"]:
        ratio = Fraction(str(row["scoring_scale"])) / Fraction(str(row["evaluation_scale"]))
        key = (row["window"], row["timing"], row["normalized_budget"], row["policy"], str(ratio))
        grouped.setdefault(key, []).append(row)
    comparisons, mismatches = 0, []
    metrics = (
        "mean_achievements",
        "probability_any_achievement",
        "paired_yield_difference",
        "paired_first_success_difference",
    )
    for key, rows in sorted(grouped.items()):
        for row in rows[1:]:
            comparisons += 1
            if any(row[name] != rows[0][name] for name in metrics):
                mismatches.append({"key": key, "values": [{name: x[name] for name in metrics} for x in rows]})
    if mismatches:
        raise ValueError("existing equal-ratio cells disagree")
    betas = np.asarray([0.05, 0.10, 0.20, 0.25, 0.40, 0.50, 0.60, 0.75, 1.0])
    ratios = [0.0, 0.01, 0.025, 0.05, 0.1, 0.2, 0.25, 1 / 3, 0.5, 0.75, 1.0, 1.5, 2.0, 4.0, 8.0]
    output, original_grid_checks = [], 0
    for window, cohort in frame.groupby("window", sort=True):
        cohort = cohort.sort_values("id", kind="mergesort").reset_index(drop=True)
        data = cohort.assign(score=cohort.original_astra_joint, duration=cohort.wall_sec, reward=np.arange(len(cohort)))
        total = float(data.duration.sum())
        labels = {name: cohort[name].to_numpy(dtype=float) for name in ("achieved", "active_achieved")}
        jobs = [row for row in original["model_costs"]["judgments"] if row["model_id"] == "astra"]
        for timing in ("wall_sec", "successful_wall_sec"):
            plans = schedules(data, jobs, timing, repetitions, 20261030, True)
            plans = {
                name: plan
                for name, plan in plans.items()
                if name in ("batch_random_direct", "streaming_top_quarter", "global_top_quarter")
            }
            rewards = {
                (policy, endpoint): yy[plan.rewards.astype(int)]
                for policy, plan in plans.items()
                for endpoint, yy in labels.items()
            }
            # Check every previously plotted cell, not just equal-ratio examples.
            if repetitions == 10000:
                for row in revision["replay"]["cost_grid"]:
                    if row["window"] != window or row["timing"] != timing:
                        continue
                    ratio = row["scoring_scale"] / row["evaluation_scale"]
                    counts = relative_counts(
                        plans[row["policy"]],
                        rewards[(row["policy"], "achieved")],
                        ratio,
                        [row["normalized_budget"] * total],
                    )[:, 0]
                    if (
                        float(counts.mean()) != row["mean_achievements"]
                        or float((counts > 0).mean()) != row["probability_any_achievement"]
                    ):
                        raise ValueError("normalized replay changes a reported original cell")
                    original_grid_checks += 1
            a_over_e = sum(job[timing] for job in jobs) / total
            for ratio in ratios:
                for endpoint in labels:
                    counts_by_policy = {
                        policy: relative_counts(plan, rewards[(policy, endpoint)], ratio, betas * total)
                        for policy, plan in plans.items()
                    }
                    direct = counts_by_policy["batch_random_direct"]
                    for policy, counts in counts_by_policy.items():
                        for i, beta in enumerate(betas):
                            delta = counts[:, i] - direct[:, i]
                            any_delta = (counts[:, i] > 0).astype(int) - (direct[:, i] > 0).astype(int)
                            output.append(
                                {
                                    "window": window,
                                    "timing": timing,
                                    "endpoint": endpoint,
                                    "policy": policy,
                                    "relative_cost_multiplier_ratio": ratio,
                                    "actual_mean_scoring_to_evaluation_cost_ratio": ratio * a_over_e,
                                    "normalized_budget": float(beta),
                                    "mean_achievements": float(counts[:, i].mean()),
                                    "probability_any_achievement": float((counts[:, i] > 0).mean()),
                                    "paired_yield_difference": float(delta.mean()),
                                    "paired_first_success_difference": float(any_delta.mean()),
                                    "conditional_order_count_quantiles": np.quantile(
                                        counts[:, i], [0.025, 0.975]
                                    ).tolist(),
                                    "conditional_order_difference_quantiles": np.quantile(
                                        delta, [0.025, 0.975]
                                    ).tolist(),
                                    "first_success_difference_mc_se": float(
                                        any_delta.std(ddof=1) / math.sqrt(repetitions)
                                    ),
                                }
                            )
    return {
        "equal_ratio_cell_comparisons": comparisons,
        "equal_ratio_mismatches": mismatches,
        "normalized_original_grid_cells_checked": original_grid_checks,
        "mathematical_identity": "lambda_a*A + lambda_e*E <= beta*lambda_e*T_D iff (lambda_a/lambda_e)*A + E <= beta*T_D for lambda_e>0",
        "numerical_rule": "comparison tolerance 1e-10 in base evaluation seconds; existing grid agrees exactly; no claim for arbitrary rounding in an unnormalized expression",
        "budget_uncertainty": "conditional order/tie randomization, not population confidence intervals",
        "relative_cost_budget_map": output,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repetitions", type=int, default=10000)
    args = parser.parse_args()
    root = ROOT / "output/paper_q2_20261028"
    output = root / "semantic_audit_20261030"
    original = read_json(root / "formal/analysis/results.json")
    revision = read_json(root / "revision01/results.json")
    frame = pd.DataFrame(original["candidate_records"])
    frame = frame.loc[frame.input == "primary"]
    label_audit = pd.read_csv(output / "labels.csv")
    common = label_audit.loc[label_audit["mode"] == "cost_projection"].sort_values(["window", "id"])
    for mode in ("market_mark", "closed_only"):
        other = label_audit.loc[label_audit["mode"] == mode].sort_values(["window", "id"])
        if not np.array_equal(
            common[["achieved", "active_achieved"]].to_numpy(), other[["achieved", "active_achieved"]].to_numpy()
        ):
            raise ValueError("label variants differ; compute their uncertainty separately")
    print("family uncertainty including nonfinite crossover categories", flush=True)
    intervals = uncertainty(frame, original["model_costs"], args.repetitions, 20261029)
    print("relative-cost identity and active-label budget replay", flush=True)
    budget = ratio_audit_and_map(frame, original, revision, args.repetitions)
    report = {
        "role": "post_hoc_semantic_and_relative_cost_sensitivity",
        "label_vectors_equal_in_this_observed_cohort": True,
        "label_modes": ["cost_projection", "market_mark", "closed_only"],
        "uncertainty": intervals,
        "budget": budget,
        "input_sha256": {
            name: sha256_file(root / name)
            for name in (
                "formal/analysis/results.json",
                "revision01/results.json",
                "semantic_audit_20261030/labels.csv",
            )
        },
        "implementation_sha256": sha256_file(Path(__file__)),
    }
    (output / "uncertainty_and_cost.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    pd.DataFrame(budget["relative_cost_budget_map"]).to_csv(output / "relative_cost_budget_map.csv", index=False)
    print(
        json.dumps(
            {
                "screening": intervals["screening"],
                "ratio_checks": budget["equal_ratio_cell_comparisons"],
                "original_grid_cells_checked": budget["normalized_original_grid_cells_checked"],
            }
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
