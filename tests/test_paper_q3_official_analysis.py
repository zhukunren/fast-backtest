from __future__ import annotations

import base64
import hashlib
import json
import shutil
from pathlib import Path
from typing import Callable, Mapping

import pytest

from tools import paper_q3_official_analysis as analysis
from tools import paper_q3_blinded_review as review
from tools import paper_official_api_formal as formal
from tools import paper_q3_preregistration_bundle as preregistration


_TEST_CUSTODIAN_RSA_MODULUS = int(
    "e6d5a62115df2854e67eefa82f2427883336641980a5867bd57ae0ffe9abb237"
    "6500b55b0561b21811b772aaa9e07d5840eb33f75a47f12f42c387fa65bc7283"
    "4e76a13c4b94580becbbdc134a79cc203a6196655828a04737de7febbfc5a78f"
    "23e655b933ed8e502b6c3b1be5cddae6e92ee94c7be290bf0a211d4b90f4794"
    "46bfadb3b0e7a2784989f70a94f0a73c19be445e0edc2cad70a9b3161f50e26"
    "c8a5d9e3d860784b9459ffd2a48634e749d0ad7bed59462e281eea69ad13ee8e"
    "46fa3ecc33c4bad18d9576b967be76bc67d5e78dabd4c038c2983e951f88827c"
    "5651d69703d647715251d0139c852f6f1179f86cf14c9419df7a169f68a4697"
    "44b",
    16,
)
_TEST_CUSTODIAN_RSA_PRIVATE_EXPONENT = int(
    "597fc8d3d72918f8220e6159723db05e2c8d102e9b249289fcf191bf67983c97"
    "21c02e90c5fb6513d3faaea8e108bb50b68afb31127e06536ead65517e949c49"
    "b0e86a0778be618cee12c077724edb083bda8e7768c107b3d5439d91885f586"
    "235671f2199b2a79509e102e2042dd68be5295d275c7931ea00416a9c5bed8d"
    "fe6ee5d3e0ada999b91c373f635e82a982a3897cdcfd0cedd9a09af0fbbf5e8"
    "b3f385a35ce75209a8a1a97f160d177956028c58f2c9e5e40e7efeb240efea"
    "54ec429a6eb7c6784987568771436f36f58948f3b75744eb494c7aaa6b5a867"
    "0b9ed48ff6aa8e163cff27cbf53fbe4d2fc2f9f809cb1275f6a0e0d11e6dc7"
    "b8794f71",
    16,
)
_TEST_CUSTODIAN_RSA_PUBLIC_EXPONENT = 65537


def _base64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _signed_custodian_commitment(
    unsigned: dict[str, object],
) -> dict[str, object]:
    def integer_bytes(value: int) -> bytes:
        return value.to_bytes((value.bit_length() + 7) // 8, "big")

    public_key_jwk = {
        "e": _base64url(integer_bytes(_TEST_CUSTODIAN_RSA_PUBLIC_EXPONENT)),
        "kty": "RSA",
        "n": _base64url(integer_bytes(_TEST_CUSTODIAN_RSA_MODULUS)),
    }
    unsigned["public_key_fingerprint_sha256"] = analysis._stable_hash(
        public_key_jwk
    )
    digest = bytes.fromhex(analysis._stable_hash(unsigned))
    digest_info = bytes.fromhex("3031300d060960864801650304020105000420") + digest
    modulus_bytes = integer_bytes(_TEST_CUSTODIAN_RSA_MODULUS)
    encoded = (
        b"\x00\x01"
        + b"\xff" * (len(modulus_bytes) - len(digest_info) - 3)
        + b"\x00"
        + digest_info
    )
    signature = pow(
        int.from_bytes(encoded, "big"),
        _TEST_CUSTODIAN_RSA_PRIVATE_EXPONENT,
        _TEST_CUSTODIAN_RSA_MODULUS,
    ).to_bytes(len(modulus_bytes), "big")
    payload = dict(unsigned)
    payload["signature_material"] = {
        "algorithm": formal.CUSTODIAN_SIGNATURE_ALGORITHM,
        "public_key_jwk": public_key_jwk,
        "signature_base64url": _base64url(signature),
        "signed_payload_sha256": analysis._stable_hash(unsigned),
    }
    return _with_hash(payload, "commitment_sha256")


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        (json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode(
            "utf-8"
        )
    )


def _with_hash(value: dict[str, object], field: str) -> dict[str, object]:
    result = dict(value)
    result[field] = analysis._stable_hash(result)
    return result


def _rehash_analysis_input(payload: dict[str, object]) -> dict[str, object]:
    payload.pop("analysis_input_sha256", None)
    payload["analysis_input_sha256"] = analysis._stable_hash(payload)
    return payload


def _passing_diagnostic_report(source_sha256: str) -> dict[str, object]:
    runtime_checks = {
        check_id: {"passed": True}
        for check_id in analysis.DIAGNOSTIC_RUNTIME_CHECK_IDS
    }
    return {
        "artifact_type": "paper_strategy_runtime_conformance",
        "schema_version": analysis.RUNTIME_CONFORMANCE_SCHEMA_VERSION,
        "endpoint": "diagnostic",
        "source_sha256": source_sha256,
        "static": {"accepted": True},
        "runtime": {
            "attempted": True,
            "endpoint": "diagnostic",
            "endpoint_passed": True,
            "passed": True,
            "checks": runtime_checks,
            "endpoints": {
                "diagnostic": {
                    "passed": True,
                    "checks": {
                        check_id: {"passed": True}
                        for check_id in analysis.DIAGNOSTIC_RUNTIME_CHECK_IDS
                    },
                }
            },
        },
        "endpoint_passed": True,
        "passed": True,
    }


def _artifact_file_hash(value: dict[str, object]) -> str:
    return hashlib.sha256(review._json_bytes(value)).hexdigest()


def _reviewer_commitment(
    index: int,
    *,
    design_fingerprint_sha256: str = "d" * 64,
) -> dict[str, object]:
    def fixture_hash(label: str) -> str:
        return hashlib.sha256(
            f"offline-analysis-test:{label}".encode("utf-8")
        ).hexdigest()

    return review.build_reviewer_commitment(
        f"offline-analysis-reviewer-{index}",
        identity_commitment_sha256=fixture_hash(f"identity-{index}"),
        public_key_fingerprint_sha256=fixture_hash(f"public-key-{index}"),
        python_qualification=(
            "Synthetic Python qualification used only by the offline analysis test."
        ),
        quantitative_strategy_qualification=(
            "Synthetic quantitative-strategy qualification used only by the offline "
            "analysis test."
        ),
        not_manuscript_author=True,
        no_study_development_contribution=True,
        no_conflict_of_interest=True,
        design_fingerprint_sha256=design_fingerprint_sha256,
        task_corpus_file_sha256=analysis.FROZEN_TASKS_FILE_SHA256,
        rubric_file_sha256=analysis.FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
        blinded_review_runner_file_sha256=analysis._sha256_file(
            Path(review.__file__).resolve()
        ),
        review_packet_not_accessed_before_commitment=True,
        independent_first_pass=True,
        discussion_before_first_pass_prohibited=True,
        signed_at_utc=f"2026-07-20T00:00:0{index}Z",
    )


@pytest.fixture(scope="module")
def frozen_contract() -> analysis.FrozenContract:
    return analysis.load_frozen_contract()


def _analysis_payload(
    contract: analysis.FrozenContract,
    outcome: Callable[[str, str, int, str], bool] | None = None,
) -> dict[str, object]:
    endpoint = outcome or (lambda _task, _provider, _replicate, _arm: False)
    source_hash = "a" * 64
    cells: list[dict[str, object]] = []
    for task_id in contract.task_ids:
        for provider_id in analysis.PROVIDERS:
            for replicate in analysis.REPLICATES:
                first_arm = (
                    "interface_one_shot" if replicate == 1 else "contract_one_shot"
                )
                for arm in analysis.ARMS:
                    passed = endpoint(task_id, provider_id, replicate, arm)
                    repairs_used = 1 if arm == "contract_bounded_repair" else 0
                    cells.append(
                        {
                            "task_id": task_id,
                            "provider_id": provider_id,
                            "replicate": replicate,
                            "arm": arm,
                            "scheduled_first_arm": first_arm,
                            "terminal_record_present": True,
                            "usable_terminal_record": True,
                            "diagnostic_passed": passed,
                            "confirmation_passed": passed,
                            "terminal_source_sha256": source_hash,
                            "diagnostic_source_sha256": source_hash,
                            "confirmation_source_sha256": source_hash,
                            "semantic_full_match": None,
                            "semantic_dimension_mean": None,
                            "repairs_used": repairs_used,
                            "generation_elapsed_sec": 0.25,
                            "input_tokens": 10,
                            "output_tokens": 20,
                            "total_tokens": 30,
                            "logical_generation_calls": 1,
                            "physical_http_attempts": 1,
                        }
                    )
    return _rehash_analysis_input({
        "artifact_type": "q3_official_api_analysis_input",
        "schema_version": 1,
        "bindings": dict(contract.bindings),
        "semantic_review_evidence": {"status": "not_evaluated"},
        "cells": cells,
    })


def test_frozen_contract_and_complete_itt_design(
    frozen_contract: analysis.FrozenContract,
) -> None:
    payload = _analysis_payload(frozen_contract)
    cells = analysis.validate_analysis_input(payload, frozen_contract)

    assert frozen_contract.planned_cell_count == 720
    assert len(cells) == 720
    assert frozen_contract.bindings["semantic_rubric_file_sha256"] == (
        analysis.FROZEN_SEMANTIC_RUBRIC_FILE_SHA256
    )

    payload["cells"] = list(payload["cells"])[:-1]
    _rehash_analysis_input(payload)
    with pytest.raises(analysis.OfficialAnalysisContractError, match="exact 720-cell design"):
        analysis.validate_analysis_input(payload, frozen_contract)


def test_diagnostic_layer_projection_is_source_bound_and_fail_closed() -> None:
    source_hash = "a" * 64
    passing = _passing_diagnostic_report(source_hash)

    projected = analysis._diagnostic_layer_projection(
        passing,
        source_sha256=source_hash,
        label="fixture",
    )
    assert projected == {
        layer_id: True for layer_id in analysis.DIAGNOSTIC_LAYER_IDS
    }

    failed = {
        "artifact_type": "paper_strategy_runtime_conformance",
        "schema_version": analysis.RUNTIME_CONFORMANCE_SCHEMA_VERSION,
        "endpoint": "diagnostic",
        "source_sha256": source_hash,
        "static": {"accepted": False},
        "runtime": {
            "attempted": False,
            "endpoint": "diagnostic",
            "endpoint_passed": False,
            "passed": False,
            "checks": {},
            "endpoints": {},
        },
        "endpoint_passed": False,
        "passed": False,
    }
    failed_projection = analysis._diagnostic_layer_projection(
        failed,
        source_sha256=source_hash,
        label="failed-fixture",
    )
    assert failed_projection["diagnostic_source_bound"] is True
    assert all(
        passed is False
        for layer_id, passed in failed_projection.items()
        if layer_id != "diagnostic_source_bound"
    )

    passing["runtime"]["checks"]["determinism"]["passed"] = "yes"
    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match=r"runtime check differs \(determinism\)",
    ):
        analysis._diagnostic_layer_projection(
            passing,
            source_sha256=source_hash,
            label="malformed-fixture",
        )


