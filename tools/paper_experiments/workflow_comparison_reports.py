from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from typing import Any

from .common import wilson_interval


def arm_summary(sessions: Sequence[Mapping[str, Any]], arm: str) -> dict[str, Any]:
    selected = [item for item in sessions if item.get("arm") == arm]
    successes = [item for item in selected if bool(item.get("success"))]
    pass_count = len(successes)
    total_candidates = sum(int(item.get("iterations_used", 0)) for item in selected)
    valid_candidates = sum(int(item.get("valid_candidate_count", 0)) for item in selected)
    first_passages = [
        int(item["first_passage_iteration"])
        for item in successes
        if item.get("first_passage_iteration") is not None
    ]
    return {
        "arm": arm,
        "session_count": len(selected),
        "pass_count": pass_count,
        "within_budget_pass_rate": pass_count / len(selected) if selected else 0.0,
        "pass_rate_wilson_95": list(wilson_interval(pass_count, len(selected))),
        "one_shot_pass_count": sum(
            bool(item.get("first_attempt_success")) for item in selected
        ),
        "median_first_passage_iteration_successes": (
            statistics.median(first_passages) if first_passages else None
        ),
        "median_session_wall_sec": (
            statistics.median(float(item.get("wall_sec", 0.0)) for item in selected)
            if selected
            else None
        ),
        "candidate_count": total_candidates,
        "valid_candidate_count": valid_candidates,
        "valid_candidate_rate": (
            valid_candidates / total_candidates if total_candidates else 0.0
        ),
        "invalid_candidate_count": total_candidates - valid_candidates,
        "total_input_tokens": sum(int(item.get("total_input_tokens", 0)) for item in selected),
        "total_output_tokens": sum(int(item.get("total_output_tokens", 0)) for item in selected),
    }

def paired_outcomes(sessions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    keyed = {
        (str(item["task_id"]), int(item["repetition"]), str(item["arm"])): item
        for item in sessions
    }
    pairs: list[dict[str, Any]] = []
    task_reps = sorted(
        {(key[0], key[1]) for key in keyed},
        key=lambda item: (item[0].casefold(), item[1]),
    )
    for task_id, repetition in task_reps:
        left = keyed.get((task_id, repetition, "jshs"))
        right = keyed.get((task_id, repetition, "direct"))
        if left is None or right is None:
            continue
        pairs.append(
            {
                "task_id": task_id,
                "repetition": repetition,
                "jshs_success": bool(left.get("success")),
                "direct_success": bool(right.get("success")),
                "jshs_first_passage_iteration": left.get("first_passage_iteration"),
                "direct_first_passage_iteration": right.get("first_passage_iteration"),
                "jshs_wall_sec": left.get("wall_sec"),
                "direct_wall_sec": right.get("wall_sec"),
            }
        )
    return {
        "pair_count": len(pairs),
        "jshs_only_pass": sum(
            item["jshs_success"] and not item["direct_success"] for item in pairs
        ),
        "direct_only_pass": sum(
            item["direct_success"] and not item["jshs_success"] for item in pairs
        ),
        "both_pass": sum(
            item["jshs_success"] and item["direct_success"] for item in pairs
        ),
        "neither_pass": sum(
            not item["jshs_success"] and not item["direct_success"] for item in pairs
        ),
        "pairs": pairs,
    }
