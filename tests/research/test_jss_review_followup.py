"""Review-archive checks for the real deadline and the bounded replay calculation."""

import numpy as np
import pandas as pd
import pytest

from tools.paper_q2_study.replication_replay import schedules
from tools.paper_q2_study.review_statistics import paired_paths, wall_results


def test_bounded_draws_match_frozen_scheduler_with_ties_and_incomplete_blocks():
    data = pd.DataFrame(
        {"id": list("abcdef"), "score": [0.5, 0.5, 0.4, 0.3, 0.8, 0.8], "wall_sec": [2.0, 3.0, 1.0, 5.0, 6.0, 4.0]}
    )
    jobs = [{"candidate_ids": list("bacd"), "wall_sec": 9.0}, {"candidate_ids": list("fe"), "wall_sec": 6.0}]
    labels = np.array([1, 0, 0, 1, 1, 0])
    budgets = [5.0, 10.0, 18.0, 38.0]
    expected = schedules(data, jobs, "wall_sec", 273, 1234, True)
    batches = list(paired_paths(data, jobs, 273, 1234))
    for policy in batches[0]:
        for ratio in (0.0, 0.5, 1.0):
            actual = np.vstack([batch[policy].counts(labels, budgets, ratio) for batch in batches])
            np.testing.assert_array_equal(actual, expected[policy].counts(labels, budgets, ratio))


def test_deadline_credits_valid_completion_at_boundary_and_censors_later_success():
    run = {
        "window": "w",
        "seed": 1,
        "policy": "overlap",
        "deadline": 120,
        "policy_setup_s": 0.01,
        "start_available_mib": 2048,
        "account_gate_wait_s": 3.0,
        "promoted_evaluations_started": 1,
        "events": [
            {"kind": "evaluation", "id": "a", "start": 3, "end": 60, "valid": True, "qualified": False},
            {"kind": "judgment", "start": 10, "end": 50, "valid": True, "promoted": "b"},
            {"kind": "evaluation", "id": "b", "start": 60, "end": 120, "valid": True, "qualified": True},
            {"kind": "evaluation", "id": "c", "start": 120, "end": 120.1, "valid": True, "qualified": True},
        ],
    }
    row = wall_results([run])[0]
    assert (row["completed"], row["qualified"], row["first_success_s"]) == (2, 1, 120)
    assert row["overlap_s"] == pytest.approx(40.0)
    assert row["promoted_evaluations_completed"] == 1
    run["events"][2]["end"] = 120.01
    assert wall_results([run])[0]["first_success_s"] is None
