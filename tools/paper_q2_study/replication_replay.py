"""Paired ready-pool schedules with costs attached to their original blocks."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Schedule:
    evaluation: np.ndarray
    scoring: np.ndarray
    candidate_indices: np.ndarray

    def counts(self, labels, budgets, ratio=1.0):
        if ratio < 0 or not math.isfinite(ratio):
            raise ValueError("relative scoring cost must be finite and nonnegative")
        labels = np.append(np.asarray(labels, dtype=float), 0.0)
        reward = labels[self.candidate_indices]
        finish = self.evaluation + ratio * self.scoring
        cumulative = np.cumsum(reward, axis=1)
        output = []
        for budget in budgets:
            positions = (finish <= float(budget) + 1e-10).sum(axis=1)
            if cumulative.shape[1]:
                total = cumulative[np.arange(len(positions)), np.maximum(positions - 1, 0)]
                output.append(np.where(positions > 0, total, 0.0))
            else:
                output.append(np.zeros(finish.shape[0]))
        return np.stack(output, axis=1)


def schedules(data, jobs, timing, repetitions, seed, shuffle_blocks, fraction=0.25):
    """Support incomplete generation blocks without dropping invalid programs."""
    data = data.sort_values("id", kind="mergesort").reset_index(drop=True)
    lookup = {identifier: index for index, identifier in enumerate(data.id)}
    members = [[lookup[identifier] for identifier in job["candidate_ids"]] for job in jobs]
    if sorted(index for group in members for index in group) != list(range(len(data))):
        raise ValueError("scoring blocks must partition the assembled pool once")
    if not jobs or repetitions < 2:
        raise ValueError("nonempty block plan and at least two randomizations required")
    n, block_count = len(data), len(jobs)
    width = max(1, max(map(len, members)))
    sentinel = n
    blocks = np.full((block_count, width), sentinel, dtype=int)
    keep = np.zeros(block_count, dtype=int)
    for index, group in enumerate(members):
        blocks[index, : len(group)] = group
        keep[index] = math.ceil(fraction * len(group))
    rng = np.random.default_rng(seed)
    keys = rng.random((repetitions, n))
    padded_keys = np.column_stack((keys, np.full(repetitions, 2.0)))
    block_keys = padded_keys[:, blocks]
    scores = np.append(data.score.to_numpy(dtype=float), -np.inf)
    durations = np.append(data.wall_sec.to_numpy(dtype=float), 0.0)
    if not np.isfinite(scores[:-1]).all() or not np.isfinite(durations).all() or np.any(durations < 0):
        raise ValueError("scores and nonnegative evaluation times must be finite")
    block_order = (
        np.argsort(rng.random((repetitions, block_count)), axis=1, kind="stable")
        if shuffle_blocks
        else np.broadcast_to(np.arange(block_count), (repetitions, block_count))
    )
    packets = np.broadcast_to(blocks, (repetitions, block_count, width))
    random_order = np.take_along_axis(packets, np.argsort(block_keys, axis=2, kind="stable"), axis=2)
    ranked = np.take_along_axis(
        packets, np.lexsort((block_keys, -np.broadcast_to(scores[blocks], block_keys.shape)), axis=2), axis=2
    )
    retained = np.where(np.arange(width)[None, None, :] < keep[None, :, None], ranked, sentinel)
    costs = np.asarray([job[timing] for job in jobs], dtype=float)
    if not np.isfinite(costs).all() or np.any(costs < 0):
        raise ValueError("scoring time must be finite and nonnegative")
    cumulative_cost = np.cumsum(costs[block_order], axis=1)

    def ordered(values):
        return np.take_along_axis(values, block_order[:, :, None], axis=1).reshape(repetitions, -1)

    def build(order, score_cost):
        return Schedule(np.cumsum(durations[order], axis=1), np.broadcast_to(score_cost, order.shape), order)

    global_count = math.ceil(fraction * n)
    global_order = np.lexsort((keys, -np.broadcast_to(scores[:-1], keys.shape)), axis=1)[:, :global_count]
    return {
        "same_packet_order_direct": build(ordered(packets), 0.0),
        "paired_batch_random_direct": build(ordered(random_order), 0.0),
        "globally_random_direct": build(np.argsort(keys, axis=1, kind="stable"), 0.0),
        "streaming_top_quarter": build(ordered(retained), np.repeat(cumulative_cost, width, axis=1)),
        "global_top_quarter": build(global_order, float(costs.sum())),
    }


def compare_counts(counts, direct):
    delta = counts - direct
    events = (counts > 0).astype(float) - (direct > 0).astype(float)
    repetitions = len(counts)
    return {
        "mean_achievements": float(counts.mean()),
        "probability_any_achievement": float((counts > 0).mean()),
        "paired_yield_difference": float(delta.mean()),
        "paired_first_success_difference": float(events.mean()),
        "conditional_order_count_quantiles": np.quantile(counts, [0.025, 0.975]).tolist(),
        "conditional_order_difference_quantiles": np.quantile(delta, [0.025, 0.975]).tolist(),
        "paired_yield_mc_se": float(delta.std(ddof=1) / math.sqrt(repetitions)),
        "paired_first_success_mc_se": float(events.std(ddof=1) / math.sqrt(repetitions)),
    }


def summarize(plans, labels, budgets, metadata, ratio=1.0):
    counts = {policy: plan.counts(labels, budgets, ratio) for policy, plan in plans.items()}
    direct = counts["paired_batch_random_direct"]
    rows = []
    for policy, values in counts.items():
        for index, budget in enumerate(budgets):
            rows.append(
                {
                    **metadata,
                    "policy": policy,
                    "budget_sec": float(budget),
                    "relative_cost_multiplier_ratio": ratio,
                    **compare_counts(values[:, index], direct[:, index]),
                }
            )
    return rows


def replay(frame, costs, protocol, repetitions=None):
    spec = protocol["budget_replay"]
    repetitions = repetitions or spec["randomizations"]
    order_lookup = {identifier: index for index, identifier in enumerate(protocol["streaming_batch_order"])}
    observed, maps = [], []
    for model in protocol["models"]:
        judge = model["id"]
        jobs = sorted(
            [row for row in costs["judgments"] if row["model_id"] == judge],
            key=lambda row: order_lookup[row["block_id"]],
        )
        for window, all_candidates in frame.groupby("window", sort=True):
            # Generation failures have no executable source. They remain in the
            # full 192-proposal funnel and common construction cost, not the ready pool.
            data = (
                all_candidates.loc[all_candidates.assembly_status == "completed"]
                .sort_values("id", kind="mergesort")
                .reset_index(drop=True)
            )
            data = data.assign(score=data[f"{judge}_joint"])
            total = float(data.wall_sec.sum())
            if not len(data) or total <= 0:
                continue
            normalized = np.asarray(spec["normalized_budgets"], dtype=float)
            for timing in ("wall_sec", "successful_wall_sec"):
                cost_ratio = sum(row[timing] for row in jobs) / total
                for shuffle in (False, True):
                    plans = schedules(
                        data,
                        jobs,
                        timing,
                        repetitions,
                        spec["seed"],
                        shuffle,
                        protocol["analysis"]["selection_fraction"],
                    )
                    metadata = {
                        "judge": judge,
                        "window": window,
                        "timing": timing,
                        "block_order": "permuted" if shuffle else "frozen",
                        "direct_pool_sec": total,
                        "ready_pool_n": len(data),
                        "mean_scoring_to_evaluation_cost_ratio": cost_ratio,
                    }
                    for endpoint in ("achieved", "active_achieved"):
                        labels = data[endpoint].to_numpy(dtype=float)
                        for budget_kind, budgets in (
                            ("absolute", spec["absolute_budgets_sec"]),
                            ("normalized", normalized * total),
                        ):
                            rows = summarize(
                                plans, labels, budgets, {**metadata, "endpoint": endpoint, "budget_kind": budget_kind}
                            )
                            for row in rows:
                                row["normalized_budget"] = row["budget_sec"] / total
                            observed.extend(rows)
                        if not shuffle:
                            continue
                        policies = {
                            name: plans[name]
                            for name in ("paired_batch_random_direct", "streaming_top_quarter", "global_top_quarter")
                        }
                        for ratio in spec["cost_ratios"]:
                            rows = summarize(
                                policies,
                                labels,
                                normalized * total,
                                {**metadata, "endpoint": endpoint, "budget_kind": "counterfactual_normalized"},
                                ratio,
                            )
                            for row in rows:
                                row["normalized_budget"] = row["budget_sec"] / total
                                row["actual_mean_scoring_to_evaluation_cost_ratio"] = ratio * cost_ratio
                            maps.extend(rows)
    return {
        "randomizations": repetitions,
        "seed": spec["seed"],
        "observed": observed,
        "relative_cost_budget_map": maps,
        "budget_boundary": "ready assembled pool; serial charged scoring and evaluation process time; generation and resource waiting reported separately",
        "generation_failure_rule": "no executable source and no evaluation reward; retained in full requested-cohort funnel and shared generation cost",
        "invalid_program_rule": "invalid assembled candidates remain available to ranking and incur observed evaluation costs with zero delivered achievement; no fabricated economic return",
        "uncertainty_note": "order/tie randomization conditional on the observed candidate pool; quantiles are not population confidence intervals",
        "cost_scaling_identity": "lambda_a*A+lambda_e*E <= beta*lambda_e*T_D iff (lambda_a/lambda_e)*A+E <= beta*T_D for lambda_e>0",
        "successful_call_note": "conditional retry-free scenario using observed successful process times; does not estimate a stable failure rate",
    }