def test_primary_itt_recovery_order_provider_and_multiplicity(
    frozen_contract: analysis.FrozenContract,
) -> None:
    def outcome(_task: str, _provider: str, replicate: int, arm: str) -> bool:
        if arm == "contract_bounded_repair":
            return True
        if arm == "contract_one_shot":
            return replicate == 1
        return False

    report = analysis.analyze_official_study(
        _analysis_payload(frozen_contract, outcome), contract=frozen_contract
    )
    primary = report["comparisons"][analysis.PRIMARY_COMPARISON]

    assert primary["effect"] == pytest.approx(0.5)
    assert primary["task_cluster_percentile_95_ci"] == pytest.approx([0.5, 0.5])
    assert primary["bootstrap"] == {
        "cluster": "task",
        "draws": 20_000,
        "method": "paired_task_cluster_percentile",
        "seed": 20260719,
    }
    assert primary["equal_task_weight"] == pytest.approx(1 / 60)
    assert report["primary_decision"]["primary_support_rule_met"] is True
    assert report["multiplicity"]["primary_gate_opened"] is True
    assert report["multiplicity"]["secondary_family"]["status"] == (
        "evaluated_after_primary_gate_opened"
    )
    assert report["provider_stratified_comparisons"]["qwen_official"][
        analysis.PRIMARY_COMPARISON
    ]["effect"] == pytest.approx(0.5)
    assert report["provider_stratified_comparisons"]["deepseek_official"][
        analysis.PRIMARY_COMPARISON
    ]["effect"] == pytest.approx(0.5)

    for endpoint, expected_successes in {
        "all_required_endpoints_passed": {
            "interface_one_shot": 0,
            "contract_one_shot": 60,
            "contract_bounded_repair": 120,
        },
        "usable_terminal_record": {
            "interface_one_shot": 120,
            "contract_one_shot": 120,
            "contract_bounded_repair": 120,
        },
        "diagnostic_passed": {
            "interface_one_shot": 0,
            "contract_one_shot": 60,
            "contract_bounded_repair": 120,
        },
        "confirmation_passed": {
            "interface_one_shot": 0,
            "contract_one_shot": 60,
            "contract_bounded_repair": 120,
        },
    }.items():
        endpoint_report = report["binary_outcomes"][endpoint]
        assert set(endpoint_report["by_provider_and_arm"]) == set(
            analysis.PROVIDERS
        )
        for provider_id in analysis.PROVIDERS:
            for arm, successes in expected_successes.items():
                bucket = endpoint_report["by_provider_and_arm"][provider_id][arm]
                assert bucket["successes"] == successes
                assert bucket["denominator"] == 120
                assert bucket["rate"] == pytest.approx(successes / 120)

    endpoint_transitions = report["repair_transitions"]["binary_endpoints"]
    assert report["repair_transitions"]["frozen_estimand_unchanged"] is True
    assert endpoint_transitions["all_required_endpoints_passed"]["overall"][
        "counts"
    ] == {
        "fail_to_fail": 0,
        "fail_to_pass": 120,
        "pass_to_fail": 0,
        "pass_to_pass": 120,
    }
    assert endpoint_transitions["usable_terminal_record"]["overall"]["counts"] == {
        "fail_to_fail": 0,
        "fail_to_pass": 0,
        "pass_to_fail": 0,
        "pass_to_pass": 240,
    }
    assert report["diagnostic_layers"]["status"] == (
        "not_available_in_normalized_table"
    )
    assert report["repair_transitions"]["diagnostic_layers"]["status"] == (
        "not_available_in_normalized_table"
    )

    recovery = report["repair_recovery"]
    assert recovery["overall"] == {
        "eligible_contract_one_shot_diagnostic_failures": 120,
        "recovered_both_endpoints": 120,
        "recovery_rate": 1.0,
        "recovery_percentage": 100.0,
    }
    order = report["scheduled_order"]
    assert order["by_scheduled_first_arm"]["interface_one_shot"]["effect"] == 1.0
    assert order["by_scheduled_first_arm"]["contract_one_shot"]["effect"] == 0.0
    assert order["order_stratum_effect_difference"]["effect"] == 1.0
    assert report["semantic_review"] == {
        "status": "not_evaluated_no_independent_reviewers",
        "semantic_effectiveness_claim_allowed": False,
        "reason": (
            "Two qualified independent reviewers and retained first-pass forms were not "
            "bound to the analysis input."
        ),
    }
    assert report["process_outcomes"]["by_provider"]["qwen_official"][
        "total_tokens"
    ]["total"] == 10_800.0


def test_technical_failures_are_zero_and_primary_gate_stays_closed(
    frozen_contract: analysis.FrozenContract,
) -> None:
    payload = _analysis_payload(frozen_contract)
    first = payload["cells"][0]
    first.update(
        {
            "diagnostic_passed": True,
            "confirmation_passed": True,
            "terminal_record_present": False,
            "diagnostic_source_sha256": "b" * 64,
        }
    )
    _rehash_analysis_input(payload)
    report = analysis.analyze_official_study(payload, contract=frozen_contract)

    assert report["binary_outcomes"]["all_required_endpoints_passed"]["by_arm"][
        "interface_one_shot"
    ]["successes"] == 0
    assert report["intention_to_treat"][
        "claimed_diagnostic_passes_with_invalid_source_binding_counted_as_failures"
    ] == 1
    assert report["primary_decision"]["primary_support_rule_met"] is False
    assert report["multiplicity"]["secondary_family"]["status"] == (
        "not_evaluated_primary_gate_closed"
    )
    for row in report["multiplicity"]["secondary_family"]["comparisons"].values():
        assert row["raw_sign_flip_p_value"] is None
        assert row["holm_adjusted_p_value"] is None


def test_semantic_endpoint_requires_two_independent_reviewer_commitments(
    frozen_contract: analysis.FrozenContract,
) -> None:
    payload = _analysis_payload(frozen_contract)
    payload["cells"][0]["semantic_full_match"] = True
    payload["cells"][0]["semantic_dimension_mean"] = 1.0
    _rehash_analysis_input(payload)

    with pytest.raises(analysis.OfficialAnalysisContractError, match="two independent reviewers"):
        analysis.analyze_official_study(payload, contract=frozen_contract)


def test_semantic_endpoint_reconstructs_retained_review_chain(
    frozen_contract: analysis.FrozenContract,
) -> None:
    payload = _analysis_payload(frozen_contract)
    review_cells: list[dict[str, object]] = []
    for row in payload["cells"]:
        source = f"# semantic fixture for {row['task_id']}\n"
        source_hash = hashlib.sha256(source.encode("utf-8")).hexdigest()
        row["terminal_source_sha256"] = source_hash
        row["diagnostic_source_sha256"] = source_hash
        row["confirmation_source_sha256"] = source_hash
        review_cells.append(
            {
                "task_id": row["task_id"],
                "provider_id": row["provider_id"],
                "replicate": row["replicate"],
                "arm": row["arm"],
                "source": source,
                "source_sha256": source_hash,
            }
        )
    rubric = json.loads(analysis.DEFAULT_SEMANTIC_RUBRIC.read_text(encoding="utf-8"))
    packet, mapping = review.build_review_materials(
        review_cells,
        tasks=frozen_contract.task_requests,
        rubric=rubric,
        rubric_file_sha256=analysis.FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
        task_corpus_file_sha256=analysis.FROZEN_TASKS_FILE_SHA256,
        campaign_bindings={"campaign_manifest_file_sha256": "d" * 64},
    )
    commitment_1 = _reviewer_commitment(1)
    commitment_2 = _reviewer_commitment(2)
    packet_file_hash = _artifact_file_hash(packet)
    commitment_file_hashes = (
        _artifact_file_hash(commitment_1),
        _artifact_file_hash(commitment_2),
    )
    ratings = [
        {
            "item_id": item["item_id"],
            "scores": {dimension["id"]: 2 for dimension in rubric["dimensions"]},
        }
        for item in packet["items"]
    ]
    form_1 = review.build_first_pass_form(
        packet,
        commitment_1,
        ratings,
        packet_file_sha256=packet_file_hash,
        commitment_file_sha256=commitment_file_hashes[0],
    )
    form_2 = review.build_first_pass_form(
        packet,
        commitment_2,
        ratings,
        packet_file_sha256=packet_file_hash,
        commitment_file_sha256=commitment_file_hashes[1],
    )
    form_file_hashes = (_artifact_file_hash(form_1), _artifact_file_hash(form_2))
    adjudication = review.build_adjudication(
        packet,
        commitment_1,
        commitment_2,
        form_1,
        form_2,
        [],
        packet_file_sha256=packet_file_hash,
        commitment_file_sha256s=commitment_file_hashes,
        form_file_sha256s=form_file_hashes,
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
        mapping_file_sha256=_artifact_file_hash(mapping),
        commitment_file_sha256s=commitment_file_hashes,
        form_file_sha256s=form_file_hashes,
        adjudication_file_sha256=_artifact_file_hash(adjudication),
    )
    _rehash_analysis_input(payload)
    applied = review.apply_evidence_to_analysis_input(
        payload,
        evidence,
        evidence_file_sha256=_artifact_file_hash(evidence),
    )
    report = analysis.analyze_official_study(applied, contract=frozen_contract)
    semantic = report["semantic_review"]
    assert semantic["semantic_effectiveness_claim_allowed"] is True
    assert semantic["first_pass_agreement"][
        "semantic_full_match_exact_agreement_rate"
    ] == 1.0
    assert semantic["by_arm"]["interface_one_shot"]["full_match_rate_among_reviewed"] == 1.0
    assert semantic["arm_differences_with_task_cluster_intervals"][
        analysis.PRIMARY_COMPARISON
    ]["semantic_full_match"]["effect"] == 0.0

    payload["semantic_review_evidence"] = {
        "status": "completed",
        "semantic_rubric_sha256": analysis.FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
        "independent_reviewer_count": 2,
        "independent_first_pass": True,
        "retained_first_pass_forms": True,
        "reviewer_commitment_sha256s": ["b" * 64, "c" * 64],
    }
    _rehash_analysis_input(payload)
    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="two independent retained first-pass reviews",
    ):
        analysis.analyze_official_study(payload, contract=frozen_contract)


def test_holm_adjustment_is_step_down_and_monotone() -> None:
    adjusted = analysis._holm_adjust({"a": 0.04, "b": 0.01})
    assert adjusted == {"b": 0.02, "a": 0.04}


def _preregistration_fixture(
    root: Path,
    sources: dict[str, tuple[Path, str]],
) -> tuple[dict[str, Path], dict[str, object]]:
    source_root = root / "preregistration-source"
    entries: list[preregistration.EntrySpec] = []
    for entry_id, (source_path, transform) in sorted(
        sources.items(), key=lambda item: item[0].casefold()
    ):
        suffix = source_path.suffix or ".bin"
        relative = f"frozen/{entry_id}{suffix}"
        staged = source_root.joinpath(*Path(relative).parts)
        staged.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, staged)
        entries.append(
            preregistration.EntrySpec(
                entry_id=entry_id,
                source_path=relative,
                archive_path=relative,
                transform=transform,
            )
        )

    evidence_root = root / "preregistration-evidence"
    archive_path = evidence_root / "preregistration-bundle.zip"
    record_path = evidence_root / "preregistration-bundle.json"
    record = preregistration.build_bundle(
        source_root=source_root,
        entries=tuple(entries),
        archive_path=archive_path,
        record_path=record_path,
    )
    verification = preregistration.verify_bundle(
        archive_path=archive_path,
        record_path=record_path,
    )
    downloaded_path = evidence_root / "external-preregistration-redownload.zip"
    shutil.copyfile(archive_path, downloaded_path)
    metadata_path = evidence_root / "external-preregistration-metadata.json"
    _write_json(
        metadata_path,
        {
            "data": {
                "type": "registrations",
                "id": "abc12",
                "attributes": {
                    "date_registered": "2026-07-20T00:00:00Z",
                    "withdrawn": False,
                },
            }
        },
    )
    receipt = _with_hash(
        {
            "artifact_type": "q3_external_preregistration_receipt",
            "schema_version": 1,
            "service": "osf",
            "record_kind": "osf_registration",
            "record_status": "registered",
            "record_id": "abc12",
            "registered_at_utc": "2026-07-20T00:00:00Z",
            "public_record_url": "https://osf.io/abc12/",
            "metadata_url": "https://api.osf.io/v2/registrations/abc12/",
            "archive_download_url": (
                "https://osf.io/abc12/files/osfstorage/preregistration-bundle.zip"
            ),
            "registration_metadata_sha256": analysis._sha256_file(metadata_path),
            "bundle_binding": {
                "archive_sha256": verification["archive_sha256"],
                "archive_size_bytes": verification["archive_size_bytes"],
                "manifest_sha256": verification["manifest_sha256"],
                "manifest_entry_sha256": verification["manifest_entry_sha256"],
                "design_fingerprint_sha256": verification[
                    "design_fingerprint_sha256"
                ],
                "bundle_record_sha256": record["bundle_record_sha256"],
            },
        },
        "receipt_sha256",
    )
    receipt_path = evidence_root / "external-preregistration.json"
    _write_json(receipt_path, receipt)
    return (
        {
            "external_preregistration": receipt_path,
            "preregistration_archive": archive_path,
            "external_preregistration_metadata": metadata_path,
            "external_preregistration_redownload": downloaded_path,
            "preregistration_bundle": record_path,
        },
        verification,
    )


