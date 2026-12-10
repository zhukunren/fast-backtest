"""Pre-outcome protocol, identity and blinding checks for the fresh cohort."""

from __future__ import annotations

import copy
import json

import pytest

from tools.paper_q2_study.common import content_hash, write_json_new
from tools.paper_q2_study.replication_run import generation_packet, prepared_generation_packet, validate_scores
from tools.paper_q2_study.replication_semantics import execution_contract


def test_generation_packet_does_not_serialize_old_results_or_generator_labels(tmp_path):
    folder = tmp_path / "strategies/templates"
    folder.mkdir(parents=True)
    (folder / "FRAMEWORK_CAPABILITIES.md").write_text("Synthetic complete guide", encoding="utf-8")
    protocol = {
        "source": {"source_root": str(tmp_path)},
        "execution": {"known_task": True},
        "inputs": {"symbols": ["A"]},
        "prior_result_secret": "OLD_RESULTS_MUST_NOT_APPEAR",
        "candidates": [{"id": "r001", "family": "theme", "proposal_index": 1, "generator_id": "HIDDEN_ORIGIN"}],
    }
    job = {"id": "generate_astra_block_01", "block_id": "block_01", "candidate_ids": ["r001"]}
    packet = generation_packet(protocol, "hash", job)
    assert "OLD_RESULTS_MUST_NOT_APPEAR" not in packet["prompt"]
    assert "HIDDEN_ORIGIN" not in packet["prompt"]
    assert "Synthetic complete guide" in packet["prompt"]
    assert packet["candidate_ids"] == ["r001"] and packet["block_id"] == "block_01"


def scores():
    return {
        "scores": [
            {
                "id": "r001",
                "financial_plausibility": 50,
                "predictions": [
                    {"window_id": window, "probability_positive_net_return": 0.3, "probability_joint_target": 0.2}
                    for window in ("a", "b")
                ],
            }
        ]
    }


def test_complete_score_ids_and_scenarios_required():
    assert validate_scores(scores(), ["r001"], {"a", "b"})
    assert not validate_scores(scores(), ["r001", "r002"], {"a", "b"})
    value = scores()
    value["scores"][0]["predictions"][1]["window_id"] = "a"
    assert not validate_scores(value, ["r001"], {"a", "b"})


def test_prepared_prompt_bytes_survive_protocol_json_key_reordering(tmp_path):
    folder = tmp_path / "strategies/templates"
    folder.mkdir(parents=True)
    (folder / "FRAMEWORK_CAPABILITIES.md").write_text("guide", encoding="utf-8")
    protocol = {
        "source": {"source_root": str(tmp_path)},
        "execution": {"z_rule": 1, "a_rule": 2},
        "inputs": {"symbols": ["A"]},
        "candidates": [{"id": "r001", "family": "theme", "proposal_index": 1}],
    }
    protocol["semantic_contract_sha256"] = content_hash(protocol["execution"])
    job = {"id": "generate_astra_block_01", "block_id": "block_01", "candidate_ids": ["r001"]}
    packet = generation_packet(protocol, content_hash(protocol), job)
    directory = tmp_path / "packet"
    write_json_new(directory / "packet.json", packet)
    reloaded = json.loads(json.dumps(protocol, sort_keys=True))
    assert content_hash(reloaded) == content_hash(protocol)
    assert generation_packet(reloaded, content_hash(reloaded), job)["prompt"] != packet["prompt"]
    assert prepared_generation_packet(reloaded, job, directory)["prompt"] == packet["prompt"]


@pytest.mark.parametrize("probability", [float("nan"), float("inf"), -0.1, 1.1])
def test_invalid_probability_cannot_enter_frozen_score_collection(probability):
    value = scores()
    value["scores"][0]["predictions"][0]["probability_joint_target"] = probability
    assert not validate_scores(value, ["r001"], {"a", "b"})


def test_contract_enrichment_preserves_fixed_thresholds_and_does_not_mutate_old_protocol():
    original = {
        "joint_target": {"cum_return_gte": 0, "max_drawdown_lte": 0.3, "actual_segment_win_rate_gte": 0.5},
        "cash_buffer_pct": 0.05,
        "activity_sensitivity": {"old": True},
    }
    before = copy.deepcopy(original)
    corrected = execution_contract(original)
    assert original == before
    assert corrected["joint_target"] == original["joint_target"]
    assert corrected["worked_examples"][0]["cycle_return_for_W"] == 0
    assert corrected["worked_examples"][1]["cycle_return_for_W"] == 0.1
    assert corrected["worked_examples"][2]["account_equity"] == 10382
    assert corrected["activity_sensitivity"]["minimum_reported_cycles"] == 12
