"""Small dependency-light statistical primitives for the frozen analysis plan."""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Callable

import numpy as np


class StatisticsError(ValueError):
    """Raised when paired observations cannot support a planned test."""


def _binary(value: Any) -> bool:
    if not isinstance(value, (bool, np.bool_)):
        raise StatisticsError("paired binary observations must be boolean")
    return bool(value)


def mcnemar_exact(left: Sequence[bool], right: Sequence[bool]) -> dict[str, float | int]:
    if len(left) != len(right) or len(left) == 0:
        raise StatisticsError("McNemar inputs must have equal non-zero length")
    b = sum(int(_binary(a) and not _binary(c)) for a, c in zip(left, right, strict=True))
    c = sum(int(not _binary(a) and _binary(c)) for a, c in zip(left, right, strict=True))
    discordant = b + c
    if discordant == 0:
        p_value = 1.0
    else:
        lower = min(b, c)
        tail = sum(math.comb(discordant, index) for index in range(lower + 1)) / (2.0**discordant)
        p_value = min(1.0, 2.0 * tail)
    left_rate = sum(_binary(value) for value in left) / len(left)
    right_rate = sum(_binary(value) for value in right) / len(right)
    return {
        "n": len(left),
        "left_successes": sum(_binary(value) for value in left),
        "right_successes": sum(_binary(value) for value in right),
        "discordant_left_only": b,
        "discordant_right_only": c,
        "risk_difference": right_rate - left_rate,
        "p_value": p_value,
    }


def paired_bootstrap(
    left: Sequence[float],
    right: Sequence[float],
    *,
    seed: int,
    repetitions: int = 2000,
    statistic: Callable[[np.ndarray], float] | None = None,
) -> dict[str, float | int]:
    if len(left) != len(right) or len(left) == 0:
        raise StatisticsError("paired bootstrap inputs must have equal non-zero length")
    if repetitions < 100:
        raise StatisticsError("paired bootstrap repetitions must be at least 100")
    left_values = np.asarray(left, dtype=float)
    right_values = np.asarray(right, dtype=float)
    if not np.isfinite(left_values).all() or not np.isfinite(right_values).all():
        raise StatisticsError("paired bootstrap inputs must be finite")
    difference = right_values - left_values
    fn = statistic or np.mean
    observed = float(fn(difference))
    rng = np.random.default_rng(int(seed))
    samples = np.empty(repetitions, dtype=float)
    for index in range(repetitions):
        samples[index] = float(fn(difference[rng.integers(0, len(difference), len(difference))]))
    low, high = np.quantile(samples, [0.025, 0.975])
    return {
        "n": len(difference),
        "repetitions": repetitions,
        "estimate": observed,
        "ci_low": float(low),
        "ci_high": float(high),
    }


def holm_adjust(p_values: Mapping[str, float]) -> dict[str, float]:
    cleaned: dict[str, float] = {}
    for key, raw in p_values.items():
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise StatisticsError(f"p-value is not numeric: {key}") from exc
        if not 0.0 <= value <= 1.0:
            raise StatisticsError(f"p-value must be between 0 and 1: {key}")
        cleaned[str(key)] = value
    ordered = sorted(cleaned.items(), key=lambda item: (item[1], item[0].casefold()))
    adjusted: dict[str, float] = {}
    running = 0.0
    total = len(ordered)
    for index, (key, value) in enumerate(ordered):
        running = max(running, min(1.0, (total - index) * value))
        adjusted[key] = running
    return adjusted


def bonferroni_adjust(p_values: Mapping[str, float]) -> dict[str, float]:
    cleaned = {
        str(key): float(value)
        for key, value in p_values.items()
    }
    if any(not 0.0 <= value <= 1.0 for value in cleaned.values()):
        raise StatisticsError("p-values must be between 0 and 1")
    multiplier = len(cleaned)
    return {key: min(1.0, value * multiplier) for key, value in cleaned.items()}


def benjamini_hochberg_adjust(p_values: Mapping[str, float]) -> dict[str, float]:
    cleaned = {
        str(key): float(value)
        for key, value in p_values.items()
    }
    if any(not 0.0 <= value <= 1.0 for value in cleaned.values()):
        raise StatisticsError("p-values must be between 0 and 1")
    ordered = sorted(cleaned.items(), key=lambda item: (item[1], item[0].casefold()))
    adjusted: dict[str, float] = {}
    running = 1.0
    total = len(ordered)
    for index in range(total - 1, -1, -1):
        key, value = ordered[index]
        rank = index + 1
        running = min(running, value * total / rank)
        adjusted[key] = min(1.0, running)
    return adjusted


def summarize_paired_budget_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    left_condition: str,
    right_condition: str,
    budget: int,
) -> dict[str, Any]:
    selected = [
        item
        for item in rows
        if str(item.get("condition") or "") in {left_condition, right_condition}
        and int(item.get("budget")) == int(budget)
    ]
    keyed: dict[tuple[str, str], dict[str, bool]] = {}
    for item in selected:
        key = (str(item.get("objective_id") or ""), str(item.get("replicate") or ""))
        condition = str(item.get("condition") or "")
        keyed.setdefault(key, {})[condition] = _binary(item.get("success"))
    pairs = [pair for pair in keyed.values() if left_condition in pair and right_condition in pair]
    if not pairs:
        raise StatisticsError("no complete paired budget rows")
    test = mcnemar_exact(
        [pair[left_condition] for pair in pairs],
        [pair[right_condition] for pair in pairs],
    )
    return {
        "left_condition": left_condition,
        "right_condition": right_condition,
        "budget": int(budget),
        "pair_count": len(pairs),
        "mcnemar": test,
    }


def paired_gap_bootstrap(
    rows: Sequence[Mapping[str, Any]],
    *,
    left_condition: str,
    right_condition: str,
    budget: int,
    seed: int,
    repetitions: int = 2000,
) -> dict[str, Any]:
    keyed: dict[tuple[str, str], dict[str, float]] = {}
    for item in rows:
        if str(item.get("condition") or "") not in {left_condition, right_condition}:
            continue
        if int(item.get("budget")) != int(budget):
            continue
        raw_gap = item.get("best_gap")
        if raw_gap is None:
            continue
        try:
            gap = float(raw_gap)
        except (TypeError, ValueError) as exc:
            raise StatisticsError("best_gap must be numeric or null") from exc
        if not math.isfinite(gap):
            continue
        key = (str(item.get("objective_id") or ""), str(item.get("replicate") or ""))
        keyed.setdefault(key, {})[str(item.get("condition") or "")] = gap
    pairs = [pair for pair in keyed.values() if left_condition in pair and right_condition in pair]
    if not pairs:
        raise StatisticsError("no complete finite paired gap rows")
    return paired_bootstrap(
        [pair[left_condition] for pair in pairs],
        [pair[right_condition] for pair in pairs],
        seed=seed,
        repetitions=repetitions,
    )


__all__ = [
    "StatisticsError",
    "benjamini_hochberg_adjust",
    "bonferroni_adjust",
    "holm_adjust",
    "mcnemar_exact",
    "paired_bootstrap",
    "paired_gap_bootstrap",
    "summarize_paired_budget_rows",
]