def _small_contract() -> analysis.FrozenContract:
    return analysis.FrozenContract(
        task_ids=("q01",),
        task_categories={"q01": "fixture"},
        task_oracle_families={"q01": "fixture"},
        task_requests={"q01": "Implement the fixture strategy."},
        bindings=analysis.frozen_input_bindings(),
    )


def _catalog_payload(
    provider_id: str,
    model: str,
    *,
    authorization_path: Path,
    collector_path: Path,
    observation_purpose: str = analysis.CATALOG_OBSERVATION_PURPOSE,
    request_started_at_utc: str = "2026-07-20T00:50:00.000+00:00",
    request_finished_at_utc: str = "2026-07-20T00:50:01.000+00:00",
    authorization_recorded_at_field: str = "recorded_at_utc",
    post_campaign_binding: Mapping[str, object] | None = None,
) -> dict[str, object]:
    provider_fields = {
        "qwen_official": (
            "Alibaba Cloud DashScope",
            "https://dashscope.aliyuncs.com/compatible-mode/v1/models",
            "DASHSCOPE_API_KEY",
        ),
        "deepseek_official": (
            "DeepSeek",
            "https://api.deepseek.com/models",
            "DEEPSEEK_API_KEY",
        ),
    }
    organization, endpoint, environment_name = provider_fields[provider_id]
    authorization = json.loads(authorization_path.read_text(encoding="utf-8"))
    payload: dict[str, object] = {
        "artifact_type": "q3_official_provider_catalog_manifest",
        "schema_version": 1,
        "provider_id": provider_id,
        "provider_organization": organization,
        "official_endpoint": endpoint,
        "request_method": "GET",
        "request_started_at_utc": request_started_at_utc,
        "request_finished_at_utc": request_finished_at_utc,
        "observed_at_utc": request_finished_at_utc,
        "elapsed_ms": 1000,
        "http_status": 200,
        "content_type": "application/json; charset=utf-8",
        "response_date_header": "Sun, 19 Jul 2026 00:00:01 GMT",
        "response_body_bytes": 128,
        "response_body_size_limit_bytes": 2_000_000,
        "decoded_response_body_sha256": "b" * 64,
        "response_body_retained": False,
        "credential_environment_variable": environment_name,
        "credential_value_retained": False,
        "authorization_header_retained": False,
        "raw_request_or_response_headers_retained": False,
        "generation_performed_by_catalog_request": False,
        "retry_count": 0,
        "selected_request_model": model,
        "selected_request_model_observed": True,
        "catalog_refresh_after_excluded_pilots": True,
        "selection_changed_by_refresh": False,
        "selection_rule": "Retain the model identifier frozen before the excluded pilots.",
        "formal_identity_limit": "The catalog binds a request identifier, not provider weights.",
        "observation_purpose": observation_purpose,
        "pagination_complete": True,
        "authorization_amendment": {
            "amendment_id": authorization["amendment_id"],
            "path": str(authorization_path.resolve()),
            "file_sha256": analysis._sha256_file(authorization_path),
            "self_sha256": authorization["amendment_sha256"],
            "recorded_at_utc": authorization[authorization_recorded_at_field],
        },
        "collector_file_sha256": analysis._sha256_file(collector_path),
    }
    if post_campaign_binding is not None:
        payload["post_campaign_binding"] = dict(post_campaign_binding)
    if provider_id == "qwen_official":
        payload.update(
            {
                "code_model_ids_observed": [model],
                "selection_made_before_generation_pilot": True,
            }
        )
    else:
        payload.update(
            {
                "models_observed": [
                    {"id": model, "object": "model", "owned_by": "deepseek"}
                ],
                "selection_made_before_any_deepseek_generation": True,
            }
        )
    return _with_hash(payload, "manifest_sha256")


