"""Check bounded reviewer diagnostics against enumerated choices and timing arithmetic."""

from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd
import pytest

from tools.paper_q2_study.presubmission_analysis import (
    selection_diagnostics,
    selection_metrics,
    stationary_threshold,
    timing_parts,
    top_weights,
)


def frame_from_blocks(blocks, *, complement_second=False):
    rows = []
    for window in ("w1", "w2"):
        for block_index, (scores, labels) in enumerate(blocks):
            for index, (score, label) in enumerate(zip(scores, labels, strict=True)):
                rows.append(
                    {
                        "id": f"b{block_index}c{index}",
                        "block_id": f"b{block_index}",
                        "window": window,
                        "assembly_status": "completed",
                        "valid": True,
                        "achieved": 1 - label if window == "w2" and complement_second else label,
                        "astra_joint": score,
                        "sol_joint": score,
                    }
                )
    return pd.DataFrame(rows)


def row(result, selection, window="w1", judge="astra"):
    return next(
        x for x in result["rows"] if x["selection"] == selection and x["window"] == window and x["judge"] == judge
    )


def test_global_tie_weights_equal_enumerated_retained_sets():
    # Candidate 0 is always retained; choose two of the three boundary ties.
    weights = top_weights([4, 3, 3, 3, 1], 3)
    enumerated = np.zeros(5)
    choices = list(combinations([1, 2, 3], 2))
    for tied in choices:
        enumerated[[0, *tied]] += 1 / len(choices)
    np.testing.assert_allclose(weights, enumerated)
    assert weights.sum() == pytest.approx(3)


def test_global_enrichment_can_exist_without_any_within_block_information():
    frame = frame_from_blocks([([9, 8, 7, 6], [1, 1, 1, 1]), ([5, 4, 3, 2], [0, 0, 0, 0])])
    result = selection_diagnostics(frame, repetitions=100)
    assert row(result, "global_quarter")["expected_precision"] == 1
    assert row(result, "one_best_per_block")["expected_precision"] == 0.5
    assert row(result, "one_random_per_block")["expected_precision"] == 0.5
    assert result["within_block_gain"][0]["paired_block_percentile_95_interval"] == [0, 0]


def test_random_block_comparator_respects_unequal_block_sizes():
    frame = frame_from_blocks([([2, 1], [1, 0]), ([4, 3, 2, 1], [1, 0, 0, 0])])
    result = selection_diagnostics(frame, repetitions=100)
    random = row(result, "one_random_per_block")
    assert random["selected_n"] == 2
    assert random["expected_selected_qualified"] == 0.75
    assert random["expected_precision"] == 0.375
    assert random["expected_recall"] == 0.375
    assert random["expected_precision"] != 2 / 6
    assert row(result, "one_best_per_block")["expected_precision"] == 1


def test_all_tied_scores_match_constraint_matched_random_selection():
    frame = frame_from_blocks([([1, 1], [1, 0]), ([1, 1, 1, 1], [1, 0, 1, 0])])
    result = selection_diagnostics(frame, repetitions=100)
    top = row(result, "one_best_per_block")
    random = row(result, "one_random_per_block")
    for name in ("expected_precision", "expected_recall", "expected_selected_qualified"):
        assert top[name] == random[name]


def test_matched_cardinality_global_selection_uses_the_exact_integer_count():
    frame = frame_from_blocks([([2, 1], [1, 0]), ([6, 5, 4, 3], [1, 1, 0, 0]), ([9, 8, 7, 6], [1, 1, 0, 0])])
    result = selection_diagnostics(frame, repetitions=100)
    assert row(result, "global_equal_to_blocks")["selected_n"] == 3
    assert row(result, "one_best_per_block")["selected_n"] == 3


def test_bootstrap_retains_the_same_blocks_across_both_scenarios():
    frame = frame_from_blocks([([4, 3, 2, 1], [1, 0, 0, 0]), ([4, 3, 2, 1], [0, 0, 0, 1])], complement_second=True)
    result = selection_diagnostics(frame, repetitions=1000)
    for estimate in result["within_block_gain"]:
        assert estimate["mean_precision_gain_over_block_random"] == 0
        assert estimate["paired_block_percentile_95_interval"] == [0, 0]


def test_no_positive_pool_keeps_recall_undefined():
    result = selection_metrics([0, 0, 0], top_weights([3, 2, 1], 1))
    assert result["expected_precision"] == 0
    assert result["expected_recall"] is None


def test_duplicate_ids_and_invalid_assembled_programs_are_not_silently_filtered():
    frame = frame_from_blocks([([2, 1], [1, 0]), ([2, 1], [0, 1])])
    duplicate = pd.concat([frame, frame.iloc[:1]])
    with pytest.raises(ValueError, match="duplicate"):
        selection_diagnostics(duplicate, repetitions=10)
    frame.loc[0, "valid"] = False
    with pytest.raises(ValueError, match="fully valid"):
        selection_diagnostics(frame, repetitions=10)


def test_recorded_interval_components_close_to_whole_process_time():
    parts = timing_parts(12, 11.5, 1, 8.5, 2, 6)
    assert parts == {
        "server_initialization_sec": 1,
        "thread_setup_sec": 2,
        "recorded_turn_elapsed_sec": 6,
        "other_measured_call_sec": 0.5,
        "other_worker_and_cleanup_sec": 2,
        "interpreter_finalization_and_poll_sec": 0.5,
    }
    assert sum(parts.values()) == 12


@pytest.mark.parametrize("values", [(8, 9, 1, 7, 1, 6), (12, 11, 1, 8, 4, 5), (12, 11, 1, float("nan"), 1, 6)])
def test_missing_or_overlapping_time_intervals_fail_closed(values):
    with pytest.raises(ValueError):
        timing_parts(*values)


def test_stationary_crossover_uses_unrounded_probabilities():
    result = stationary_threshold(0.1, 0.3, 8, 0.25)
    assert result["kind"] == "finite"
    assert result["ratio_bound"] == pytest.approx(0.5)
    assert result["seconds"] == pytest.approx(16)


@pytest.mark.parametrize(
    "p,q,kind",
    [
        (0, 0, "no_positive_examples"),
        (0.2, 0.2, "no_finite_positive_crossover"),
        (0.2, 0.1, "no_finite_positive_crossover"),
    ],
)
def test_nonfinite_crossover_cases_are_retained(p, q, kind):
    result = stationary_threshold(p, q, 8, 0.25)
    assert result["kind"] == kind
    assert result["seconds"] is None
