"""Independent boundary checks for exploratory paper scheduling analyses."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from tools.paper_q2_study.revision_analysis import paired_judge_interval
from tools.paper_q2_study.revision_replay import Schedule, paired_summary, schedules


def pool():
    data = pd.DataFrame(
        {
            "id": [f"c{i}" for i in range(8)],
            "duration": [1.0] * 8,
            "score": [4, 3, 2, 1, 4, 3, 2, 1],
            "reward": [1, 0, 0, 0, 1, 0, 0, 0],
        }
    )
    jobs = [
        {"candidate_ids": [f"c{i}" for i in range(4)], "wall_sec": 100.0},
        {"candidate_ids": [f"c{i}" for i in range(4, 8)], "wall_sec": 1.0},
    ]
    return data, jobs


def test_whole_batch_permutation_keeps_failed_cost_with_its_candidate():
    data, jobs = pool()
    data.loc[data.id == "c4", "reward"] = 10
    plan = schedules(data, jobs, "wall_sec", 500, 42, True)["streaming_top_quarter"]
    for durations, scoring, rewards in zip(plan.evaluation, plan.scoring, plan.rewards, strict=True):
        assert durations.tolist() == [1, 2]
        assert scoring[-1] == 101
        assert scoring[0] == (100 if rewards[0] == 1 else 1)
    assert set(plan.counts(2)) == {0, 10}


def test_direct_exhaustion_bounds_any_subset_and_timing_is_inclusive():
    data, jobs = pool()
    plans = schedules(data, jobs, "wall_sec", 200, 73, True)
    assert np.all(plans["batch_random_direct"].counts(8) == 2)
    assert np.all(plans["streaming_top_quarter"].counts(102) == 1)
    assert np.all(plans["streaming_top_quarter"].counts(103) == 2)
    assert np.all(plans["global_top_quarter"].counts(100) == 0)


def test_paired_control_is_identical_for_each_cost_scenario():
    data, jobs = pool()
    plans = schedules(data, jobs, "wall_sec", 200, 43, True)
    rows = paired_summary(plans, [2, 4, 8], {})
    for row in rows:
        if row["policy"] == "batch_random_direct":
            assert row["paired_yield_difference"] == 0
            assert row["paired_first_success_difference"] == 0
            assert row["paired_yield_randomization_interval"] == [0, 0]


def test_duplicate_or_missing_batch_member_fails_closed():
    data, jobs = pool()
    jobs[1]["candidate_ids"][0] = "c0"
    with pytest.raises(ValueError, match="partition"):
        schedules(data, jobs, "wall_sec", 10, 1, False)


def test_evaluation_and_score_multipliers_have_distinct_boundaries():
    plan = Schedule(np.array([[3.0, 8.0]]), np.array([[10.0, 20.0]]), np.array([[1, 2]]))
    assert plan.counts(26, 2, 2).tolist() == [1]
    assert plan.counts(56, 2, 2).tolist() == [3]
    assert plan.counts(8, 1, 0).tolist() == [3]


def test_paired_judge_interval_is_zero_for_identical_judges():
    frame = pd.DataFrame(
        [
            {
                "window": window,
                "family_id": str(family),
                "achieved": family % 2 == 0,
                "valid": True,
                "original_astra_joint": family / 16,
                "original_sol_joint": family / 16,
            }
            for window in ("a", "b")
            for family in range(16)
        ]
    )
    result = paired_judge_interval(frame, 200, 42)
    assert result["astra_minus_sol_lift"] == 0
    assert result["paired_family_percentile_interval"] == [0, 0]