def _write_small_campaign(
    root: Path,
    *,
    relative_predecessor: bool = False,
    credential_predecessor_case: str = "valid",
    repair_initial_source_sha256_override: str | None = None,
    attempt_identity_overrides: dict[
        tuple[str, int, str], dict[str, object]
    ] | None = None,
) -> None:
    contract = _small_contract()
    provider_hashes = {
        "qwen_official": "1" * 64,
        "deepseek_official": "2" * 64,
    }
    models = {
        "qwen_official": "qwen3-coder-plus-2025-09-23",
        "deepseek_official": "deepseek-v4-pro",
    }
    binding_root = root.parent / "formal-bindings"

    def file_binding(path: Path) -> dict[str, object]:
        return {"path": str(path.resolve()), "sha256": analysis._sha256_file(path)}

    def fixture_binding(name: str, payload: dict[str, object]) -> dict[str, object]:
        path = binding_root / f"{name}.json"
        _write_json(path, payload)
        return file_binding(path)

    correction_binding_path = (
        analysis.CREDENTIAL_CORRECTION_PATH.relative_to(analysis.ROOT).as_posix()
        if relative_predecessor
        else str(analysis.CREDENTIAL_CORRECTION_PATH.resolve())
    )
    credential_successor = {
        "artifact_type": "q3_official_api_protocol_amendment",
        "schema_version": 1,
        "amendment_id": analysis.CREDENTIAL_SUCCESSOR_ID,
        "status": "credential_governance_remediated_catalog_only_formal_generation_locked",
        "created_date": "2026-07-20",
        "recorded_at_utc": "2026-07-20T00:45:00Z",
        "amends": {
            "official_api_amendment_002j": {
                "path": correction_binding_path,
                "file_sha256": analysis.CREDENTIAL_CORRECTION_FILE_SHA256,
                "self_sha256": analysis.CREDENTIAL_CORRECTION_SELF_SHA256,
                "preserved_byte_for_byte": True,
            }
        },
        "preserved_audit_history": {
            "official_api_amendment_002i": {
                "path": analysis.INVALID_A002I_PATH.relative_to(
                    analysis.ROOT
                ).as_posix(),
                "file_sha256": analysis.INVALID_A002I_FILE_SHA256,
                "self_sha256": analysis.INVALID_A002I_SELF_SHA256,
                "preserved_byte_for_byte": True,
                "credential_attestation_admissible": False,
                "may_directly_unlock_a003": False,
            }
        },
        "post_a002j_user_confirmation": {
            "confirmation_received_after_a002j": True,
            "all_previously_exposed_deepseek_credentials_revoked_confirmed": True,
            "distinct_replacement_credential_created_confirmed": True,
            "replacement_credential_local_environment_only_confirmed": True,
            "replacement_environment_variable_name": "DEEPSEEK_API_KEY",
            "credential_value_received_in_confirmation": False,
            "credential_value_read_compared_retained_or_hashed_by_agent": False,
        },
        "non_retroactivity": {
            "prior_amendments_modified": False,
            "prior_catalog_or_pilot_evidence_modified_or_deleted": False,
            "excluded_pilots_reclassified_as_confirmatory": False,
            "formal_official_api_outcomes_observed_before_this_amendment": False,
            "formal_schedule_existed_at_this_amendment": False,
            "q3_a003_existed_at_this_amendment": False,
        },
        "admissibility": {
            "a002i_credential_attestation_admissible": False,
            "a002j_correction_preserved": True,
            "a002k_may_serve_as_credential_governance_predecessor_for_a003": True,
            "a002k_alone_may_unlock_a003": False,
            "existing_excluded_pilots_included_in_confirmatory_denominator": False,
        },
        "authorization_scope": {
            "authenticated_catalog_observation_calls_allowed": True,
            "formal_generation_authorized": False,
            "schedule_creation_authorized": False,
            "formal_authorization_requires_q3_a003": True,
            "credential_values_retained": False,
        },
        "execution_freeze_gate": {
            "credential_provenance_ready": True,
            "formal_model_generation_allowed": False,
            "ready_for_schedule": False,
            "schedule_creation_allowed": False,
        },
        "observability_at_freeze": {
            "formal_official_api_generation_attempt_count_observed_in_workspace": 0,
            "formal_schedule_exists": False,
            "q3_a003_exists": False,
        },
    }
    if credential_predecessor_case == "wrong_id":
        credential_successor["amendment_id"] = "Q3-A002i-post-correction-credential-rotation-confirmation"
    elif credential_predecessor_case == "wrong_status":
        credential_successor["status"] = "frozen_for_execution"
    elif credential_predecessor_case == "wrong_correction_binding":
        credential_successor["amends"]["official_api_amendment_002j"][
            "file_sha256"
        ] = "f" * 64
    elif credential_predecessor_case not in {"valid", "bad_self_hash", "a002i"}:
        raise AssertionError(
            f"unsupported credential predecessor case: {credential_predecessor_case}"
        )
    credential_successor = _with_hash(
        credential_successor,
        "amendment_sha256",
    )
    if credential_predecessor_case == "bad_self_hash":
        credential_successor["amendment_sha256"] = "f" * 64
    credential_successor_path = binding_root / "q3_official_api_amendment_002k.json"
    _write_json(credential_successor_path, credential_successor)
    collector_path = analysis.ROOT / "tools" / "paper_provider_catalog_snapshot.py"
    catalogs: dict[str, dict[str, object]] = {}
    for provider_id in analysis.PROVIDERS:
        catalog = _catalog_payload(
            provider_id,
            models[provider_id],
            authorization_path=credential_successor_path,
            collector_path=collector_path,
        )
        catalogs[provider_id] = fixture_binding(f"{provider_id}-catalog", catalog)
    pilot_freeze_path = (
        analysis.INVALID_A002I_PATH
        if credential_predecessor_case == "a002i"
        else credential_successor_path
    )
    pilot_freeze_binding_path = str(pilot_freeze_path.resolve())
    post_catalog_paths = {
        provider_id: (
            binding_root / f"{provider_id}-post-campaign-catalog.json"
        ).resolve()
        for provider_id in analysis.PROVIDERS
    }
    a003 = _with_hash(
        {
            "artifact_type": "q3_official_api_protocol_amendment",
            "schema_version": 1,
            "amendment_id": "Q3-A003-analysis-fixture",
            "status": "frozen_for_execution",
            "frozen_at_utc": "2026-07-20T01:00:00Z",
            "amends": {
                "pilot_freeze_amendment": {
                    "path": pilot_freeze_binding_path,
                    "file_sha256": analysis._sha256_file(pilot_freeze_path),
                    "preserved_byte_for_byte": True,
                }
            },
            "formal_execution": {
                "status": "frozen_for_execution",
                "formal_outcomes_observed_before_freeze": False,
                "provider_identity_gate": dict(
                    analysis.POST_CAMPAIGN_IDENTITY_GATE_CONTRACT
                ),
                "post_campaign_catalog_bindings": [
                    {
                        "provider_id": provider_id,
                        "path": str(post_catalog_paths[provider_id]),
                        "artifact_existed_at_a003_freeze": False,
                    }
                    for provider_id in analysis.PROVIDERS
                ],
            },
            "authorization_scope": {
                "formal_generation_authorized": True,
                "post_campaign_catalog_observation_authorized": True,
            },
            "execution_freeze_gate": {"ready_for_execution": True},
        },
        "amendment_sha256",
    )
    a003_path = binding_root / "q3_official_api_amendment_003.json"
    _write_json(a003_path, a003)
    schedule = _with_hash(
        {
            "artifact_type": "q3_counterbalanced_execution_schedule",
            "schema_version": 2,
            "seed": analysis.BOOTSTRAP_SEED,
            "protocol_sha256": analysis.FROZEN_PROTOCOL_FILE_SHA256,
            "amendment_sha256": analysis._sha256_file(a003_path),
            "tasks_sha256": analysis.FROZEN_TASKS_FILE_SHA256,
            "block_count": 2,
            "one_shot_cell_count": 4,
            "blocks": [
                {
                    "block_id": "q01-r01",
                    "condition_order": list(analysis.ARMS[:2]),
                    "replicate": 1,
                    "sequence": 1,
                    "task_id": "q01",
                },
                {
                    "block_id": "q01-r02",
                    "condition_order": list(reversed(analysis.ARMS[:2])),
                    "replicate": 2,
                    "sequence": 2,
                    "task_id": "q01",
                },
            ],
        },
        "allocation_sha256",
    )
    schedule_path = binding_root / "schedule.json"
    _write_json(schedule_path, schedule)
    frozen_paths = {
        "pilot_freeze_amendment": pilot_freeze_path,
        "protocol": analysis.ROOT / "paper" / "control_plane" / "q3_confirmatory_protocol.json",
        "tasks": analysis.DEFAULT_TASKS,
        "oracle_manifest": analysis.ROOT
        / "paper"
        / "control_plane"
        / "q3_oracle_manifest.json",
        "analysis_plan": analysis.DEFAULT_ANALYSIS_PLAN,
        "analysis_addendum": analysis.DEFAULT_ANALYSIS_ADDENDUM,
        "semantic_rubric": analysis.DEFAULT_SEMANTIC_RUBRIC,
        "official_api_adapter": analysis.ROOT / "tools" / "paper_official_api_experiment.py",
        "official_api_adapter_tests": analysis.ROOT
        / "tests"
        / "test_paper_official_api_experiment.py",
        "runtime_oracle": analysis.ROOT / "tools" / "paper_runtime_conformance.py",
        "runtime_oracle_tests": analysis.ROOT
        / "tests"
        / "test_paper_runtime_conformance.py",
        "formal_runner": analysis.ROOT / "tools" / "paper_official_api_formal.py",
        "formal_runner_tests": analysis.ROOT / "tests" / "test_paper_official_api_formal.py",
        "analysis_runner": Path(analysis.__file__).resolve(),
        "analysis_runner_tests": Path(__file__).resolve(),
        "blinded_review_runner": Path(review.__file__).resolve(),
        "blinded_review_runner_tests": analysis.ROOT
        / "tests"
        / "test_paper_q3_blinded_review.py",
        "local_model_adapter": analysis.ROOT
        / "tools"
        / "paper_local_model_experiment.py",
        "local_model_adapter_tests": analysis.ROOT
        / "tests"
        / "test_paper_local_model_experiment.py",
        "preregistration_runner": analysis.ROOT
        / "tools"
        / "paper_q3_preregistration_bundle.py",
        "preregistration_runner_tests": analysis.ROOT
        / "tests"
        / "test_paper_q3_preregistration_bundle.py",
        "catalog_collector": collector_path,
        "catalog_collector_tests": analysis.ROOT
        / "tests"
        / "test_paper_provider_catalog_snapshot.py",
        "schedule_generator": analysis.ROOT / "tools" / "paper_q3_experiment.py",
    }
    formal_bindings = {key: file_binding(path) for key, path in frozen_paths.items()}
    formal_bindings["qwen_catalog"] = catalogs["qwen_official"]
    formal_bindings["deepseek_catalog"] = catalogs["deepseek_official"]

    pilot_bindings: list[dict[str, object]] = []
    for provider_id in analysis.PROVIDERS:
        pilot_summary = _with_hash(
            {
                "artifact_type": "q3_official_api_excluded_pilot_summary",
                "schema_version": 1,
                "status": "completed_excluded",
                "runner_file_sha256": formal_bindings["official_api_adapter"][
                    "sha256"
                ],
                "amendment_file_sha256_at_pilot": "a" * 64,
                "provider_configuration_sha256": provider_hashes[provider_id],
            },
            "summary_sha256",
        )
        pilot_path = binding_root / f"{provider_id}-excluded-pilot.json"
        _write_json(pilot_path, pilot_summary)
        pilot_bindings.append(
            {
                "provider_id": provider_id,
                "path": str(pilot_path.resolve()),
                "sha256": analysis._sha256_file(pilot_path),
                "summary_sha256": pilot_summary["summary_sha256"],
                "runner_file_sha256": pilot_summary["runner_file_sha256"],
                "amendment_file_sha256_at_pilot": pilot_summary[
                    "amendment_file_sha256_at_pilot"
                ],
                "provider_configuration_sha256": provider_hashes[provider_id],
            }
        )
    preregistration_sources = {
        binding_id: (
            Path(str(formal_bindings[binding_id]["path"])),
            transform,
        )
        for binding_id, transform in formal.PREREGISTERED_BINDING_TRANSFORMS.items()
    }
    for pilot_binding in pilot_bindings:
        provider_id = str(pilot_binding["provider_id"])
        preregistration_sources[f"excluded_pilot_{provider_id}"] = (
            Path(str(pilot_binding["path"])),
            "pilot_summary_public",
        )
    preregistration_paths, preregistration_verification = _preregistration_fixture(
        binding_root,
        preregistration_sources,
    )
    design_fingerprint_sha256 = str(
        preregistration_verification["design_fingerprint_sha256"]
    )
    governance = {
        key: file_binding(path) for key, path in preregistration_paths.items()
    }

    material_paths = {
        "confirmation_runner_path": binding_root / "confirmation_runner.py",
        "confirmation_generator_path": binding_root / "confirmation_generator.py",
        "confirmation_fixture_manifest_path": binding_root / "confirmation_fixture.json",
    }
    for name, path in material_paths.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {name}\n", encoding="utf-8")
    material_hashes = {
        "confirmation_runner_file_sha256": analysis._sha256_file(
            material_paths["confirmation_runner_path"]
        ),
        "confirmation_generator_file_sha256": analysis._sha256_file(
            material_paths["confirmation_generator_path"]
        ),
        "confirmation_fixture_manifest_sha256": analysis._sha256_file(
            material_paths["confirmation_fixture_manifest_path"]
        ),
    }
    fixture_salt = hashlib.sha256(b"offline-analysis-custodian-salt").digest()
    sealed_package_path = binding_root / "hidden_fixture_sealed_package.bin"
    sealed_package_path.write_bytes(b"offline sealed confirmation package")
    sealed_package_binding = file_binding(sealed_package_path)
    custodian_commitment = _signed_custodian_commitment(
        {
            "artifact_type": "q3_hidden_fixture_custodian_commitment",
            "schema_version": 2,
            "status": "frozen_before_formal_generation",
            "custodian_id_sha256": "9" * 64,
            "identity_commitment_sha256": hashlib.sha256(
                b"offline-analysis-custodian-identity"
            ).hexdigest(),
            "independent_of_manuscript_authors_and_system_developers": True,
            "independent_of_semantic_reviewers": True,
            "no_conflict_of_interest": True,
            "design_fingerprint_sha256": design_fingerprint_sha256,
            "fixture_salted_commitment_sha256": hashlib.sha256(
                fixture_salt
                + b"\x00"
                + material_paths["confirmation_fixture_manifest_path"].read_bytes()
            ).hexdigest(),
            "sealed_confirmation_package_sha256": sealed_package_binding["sha256"],
            **material_hashes,
            "release_conditions": dict(formal.CUSTODIAN_RELEASE_CONDITIONS),
            "post_release_generation_prohibited": True,
            "fixture_payload_released_before_terminal_index": False,
            "prepared_at_utc": "2026-07-20T00:30:00Z",
        }
    )
    custodian_binding = fixture_binding(
        "hidden_fixture_custodian_commitment",
        custodian_commitment,
    )
    governance["hidden_fixture_sealed_package"] = sealed_package_binding
    governance["independent_reviewer_commitment_1"] = fixture_binding(
        "independent_reviewer_commitment_1",
        _reviewer_commitment(
            1,
            design_fingerprint_sha256=design_fingerprint_sha256,
        ),
    )
    governance["independent_reviewer_commitment_2"] = fixture_binding(
        "independent_reviewer_commitment_2",
        _reviewer_commitment(
            2,
            design_fingerprint_sha256=design_fingerprint_sha256,
        ),
    )
    governance["hidden_fixture_custodian_commitment"] = custodian_binding
    formal_bindings.update(governance)
    preregistration_receipt = json.loads(
        preregistration_paths["external_preregistration"].read_text(
            encoding="utf-8"
        )
    )
    campaign = {
        "artifact_type": "q3_official_api_formal_campaign_manifest",
        "schema_version": 1,
        "execution_mode": "official_formal",
        "formal_outcome_eligible": True,
        "pre_network_manifest": True,
        "network_dispatch_had_not_started_when_written": True,
        "created_at_utc": "2026-07-20T02:00:00Z",
        "formal_amendment": {
            "path": str(a003_path.resolve()),
            "file_sha256": analysis._sha256_file(a003_path),
            "amendment_sha256": a003["amendment_sha256"],
        },
        "derived_schedule": {
            "path": str(schedule_path.resolve()),
            "file_sha256": analysis._sha256_file(schedule_path),
            "allocation_sha256": schedule["allocation_sha256"],
            "seed": analysis.BOOTSTRAP_SEED,
            "generator_symbol": "tools.paper_q3_experiment.generate_counterbalanced_schedule",
            "generator_file_sha256": formal_bindings["schedule_generator"]["sha256"],
            "amendment_file_sha256": analysis._sha256_file(a003_path),
        },
        "bindings": formal_bindings,
        "excluded_pilot_bindings": pilot_bindings,
        "governance_freeze": {
            "a003_frozen_at_utc": "2026-07-20T01:00:00Z",
            "external_preregistration_registered_at_utc": "2026-07-20T00:00:00Z",
            "external_preregistration_receipt_sha256": preregistration_receipt[
                "receipt_sha256"
            ],
            "preregistration_design_fingerprint_sha256": design_fingerprint_sha256,
        },
        "providers": [
            {
                "provider_id": provider_id,
                "requested_model": models[provider_id],
                "provider_configuration_sha256": provider_hashes[provider_id],
            }
            for provider_id in analysis.PROVIDERS
        ],
    }
    campaign = _with_hash(campaign, "campaign_manifest_sha256")
    _write_json(root / "campaign_manifest.json", campaign)
    campaign_file_hash = analysis._sha256_file(root / "campaign_manifest.json")

    candidates: list[dict[str, object]] = []
    confirmation_stage_rows: list[dict[str, object]] = []
    one_shot_rows: list[dict[str, object]] = []
    repair_rows: list[dict[str, object]] = []
    ledger_attempts: list[dict[str, object]] = []
    ledger_by_provider: dict[str, dict[str, int]] = {}
    for provider_id in analysis.PROVIDERS:
        ledger_by_provider[provider_id] = {
            "logical_generation_call_count": 4,
            "physical_http_attempt_count": 4,
            "prompt_tokens": 40,
            "completion_tokens": 80,
            "total_tokens": 120,
        }

    for replicate in analysis.REPLICATES:
        order = (
            analysis.ARMS[:2] if replicate == 1 else tuple(reversed(analysis.ARMS[:2]))
        )
        for provider_id in analysis.PROVIDERS:
            block_id = f"q01-r{replicate:02d}"
            for arm in (*order, "contract_bounded_repair"):
                cell_dir = root / provider_id / arm / "q01" / f"r{replicate:02d}"
                source = f"# {provider_id}|{replicate}|{arm}\n"
                source_hash = hashlib.sha256(source.encode("utf-8")).hexdigest()
                report = _passing_diagnostic_report(source_hash)
                if arm == "contract_bounded_repair":
                    initial_source = (
                        f"# {provider_id}|{replicate}|contract_one_shot\n"
                    )
                    initial_source_hash = hashlib.sha256(
                        initial_source.encode("utf-8")
                    ).hexdigest()
                    terminal: dict[str, object] = {
                        "artifact_type": "q3_official_api_repair_cell",
                        "schema_version": 1,
                        "provider_id": provider_id,
                        "provider_configuration_sha256": provider_hashes[provider_id],
                        "initial_source_sha256": (
                            repair_initial_source_sha256_override
                            or initial_source_hash
                        ),
                        "final_source": source,
                        "final_source_sha256": source_hash,
                        "repairs_used": 0,
                        "diagnostic_report": report,
                    }
                else:
                    terminal = {
                        "artifact_type": "q3_official_api_cell",
                        "schema_version": 1,
                        "provider_id": provider_id,
                        "provider_configuration_sha256": provider_hashes[provider_id],
                        "usable_terminal_record": True,
                        "response": {"code": source},
                        "source_sha256": source_hash,
                        "diagnostic_report": report,
                    }
                    identity_override = (attempt_identity_overrides or {}).get(
                        (provider_id, replicate, arm),
                        {},
                    )
                    response_model = identity_override.get(
                        "response_model", models[provider_id]
                    )
                    system_fingerprint = identity_override.get(
                        "system_fingerprint", f"fp_{provider_id}"
                    )
                    response_id = f"response-{provider_id}-r{replicate:02d}-{arm}"
                    provider_request_ids = {
                        "request-id": f"request-{provider_id}-r{replicate:02d}-{arm}",
                        "x-request-id": None,
                    }
                    attempt = {
                        "artifact_type": "q3_official_api_attempt",
                        "schema_version": 1,
                        "provider_id": provider_id,
                        "requested_model": models[provider_id],
                        "response_model": response_model,
                        "response_id": response_id,
                        "system_fingerprint": system_fingerprint,
                        "provider_request_ids": provider_request_ids,
                        "started_at_utc": "2026-07-19T00:00:00Z",
                        "finished_at_utc": "2026-07-19T00:00:01Z",
                        "elapsed_sec": 1.0,
                        "http_status": 200,
                        "transport_failure": False,
                        "usage": {
                            "prompt_tokens": 10,
                            "completion_tokens": 20,
                            "total_tokens": 30,
                        },
                        "usage_binding_errors": [],
                    }
                    attempt_path = cell_dir / "attempts" / "a01" / "attempt.json"
                    _write_json(
                        attempt_path.parent / "request.json",
                        {
                            "artifact_type": "q3_official_api_request",
                            "schema_version": 1,
                        },
                    )
                    _write_json(attempt_path, attempt)
                    ledger_attempts.append(
                        {
                            "path": attempt_path.relative_to(root).as_posix(),
                            "provider_id": provider_id,
                            "requested_model": models[provider_id],
                            "response_model": response_model,
                            "response_id": response_id,
                            "system_fingerprint": system_fingerprint,
                            "provider_request_ids": provider_request_ids,
                            "started_at_utc": "2026-07-19T00:00:00Z",
                            "finished_at_utc": "2026-07-19T00:00:01Z",
                            "http_status": 200,
                            "transport_failure": False,
                            "usage": {
                                "prompt_tokens": 10,
                                "completion_tokens": 20,
                                "total_tokens": 30,
                            },
                            "usage_binding_errors": [],
                        }
                    )
                _write_json(cell_dir / "cell.json", terminal)
                terminal_hash = analysis._sha256_file(cell_dir / "cell.json")
                claim_key = hashlib.sha256(f"claim|{source_hash}".encode()).hexdigest()
                claim = {
                    "artifact_type": "q3_official_api_formal_confirmation_claim",
                    "schema_version": 1,
                    "source_sha256": source_hash,
                    "task_id": "q01",
                    "oracle_family": "fixture",
                    "candidate_bindings": [
                        {
                            "provider_id": provider_id,
                            "provider_configuration_sha256": provider_hashes[provider_id],
                            "arm": arm,
                            "block_id": block_id,
                            "task_id": "q01",
                            "replicate": replicate,
                            "terminal_sha256": terminal_hash,
                        }
                    ],
                    "confirmation_passed": True,
                }
                claim = _with_hash(claim, "claim_sha256")
                _write_json(root / "confirmation_claims" / claim_key / "claim.json", claim)
                confirmation = {
                    "artifact_type": "q3_official_api_candidate_confirmation",
                    "schema_version": 2,
                    "provider_id": provider_id,
                    "provider_configuration_sha256": provider_hashes[provider_id],
                    "arm": arm,
                    "block_id": block_id,
                    "task_id": "q01",
                    "oracle_family": "fixture",
                    "replicate": replicate,
                    "source_sha256": source_hash,
                    "terminal_sha256": terminal_hash,
                    "diagnostic_passed": True,
                    "confirmation_passed": True,
                    "all_required_endpoints_passed": True,
                    "confirmation_claim_key": claim_key,
                    "confirmation_claim_sha256": claim["claim_sha256"],
                }
                _write_json(cell_dir / "confirmation.json", confirmation)
                candidate = {
                    "provider_id": provider_id,
                    "provider_configuration_sha256": provider_hashes[provider_id],
                    "arm": arm,
                    "block_id": block_id,
                    "task_id": "q01",
                    "oracle_family": "fixture",
                    "replicate": replicate,
                    "terminal_sha256": terminal_hash,
                    "source_sha256": source_hash,
                    "diagnostic_report_sha256": analysis._stable_hash(report),
                    "diagnostic_passed": True,
                }
                candidates.append(candidate)
                confirmation_stage_rows.append(
                    {
                        "provider_id": provider_id,
                        "arm": arm,
                        "block_id": block_id,
                        "task_id": "q01",
                        "replicate": replicate,
                        "diagnostic_passed": True,
                        "confirmation_passed": True,
                        "all_required_endpoints_passed": True,
                        "confirmation_claim_key": claim_key,
                    }
                )
                stage_row = {
                    "sequence": replicate,
                    "block_id": block_id,
                    "provider_id": provider_id,
                    "provider_configuration_sha256": provider_hashes[provider_id],
                    "task_id": "q01",
                    "replicate": replicate,
                    "arm": arm,
                    "terminal_file_sha256": terminal_hash,
                }
                if arm == "contract_bounded_repair":
                    stage_row.update({"repairs_used": 0, "diagnostic_passed": True})
                    repair_rows.append(stage_row)
                else:
                    stage_row.update(
                        {
                            "attempt_count": 1,
                            "usable_terminal_record": True,
                            "diagnostic_passed": True,
                        }
                    )
                    one_shot_rows.append(stage_row)

    one_stage = _with_hash(
        {
            "artifact_type": "q3_official_api_one_shot_stage",
            "schema_version": 1,
            "campaign_manifest_file_sha256": campaign_file_hash,
            "row_count": len(one_shot_rows),
            "rows": one_shot_rows,
        },
        "stage_sha256",
    )
    repair_stage = _with_hash(
        {
            "artifact_type": "q3_official_api_repair_stage",
            "schema_version": 1,
            "campaign_manifest_file_sha256": campaign_file_hash,
            "row_count": len(repair_rows),
            "rows": repair_rows,
        },
        "stage_sha256",
    )
    _write_json(root / "one_shot_stage.json", one_stage)
    _write_json(root / "repair_stage.json", repair_stage)
    generation_stage = _with_hash(
        {
            "artifact_type": "q3_official_api_generation_stage",
            "schema_version": 1,
            "execution_mode": "official_formal",
            "formal_outcome_eligible": True,
            "campaign_manifest_file_sha256": campaign_file_hash,
            "terminal_policy_cell_count": contract.planned_cell_count,
        },
        "stage_sha256",
    )
    _write_json(root / "generation_stage.json", generation_stage)
    deviations = _with_hash(
        {
            "artifact_type": "q3_official_api_campaign_deviations",
            "schema_version": 1,
            "execution_mode": "official_formal",
            "formal_outcome_eligible": True,
            "campaign_manifest_file_sha256": campaign_file_hash,
            "generation_stage_file_sha256": analysis._sha256_file(
                root / "generation_stage.json"
            ),
            "generation_stage_sha256": generation_stage["stage_sha256"],
            "terminal_generation_complete": True,
            "planned_policy_cell_count": contract.planned_cell_count,
            "terminal_policy_cell_count": contract.planned_cell_count,
            "campaign_incomplete": False,
            "deviation_count": 0,
            "deviations": [],
            "interruption_interval_count": 0,
            "interruption_intervals": [],
            "transport_pause_receipts": [],
        },
        "deviations_sha256",
    )
    _write_json(root / "campaign_deviations.json", deviations)
    terminal_index = _with_hash(
        {
            "artifact_type": "q3_official_api_terminal_candidate_index",
            "schema_version": 1,
            "experiment_bindings": {
                "analysis_plan_sha256": analysis.FROZEN_ANALYSIS_PLAN_FILE_SHA256,
                "analysis_addendum_sha256": analysis.FROZEN_ANALYSIS_ADDENDUM_FILE_SHA256,
                "tasks_sha256": analysis.FROZEN_TASKS_FILE_SHA256,
                "semantic_rubric_sha256": analysis.FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
            },
            "candidate_count": len(candidates),
            "candidates": candidates,
        },
        "terminal_index_sha256",
    )
    _write_json(root / "terminal_candidate_index.json", terminal_index)
    confirmation_commitment_sha256 = analysis._stable_hash(
        {
            "oracle_manifest_sha256": formal_bindings["oracle_manifest"]["sha256"],
            "runtime_oracle_sha256": formal_bindings["runtime_oracle"]["sha256"],
            "custodian_commitment_file_sha256": custodian_binding["sha256"],
            "custodian_commitment_sha256": custodian_commitment["commitment_sha256"],
            **material_hashes,
            "endpoint": "confirmation",
        }
    )
    release = _with_hash(
        {
            "artifact_type": "q3_official_api_confirmation_custodian_release",
            "schema_version": 2,
            "status": "released_after_terminal_index_validation",
            "execution_mode": "official_formal",
            "campaign_manifest_file_sha256": campaign_file_hash,
            "terminal_index_file_sha256": analysis._sha256_file(
                root / "terminal_candidate_index.json"
            ),
            "terminal_index_sha256": terminal_index["terminal_index_sha256"],
            "campaign_deviations_file_sha256": analysis._sha256_file(
                root / "campaign_deviations.json"
            ),
            "confirmation_commitment_sha256": confirmation_commitment_sha256,
            "custodian_commitment_file_sha256": custodian_binding["sha256"],
            "custodian_commitment_sha256": custodian_commitment["commitment_sha256"],
            "custodian_id_sha256": custodian_commitment["custodian_id_sha256"],
            "identity_commitment_sha256": custodian_commitment[
                "identity_commitment_sha256"
            ],
            "public_key_fingerprint_sha256": custodian_commitment[
                "public_key_fingerprint_sha256"
            ],
            "design_fingerprint_sha256": custodian_commitment[
                "design_fingerprint_sha256"
            ],
            "fixture_salted_commitment_sha256": custodian_commitment[
                "fixture_salted_commitment_sha256"
            ],
            "sealed_confirmation_package_sha256": custodian_commitment[
                "sealed_confirmation_package_sha256"
            ],
            "sealed_confirmation_package_file_sha256": sealed_package_binding[
                "sha256"
            ],
            **material_hashes,
            **{key: str(path.resolve()) for key, path in material_paths.items()},
            "release_conditions": dict(formal.CUSTODIAN_RELEASE_CONDITIONS),
            "post_release_generation_prohibited": True,
            "confirmation_material_released": True,
            "attestation": "Fixture custodian validated the frozen terminal index.",
            "released_at_utc": "2026-07-20T03:00:00Z",
            "fixture_commitment_salt_base64url": _base64url(fixture_salt),
        },
        "release_sha256",
    )
    _write_json(root / "custodian_release.json", release)
    confirmation_protocol_sha256 = analysis._stable_hash(
        {
            "confirmation_commitment_sha256": confirmation_commitment_sha256,
            "custodian_release_file_sha256": analysis._sha256_file(
                root / "custodian_release.json"
            ),
            "custodian_release_sha256": release["release_sha256"],
            **material_hashes,
            "endpoint": "confirmation",
        }
    )
    for confirmation_path in sorted(
        root.rglob("confirmation.json"), key=lambda path: path.as_posix().casefold()
    ):
        confirmation = json.loads(confirmation_path.read_text(encoding="utf-8"))
        old_claim_key = confirmation["confirmation_claim_key"]
        old_claim_path = root / "confirmation_claims" / old_claim_key / "claim.json"
        claim = json.loads(old_claim_path.read_text(encoding="utf-8"))
        claim.pop("claim_sha256", None)
        claim["confirmation_protocol_sha256"] = confirmation_protocol_sha256
        claim["confirmation_bindings"] = dict(material_hashes)
        claim = _with_hash(claim, "claim_sha256")
        new_claim_key = analysis._stable_hash(
            {
                "source_sha256": confirmation["source_sha256"],
                "task_id": confirmation["task_id"],
                "oracle_family": confirmation["oracle_family"],
                "confirmation_protocol_sha256": confirmation_protocol_sha256,
            }
        )
        _write_json(
            root / "confirmation_claims" / new_claim_key / "claim.json",
            claim,
        )
        confirmation["confirmation_claim_key"] = new_claim_key
        confirmation["confirmation_claim_sha256"] = claim["claim_sha256"]
        confirmation["terminal_index_sha256"] = terminal_index["terminal_index_sha256"]
        confirmation["custodian_release_sha256"] = release["release_sha256"]
        _write_json(confirmation_path, confirmation)
        for row in confirmation_stage_rows:
            if (
                row["task_id"] == confirmation["task_id"]
                and row["provider_id"] == confirmation["provider_id"]
                and row["replicate"] == confirmation["replicate"]
                and row["arm"] == confirmation["arm"]
            ):
                row["confirmation_claim_key"] = new_claim_key
                break
    confirmation_stage = _with_hash(
        {
            "artifact_type": "q3_official_api_confirmation_stage",
            "schema_version": 1,
            "campaign_manifest_file_sha256": campaign_file_hash,
            "terminal_index_file_sha256": analysis._sha256_file(
                root / "terminal_candidate_index.json"
            ),
            "custodian_release_file_sha256": analysis._sha256_file(
                root / "custodian_release.json"
            ),
            "candidate_count": len(confirmation_stage_rows),
            "unique_claim_count": len(confirmation_stage_rows),
            "rows": confirmation_stage_rows,
        },
        "stage_sha256",
    )
    _write_json(root / "confirmation_stage.json", confirmation_stage)
    ledger_attempts.sort(key=lambda row: str(row["path"]).casefold())
    ledger = _with_hash(
        {
            "artifact_type": "q3_official_api_formal_token_ledger",
            "schema_version": 1,
            "usage_complete": True,
            "logical_generation_call_count": 8,
            "physical_http_attempt_count": 8,
            "token_totals": {
                "prompt_tokens": 80,
                "completion_tokens": 160,
                "total_tokens": 240,
            },
            "by_provider": ledger_by_provider,
            "attempts": ledger_attempts,
        },
        "token_ledger_sha256",
    )
    _write_json(root / "token_ledger.json", ledger)
    post_campaign_binding = analysis._post_campaign_state_binding(root)
    post_catalogs: dict[str, dict[str, object]] = {}
    for provider_id in analysis.PROVIDERS:
        post_catalog = _catalog_payload(
            provider_id,
            models[provider_id],
            authorization_path=a003_path,
            collector_path=collector_path,
            observation_purpose=(
                analysis.POST_CAMPAIGN_CATALOG_OBSERVATION_PURPOSE
            ),
            request_started_at_utc="2026-07-20T04:00:00.000+00:00",
            request_finished_at_utc="2026-07-20T04:00:01.000+00:00",
            authorization_recorded_at_field="frozen_at_utc",
            post_campaign_binding=post_campaign_binding,
        )
        _write_json(post_catalog_paths[provider_id], post_catalog)
        post_catalogs[provider_id] = post_catalog
    formal_provider_identity = {
        provider_id: {
            "frozen_requested_model": models[provider_id],
            "requested_models_observed": [models[provider_id]],
            "response_models_observed": [models[provider_id]],
            "successful_identity_response_count": 4,
            "response_ids_present_count": 4,
            "system_fingerprint_status": "continuous",
            "system_fingerprints_observed": [f"fp_{provider_id}"],
            "system_fingerprint_coverage_count": 4,
            "last_attempt_finished_at_utc": "2026-07-19T00:00:01Z",
            "identity_continuity_passed": True,
        }
        for provider_id in analysis.PROVIDERS
    }
    archived_pre_catalogs: dict[str, dict[str, object]] = {}
    archived_post_catalogs: dict[str, dict[str, object]] = {}
    for provider_id in analysis.PROVIDERS:
        pre_source_path = Path(str(catalogs[provider_id]["path"]))
        pre_manifest = json.loads(pre_source_path.read_text(encoding="utf-8"))
        pre_evidence_path = (
            root / "provider_catalogs" / "pre_campaign" / f"{provider_id}.json"
        )
        _write_json(pre_evidence_path, pre_manifest)
        archived_pre_catalogs[provider_id] = {
            "evidence_path": pre_evidence_path.relative_to(root).as_posix(),
            "evidence_file_sha256": analysis._sha256_file(pre_evidence_path),
            "source_file_sha256": analysis._sha256_file(pre_source_path),
            "manifest_sha256": pre_manifest["manifest_sha256"],
            "observed_at_utc": pre_manifest["observed_at_utc"],
            "selected_request_model": pre_manifest["selected_request_model"],
            "selected_request_model_observed": True,
            "observation_purpose": analysis.CATALOG_OBSERVATION_PURPOSE,
        }
        post_evidence_path = (
            root / "provider_catalogs" / "post_campaign" / f"{provider_id}.json"
        )
        _write_json(post_evidence_path, post_catalogs[provider_id])
        frozen_post_path = str(post_catalog_paths[provider_id].resolve())
        archived_post_catalogs[provider_id] = {
            "evidence_path": post_evidence_path.relative_to(root).as_posix(),
            "evidence_file_sha256": analysis._sha256_file(post_evidence_path),
            "source_file_sha256": analysis._sha256_file(
                post_catalog_paths[provider_id]
            ),
            "manifest_sha256": post_catalogs[provider_id]["manifest_sha256"],
            "observed_at_utc": post_catalogs[provider_id]["observed_at_utc"],
            "selected_request_model": post_catalogs[provider_id][
                "selected_request_model"
            ],
            "selected_request_model_observed": True,
            "observation_purpose": (
                analysis.POST_CAMPAIGN_CATALOG_OBSERVATION_PURPOSE
            ),
            "a003_frozen_path_sha256": analysis._sha256_bytes(
                frozen_post_path.encode("utf-8")
            ),
        }
    identity_gate = _with_hash(
        {
            "artifact_type": "q3_official_api_provider_identity_gate",
            "schema_version": 1,
            "campaign_manifest_file_sha256": campaign_file_hash,
            "generation_stage_file_sha256": analysis._sha256_file(
                root / "generation_stage.json"
            ),
            "token_ledger_sha256": ledger["token_ledger_sha256"],
            "attempt_identity_sha256": analysis._stable_hash(ledger_attempts),
            "a003_authorization": {
                "path": str(a003_path.resolve()),
                "file_sha256": analysis._sha256_file(a003_path),
                "self_sha256": a003["amendment_sha256"],
                "frozen_at_utc": a003["frozen_at_utc"],
            },
            "pre_campaign_catalogs": archived_pre_catalogs,
            "post_campaign_catalogs": archived_post_catalogs,
            "post_campaign_binding": post_campaign_binding,
            "provider_identity": formal_provider_identity,
            "post_campaign_catalog_observation_purpose": (
                analysis.POST_CAMPAIGN_CATALOG_OBSERVATION_PURPOSE
            ),
            "identity_interrupted": False,
            "gate_passed": True,
        },
        "identity_gate_sha256",
    )
    _write_json(root / "provider_identity_gate.json", identity_gate)
    completion = _with_hash(
        {
            "artifact_type": "q3_official_api_formal_campaign_completion",
            "schema_version": 1,
            "status": "complete",
            "execution_mode": "official_formal",
            "formal_outcome_eligible": True,
            "campaign_manifest_file_sha256": campaign_file_hash,
            "generation_stage_file_sha256": analysis._sha256_file(
                root / "generation_stage.json"
            ),
            "one_shot_stage_file_sha256": analysis._sha256_file(
                root / "one_shot_stage.json"
            ),
            "repair_stage_file_sha256": analysis._sha256_file(root / "repair_stage.json"),
            "campaign_deviations_file_sha256": analysis._sha256_file(
                root / "campaign_deviations.json"
            ),
            "terminal_index_file_sha256": analysis._sha256_file(
                root / "terminal_candidate_index.json"
            ),
            "custodian_release_file_sha256": analysis._sha256_file(
                root / "custodian_release.json"
            ),
            "confirmation_stage_file_sha256": analysis._sha256_file(
                root / "confirmation_stage.json"
            ),
            "token_ledger_file_sha256": analysis._sha256_file(root / "token_ledger.json"),
            "provider_identity_gate_file_sha256": analysis._sha256_file(
                root / "provider_identity_gate.json"
            ),
            "planned_policy_cell_count": contract.planned_cell_count,
            "confirmed_policy_cell_count": contract.planned_cell_count,
        },
        "completion_sha256",
    )
    _write_json(root / "campaign_completion.json", completion)
    evidence_files = [
        {
            "path": path.relative_to(root).as_posix(),
            "size_bytes": path.stat().st_size,
            "sha256": analysis._sha256_file(path),
        }
        for path in sorted(root.rglob("*"), key=lambda item: item.as_posix().casefold())
        if path.is_file() and path.name != "evidence_manifest.json"
    ]
    evidence = _with_hash(
        {
            "artifact_type": "q3_official_api_formal_recursive_evidence_manifest",
            "schema_version": 1,
            "excluded_paths": ["evidence_manifest.json"],
            "files": evidence_files,
        },
        "evidence_manifest_sha256",
    )
    _write_json(root / "evidence_manifest.json", evidence)


