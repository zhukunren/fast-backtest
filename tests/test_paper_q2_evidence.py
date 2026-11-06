"""Research evidence must fail closed when post-scoring identities change."""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import datetime, timezone

import pytest

from tools.paper_q2_study.common import content_hash, sha256_file, write_json_new
from tools.paper_q2_study.evaluate_candidate import verify_lock
from tools.paper_q2_study.run_formal_outcomes import audit_inputs


@pytest.fixture
def formal_cohort(tmp_path):
    """A fully hashed cohort, raw blind response, price sidecars and frozen core."""
    formal = tmp_path / "formal"
    formal.mkdir()
    source = tmp_path / "candidate.py"
    source.write_text("answer = 1\n", encoding="utf-8")
    core = tmp_path / "frozen_core"
    core.mkdir()
    (core / "main.py").write_text("answer = 2\n", encoding="utf-8")
    with zipfile.ZipFile(core.with_suffix(".zip"), "w") as archive:
        archive.write(core / "main.py", "main.py")
    protocol = {
        "candidates": [{"id": "one"}],
        "models": [{"id": "judge"}],
        "execution": {"windows": [{"id": "window"}]},
        "source": {"source_root": str(core), "archive_sha256": sha256_file(core.with_suffix(".zip"))},
    }
    identity = content_hash(protocol)
    write_json_new(formal / "protocol.json", protocol)
    (formal / "protocol.sha256").write_text(identity, encoding="utf-8")
    manifest = {
        "protocol_sha256": identity,
        "candidates": [
            {
                "id": "one",
                "assembly_status": "completed",
                "source_path": str(source),
                "source_sha256": sha256_file(source),
            }
        ],
    }
    manifest_path = formal / "candidate_manifest.json"
    write_json_new(manifest_path, manifest)
    directory = formal / "judge"
    write_json_new(directory / "packet.json", {"prompt": "blind prompt", "candidate_ids": ["one"]})
    scores = [
        {
            "id": "one",
            "financial_plausibility": 50,
            "predictions": [
                {"window_id": "window", "probability_positive_net_return": 0.5, "probability_joint_target": 0.2}
            ],
        }
    ]
    write_json_new(
        directory / "attempt_01/result.json",
        {
            "protocol_sha256": identity,
            "tool_events": [],
            "prompt_sha256": hashlib.sha256(b"blind prompt").hexdigest(),
            "ended_at_utc": "2020-01-01T00:00:00+00:00",
            "answer": {"scores": scores},
        },
    )
    for name in ("judgments_locked", "judgments_clarified_locked"):
        write_json_new(
            formal / f"{name}.json",
            {
                "protocol_sha256": identity,
                "candidate_manifest_sha256": sha256_file(manifest_path),
                "locked_at_utc": "2020-01-02T00:00:00+00:00",
                "outcomes_observed": False,
                "jobs": [{"directory": str(directory), "model_id": "judge", "valid": True, "scores": scores}],
            },
        )
    data = tmp_path / "data"
    data.mkdir()
    (data / "stock_daily.parquet").write_bytes(b"frozen prices")
    (data / "calendar.csv").write_bytes(b"frozen calendar")
    write_json_new(
        data / "stock_daily.manifest.json",
        {"sidecars": {"calendar": {"file": "calendar.csv", "file_sha256": sha256_file(data / "calendar.csv")}}},
    )
    write_json_new(
        formal / "amendments/warmup_coverage_01.json",
        {
            "base_protocol_sha256": identity,
            "inputs": {
                "window": {
                    "directory": str(data),
                    "price_sha256": sha256_file(data / "stock_daily.parquet"),
                    "manifest_sha256": sha256_file(data / "stock_daily.manifest.json"),
                }
            },
        },
    )
    return tmp_path


def test_formal_cohort_audits_every_identity_and_both_judgment_locks(formal_cohort):
    result = audit_inputs(formal_cohort)
    assert result["core_files_verified"] == result["candidates"] == result["assembled"] == 1
    assert set(result["judgments"]) == {"judgments_locked", "judgments_clarified_locked"}
    assert all(item["scores"] == {"judge": 1} for item in result["judgments"].values())


@pytest.mark.parametrize(
    "relative,field,value,message",
    [
        ("formal/judgments_locked.json", "outcomes_observed", True, "blinding chronology"),
        ("formal/judgments_clarified_locked.json", "candidate_manifest_sha256", "changed", "lock identity"),
        ("formal/judge/attempt_01/result.json", "tool_events", ["command"], "isolation evidence"),
        ("formal/judge/attempt_01/result.json", "prompt_sha256", "changed", "prompt mismatch"),
        ("formal/judge/attempt_01/result.json", "ended_at_utc", "2020-01-03T00:00:00+00:00", "follows score lock"),
        ("formal/judgments_locked.json", "jobs", [], "incomplete judgment coverage"),
    ],
)
def test_formal_cohort_rejects_changed_blinding_evidence(formal_cohort, relative, field, value, message):
    path = formal_cohort / relative
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload[field] = value
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        audit_inputs(formal_cohort)


@pytest.mark.parametrize(
    "relative,message",
    [
        ("candidate.py", "changed candidate source"),
        ("data/stock_daily.parquet", "changed prices"),
        ("data/calendar.csv", "changed input sidecar"),
        ("frozen_core/main.py", "frozen core changed"),
    ],
)
def test_formal_cohort_rejects_changed_frozen_files(formal_cohort, relative, message):
    (formal_cohort / relative).write_bytes(b"changed")
    with pytest.raises(ValueError, match=message):
        audit_inputs(formal_cohort)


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
