"""Independent arithmetic and chronology checks for the prespecified replication."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from tools.paper_q2_study.analyze_replication import lock_analysis
from tools.paper_q2_study.common import content_hash, write_json_new
from tools.paper_q2_study.replication_collect import audit_outcome_identity, financial_fields, model_call_records
from tools.paper_q2_study.replication_model_calls import measured_call
from tools.paper_q2_study.replication_replay import schedules
from tools.paper_q2_study.replication_statistics import (
    calibration_bins,
    paired_block_bootstrap,
    screening_estimate,
    selection_estimate,
)


def paired_frame():
    return pd.DataFrame(
        [
            {
                "id": f"c{index}",
                "window": window,
                "block_id": f"block_{index // 4}",
                "family_id": f"family_{index // 4}",
                "generator_id": ("astra", "sol")[index % 2],
                "valid": True,
                "achieved": index % 4 == 0,
                "active_achieved": index == 0,
                "astra_joint": float(8 - index) / 8,
                "sol_joint": float(8 - index) / 8,
            }
            for window in ("first", "second")
            for index in range(8)
        ]
    )


def schedule_fixture():
    data = pd.DataFrame(
        {"id": list("abcdefg"), "score": [1, 0.7, 0.2, 0.1, 0.3, 0.9, 0.5], "wall_sec": [2, 3, 5, 7, 11, 13, 17]}
    )
    jobs = [
        {"candidate_ids": list("abcd"), "wall_sec": 19.0, "successful_wall_sec": 4.0},
        {"candidate_ids": list("efg"), "wall_sec": 23.0, "successful_wall_sec": 23.0},
        {"candidate_ids": [], "wall_sec": 0.0, "successful_wall_sec": 0.0},
    ]
    return data, jobs


def test_fractional_ties_have_no_artificial_screening_lift():
    result = selection_estimate(np.ones(7), [1, 0, 0, 1, 0, 0, 0])
    assert result["selected_n"] == 2
    assert result["precision"] == pytest.approx(2 / 7)
    assert result["lift"] == pytest.approx(0)
    assert result["recall"] == pytest.approx(2 / 7)


def test_top_quarter_hand_calculation():
    result = selection_estimate([1, 0.8, 0.2, 0], [1, 0, 0, 0])
    assert result["base_rate"] == 0.25
    assert result["precision"] == 1
    assert result["lift"] == 0.75


def test_invalid_program_is_excluded_only_from_conditional_accuracy():
    frame = paired_frame()
    frame.loc[frame.id == "c0", "valid"] = False
    frame.loc[frame.id == "c0", "astra_joint"] = np.nan
    point = screening_estimate(frame, "astra", "achieved")
    assert all(row["valid_n"] == 7 for row in point["windows"])
    assert all(row["success_n"] == 1 for row in point["windows"])


def test_paired_identical_judges_have_exact_zero_difference():
    result = paired_block_bootstrap(paired_frame(), "block_id", 200, 101)
    for row in result["paired_astra_minus_sol"]:
        assert row["percentile_95_interval"] == [0, 0]
        assert row["undefined_draws"] == 0


def test_undefined_bootstrap_samples_are_reported_instead_of_removed_silently():
    frame = paired_frame()
    frame.loc[frame.block_id == "block_1", "valid"] = False
    result = paired_block_bootstrap(frame, "block_id", 200, 101)
    for row in result["screening"]:
        assert 0 < row["undefined_draws"] < 200
        assert row["defined_draws"] + row["undefined_draws"] == 200
        assert row["interval_conditioning"].startswith("defined draws")


def test_fixed_probability_bins_partition_boundaries_once():
    probabilities = np.array([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    bins = calibration_bins(probabilities, np.array([0, 0, 0, 1, 1, 1]))
    assert sum(row["n"] for row in bins) == 6
    assert bins[-1]["n"] == 2


def test_frozen_schedule_costs_match_manual_selected_candidates():
    data, jobs = schedule_fixture()
    plans = schedules(data, jobs, "wall_sec", 10, 3, False)
    streaming = plans["streaming_top_quarter"]
    actual = streaming.candidate_indices[0] < len(data)
    assert streaming.candidate_indices[0, actual].tolist() == [0, 5]
    assert (streaming.evaluation + streaming.scoring)[0, actual].tolist() == [21, 57]
    counts = streaming.counts([1, 0, 0, 0, 0, 1, 0], [20, 21, 56, 57])
    assert counts[0].tolist() == [0, 1, 1, 2]
    assert np.all(counts == counts[0])


def test_failure_cost_stays_with_its_batch_under_permutation():
    data, jobs = schedule_fixture()
    full = schedules(data, jobs, "wall_sec", 100, 41, True)["streaming_top_quarter"]
    successful = schedules(data, jobs, "successful_wall_sec", 100, 41, True)["streaming_top_quarter"]
    np.testing.assert_array_equal(full.candidate_indices, successful.candidate_indices)
    for row in range(100):
        charged = False
        for position, candidate in enumerate(full.candidate_indices[row]):
            if candidate == 0:
                charged = True
            expected = 15 if charged else 0
            assert full.scoring[row, position] - successful.scoring[row, position] == expected


def test_replay_matches_independent_scalar_clock():
    data, jobs = schedule_fixture()
    plans = schedules(data, jobs, "wall_sec", 50, 71, True)
    labels = np.array([1, 0, 1, 0, 1, 0, 0], dtype=float)
    budgets = [0, 2, 20, 57, 1000]
    for plan in plans.values():
        counts = plan.counts(labels, budgets, 0.5)
        for row in range(50):
            for col, budget in enumerate(budgets):
                total = sum(
                    labels[candidate]
                    for position, candidate in enumerate(plan.candidate_indices[row])
                    if candidate < len(data)
                    and plan.evaluation[row, position] + 0.5 * plan.scoring[row, position] <= budget
                )
                assert counts[row, col] == total


def test_relative_cost_ratio_is_invariant_to_common_time_scaling():
    data, jobs = schedule_fixture()
    labels = [1, 0, 0, 0, 0, 1, 0]
    original = schedules(data, jobs, "wall_sec", 30, 51, True)
    scaled = schedules(
        data.assign(wall_sec=data.wall_sec * 3),
        [{**job, "wall_sec": job["wall_sec"] * 6} for job in jobs],
        "wall_sec",
        30,
        51,
        True,
    )
    for key in original:
        np.testing.assert_array_equal(
            original[key].counts(labels, [20, 70, 150], ratio=2), scaled[key].counts(labels, [60, 210, 450])
        )


def test_all_direct_policies_exhaust_ready_pool_rewards():
    data, jobs = schedule_fixture()
    for name, plan in schedules(data, jobs, "wall_sec", 30, 3, True).items():
        if name.endswith("direct"):
            assert np.all(plan.counts([1, 0, 0, 0, 0, 1, 0], [1000]) == 2)


def test_invalid_ready_pool_candidate_can_still_be_selected_and_cost_time():
    data, jobs = schedule_fixture()
    # Highest-ranked a is invalid; it retains its score and two-second check cost.
    plan = schedules(data, jobs, "wall_sec", 10, 3, False)["streaming_top_quarter"]
    assert plan.counts([0, 0, 0, 0, 0, 1, 0], [21])[0, 0] == 0
    assert plan.evaluation[0, 0] == 2


def test_schedule_rejects_missing_candidates_in_partition():
    data, jobs = schedule_fixture()
    with pytest.raises(ValueError, match="partition"):
        schedules(data, jobs[:1], "wall_sec", 10, 3, False)


TARGET = {"cum_return_gte": 0, "max_drawdown_lte": 0.3, "actual_segment_win_rate_gte": 0.5}


def test_inactive_return_stays_missing_and_is_not_qualified():
    run = {
        "status": "completed",
        "objective": {"passed": False},
        "metrics": {
            "cum_return": None,
            "max_drawdown": None,
            "actual_segment_win_rate": 0,
            "actual_segment_trade_count": 0,
            "signal_stock_count": 0,
        },
    }
    result = financial_fields(run, TARGET)
    assert result["return"] is None
    assert result["valid"] and not result["achieved"]


def test_joint_label_and_active_threshold_are_independently_checked():
    run = {
        "status": "completed",
        "objective": {"passed": True},
        "metrics": {
            "cum_return": 0,
            "max_drawdown": 0.3,
            "actual_segment_win_rate": 0.5,
            "actual_segment_trade_count": 11,
        },
    }
    assert financial_fields(run, TARGET)["achieved"]
    assert not financial_fields(run, TARGET)["active_achieved"]
    run["metrics"]["actual_segment_trade_count"] = 12
    assert financial_fields(run, TARGET)["active_achieved"]
    run["metrics"]["cum_return"] = -0.000001
    with pytest.raises(ValueError, match="qualification"):
        financial_fields(run, TARGET)


def test_initial_analysis_lock_refuses_post_outcome_registration(tmp_path):
    protocol = {"analysis": {}}
    write_json_new(tmp_path / "formal/protocol.json", protocol)
    (tmp_path / "formal/protocol.sha256").write_text(content_hash(protocol))
    (tmp_path / "formal/outcomes").mkdir()
    with pytest.raises(ValueError, match="after outcomes"):
        lock_analysis(tmp_path)


def test_outcome_requires_both_analysis_and_score_locks_to_precede_it():
    protocol = {
        "semantic_contract_sha256": "s",
        "inputs": {"primary": {"price_sha256": "p"}},
        "code_sha256": {"tools/paper_q2_study/replication_outcome_worker.py": "worker"},
    }
    candidate = {"id": "c", "source_sha256": "source", "block_id": "block"}
    window = {"id": "w"}
    locks = {
        "judgments": "scores",
        "score_time": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "analysis_time": datetime(2026, 1, 3, tzinfo=timezone.utc),
    }
    run = {
        "candidate_id": "c",
        "candidate_source_sha256": "source",
        "protocol_sha256": content_hash(protocol),
        "semantic_contract_sha256": "s",
        "judgments_lock_sha256": "scores",
        "input_sha256": "p",
        "worker_source_sha256": "worker",
        "block_id": "block",
        "window": window,
        "started_at_utc": "2026-01-02T00:00:00+00:00",
        "status": "invalid_static",
    }
    with pytest.raises(ValueError, match="precedes"):
        audit_outcome_identity(run, candidate, window, protocol, locks, {"timed_out": False})


def test_interrupted_generation_consumes_one_retry_and_preserves_missing_cost(tmp_path, monkeypatch):
    import hashlib
    from types import SimpleNamespace

    model = {"id": "astra", "name": "test", "reasoning_effort": "medium"}
    job = {"id": "generate_astra_block_01", "model": model, "block_id": "block_01", "candidate_ids": ["r001"]}
    protocol = {"generation_jobs": [job], "scoring_jobs": []}
    packet = {
        "prompt": "fixed prompt",
        "protocol_sha256": content_hash(protocol),
        "role": "generation",
        "job_id": job["id"],
        "candidate_ids": job["candidate_ids"],
    }
    output = tmp_path / "formal/generation" / job["id"]
    write_json_new(
        output / "attempt_01/process/interruption_audit.json",
        {
            "protocol_sha256": content_hash(protocol),
            "job_id": packet["job_id"],
            "confirmed_no_owned_worker_at_audit": True,
            "wall_sec": None,
            "audit_at_utc": "2026-01-01T00:00:00+00:00",
        },
    )
    launches = []

    def fake_process(command, directory, timeout):
        launches.append(directory.parent.name)
        write_json_new(
            directory / "attempt.json",
            {
                "wall_sec": 7.5,
                "exit_code": 0,
                "timed_out": False,
                "started_at_utc": "2026-01-02T00:00:00+00:00",
                "finished_at_utc": "2026-01-02T00:00:07.5+00:00",
            },
        )
        write_json_new(
            directory.parent / "model/response/result.json",
            {
                "prompt_sha256": hashlib.sha256(packet["prompt"].encode()).hexdigest(),
                "protocol_sha256": content_hash(protocol),
                "tool_events": [],
                "status": "completed",
                "answer": {"candidates": []},
            },
        )

    monkeypatch.setattr("tools.paper_q2_study.replication_model_calls.measured_process", fake_process)
    monkeypatch.setattr(
        "tools.paper_q2_study.replication_model_calls.psutil.virtual_memory",
        lambda: SimpleNamespace(available=2 * 1024**3),
    )
    result = measured_call(packet, output, model)
    assert launches == ["attempt_02"]
    assert result["status"] == "completed"
    assert result["wall_sec"] is None
    assert result["observed_wall_sec_lower_bound"] == 7.5
    assert result["successful_wall_sec"] == 7.5
    assert result["unmeasured_attempts"] == [1]
    cost = model_call_records(tmp_path, protocol, {})["generation"][0]
    assert cost["wall_sec"] is None
    assert cost["observed_wall_sec_lower_bound"] == 7.5
    assert cost["unmeasured_attempt_count"] == 1
