"""Deterministic paired statistics for the paper Codex experiment."""
from __future__ import annotations

import math
import random
import statistics
from collections import Counter
from typing import Any


def wilson_interval(successes: int, total: int, confidence: float) -> list[float]:
    if total < 1:
        return [math.nan, math.nan]
    z = statistics.NormalDist().inv_cdf(0.5 + confidence / 2)
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return [max(0.0, center - half), min(1.0, center + half)]


def percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def bootstrap_interval(values: list[float], confidence: float) -> list[float]:
    alpha = (1 - confidence) / 2
    return [percentile(values, alpha), percentile(values, 1 - alpha)]


def exact_mcnemar(minimal_only: int, controlled_only: int) -> float:
    discordant = minimal_only + controlled_only
    if discordant == 0:
        return 1.0
    tail = min(minimal_only, controlled_only)
    probability = sum(math.comb(discordant, index) for index in range(tail + 1)) / (2**discordant)
    return min(1.0, 2 * probability)


def holm_adjust(p_values: dict[str, float]) -> dict[str, float]:
    ordered = sorted(p_values.items(), key=lambda item: (item[1], item[0]))
    adjusted: dict[str, float] = {}
    running = 0.0
    total = len(ordered)
    for index, (name, value) in enumerate(ordered):
        running = max(running, min(1.0, (total - index) * value))
        adjusted[name] = running
    return adjusted


def cluster_draws(task_ids: list[str], count: int, seed: int) -> list[list[str]]:
    generator = random.Random(seed)
    return [[task_ids[generator.randrange(len(task_ids))] for _ in task_ids] for _ in range(count)]