def _rehash_json_artifact(path: Path, hash_field: str) -> dict[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload.pop(hash_field, None)
    payload = _with_hash(payload, hash_field)
    _write_json(path, payload)
    return payload


def _rewrite_campaign_evidence_manifest(root: Path) -> None:
    evidence_files = [
        {
            "path": path.relative_to(root).as_posix(),
            "size_bytes": path.stat().st_size,
            "sha256": analysis._sha256_file(path),
        }
        for path in sorted(root.rglob("*"), key=lambda item: item.as_posix().casefold())
        if path.is_file() and path.name != "evidence_manifest.json"
    ]
    evidence = _with_hash(
        {
            "artifact_type": "q3_official_api_formal_recursive_evidence_manifest",
            "schema_version": 1,
            "excluded_paths": ["evidence_manifest.json"],
            "files": evidence_files,
        },
        "evidence_manifest_sha256",
    )
    _write_json(root / "evidence_manifest.json", evidence)


def _rebind_completion_after_identity_mutation(root: Path) -> None:
    completion_path = root / "campaign_completion.json"
    completion = json.loads(completion_path.read_text(encoding="utf-8"))
    completion["token_ledger_file_sha256"] = analysis._sha256_file(
        root / "token_ledger.json"
    )
    completion["provider_identity_gate_file_sha256"] = analysis._sha256_file(
        root / "provider_identity_gate.json"
    )
    completion.pop("completion_sha256", None)
    _write_json(
        completion_path,
        _with_hash(completion, "completion_sha256"),
    )
    _rewrite_campaign_evidence_manifest(root)


@pytest.mark.parametrize(
    ("provider_id", "case"),
    (
        ("qwen_official", "endpoint"),
        ("qwen_official", "method"),
        ("qwen_official", "numeric_type_smuggling"),
        ("qwen_official", "body_hash_format"),
        ("qwen_official", "non_utc_start"),
        ("qwen_official", "time_reversal"),
        ("qwen_official", "authorization_retained"),
        ("qwen_official", "generation_performed"),
        ("qwen_official", "selected_not_observed"),
        ("qwen_official", "selected_model_alias"),
        ("qwen_official", "duplicate_models"),
        ("qwen_official", "unsorted_models"),
        ("deepseek_official", "duplicate_models"),
        ("deepseek_official", "unsorted_models"),
        ("deepseek_official", "provider_model_projection"),
    ),
)
def test_analysis_catalog_rejects_rehashed_semantic_tampering(
    tmp_path: Path,
    provider_id: str,
    case: str,
) -> None:
    model = str(analysis.CATALOG_PROVIDER_CONTRACTS[provider_id]["selected_request_model"])
    authorization = _with_hash(
        {
            "artifact_type": "q3_official_api_protocol_amendment",
            "schema_version": 1,
            "amendment_id": analysis.CATALOG_AUTHORIZATION_AMENDMENT_ID,
            "recorded_at_utc": "2026-07-20T00:45:00Z",
            "authorization_scope": {
                "authenticated_catalog_observation_calls_allowed": True,
                "formal_generation_authorized": False,
                "schedule_creation_authorized": False,
            },
            "execution_freeze_gate": {"formal_model_generation_allowed": False},
        },
        "amendment_sha256",
    )
    authorization_path = tmp_path / "authorization.json"
    _write_json(authorization_path, authorization)
    collector_path = analysis.ROOT / "tools" / "paper_provider_catalog_snapshot.py"
    payload = _catalog_payload(
        provider_id,
        model,
        authorization_path=authorization_path,
        collector_path=collector_path,
    )
    if case == "endpoint":
        payload["official_endpoint"] = "https://example.invalid/models"
    elif case == "method":
        payload["request_method"] = "POST"
    elif case == "numeric_type_smuggling":
        payload["schema_version"] = 1.0
    elif case == "body_hash_format":
        payload["decoded_response_body_sha256"] = "B" * 64
    elif case == "non_utc_start":
        payload["request_started_at_utc"] = "2026-07-19T08:00:00+08:00"
    elif case == "time_reversal":
        payload["request_started_at_utc"] = "2026-07-19T00:00:02Z"
    elif case == "authorization_retained":
        payload["authorization_header_retained"] = True
    elif case == "generation_performed":
        payload["generation_performed_by_catalog_request"] = True
    elif case == "selected_not_observed":
        payload["selected_request_model_observed"] = False
    elif case == "selected_model_alias":
        payload["selected_request_model"] = f"{model}-alias"
    elif case in {"duplicate_models", "unsorted_models"}:
        if provider_id == "qwen_official":
            other = "zz-test-coder"
            payload["code_model_ids_observed"] = (
                [model, model]
                if case == "duplicate_models"
                else [other, model]
            )
        else:
            selected = {"id": model, "object": "model"}
            other = {"id": "zz-test-model", "object": "model"}
            payload["models_observed"] = (
                [selected, selected]
                if case == "duplicate_models"
                else [other, selected]
            )
    elif case == "provider_model_projection":
        payload["code_model_ids_observed"] = [model]
        payload.pop("models_observed")
    else:
        raise AssertionError(f"unsupported catalog attack case: {case}")
    payload.pop("manifest_sha256")
    payload["manifest_sha256"] = analysis._stable_hash(payload)
    path = tmp_path / f"{provider_id}.json"
    _write_json(path, payload)

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="provider catalog is invalid",
    ):
        analysis._validate_catalog(
            path,
            provider_id=provider_id,
            requested_model=model,
            authorization_path=authorization_path,
            collector_path=collector_path,
        )


