"""Post hoc paired finite-pool scheduling; no model or financial re-evaluation."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Schedule:
    evaluation: np.ndarray
    scoring: np.ndarray
    rewards: np.ndarray

    def counts(self, budget: float, evaluation_scale=1.0, scoring_scale=1.0):
        finished = self.evaluation * evaluation_scale + self.scoring * scoring_scale <= budget + 1e-10
        return (finished * self.rewards).sum(axis=1)


def schedules(data, jobs, timing, repetitions, seed, shuffle_batches):
    """Use identical batch permutations and candidate tie keys in each policy pair."""
    data = data.sort_values("id", kind="mergesort").reset_index(drop=True)
    lookup = {identifier: i for i, identifier in enumerate(data.id)}
    batches = np.asarray([[lookup[x] for x in job["candidate_ids"]] for job in jobs])
    if sorted(batches.ravel().tolist()) != list(range(len(data))):
        raise ValueError("scoring batches must partition the candidate pool exactly once")
    rng = np.random.default_rng(seed)
    batch_count, batch_size = batches.shape
    keep = max(1, int(np.ceil(batch_size / 4)))
    tie_keys = rng.random((repetitions, len(data)))
    keys = tie_keys[:, batches]
    scores = data.score.to_numpy(dtype=float)
    durations = data.duration.to_numpy(dtype=float)
    rewards = data.reward.to_numpy(dtype=float)
    batch_order = (
        np.argsort(rng.random((repetitions, batch_count)), axis=1, kind="stable")
        if shuffle_batches
        else np.broadcast_to(np.arange(batch_count), (repetitions, batch_count))
    )
    packet = np.broadcast_to(batches, (repetitions, batch_count, batch_size))
    random = np.take_along_axis(packet, np.argsort(keys, axis=2, kind="stable"), axis=2)
    ranked = np.take_along_axis(
        packet, np.lexsort((keys, -np.broadcast_to(scores[batches], keys.shape)), axis=2), axis=2
    )
    costs = np.asarray([job[timing] for job in jobs], dtype=float)
    batch_cost = np.cumsum(costs[batch_order], axis=1)

    def ordered(blocks):
        return np.take_along_axis(blocks, batch_order[:, :, None], axis=1).reshape(repetitions, -1)

    def build(order, cost):
        return Schedule(np.cumsum(durations[order], axis=1), np.broadcast_to(cost, order.shape), rewards[order])

    all_random = np.argsort(tie_keys, axis=1, kind="stable")
    global_order = np.lexsort((tie_keys, -np.broadcast_to(scores, tie_keys.shape)), axis=1)[
        :, : int(np.ceil(len(data) / 4))
    ]
    return {
        "packet_direct": build(ordered(packet), 0.0),
        "batch_random_direct": build(ordered(random), 0.0),
        "streaming_top_quarter": build(ordered(ranked[:, :, :keep]), np.repeat(batch_cost, keep, axis=1)),
        "random_direct": build(all_random, 0.0),
        "global_top_quarter": build(global_order, float(costs.sum())),
    }


def paired_summary(choices, budgets, metadata, evaluation_scale=1.0, scoring_scale=1.0):
    rows = []
    for budget in sorted(set(float(x) for x in budgets)):
        direct = choices["batch_random_direct"].counts(budget, evaluation_scale, scoring_scale)
        for policy, plan in choices.items():
            counts = plan.counts(budget, evaluation_scale, scoring_scale)
            delta = counts - direct
            event_delta = (counts > 0).astype(float) - (direct > 0).astype(float)
            rows.append(
                {
                    **metadata,
                    "policy": policy,
                    "budget_sec": budget,
                    "evaluation_scale": evaluation_scale,
                    "scoring_scale": scoring_scale,
                    "mean_achievements": float(counts.mean()),
                    "probability_any_achievement": float((counts > 0).mean()),
                    "paired_yield_difference": float(delta.mean()),
                    "paired_first_success_difference": float(event_delta.mean()),
                    "paired_yield_randomization_interval": np.quantile(delta, [0.025, 0.975]).tolist(),
                    "paired_first_success_mc_se": float(event_delta.std(ddof=1) / np.sqrt(len(counts))),
                }
            )
    return rows


def analyze_replays(frame: pd.DataFrame, model_costs: dict, repetitions=10000, seed=20261030):
    """Observed cost replay, explicit counterfactual grid, and amortized two-task replay."""
    primary = frame.loc[frame.input == "primary"].copy()
    paired, grid, joint = [], [], []
    for model in ("astra", "sol"):
        jobs = [x for x in model_costs["judgments"] if x["model_id"] == model]
        for timing in ("wall_sec", "successful_wall_sec"):
            for window, cohort in primary.groupby("window", sort=True):
                data = cohort.assign(
                    score=cohort[f"original_{model}_joint"], duration=cohort.wall_sec, reward=cohort.achieved
                )
                total = float(data.duration.sum())
                for shuffle in (False, True):
                    choices = schedules(data, jobs, timing, repetitions, seed, shuffle)
                    metadata = {
                        "judge": model,
                        "timing": timing,
                        "window": window,
                        "batch_order": "permuted" if shuffle else "frozen",
                        "direct_pool_sec": total,
                    }
                    budgets = [30, 60, 120, 300, 600, 1200, 2400] + [total * x for x in (0.1, 0.25, 0.5, 0.75, 1.0)]
                    paired.extend(paired_summary(choices, budgets, metadata))
                    if not shuffle or model != "astra":
                        continue
                    selected = {
                        k: choices[k] for k in ("batch_random_direct", "streaming_top_quarter", "global_top_quarter")
                    }
                    for evaluation_scale in (0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 10.0):
                        for scoring_scale in (0.0, 0.1, 0.25, 0.5, 1.0, 2.0):
                            for fraction in (0.1, 0.25, 0.5, 0.75):
                                grid.extend(
                                    paired_summary(
                                        selected,
                                        [total * evaluation_scale * fraction],
                                        {**metadata, "normalized_budget": fraction},
                                        evaluation_scale,
                                        scoring_scale,
                                    )
                                )
            windows = [
                x.sort_values("id", kind="mergesort").reset_index(drop=True)
                for _, x in primary.groupby("window", sort=True)
            ]
            first, second = windows
            if not first.id.equals(second.id):
                raise ValueError("joint tasks require the same candidate set")
            p1, p2 = first[f"original_{model}_joint"], second[f"original_{model}_joint"]
            y1, y2 = first.achieved.astype(int), second.achieved.astype(int)
            for target, score, reward in (
                ("any_scenario", np.maximum(p1, p2), np.maximum(y1, y2)),
                ("both_scenarios", np.minimum(p1, p2), np.minimum(y1, y2)),
                ("program_scenario_pairs", p1 + p2, y1 + y2),
            ):
                data = first.assign(score=score, reward=reward, duration=first.wall_sec + second.wall_sec)
                total = float(data.duration.sum())
                choices = schedules(data, jobs, timing, repetitions, seed, True)
                joint.extend(
                    paired_summary(
                        choices,
                        [total * x for x in (0.1, 0.25, 0.5, 0.75, 1.0)] + [120, 300, 600],
                        {
                            "judge": model,
                            "timing": timing,
                            "target": target,
                            "batch_order": "permuted",
                            "direct_pool_sec": total,
                            "pool_reward": int(reward.sum()),
                        },
                    )
                )
    return {"paired": paired, "cost_grid": grid, "joint_tasks": joint}
