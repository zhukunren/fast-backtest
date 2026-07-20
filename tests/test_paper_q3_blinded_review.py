from __future__ import annotations

import copy
import hashlib
from pathlib import Path

import pytest

from tools import paper_q3_blinded_review as review


RUBRIC_HASH = "a" * 64
TASK_HASH = "b" * 64
DESIGN_HASH = "c" * 64
RUNNER_HASH = "d" * 64


def _hash_source(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def _file_hash(payload: dict) -> str:
    return hashlib.sha256(review._json_bytes(payload)).hexdigest()


def _fixture_hash(label: str) -> str:
    return hashlib.sha256(f"offline-test-only:{label}".encode("utf-8")).hexdigest()


def _commitment_kwargs(index: int) -> dict:
    return {
        "reviewer_id": f"offline-test-reviewer-{index}",
        "identity_commitment_sha256": _fixture_hash(f"identity-{index}"),
        "public_key_fingerprint_sha256": _fixture_hash(f"public-key-{index}"),
        "python_qualification": (
            "Synthetic Python qualification text for an offline test fixture; "
            "no real person is represented."
        ),
        "quantitative_strategy_qualification": (
            "Synthetic quantitative-strategy qualification text for an offline "
            "test fixture; no real person is represented."
        ),
        "not_manuscript_author": True,
        "no_study_development_contribution": True,
        "no_conflict_of_interest": True,
        "design_fingerprint_sha256": DESIGN_HASH,
        "task_corpus_file_sha256": TASK_HASH,
        "rubric_file_sha256": RUBRIC_HASH,
        "blinded_review_runner_file_sha256": RUNNER_HASH,
        "review_packet_not_accessed_before_commitment": True,
        "independent_first_pass": True,
        "discussion_before_first_pass_prohibited": True,
        "signed_at_utc": f"2026-07-20T00:00:0{index}Z",
    }


def _reviewer_commitment(index: int, **overrides: object) -> dict:
    values = _commitment_kwargs(index)
    values.update(overrides)
    reviewer_id = values.pop("reviewer_id")
    return review.build_reviewer_commitment(str(reviewer_id), **values)


def _rehash_commitment(payload: dict) -> None:
    payload.pop(review.COMMITMENT_HASH_FIELD, None)
    payload[review.COMMITMENT_HASH_FIELD] = review._stable_hash(payload)


def _rubric() -> dict:
    dimensions = []
    for dimension_id, essential in (
        ("entry_logic", True),
        ("exit_logic", True),
        ("score_logic", True),
        ("window_and_threshold_fidelity", True),
        ("field_and_safety_fidelity", False),
    ):
        dimensions.append(
            {
                "id": dimension_id,
                "essential": essential,
                "score_0": "absent",
                "score_1": "partial",
                "score_2": "complete",
            }
        )
    return {
        "artifact_type": "fixture_rubric",
        "schema_version": 1,
        "dimensions": dimensions,
        "derived_outcomes": {
            "semantic_full_match": "fixture frozen rule",
            "semantic_dimension_mean": "fixture frozen rule",
        },
    }


def _cell(
    task_id: str,
    provider_id: str,
    replicate: int,
    arm: str,
    source: str,
) -> dict:
    return {
        "task_id": task_id,
        "provider_id": provider_id,
        "replicate": replicate,
        "arm": arm,
        "source": source,
        "source_sha256": _hash_source(source),
    }


def _small_materials() -> tuple[dict, dict]:
    source_a = "def strategy(data):\n    return data\n"
    source_b = "def strategy(data):\n    return None\n"
    cells = [
        _cell("q01", "provider-a", 1, "policy-a", source_a),
        _cell("q01", "provider-b", 1, "policy-b", source_a),
        _cell("q01", "provider-a", 2, "policy-c", source_b),
        _cell("q02", "provider-a", 1, "policy-a", source_a),
    ]
    return review.build_review_materials(
        cells,
        tasks={"q01": "Implement task one.", "q02": "Implement task two."},
        rubric=_rubric(),
        rubric_file_sha256=RUBRIC_HASH,
        task_corpus_file_sha256=TASK_HASH,
        campaign_bindings={"campaign_manifest_file_sha256": "c" * 64},
        expected_cell_count=4,
        enforce_formal_design=False,
    )


def _ratings(packet: dict, *, default: int = 2) -> list[dict]:
    dimensions = [row["id"] for row in packet["rubric"]["dimensions"]]
    return [
        {
            "item_id": item["item_id"],
            "scores": {dimension: default for dimension in dimensions},
        }
        for item in packet["items"]
    ]


def _chain(
    packet: dict,
    mapping: dict,
    *,
    expected_cell_count: int,
) -> tuple[dict, dict, dict, dict, dict, dict]:
    commitment_1 = _reviewer_commitment(1)
    commitment_2 = _reviewer_commitment(2)
    packet_file_hash = _file_hash(packet)
    commitment_file_hashes = (_file_hash(commitment_1), _file_hash(commitment_2))
    ratings_1 = _ratings(packet)
    ratings_2 = _ratings(packet)
    for row in ratings_1:
        row["scores"]["field_and_safety_fidelity"] = 1
    for row in ratings_2:
        row["scores"]["field_and_safety_fidelity"] = 1
    ratings_2[0]["scores"]["entry_logic"] = 1
    if len(ratings_2) > 1:
        ratings_2[1]["scores"]["field_and_safety_fidelity"] = 0
    form_1 = review.build_first_pass_form(
        packet,
        commitment_1,
        ratings_1,
        packet_file_sha256=packet_file_hash,
        commitment_file_sha256=commitment_file_hashes[0],
        expected_rubric_file_sha256=RUBRIC_HASH,
    )
    form_2 = review.build_first_pass_form(
        packet,
        commitment_2,
        ratings_2,
        packet_file_sha256=packet_file_hash,
        commitment_file_sha256=commitment_file_hashes[1],
        expected_rubric_file_sha256=RUBRIC_HASH,
    )
    form_file_hashes = (_file_hash(form_1), _file_hash(form_2))
    decisions = [
        {"item_id": packet["items"][0]["item_id"], "dimension_id": "entry_logic", "score": 2}
    ]
    if len(ratings_2) > 1:
        decisions.append(
            {
                "item_id": packet["items"][1]["item_id"],
                "dimension_id": "field_and_safety_fidelity",
                "score": 0,
            }
        )
    adjudication = review.build_adjudication(
        packet,
        commitment_1,
        commitment_2,
        form_1,
        form_2,
        decisions,
        packet_file_sha256=packet_file_hash,
        commitment_file_sha256s=commitment_file_hashes,
        form_file_sha256s=form_file_hashes,
        expected_rubric_file_sha256=RUBRIC_HASH,
    )
    evidence = review.build_semantic_review_evidence(
        packet=packet,
        mapping=mapping,
        commitment_1=commitment_1,
        commitment_2=commitment_2,
        form_1=form_1,
        form_2=form_2,
        adjudication=adjudication,
        packet_file_sha256=packet_file_hash,
        mapping_file_sha256=_file_hash(mapping),
        commitment_file_sha256s=commitment_file_hashes,
        form_file_sha256s=form_file_hashes,
        adjudication_file_sha256=_file_hash(adjudication),
        expected_cell_count=expected_cell_count,
        expected_rubric_file_sha256=RUBRIC_HASH,
    )
    return commitment_1, commitment_2, form_1, form_2, adjudication, evidence


def test_packet_is_field_allowlisted_and_deduplicates_only_task_source_pairs() -> None:
    packet, mapping = _small_materials()

    assert set(packet) == review._PUBLIC_PACKET_KEYS
    assert all(set(item) == {"item_id", "task_text", "source"} for item in packet["items"])
    assert len(packet["items"]) == 3
    assert mapping["formal_cell_count"] == 4
    assert len(mapping["cells"]) == 4
    duplicate_pair_rows = [
        row
        for row in mapping["cells"]
        if row["task_id"] == "q01"
        and row["source_sha256"]
        == _hash_source("def strategy(data):\n    return data\n")
    ]
    assert len(duplicate_pair_rows) == 2
    assert len({row["item_id"] for row in duplicate_pair_rows}) == 1

    public_bytes = review._json_bytes(packet).decode("ascii")
    for forbidden in (
        "provider-a",
        "provider_id",
        "policy-a",
        "replicate",
        "diagnostic_passed",
        "confirmation_passed",
        "repairs_used",
        "source_sha256",
    ):
        assert forbidden not in public_bytes
    with pytest.raises(review.BlindedReviewError, match="filename leaks"):
        review._validate_public_packet_filename(Path("qwen_contract_bounded_repair_r01.json"))


def test_strict_json_rejects_duplicate_keys_and_nan(tmp_path: Path) -> None:
    duplicate = tmp_path / "duplicate.json"
    duplicate.write_text('{"score": 1, "score": 2}', encoding="utf-8")
    with pytest.raises(review.BlindedReviewError, match="duplicate JSON"):
        review.read_strict_json(duplicate)

    nonfinite = tmp_path / "nonfinite.json"
    nonfinite.write_text('{"score": NaN}', encoding="utf-8")
    with pytest.raises(review.BlindedReviewError, match="non-finite JSON"):
        review.read_strict_json(nonfinite)


def test_reviewer_commitment_v2_is_strict_self_hashed_and_identity_opaque() -> None:
    commitment = _reviewer_commitment(1)

    assert set(commitment) == review._REVIEWER_COMMITMENT_KEYS
    assert commitment["schema_version"] == 2
    assert commitment["identity_commitment_sha256"] == _fixture_hash("identity-1")
    assert commitment["public_key_fingerprint_sha256"] == _fixture_hash("public-key-1")
    assert commitment["design_fingerprint_sha256"] == DESIGN_HASH
    assert commitment["task_corpus_file_sha256"] == TASK_HASH
    assert commitment["semantic_rubric_file_sha256"] == RUBRIC_HASH
    assert commitment["blinded_review_runner_file_sha256"] == RUNNER_HASH
    assert commitment["review_packet_not_accessed_before_commitment"] is True
    assert commitment["independent_first_pass"] is True
    assert commitment["discussion_before_first_pass_prohibited"] is True
    assert review._validate_commitment(
        commitment, rubric_file_sha256=RUBRIC_HASH
    ) == commitment[review.COMMITMENT_HASH_FIELD]


@pytest.mark.parametrize(
    ("field", "invalid_value"),
    (
        ("reviewer_id", "not a stable id"),
        ("identity_commitment_sha256", "A" * 64),
        ("public_key_fingerprint_sha256", "not-a-sha256"),
        ("python_qualification", "  "),
        ("quantitative_strategy_qualification", None),
        ("not_manuscript_author", False),
        ("no_study_development_contribution", 1),
        ("no_conflict_of_interest", False),
        ("design_fingerprint_sha256", "bad"),
        ("task_corpus_file_sha256", "bad"),
        ("rubric_file_sha256", "bad"),
        ("blinded_review_runner_file_sha256", "bad"),
        ("review_packet_not_accessed_before_commitment", False),
        ("independent_first_pass", False),
        ("discussion_before_first_pass_prohibited", False),
        ("signed_at_utc", "2026-02-30T00:00:00Z"),
        ("signed_at_utc", "2026-07-20T00:00:00+00:00"),
    ),
)
def test_reviewer_commitment_builder_rejects_invalid_evidence(
    field: str, invalid_value: object
) -> None:
    with pytest.raises(review.BlindedReviewError):
        _reviewer_commitment(1, **{field: invalid_value})


@pytest.mark.parametrize("mutation", ("extra_field", "missing_field", "false_attestation"))
def test_reviewer_commitment_rejects_rehashed_schema_tampering(mutation: str) -> None:
    commitment = _reviewer_commitment(1)
    if mutation == "extra_field":
        commitment["unregistered_identity"] = "must not be accepted"
    elif mutation == "missing_field":
        commitment.pop("python_qualification")
    else:
        commitment["no_conflict_of_interest"] = False
    _rehash_commitment(commitment)

    with pytest.raises(review.BlindedReviewError, match="contract differs"):
        review._validate_commitment(commitment, rubric_file_sha256=RUBRIC_HASH)


@pytest.mark.parametrize(
    "duplicate_field",
    ("reviewer_id", "identity_commitment_sha256", "public_key_fingerprint_sha256"),
)
def test_adjudication_requires_distinct_reviewer_identity_fields(
    duplicate_field: str,
) -> None:
    packet, _ = _small_materials()
    commitment_1 = _reviewer_commitment(1)
    commitment_2 = _reviewer_commitment(
        2, **{duplicate_field: commitment_1[duplicate_field]}
    )
    packet_file_hash = _file_hash(packet)
    commitment_file_hashes = (_file_hash(commitment_1), _file_hash(commitment_2))
    ratings = _ratings(packet)
    form_1 = review.build_first_pass_form(
        packet,
        commitment_1,
        ratings,
        packet_file_sha256=packet_file_hash,
        commitment_file_sha256=commitment_file_hashes[0],
        expected_rubric_file_sha256=RUBRIC_HASH,
    )
    form_2 = review.build_first_pass_form(
        packet,
        commitment_2,
        ratings,
        packet_file_sha256=packet_file_hash,
        commitment_file_sha256=commitment_file_hashes[1],
        expected_rubric_file_sha256=RUBRIC_HASH,
    )

    with pytest.raises(review.BlindedReviewError, match=f"duplicate={duplicate_field}"):
        review.build_adjudication(
            packet,
            commitment_1,
            commitment_2,
            form_1,
            form_2,
            [],
            packet_file_sha256=packet_file_hash,
            commitment_file_sha256s=commitment_file_hashes,
            form_file_sha256s=(_file_hash(form_1), _file_hash(form_2)),
            expected_rubric_file_sha256=RUBRIC_HASH,
        )


def test_first_pass_rejects_missing_item_and_wrong_packet_order() -> None:
    packet, _ = _small_materials()
    commitment = _reviewer_commitment(1)
    ratings = _ratings(packet)
    with pytest.raises(review.BlindedReviewError, match="cover every blind item"):
        review.build_first_pass_form(
            packet,
            commitment,
            ratings[:-1],
            packet_file_sha256=_file_hash(packet),
            commitment_file_sha256=_file_hash(commitment),
            expected_rubric_file_sha256=RUBRIC_HASH,
        )

    ratings[0], ratings[1] = ratings[1], ratings[0]
    with pytest.raises(review.BlindedReviewError, match="packet order"):
        review.build_first_pass_form(
            packet,
            commitment,
            ratings,
            packet_file_sha256=_file_hash(packet),
            commitment_file_sha256=_file_hash(commitment),
            expected_rubric_file_sha256=RUBRIC_HASH,
        )


def test_fake_form_self_hash_and_same_reviewer_are_rejected() -> None:
    packet, mapping = _small_materials()
    commitment_1, commitment_2, form_1, form_2, _, _ = _chain(
        packet, mapping, expected_cell_count=4
    )
    bad_form = copy.deepcopy(form_1)
    bad_form["ratings"][0]["scores"]["entry_logic"] = 0
    with pytest.raises(review.BlindedReviewError, match="self-hash"):
        review.build_adjudication(
            packet,
            commitment_1,
            commitment_2,
            bad_form,
            form_2,
            [],
            packet_file_sha256=_file_hash(packet),
            commitment_file_sha256s=(_file_hash(commitment_1), _file_hash(commitment_2)),
            form_file_sha256s=(_file_hash(bad_form), _file_hash(form_2)),
            expected_rubric_file_sha256=RUBRIC_HASH,
        )

    with pytest.raises(review.BlindedReviewError, match="independent reviewers"):
        review.build_adjudication(
            packet,
            commitment_1,
            commitment_1,
            form_1,
            form_1,
            [],
            packet_file_sha256=_file_hash(packet),
            commitment_file_sha256s=(_file_hash(commitment_1), _file_hash(commitment_1)),
            form_file_sha256s=(_file_hash(form_1), _file_hash(form_1)),
            expected_rubric_file_sha256=RUBRIC_HASH,
        )


def test_adjudication_requires_all_disagreements_in_frozen_order() -> None:
    packet, mapping = _small_materials()
    commitment_1, commitment_2, form_1, form_2, _, _ = _chain(
        packet, mapping, expected_cell_count=4
    )
    decisions = [
        {
            "item_id": packet["items"][1]["item_id"],
            "dimension_id": "field_and_safety_fidelity",
            "score": 0,
        },
        {
            "item_id": packet["items"][0]["item_id"],
            "dimension_id": "entry_logic",
            "score": 2,
        },
    ]
    with pytest.raises(review.BlindedReviewError, match="frozen item/dimension order"):
        review.build_adjudication(
            packet,
            commitment_1,
            commitment_2,
            form_1,
            form_2,
            decisions,
            packet_file_sha256=_file_hash(packet),
            commitment_file_sha256s=(_file_hash(commitment_1), _file_hash(commitment_2)),
            form_file_sha256s=(_file_hash(form_1), _file_hash(form_2)),
            expected_rubric_file_sha256=RUBRIC_HASH,
        )

    with pytest.raises(review.BlindedReviewError, match="every and only"):
        review.build_adjudication(
            packet,
            commitment_1,
            commitment_2,
            form_1,
            form_2,
            decisions[:1],
            packet_file_sha256=_file_hash(packet),
            commitment_file_sha256s=(_file_hash(commitment_1), _file_hash(commitment_2)),
            form_file_sha256s=(_file_hash(form_1), _file_hash(form_2)),
            expected_rubric_file_sha256=RUBRIC_HASH,
        )


def test_scoring_derivation_raw_agreement_and_cell_mapping() -> None:
    packet, mapping = _small_materials()
    _, _, _, _, _, evidence = _chain(packet, mapping, expected_cell_count=4)

    review._validate_evidence_self_hash(evidence)
    assert evidence["coverage"] == {
        "formal_cells_expected": 4,
        "formal_cells_mapped": 4,
        "blind_items": 3,
        "reviewer_1_items_scored": 3,
        "reviewer_2_items_scored": 3,
        "adjudicated_items": 3,
        "missing_first_pass_items": 0,
        "missing_adjudications": 0,
    }
    assert len(evidence["first_pass_raw_scores"]) == 3
    assert evidence["first_pass_agreement"]["semantic_full_match_exact_agreement_count"] == 1

    item_outcomes = {row["item_id"]: row for row in evidence["adjudicated_items"]}
    assert item_outcomes[packet["items"][0]["item_id"]]["semantic_full_match"] is True
    assert item_outcomes[packet["items"][0]["item_id"]]["semantic_dimension_mean"] == 0.9
    assert item_outcomes[packet["items"][1]["item_id"]]["semantic_full_match"] is False
    assert item_outcomes[packet["items"][1]["item_id"]]["semantic_dimension_mean"] == 0.8
    for cell in evidence["analysis_cell_outcomes"]:
        expected = item_outcomes[cell["item_id"]]
        assert cell["semantic_full_match"] is expected["semantic_full_match"]
        assert cell["semantic_dimension_mean"] == expected["semantic_dimension_mean"]


def test_small_source_fixture_maps_all_720_cells_and_applies_to_analysis() -> None:
    sources = ("def f():\n    return 1\n", "def f():\n    return 2\n")
    cells = [
        _cell("q01", "fixture-provider", index + 1, "fixture-policy", sources[index % 2])
        for index in range(720)
    ]
    packet, mapping = review.build_review_materials(
        cells,
        tasks={"q01": "Implement the frozen fixture task."},
        rubric=_rubric(),
        rubric_file_sha256=RUBRIC_HASH,
        task_corpus_file_sha256=TASK_HASH,
        campaign_bindings={"campaign_manifest_file_sha256": "c" * 64},
        expected_cell_count=720,
        enforce_formal_design=False,
    )
    assert len(packet["items"]) == 2
    assert len(mapping["cells"]) == 720
    _, _, _, _, _, evidence = _chain(packet, mapping, expected_cell_count=720)
    assert evidence["coverage"]["formal_cells_mapped"] == 720

    analysis_input = {
        "artifact_type": "fixture_analysis_input",
        "schema_version": 1,
        "semantic_review_evidence": {"status": "not_evaluated"},
        "cells": [
            {
                "task_id": row["task_id"],
                "provider_id": row["provider_id"],
                "replicate": row["replicate"],
                "arm": row["arm"],
                "terminal_source_sha256": row["source_sha256"],
                "semantic_full_match": None,
                "semantic_dimension_mean": None,
            }
            for row in mapping["cells"]
        ],
    }
    applied = review.apply_evidence_to_analysis_input(
        analysis_input,
        evidence,
        evidence_file_sha256=_file_hash(evidence),
        expected_cell_count=720,
    )
    assert len(applied["cells"]) == 720
    assert all(row["semantic_full_match"] is not None for row in applied["cells"])
    assert applied["semantic_review_evidence"]["independent_reviewer_count"] == 2
    projection = {
        key: value for key, value in applied.items() if key != "analysis_input_sha256"
    }
    assert applied["analysis_input_sha256"] == review._stable_hash(projection)


def test_immutable_write_is_idempotent_but_refuses_different_content(tmp_path: Path) -> None:
    destination = tmp_path / "artifact.json"
    first = {"value": 1}
    review._immutable_write(destination, first)
    review._immutable_write(destination, first)
    with pytest.raises(review.BlindedReviewError, match="overwrite immutable"):
        review._immutable_write(destination, {"value": 2})


def test_review_outputs_cannot_be_added_to_closed_campaign_root(tmp_path: Path) -> None:
    root = tmp_path / "campaign"
    root.mkdir()
    with pytest.raises(review.BlindedReviewError, match="outside the closed"):
        review._ensure_output_outside_campaign(root, root / "review_packet.json")