def test_completed_campaign_exports_cells_and_rejects_tampering(tmp_path: Path) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    contract = _small_contract()

    payload = analysis.build_analysis_input_from_campaign(
        campaign_root, contract=contract
    )
    assert len(payload["cells"]) == 12
    assert payload["campaign_evidence"]["request_accounting"][
        "physical_http_attempt_count"
    ] == 8
    assert payload["campaign_evidence"]["request_accounting"]["token_totals"] == {
        "prompt_tokens": 80,
        "completion_tokens": 160,
        "total_tokens": 240,
    }
    identity_rows = payload["campaign_evidence"]["attempt_identity_projection"]
    assert payload["campaign_evidence"]["attempt_identity_projection_count"] == 8
    assert len(identity_rows) == 8
    assert set(identity_rows[0]) == set(analysis.ATTEMPT_IDENTITY_PROJECTION_KEYS)
    assert all(row["response_model"] for row in identity_rows)
    assert all(row["response_id"] for row in identity_rows)
    assert all(row["provider_request_ids"]["request-id"] for row in identity_rows)
    qwen_identity = payload["campaign_evidence"]["provider_identity"][
        "qwen_official"
    ]
    assert qwen_identity["system_fingerprints_observed"] == [
        "fp_qwen_official"
    ]
    assert qwen_identity["response_model_mismatch_attempt_count"] == 0
    assert qwen_identity["system_fingerprint_consistent"] is True
    assert qwen_identity["confirmatory_identity_eligible"] is True
    cells = analysis.validate_analysis_input(payload, contract)
    assert len(cells) == 12
    assert sum(cell.generation_elapsed_sec or 0.0 for cell in cells) == 8.0
    assert all(cell.diagnostic_layers is not None for cell in cells)
    unverified = analysis.analyze_official_study(payload, contract=contract)
    assert unverified["confirmatory_campaign_integrity_bound"] is False
    assert unverified["primary_decision"]["claim_status"] == "descriptive_nonconfirmatory"
    report = analysis.analyze_official_study(
        payload,
        contract=contract,
        verified_campaign_root=campaign_root,
    )
    assert report["confirmatory_campaign_integrity_bound"] is True
    assert report["campaign_root_revalidated"] is True
    assert report["provider_identity_gate"]["status"] == "passed"
    assert report["provider_identity_gate"]["confirmatory_identity_eligible"] is True
    assert report["status"] == "deterministic_campaign_analysis_complete"
    layers = report["diagnostic_layers"]
    assert layers["status"] == (
        "available_from_validated_terminal_diagnostic_reports"
    )
    assert layers["observed_layer_projections"] == 12
    for layer_id in analysis.DIAGNOSTIC_LAYER_IDS:
        assert layers["by_layer"][layer_id]["overall"] == {
            "successes": 12,
            "denominator": 12,
            "rate": 1.0,
            "percentage": 100.0,
        }
        assert layers["by_layer"][layer_id]["by_provider_and_arm"][
            "qwen_official"
        ]["contract_bounded_repair"]["denominator"] == 2
    layer_transitions = report["repair_transitions"]["diagnostic_layers"]
    assert layer_transitions["status"] == (
        "available_from_validated_terminal_diagnostic_reports"
    )
    assert layer_transitions["by_layer"]["static_security_accepted"][
        "overall"
    ]["counts"] == {
        "fail_to_fail": 0,
        "fail_to_pass": 0,
        "pass_to_fail": 0,
        "pass_to_pass": 4,
    }
    analysis.validate_report_self_hash(report)

    missing_layers = json.loads(json.dumps(payload))
    del missing_layers["cells"][0]["diagnostic_layers"]
    _rehash_analysis_input(missing_layers)
    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="diagnostic-layer coverage|require diagnostic-layer projections",
    ):
        analysis.validate_analysis_input(missing_layers, contract)

    cell_path = next(campaign_root.rglob("cell.json"))
    cell_path.write_text(cell_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(analysis.OfficialAnalysisContractError, match="file binding differs"):
        analysis.build_analysis_input_from_campaign(campaign_root, contract=contract)


def test_token_ledger_response_identity_cannot_be_rehashed_away(
    tmp_path: Path,
) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    ledger_path = campaign_root / "token_ledger.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    ledger["attempts"][0]["response_id"] = "rehashed-ledger-only-response-id"
    ledger.pop("token_ledger_sha256")
    ledger = _with_hash(ledger, "token_ledger_sha256")
    _write_json(ledger_path, ledger)

    gate_path = campaign_root / "provider_identity_gate.json"
    gate = json.loads(gate_path.read_text(encoding="utf-8"))
    gate["token_ledger_sha256"] = ledger["token_ledger_sha256"]
    gate["attempt_identity_sha256"] = analysis._stable_hash(ledger["attempts"])
    gate.pop("identity_gate_sha256")
    _write_json(gate_path, _with_hash(gate, "identity_gate_sha256"))
    _rebind_completion_after_identity_mutation(campaign_root)

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="token ledger attempt binding differs",
    ):
        analysis.build_analysis_input_from_campaign(
            campaign_root,
            contract=_small_contract(),
        )


