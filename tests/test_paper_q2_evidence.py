"""Research evidence must fail closed when post-scoring identities change."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

import pytest

from tools.paper_q2_study.common import content_hash, sha256_file, write_json_new
from tools.paper_q2_study.evaluate_candidate import verify_lock


def make_locked_case(tmp_path):
    pilot = tmp_path / "pilot"
    pilot.mkdir()
    source = pilot / "candidate.py"
    source.write_text("answer = 1\n", encoding="utf-8")
    candidates = [
        {"id": f"p{i:03}", "source_path": str(source), "source_sha256": sha256_file(source)} for i in range(1, 5)
    ]
    manifest = {"candidates": candidates, "execution": {"engine": "broker"}}
    write_json_new(pilot / "candidate_manifest.json", manifest)
    prompt = "Fixed blinded input"
    write_json_new(
        pilot / "judgment_packet.json", {"candidate_manifest_hash": content_hash(manifest), "prompt": prompt}
    )
    judge = {
        "status": "completed",
        "tool_events": [],
        "ended_at_utc": "2026-10-28T10:00:00+00:00",
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "answer": {
            "scores": [
                {
                    "id": item["id"],
                    "financial_plausibility": 50,
                    "probability_positive_net_return": 0.5,
                    "probability_joint_target": 0.2,
                }
                for item in candidates
            ]
        },
    }
    judge_path = pilot / "judge.json"
    write_json_new(judge_path, judge)
    return source, judge_path, judge


def test_post_judgment_source_edit_cannot_enter_outcome_evaluation(tmp_path):
    source, judge_path, _ = make_locked_case(tmp_path)
    now = datetime(2026, 10, 28, 11, tzinfo=timezone.utc)
    verify_lock(tmp_path, "p001", [judge_path], now)
    source.write_text("answer = 2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="source changed"):
        verify_lock(tmp_path, "p001", [judge_path], now)


@pytest.mark.parametrize("mutation", ("wrong_prompt", "tools", "future", "duplicate", "nan_probability"))
def test_invalid_blinding_evidence_cannot_enter_outcome_evaluation(tmp_path, mutation):
    _, _, judge = make_locked_case(tmp_path)
    if mutation == "wrong_prompt":
        judge["prompt_sha256"] = "0" * 64
    elif mutation == "tools":
        judge["tool_events"] = [{"type": "command_execution"}]
    elif mutation == "future":
        judge["ended_at_utc"] = "2026-10-28T12:00:00+00:00"
    elif mutation == "duplicate":
        judge["answer"]["scores"][3]["id"] = "p001"
    else:
        judge["answer"]["scores"][0]["probability_joint_target"] = 2.0
    modified = tmp_path / "pilot/modified_judge.json"
    write_json_new(modified, judge)
    with pytest.raises(ValueError):
        verify_lock(tmp_path, "p001", [modified], datetime(2026, 10, 28, 11, tzinfo=timezone.utc))


def test_record_cannot_be_replaced_with_different_measurement(tmp_path):
    path = tmp_path / "result.json"
    write_json_new(path, {"status": "failed"})
    with pytest.raises(FileExistsError):
        write_json_new(path, {"status": "completed"})


def test_tied_screening_is_invariant_to_candidate_order():
    import numpy as np
    import pandas as pd

    from tools.paper_q2_study.analyze_formal import screening_endpoint

    frame = pd.DataFrame(
        {
            "window": ["one"] * 8,
            "valid": [True] * 8,
            "achieved": [1, 1, 0, 0, 0, 0, 0, 0],
            "score": [1, 1, 1, 1, 0, 0, 0, 0],
        }
    )
    expected = screening_endpoint(frame, "score")
    assert expected["mean_lift"] == 0.25
    assert expected["windows"][0]["expected_selected_successes"] == 1.0
    for seed in range(5):
        shuffled = frame.iloc[np.random.default_rng(seed).permutation(len(frame))]
        assert screening_endpoint(shuffled, "score") == expected


def test_cluster_resampling_keeps_the_two_scenarios_paired():
    import pandas as pd

    from tools.paper_q2_study.analyze_formal import cluster_interval

    rows = [
        {
            "window": str(window),
            "family": str(group),
            "valid": True,
            "score": group,
            "achieved": bool((group % 2) ^ window),
        }
        for window in (0, 1)
        for group in range(16)
    ]
    interval = cluster_interval(pd.DataFrame(rows), "score", "family", 100, 42)
    assert interval == pytest.approx([0.0, 0.0], abs=1e-14)


def test_invalid_candidate_cannot_inflate_conditional_screening():
    import pandas as pd

    from tools.paper_q2_study.analyze_formal import screening_endpoint

    frame = pd.DataFrame(
        {
            "window": ["one"] * 5,
            "valid": [False, True, True, True, True],
            "achieved": [False, True, False, False, False],
            "score": [99, 4, 3, 2, 1],
        }
    )
    result = screening_endpoint(frame, "score")
    assert result["mean_lift"] == 0.75
    assert result["windows"][0]["valid_n"] == 4


def test_replay_pays_scoring_and_only_counts_finished_evaluations():
    import numpy as np

    from tools.paper_q2_study.analyze_formal import completed_counts

    result = completed_counts(
        np.array([0, 1]), np.array([10.0, 20.0]), np.array([1, 1]), np.array([19.0, 20.0, 39.0, 40.0]), upfront=10.0
    )
    assert result.tolist() == [0, 1, 1, 2]