def _paired_rows(
    rows: list[dict[str, Any]], conditions: tuple[str, ...]
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    if len(conditions) != 2:
        raise ValueError("paired analysis requires exactly two conditions")
    indexed = {
        (row["cell"].task_id, row["cell"].replicate, row["cell"].condition): row
        for row in rows
    }
    keys = sorted({(row["cell"].task_id, row["cell"].replicate) for row in rows})
    return [(indexed[(*key, conditions[0])], indexed[(*key, conditions[1])]) for key in keys]


def binary_metrics(
    *,
    endpoint: str,
    rows: list[dict[str, Any]],
    conditions: tuple[str, ...],
    confidence: float,
    draws: list[list[str]],
    replicates: int,
) -> dict[str, Any]:
    per_task: dict[str, dict[str, list[int]]] = {}
    for row in rows:
        cell = row["cell"]
        value = int(bool(row["result"]["evaluation"][endpoint]))
        per_task.setdefault(cell.task_id, {}).setdefault(cell.condition, []).append(value)
    by_condition: dict[str, Any] = {}
    bootstrap_rates = {condition: [] for condition in conditions}
    bootstrap_differences: list[float] = []
    for sampled in draws:
        rates = {
            condition: sum(sum(per_task[task_id][condition]) for task_id in sampled)
            / (len(sampled) * replicates)
            for condition in conditions
        }
        for condition in conditions:
            bootstrap_rates[condition].append(rates[condition])
        bootstrap_differences.append(rates[conditions[1]] - rates[conditions[0]])
    for condition in conditions:
        values = [
            int(bool(row["result"]["evaluation"][endpoint]))
            for row in rows
            if row["cell"].condition == condition
        ]
        successes = sum(values)
        by_condition[condition] = {
            "successes": successes,
            "runs": len(values),
            "rate": successes / len(values),
            "wilson_95_ci_run_level_descriptive": wilson_interval(successes, len(values), confidence),
            "task_cluster_bootstrap_95_ci": bootstrap_interval(bootstrap_rates[condition], confidence),
        }
    pairs = _paired_rows(rows, conditions)
    both_pass = both_fail = minimal_only = controlled_only = 0
    for first, second in pairs:
        first_pass = bool(first["result"]["evaluation"][endpoint])
        second_pass = bool(second["result"]["evaluation"][endpoint])
        both_pass += int(first_pass and second_pass)
        both_fail += int(not first_pass and not second_pass)
        minimal_only += int(first_pass and not second_pass)
        controlled_only += int(not first_pass and second_pass)
    majority_threshold = replicates // 2 + 1
    task_minimal_only = task_controlled_only = task_both_pass = task_both_fail = 0
    for values in per_task.values():
        first_pass = sum(values[conditions[0]]) >= majority_threshold
        second_pass = sum(values[conditions[1]]) >= majority_threshold
        task_both_pass += int(first_pass and second_pass)
        task_both_fail += int(not first_pass and not second_pass)
        task_minimal_only += int(first_pass and not second_pass)
        task_controlled_only += int(not first_pass and second_pass)
    return {
        "by_condition": by_condition,
        "paired_rate_difference_controlled_minus_minimal": (
            by_condition[conditions[1]]["rate"] - by_condition[conditions[0]]["rate"]
        ),
        "paired_task_cluster_bootstrap_95_ci": bootstrap_interval(bootstrap_differences, confidence),
        "run_pair_table": {
            "pair_count": len(pairs),
            "both_pass": both_pass,
            "both_fail": both_fail,
            "minimal_only": minimal_only,
            "controlled_only": controlled_only,
        },
        "exact_mcnemar_run_pair_two_sided_p": exact_mcnemar(minimal_only, controlled_only),
        "exploratory_task_majority_mcnemar": {
            "majority_threshold": majority_threshold,
            "task_count": len(per_task),
            "both_pass": task_both_pass,
            "both_fail": task_both_fail,
            "minimal_only": task_minimal_only,
            "controlled_only": task_controlled_only,
            "exact_two_sided_p": exact_mcnemar(task_minimal_only, task_controlled_only),
        },
    }


def latency_metrics(
    *,
    rows: list[dict[str, Any]],
    conditions: tuple[str, ...],
    confidence: float,
    draws: list[list[str]],
    replicates: int,
) -> dict[str, Any]:
    per_task: dict[str, dict[str, list[float]]] = {}
    for row in rows:
        cell = row["cell"]
        per_task.setdefault(cell.task_id, {}).setdefault(cell.condition, []).append(
            float(row["result"]["elapsed_sec"])
        )
    by_condition: dict[str, Any] = {}
    bootstrap = {condition: [] for condition in conditions}
    differences: list[float] = []
    for sampled in draws:
        means = {
            condition: sum(sum(per_task[task_id][condition]) for task_id in sampled)
            / (len(sampled) * replicates)
            for condition in conditions
        }
        for condition in conditions:
            bootstrap[condition].append(means[condition])
        differences.append(means[conditions[1]] - means[conditions[0]])
    for condition in conditions:
        values = sorted(
            float(row["result"]["elapsed_sec"])
            for row in rows
            if row["cell"].condition == condition
        )
        by_condition[condition] = {
            "runs": len(values),
            "mean_sec": statistics.fmean(values),
            "median_sec": statistics.median(values),
            "sample_std_sec": statistics.stdev(values) if len(values) > 1 else 0.0,
            "p95_sec": percentile(values, 0.95),
            "task_cluster_bootstrap_mean_95_ci_sec": bootstrap_interval(
                bootstrap[condition], confidence
            ),
        }
    difference = by_condition[conditions[1]]["mean_sec"] - by_condition[conditions[0]]["mean_sec"]
    return {
        "by_condition": by_condition,
        "paired_mean_difference_controlled_minus_minimal_sec": difference,
        "paired_task_cluster_bootstrap_95_ci_sec": bootstrap_interval(differences, confidence),
    }


def issue_metrics(rows: list[dict[str, Any]], conditions: tuple[str, ...]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for condition in conditions:
        selected = [row for row in rows if row["cell"].condition == condition]
        occurrences: Counter[str] = Counter()
        affected: Counter[str] = Counter()
        for row in selected:
            codes = [
                str(code)
                for code in row["result"]["evaluation"].get("issue_codes", [])
                if str(code)
            ]
            occurrences.update(codes)
            affected.update(set(codes))
        output[condition] = {
            "runs": len(selected),
            "error_issue_count": sum(
                int(row["result"]["evaluation"].get("error_issue_count", 0)) for row in selected
            ),
            "warning_issue_count": sum(
                int(row["result"]["evaluation"].get("warning_issue_count", 0)) for row in selected
            ),
            "codes": [
                {
                    "code": code,
                    "occurrence_count": occurrences[code],
                    "affected_run_count": affected[code],
                    "affected_run_rate": affected[code] / len(selected),
                }
                for code in sorted(occurrences, key=str.casefold)
            ],
        }
    return output