def test_rehashed_post_campaign_alias_drift_cannot_bypass_identity_gate(
    tmp_path: Path,
) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    catalog_path = (
        campaign_root
        / "provider_catalogs"
        / "post_campaign"
        / "qwen_official.json"
    )
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    drifted_model = "qwen3-coder-drifted-alias"
    catalog["selected_request_model"] = drifted_model
    catalog["code_model_ids_observed"] = [drifted_model]
    catalog.pop("manifest_sha256")
    catalog = _with_hash(catalog, "manifest_sha256")
    _write_json(catalog_path, catalog)

    gate_path = campaign_root / "provider_identity_gate.json"
    gate = json.loads(gate_path.read_text(encoding="utf-8"))
    qwen_post = gate["post_campaign_catalogs"]["qwen_official"]
    qwen_post["evidence_file_sha256"] = analysis._sha256_file(catalog_path)
    qwen_post["source_file_sha256"] = analysis._sha256_file(catalog_path)
    qwen_post["manifest_sha256"] = catalog["manifest_sha256"]
    qwen_post["selected_request_model"] = drifted_model
    gate.pop("identity_gate_sha256")
    _write_json(gate_path, _with_hash(gate, "identity_gate_sha256"))
    _rebind_completion_after_identity_mutation(campaign_root)

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="selected model binding differs",
    ):
        analysis.build_analysis_input_from_campaign(
            campaign_root,
            contract=_small_contract(),
        )


def test_rehashed_provider_identity_attempt_digest_is_rejected(
    tmp_path: Path,
) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    gate_path = campaign_root / "provider_identity_gate.json"
    gate = json.loads(gate_path.read_text(encoding="utf-8"))
    gate["attempt_identity_sha256"] = "f" * 64
    gate.pop("identity_gate_sha256")
    _write_json(gate_path, _with_hash(gate, "identity_gate_sha256"))
    _rebind_completion_after_identity_mutation(campaign_root)

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="provider-identity gate binding or continuity differs",
    ):
        analysis.build_analysis_input_from_campaign(
            campaign_root,
            contract=_small_contract(),
        )


def test_completion_must_bind_provider_identity_gate_file(tmp_path: Path) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    completion_path = campaign_root / "campaign_completion.json"
    completion = json.loads(completion_path.read_text(encoding="utf-8"))
    completion["provider_identity_gate_file_sha256"] = "f" * 64
    completion.pop("completion_sha256")
    _write_json(
        completion_path,
        _with_hash(completion, "completion_sha256"),
    )
    _rewrite_campaign_evidence_manifest(campaign_root)

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="campaign completion binding differs: provider_identity_gate_file_sha256",
    ):
        analysis.build_analysis_input_from_campaign(
            campaign_root,
            contract=_small_contract(),
        )


@pytest.mark.parametrize(
    ("identity_override", "error_pattern"),
    (
        (
            {"response_model": "different-provider-model"},
            "response-model or response-id drift",
        ),
        (
            {"system_fingerprint": "fp_deepseek_official_changed"},
            "system_fingerprint drift or coverage loss",
        ),
    ),
)
def test_provider_identity_interruption_blocks_completed_campaign_analysis(
    tmp_path: Path,
    identity_override: dict[str, object],
    error_pattern: str,
) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(
        campaign_root,
        attempt_identity_overrides={
            ("deepseek_official", 2, "contract_one_shot"): identity_override
        },
    )
    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match=error_pattern,
    ):
        analysis.build_analysis_input_from_campaign(
            campaign_root,
            contract=_small_contract(),
        )


def test_provider_identity_diagnostics_cannot_be_rehashed_away(tmp_path: Path) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    contract = _small_contract()
    payload = analysis.build_analysis_input_from_campaign(
        campaign_root,
        contract=contract,
    )
    payload["campaign_evidence"]["provider_identity"]["qwen_official"][
        "system_fingerprint_consistent"
    ] = False
    _rehash_analysis_input(payload)

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="provider-identity diagnostics differ from attempts",
    ):
        analysis.validate_analysis_input(payload, contract)


def test_formal_provenance_resolves_repository_relative_credential_correction(
    tmp_path: Path,
) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root, relative_predecessor=True)

    payload = analysis.build_analysis_input_from_campaign(
        campaign_root,
        contract=_small_contract(),
    )

    assert payload["campaign_evidence"]["formal_provenance"][
        "formal_amendment_sha256"
    ]


@pytest.mark.parametrize(
    "credential_predecessor_case",
    ("a002i", "wrong_id", "wrong_status", "bad_self_hash", "wrong_correction_binding"),
)
def test_formal_provenance_rejects_inadmissible_credential_predecessor(
    tmp_path: Path,
    credential_predecessor_case: str,
) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(
        campaign_root,
        credential_predecessor_case=credential_predecessor_case,
    )

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="not an admissible A002k",
    ):
        analysis.build_analysis_input_from_campaign(
            campaign_root,
            contract=_small_contract(),
        )


def test_current_unsupported_a002i_cannot_unlock_formal_analysis() -> None:
    path = analysis.INVALID_A002I_PATH.resolve(strict=True)
    predecessor = json.loads(path.read_text(encoding="utf-8"))

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="not an admissible A002k",
    ):
        analysis._validate_credential_governance_predecessor(path, predecessor)


def test_formal_campaign_rejects_rehashed_repair_initial_source_mutation(
    tmp_path: Path,
) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(
        campaign_root,
        repair_initial_source_sha256_override="f" * 64,
    )

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="formal repair initial-source pairing differs",
    ):
        analysis.build_analysis_input_from_campaign(
            campaign_root,
            contract=_small_contract(),
        )


def _direct_chain_parts(
    campaign_root: Path,
) -> tuple[dict[str, object], dict[str, dict[str, object]], dict[str, object]]:
    campaign = json.loads(
        (campaign_root / "campaign_manifest.json").read_text(encoding="utf-8")
    )
    artifacts = {
        "custodian_release": json.loads(
            (campaign_root / "custodian_release.json").read_text(encoding="utf-8")
        ),
        "terminal_index": json.loads(
            (campaign_root / "terminal_candidate_index.json").read_text(
                encoding="utf-8"
            )
        ),
        "confirmation_stage": json.loads(
            (campaign_root / "confirmation_stage.json").read_text(encoding="utf-8")
        ),
    }
    amendment = json.loads(
        Path(str(campaign["formal_amendment"]["path"])).read_text(
            encoding="utf-8"
        )
    )
    return campaign, artifacts, amendment


def _rewrite_bound_commitment(
    campaign: dict[str, object],
    mutate: Callable[[dict[str, object]], None],
) -> None:
    bindings = campaign["bindings"]
    assert isinstance(bindings, dict)
    binding = bindings["hidden_fixture_custodian_commitment"]
    assert isinstance(binding, dict)
    path = Path(str(binding["path"]))
    commitment = json.loads(path.read_text(encoding="utf-8"))
    commitment.pop("commitment_sha256")
    mutate(commitment)
    commitment["commitment_sha256"] = analysis._stable_hash(commitment)
    _write_json(path, commitment)
    binding["sha256"] = analysis._sha256_file(path)


def test_analysis_rejects_custodian_signature_tamper(tmp_path: Path) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    campaign, artifacts, _amendment = _direct_chain_parts(campaign_root)

    def tamper(commitment: dict[str, object]) -> None:
        signature_material = commitment["signature_material"]
        assert isinstance(signature_material, dict)
        signature = str(signature_material["signature_base64url"])
        signature_material["signature_base64url"] = (
            ("A" if signature[0] != "A" else "B") + signature[1:]
        )

    _rewrite_bound_commitment(campaign, tamper)
    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="custodian commitment signature is invalid",
    ):
        analysis._validate_custodian_chain(campaign_root, artifacts, campaign)


def test_analysis_rejects_custodian_schema_extension(tmp_path: Path) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    campaign, artifacts, _amendment = _direct_chain_parts(campaign_root)
    _rewrite_bound_commitment(
        campaign,
        lambda commitment: commitment.__setitem__("unregistered_extension", True),
    )

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="fixed_schema",
    ):
        analysis._validate_custodian_chain(campaign_root, artifacts, campaign)


def test_analysis_rejects_late_custodian_preparation(tmp_path: Path) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    campaign, artifacts, _amendment = _direct_chain_parts(campaign_root)
    _rewrite_bound_commitment(
        campaign,
        lambda commitment: commitment.__setitem__(
            "prepared_at_utc", "2026-07-20T01:00:00Z"
        ),
    )

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="prepared_before_a003",
    ):
        analysis._validate_custodian_chain(campaign_root, artifacts, campaign)


def test_analysis_rejects_released_fixture_salt_mismatch(tmp_path: Path) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    campaign, artifacts, _amendment = _direct_chain_parts(campaign_root)
    artifacts["custodian_release"][
        "fixture_commitment_salt_base64url"
    ] = _base64url(b"different-offline-fixture-salt")

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="salted commitment differs",
    ):
        analysis._validate_custodian_chain(campaign_root, artifacts, campaign)


def test_analysis_rejects_sealed_package_drift(tmp_path: Path) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    campaign, _artifacts, _amendment = _direct_chain_parts(campaign_root)
    bindings = campaign["bindings"]
    assert isinstance(bindings, dict)
    sealed_binding = bindings["hidden_fixture_sealed_package"]
    assert isinstance(sealed_binding, dict)
    sealed_path = Path(str(sealed_binding["path"]))
    sealed_path.write_bytes(sealed_path.read_bytes() + b"tamper")

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="hidden_fixture_sealed_package file binding differs",
    ):
        analysis.build_analysis_input_from_campaign(
            campaign_root,
            contract=_small_contract(),
        )


def test_analysis_replays_and_rejects_preregistration_metadata_tamper(
    tmp_path: Path,
) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    campaign, _artifacts, amendment = _direct_chain_parts(campaign_root)
    bindings = campaign["bindings"]
    assert isinstance(bindings, dict)
    metadata_binding = bindings["external_preregistration_metadata"]
    assert isinstance(metadata_binding, dict)
    metadata_path = Path(str(metadata_binding["path"]))
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["data"]["attributes"]["withdrawn"] = True
    _write_json(metadata_path, metadata)
    metadata_binding["sha256"] = analysis._sha256_file(metadata_path)

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="external preregistration replay failed",
    ):
        analysis._validate_preregistration_chain(campaign, bindings, amendment)


def test_analysis_replays_and_rejects_preregistration_redownload_tamper(
    tmp_path: Path,
) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    campaign, _artifacts, amendment = _direct_chain_parts(campaign_root)
    bindings = campaign["bindings"]
    assert isinstance(bindings, dict)
    download_binding = bindings["external_preregistration_redownload"]
    assert isinstance(download_binding, dict)
    download_path = Path(str(download_binding["path"]))
    download_path.write_bytes(download_path.read_bytes() + b"tamper")
    download_binding["sha256"] = analysis._sha256_file(download_path)

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="external preregistration replay failed",
    ):
        analysis._validate_preregistration_chain(campaign, bindings, amendment)


def test_analysis_rejects_preregistration_a003_campaign_time_reversal(
    tmp_path: Path,
) -> None:
    campaign_root = tmp_path / "campaign"
    _write_small_campaign(campaign_root)
    campaign, _artifacts, amendment = _direct_chain_parts(campaign_root)
    bindings = campaign["bindings"]
    assert isinstance(bindings, dict)
    campaign["created_at_utc"] = "2026-07-20T00:45:00Z"

    with pytest.raises(
        analysis.OfficialAnalysisContractError,
        match="time order differs",
    ):
        analysis._validate_preregistration_chain(campaign, bindings, amendment)


def test_cli_reviewed_input_revalidates_campaign_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    campaign_root = tmp_path / "campaign"
    reviewed_input = tmp_path / "reviewed-input.json"
    normalized_output = tmp_path / "technical-input.json"
    report_output = tmp_path / "report.json"
    contract = object()
    technical_payload = {"kind": "technical"}
    reviewed_payload = {"kind": "reviewed"}
    observed: dict[str, object] = {}

    monkeypatch.setattr(analysis, "load_frozen_contract", lambda: contract)
    monkeypatch.setattr(
        analysis,
        "build_analysis_input_from_campaign",
        lambda root, *, contract: (
            observed.update(build_root=root, build_contract=contract)
            or technical_payload
        ),
    )
    monkeypatch.setattr(
        analysis,
        "write_analysis_input",
        lambda path, payload: observed.update(
            normalized_path=path,
            normalized_payload=payload,
        ),
    )
    monkeypatch.setattr(
        analysis,
        "_read_json_object",
        lambda path: observed.update(reviewed_path=path) or reviewed_payload,
    )

    def fake_analyze(
        payload: Mapping[str, object],
        *,
        contract: object,
        verified_campaign_root: Path,
    ) -> dict[str, object]:
        observed.update(
            analyzed_payload=payload,
            analyzed_contract=contract,
            verified_campaign_root=verified_campaign_root,
        )
        return {
            "comparisons": {analysis.PRIMARY_COMPARISON: {"effect": 0.0}},
            "primary_decision": {"primary_support_rule_met": False},
            "report_sha256": "a" * 64,
        }

    monkeypatch.setattr(analysis, "analyze_official_study", fake_analyze)
    monkeypatch.setattr(
        analysis,
        "write_report",
        lambda path, report: observed.update(report_path=path, report=report),
    )

    assert (
        analysis.main(
            [
                "--campaign-root",
                str(campaign_root),
                "--reviewed-input",
                str(reviewed_input),
                "--normalized-output",
                str(normalized_output),
                "--output",
                str(report_output),
            ]
        )
        == 0
    )
    assert observed["build_root"] == campaign_root
    assert observed["build_contract"] is contract
    assert observed["normalized_payload"] is technical_payload
    assert observed["reviewed_path"] == reviewed_input
    assert observed["analyzed_payload"] is reviewed_payload
    assert observed["analyzed_contract"] is contract
    assert observed["verified_campaign_root"] == campaign_root
    assert observed["report_path"] == report_output


def test_cli_reviewed_input_requires_campaign_root(
    tmp_path: Path,
) -> None:
    with pytest.raises(SystemExit, match="2"):
        analysis.main(
            [
                "--input",
                str(tmp_path / "technical-input.json"),
                "--reviewed-input",
                str(tmp_path / "reviewed-input.json"),
                "--output",
                str(tmp_path / "report.json"),
            ]
        )
