from __future__ import annotations

import importlib

import pytest

from engine_v2.adapters import (
    PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_ENTRYPOINT,
    PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_STATUS,
    PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_SURFACE,
    PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_ARTIFACTS,
    PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_FIELDS,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_ENTRYPOINT,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_STATUS,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_SURFACE,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_REQUIRED_ARTIFACTS,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_ENTRYPOINT,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_STATUS,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_SURFACE,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_ARTIFACTS,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_PAYLOAD_FIELDS,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_BLOCKED_ACTIONS,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_ENTRYPOINT,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_STATUS,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_SURFACE,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_ARTIFACTS,
    PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_PAYLOAD_FIELDS,
    PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS,
    PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT,
    PRODUCTION_IO_EVIDENCE_DRAFT_STATUS,
    PRODUCTION_IO_EVIDENCE_DRAFT_SURFACE,
    PRODUCTION_IO_EVIDENCE_REQUIRED_SECTIONS,
    ProductionIOArtifactManifestDraft,
    ProductionIOArtifactManifestDraftInput,
    ProductionIOArtifactManifestSubmissionEvidenceDraft,
    ProductionIOArtifactManifestSubmissionEvidenceDraftInput,
    ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraft,
    ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraftInput,
    ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraft,
    ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraftInput,
    ProductionIOEvidenceDraft,
    ProductionIOEvidenceDraftInput,
    build_production_io_artifact_manifest_draft,
    build_production_io_artifact_manifest_submission_evidence_draft,
    build_production_io_artifact_manifest_submission_evidence_submission_draft,
    build_production_io_artifact_manifest_submission_evidence_submission_receipt_draft,
    build_production_io_evidence_draft,
)


pytestmark = pytest.mark.unit


def _make_complete_input() -> ProductionIOEvidenceDraftInput:
    return ProductionIOEvidenceDraftInput(
        source_contract_inventory=(
            {"channel": "market_data_source", "contract": "daily_price_schema"},
            {"channel": "run_spec_source", "contract": "run_spec_schema"},
        ),
        sink_contract_inventory=(
            {"channel": "run_result_sink", "contract": "run_result_schema"},
        ),
        schema_validation_fixtures=("daily_price_fixture", "run_spec_fixture"),
        determinism_guardrails=(
            "sorted_file_lists_by_casefold",
            "trade_date_sorted_before_shift_or_rolling",
        ),
        secret_redaction_attestation="draft_redaction_review",
        rollback_reference="last_known_v1_baseline",
        metadata={"z_source": "fixture", "A_owner": "test"},
    )


def _artifact(artifact_type: str, artifact_id: str | None = None) -> dict[str, str]:
    return {
        "artifact_id": artifact_id or artifact_type,
        "artifact_type": artifact_type,
        "contract_reference": f"{artifact_type}_contract",
        "content_hash": f"sha256:{artifact_type}",
        "created_at_utc": "2026-05-11T00:00:00Z",
        "storage_scope": "configured_output_root",
        "redaction_status": "redacted",
    }


def _complete_artifacts() -> tuple[dict[str, str], ...]:
    return tuple(_artifact(artifact_type) for artifact_type in PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_ARTIFACTS)


def _complete_submission_evidence_artifacts() -> tuple[dict[str, str], ...]:
    return tuple(
        _artifact(artifact_type)
        for artifact_type in PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_REQUIRED_ARTIFACTS
    )


def _complete_submission_evidence_submission_artifacts() -> tuple[dict[str, str], ...]:
    return tuple(
        _artifact(artifact_type)
        for artifact_type in (
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_ARTIFACTS
        )
    )


def _complete_submission_receipt_artifacts() -> tuple[dict[str, str], ...]:
    return tuple(
        _artifact(artifact_type)
        for artifact_type in (
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_ARTIFACTS
        )
    )


def _complete_submission_payload() -> dict[str, str]:
    return {
        "submission_id": "submission_evidence_submission_fixture",
        "submission_evidence_contract": "production_io_submission_evidence_contract",
        "artifact_manifest_contract": "production_io_artifact_manifest_contract",
        "payload_hash": "sha256:submission_payload",
        "created_at_utc": "2026-05-11T00:00:00Z",
        "submission_channel": "configured_output_root",
        "authorization_owner": "rollout_gate",
    }


def _complete_receipt_payload() -> dict[str, str]:
    return {
        "receipt_id": "submission_receipt_fixture",
        "submission_id": "submission_evidence_submission_fixture",
        "submission_evidence_submission_contract": (
            "production_io_submission_evidence_submission_contract"
        ),
        "submission_evidence_contract": "production_io_submission_evidence_contract",
        "artifact_manifest_contract": "production_io_artifact_manifest_contract",
        "receipt_hash": "sha256:submission_receipt",
        "received_at_utc": "2026-05-11T00:00:00Z",
        "receipt_channel": "configured_output_root",
        "authorization_owner": "rollout_gate",
    }


def test_production_io_evidence_draft_blocks_binding_even_when_sections_complete() -> None:
    draft = build_production_io_evidence_draft(_make_complete_input())

    assert isinstance(draft, ProductionIOEvidenceDraft)
    assert draft.surface == PRODUCTION_IO_EVIDENCE_DRAFT_SURFACE
    assert draft.status == PRODUCTION_IO_EVIDENCE_DRAFT_STATUS
    assert draft.callable_entrypoint == "not_open"
    assert draft.missing_sections == ()
    assert draft.is_ready_for_approval_evidence is True
    assert "do_not_bind_real_production_sources_or_sinks" in draft.blocked_actions
    assert draft.blocked_actions == PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS

    manifest = draft.to_manifest()
    assert manifest["status"] == "blocked_until_production_io_approval"
    assert manifest["evidence"]["source_contract_count"] == 2
    assert manifest["evidence"]["sink_contract_count"] == 1
    assert manifest["evidence"]["metadata_keys"] == ["A_owner", "z_source"]
    assert manifest["evidence"]["production_source_binding_status"] == "not_bound"
    assert manifest["evidence"]["production_sink_persistence_status"] == "not_bound"


def test_production_io_evidence_draft_reports_missing_required_sections() -> None:
    draft = build_production_io_evidence_draft(ProductionIOEvidenceDraftInput())

    assert draft.missing_sections == PRODUCTION_IO_EVIDENCE_REQUIRED_SECTIONS
    assert draft.is_ready_for_approval_evidence is False
    assert draft.to_manifest()["missing_sections"] == list(PRODUCTION_IO_EVIDENCE_REQUIRED_SECTIONS)
    assert draft.evidence["secret_redaction_attestation_status"] == "missing"
    assert draft.evidence["rollback_reference_status"] == "missing"


def test_production_io_artifact_manifest_draft_blocks_submission_even_when_complete() -> None:
    draft = build_production_io_artifact_manifest_draft(
        ProductionIOArtifactManifestDraftInput(
            artifacts=_complete_artifacts(),
            metadata={"z_source": "fixture", "A_owner": "test"},
        )
    )

    assert isinstance(draft, ProductionIOArtifactManifestDraft)
    assert draft.surface == PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_SURFACE
    assert draft.status == PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_STATUS
    assert draft.callable_entrypoint == "not_open"
    assert draft.missing_required_artifacts == ()
    assert draft.incomplete_artifact_ids == ()
    assert draft.duplicate_artifact_ids == ()
    assert draft.is_ready_for_submission_evidence is True
    assert "do_not_open_rollout_gate" in draft.blocked_actions

    manifest = draft.to_manifest()
    assert manifest["evidence"]["artifact_count"] == len(PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_ARTIFACTS)
    assert manifest["evidence"]["metadata_keys"] == ["A_owner", "z_source"]
    assert manifest["evidence"]["manifest_status"] == "not_submitted"
    assert manifest["evidence"]["evidence_status"] == "not_submitted"
    assert manifest["evidence"]["approval_status"] == "not_approved"


def test_production_io_artifact_manifest_draft_reports_missing_incomplete_and_duplicate_items() -> None:
    incomplete = _artifact("source_sink_contract_inventory_manifest")
    incomplete.pop("content_hash")
    draft = build_production_io_artifact_manifest_draft(
        ProductionIOArtifactManifestDraftInput(
            artifacts=(
                _artifact("production_io_implementation_plan_manifest_snapshot", artifact_id="dup"),
                _artifact("production_io_implementation_plan_manifest_snapshot", artifact_id="dup"),
                incomplete,
            )
        )
    )

    assert draft.missing_required_artifacts == (
        "schema_validation_fixture_manifest",
        "determinism_guardrail_review_manifest",
        "shadow_reconciliation_dry_run_manifest",
        "rollback_evidence_pack_manifest",
        "secret_redaction_attestation",
    )
    assert draft.incomplete_artifact_ids == ("source_sink_contract_inventory_manifest",)
    assert draft.duplicate_artifact_ids == ("dup",)
    assert draft.is_ready_for_submission_evidence is False
    assert draft.to_manifest()["evidence"]["required_fields"] == list(
        PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_FIELDS
    )


def test_production_io_artifact_manifest_submission_evidence_draft_blocks_submission_when_ready() -> None:
    draft = build_production_io_artifact_manifest_submission_evidence_draft(
        ProductionIOArtifactManifestSubmissionEvidenceDraftInput(
            artifact_manifest_ready=True,
            artifacts=_complete_submission_evidence_artifacts(),
            metadata={"z_source": "fixture", "A_owner": "test"},
        )
    )

    assert isinstance(draft, ProductionIOArtifactManifestSubmissionEvidenceDraft)
    assert draft.surface == PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_SURFACE
    assert draft.status == PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_STATUS
    assert draft.callable_entrypoint == "not_open"
    assert draft.artifact_manifest_ready is True
    assert draft.missing_required_artifacts == ()
    assert draft.incomplete_artifact_ids == ()
    assert draft.duplicate_artifact_ids == ()
    assert draft.is_ready_for_submission_evidence_submission is True
    assert "do_not_bind_real_production_sources_or_sinks" in draft.blocked_actions

    manifest = draft.to_manifest()
    assert manifest["evidence"]["artifact_count"] == len(
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_REQUIRED_ARTIFACTS
    )
    assert manifest["evidence"]["metadata_keys"] == ["A_owner", "z_source"]
    assert manifest["evidence"]["artifact_manifest_ready"] is True
    assert manifest["evidence"]["submission_evidence_status"] == "not_submitted"
    assert manifest["evidence"]["manifest_status"] == "not_submitted"
    assert manifest["evidence"]["approval_status"] == "not_approved"


def test_production_io_artifact_manifest_submission_evidence_draft_requires_manifest_ready() -> None:
    draft = build_production_io_artifact_manifest_submission_evidence_draft(
        ProductionIOArtifactManifestSubmissionEvidenceDraftInput(
            artifact_manifest_ready=False,
            artifacts=_complete_submission_evidence_artifacts(),
        )
    )

    assert draft.missing_required_artifacts == ()
    assert draft.artifact_manifest_ready is False
    assert draft.is_ready_for_submission_evidence_submission is False
    assert draft.to_manifest()["artifact_manifest_ready"] is False


def test_production_io_artifact_manifest_submission_evidence_draft_reports_artifact_defects() -> None:
    incomplete = _artifact("artifact_manifest_schema_validation_report")
    incomplete.pop("storage_scope")
    draft = build_production_io_artifact_manifest_submission_evidence_draft(
        ProductionIOArtifactManifestSubmissionEvidenceDraftInput(
            artifact_manifest_ready=True,
            artifacts=(
                _artifact("submission_artifact_manifest_draft_snapshot", artifact_id="dup"),
                _artifact("submission_artifact_manifest_draft_snapshot", artifact_id="dup"),
                incomplete,
            ),
        )
    )

    assert draft.missing_required_artifacts == (
        "artifact_hash_integrity_report",
        "artifact_storage_scope_attestation",
        "secret_redaction_review_attestation",
        "rollback_reference_reachability_report",
        "approval_status_pre_submission_snapshot",
    )
    assert draft.incomplete_artifact_ids == ("artifact_manifest_schema_validation_report",)
    assert draft.duplicate_artifact_ids == ("dup",)
    assert draft.is_ready_for_submission_evidence_submission is False


def test_production_io_artifact_manifest_submission_evidence_submission_draft_blocks_receipt_when_ready() -> None:
    draft = build_production_io_artifact_manifest_submission_evidence_submission_draft(
        ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraftInput(
            submission_evidence_ready=True,
            submission_payload=_complete_submission_payload(),
            artifacts=_complete_submission_evidence_submission_artifacts(),
            metadata={"z_source": "fixture", "A_owner": "test"},
        )
    )

    assert isinstance(draft, ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraft)
    assert draft.surface == PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_SURFACE
    assert draft.status == PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_STATUS
    assert draft.callable_entrypoint == "not_open"
    assert draft.submission_evidence_ready is True
    assert draft.missing_payload_fields == ()
    assert draft.missing_required_artifacts == ()
    assert draft.incomplete_artifact_ids == ()
    assert draft.duplicate_artifact_ids == ()
    assert draft.is_ready_for_submission_receipt is True

    manifest = draft.to_manifest()
    assert manifest["evidence"]["artifact_count"] == len(
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_ARTIFACTS
    )
    assert manifest["evidence"]["metadata_keys"] == ["A_owner", "z_source"]
    assert manifest["evidence"]["submission_evidence_ready"] is True
    assert manifest["evidence"]["submission_evidence_submission_status"] == "not_submitted"
    assert manifest["evidence"]["submission_evidence_status"] == "not_submitted"
    assert manifest["evidence"]["approval_status"] == "not_approved"


def test_production_io_artifact_manifest_submission_evidence_submission_draft_requires_ready_signal() -> None:
    draft = build_production_io_artifact_manifest_submission_evidence_submission_draft(
        ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraftInput(
            submission_evidence_ready=False,
            submission_payload=_complete_submission_payload(),
            artifacts=_complete_submission_evidence_submission_artifacts(),
        )
    )

    assert draft.submission_evidence_ready is False
    assert draft.missing_payload_fields == ()
    assert draft.is_ready_for_submission_receipt is False
    assert draft.to_manifest()["submission_evidence_ready"] is False


def test_production_io_artifact_manifest_submission_evidence_submission_draft_reports_payload_and_artifact_defects() -> None:
    payload = _complete_submission_payload()
    payload.pop("payload_hash")
    incomplete = _artifact("submission_evidence_schema_validation_report")
    incomplete.pop("content_hash")
    draft = build_production_io_artifact_manifest_submission_evidence_submission_draft(
        ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraftInput(
            submission_evidence_ready=True,
            submission_payload=payload,
            artifacts=(
                _artifact("submission_evidence_payload_snapshot", artifact_id="dup"),
                _artifact("submission_evidence_payload_snapshot", artifact_id="dup"),
                incomplete,
            ),
        )
    )

    assert draft.missing_payload_fields == ("payload_hash",)
    assert draft.missing_required_artifacts == (
        "submission_evidence_payload_hash_integrity_report",
        "submission_channel_scope_attestation",
        "submission_authorization_owner_acknowledgement",
        "submission_secret_redaction_attestation",
        "approval_status_pre_submission_snapshot",
    )
    assert draft.incomplete_artifact_ids == ("submission_evidence_schema_validation_report",)
    assert draft.duplicate_artifact_ids == ("dup",)
    assert draft.is_ready_for_submission_receipt is False
    assert draft.to_manifest()["evidence"]["required_payload_fields"] == list(
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_PAYLOAD_FIELDS
    )


def test_production_io_artifact_manifest_submission_evidence_submission_receipt_draft_blocks_recording_when_ready() -> None:
    draft = build_production_io_artifact_manifest_submission_evidence_submission_receipt_draft(
        ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraftInput(
            submission_receipt_ready=True,
            receipt_payload=_complete_receipt_payload(),
            artifacts=_complete_submission_receipt_artifacts(),
            metadata={"z_source": "fixture", "A_owner": "test"},
        )
    )

    assert isinstance(draft, ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraft)
    assert draft.surface == (
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_SURFACE
    )
    assert draft.status == (
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_STATUS
    )
    assert draft.callable_entrypoint == "not_open"
    assert draft.submission_receipt_ready is True
    assert draft.missing_payload_fields == ()
    assert draft.missing_required_artifacts == ()
    assert draft.incomplete_artifact_ids == ()
    assert draft.duplicate_artifact_ids == ()
    assert draft.is_ready_for_receipt_review is True
    assert "do_not_record_submission_receipt" in draft.blocked_actions
    assert "do_not_open_rollout_gate" in draft.blocked_actions
    assert draft.blocked_actions == (
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_BLOCKED_ACTIONS
    )

    manifest = draft.to_manifest()
    assert manifest["evidence"]["artifact_count"] == len(
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_ARTIFACTS
    )
    assert manifest["evidence"]["metadata_keys"] == ["A_owner", "z_source"]
    assert manifest["evidence"]["submission_receipt_ready"] is True
    assert manifest["evidence"]["submission_receipt_status"] == "not_recorded"
    assert manifest["evidence"]["submission_evidence_submission_status"] == "not_submitted"
    assert manifest["evidence"]["approval_status"] == "not_approved"


def test_production_io_artifact_manifest_submission_evidence_submission_receipt_draft_requires_ready_signal() -> None:
    draft = build_production_io_artifact_manifest_submission_evidence_submission_receipt_draft(
        ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraftInput(
            submission_receipt_ready=False,
            receipt_payload=_complete_receipt_payload(),
            artifacts=_complete_submission_receipt_artifacts(),
        )
    )

    assert draft.submission_receipt_ready is False
    assert draft.missing_payload_fields == ()
    assert draft.is_ready_for_receipt_review is False
    assert draft.to_manifest()["submission_receipt_ready"] is False


def test_production_io_artifact_manifest_submission_evidence_submission_receipt_draft_reports_payload_and_artifact_defects() -> None:
    payload = _complete_receipt_payload()
    payload.pop("receipt_hash")
    incomplete = _artifact("submission_receipt_schema_validation_report")
    incomplete.pop("redaction_status")
    draft = build_production_io_artifact_manifest_submission_evidence_submission_receipt_draft(
        ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraftInput(
            submission_receipt_ready=True,
            receipt_payload=payload,
            artifacts=(
                _artifact("submission_evidence_submission_payload_snapshot", artifact_id="dup"),
                _artifact("submission_evidence_submission_payload_snapshot", artifact_id="dup"),
                incomplete,
            ),
        )
    )

    assert draft.missing_payload_fields == ("receipt_hash",)
    assert draft.missing_required_artifacts == (
        "submission_receipt_payload_snapshot",
        "submission_receipt_hash_integrity_report",
        "submission_receipt_storage_scope_attestation",
        "submission_receipt_secret_redaction_attestation",
        "approval_status_post_receipt_snapshot",
    )
    assert draft.incomplete_artifact_ids == ("submission_receipt_schema_validation_report",)
    assert draft.duplicate_artifact_ids == ("dup",)
    assert draft.is_ready_for_receipt_review is False
    assert draft.to_manifest()["evidence"]["required_payload_fields"] == list(
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_PAYLOAD_FIELDS
    )


def test_production_io_evidence_public_exports_resolve() -> None:
    assert PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT == (
        "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
    )
    module_name, _, attribute_name = PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT.rpartition(".")
    module = importlib.import_module(module_name)

    assert getattr(module, attribute_name) is build_production_io_evidence_draft
    artifact_module_name, _, artifact_attribute_name = (
        PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_ENTRYPOINT.rpartition(".")
    )
    artifact_module = importlib.import_module(artifact_module_name)

    assert getattr(artifact_module, artifact_attribute_name) is build_production_io_artifact_manifest_draft
    submission_module_name, _, submission_attribute_name = (
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_ENTRYPOINT.rpartition(".")
    )
    submission_module = importlib.import_module(submission_module_name)

    assert (
        getattr(submission_module, submission_attribute_name)
        is build_production_io_artifact_manifest_submission_evidence_draft
    )
    final_module_name, _, final_attribute_name = (
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_ENTRYPOINT.rpartition(
            "."
        )
    )
    final_module = importlib.import_module(final_module_name)

    assert (
        getattr(final_module, final_attribute_name)
        is build_production_io_artifact_manifest_submission_evidence_submission_draft
    )
    receipt_module_name, _, receipt_attribute_name = (
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_ENTRYPOINT.rpartition(
            "."
        )
    )
    receipt_module = importlib.import_module(receipt_module_name)

    assert (
        getattr(receipt_module, receipt_attribute_name)
        is build_production_io_artifact_manifest_submission_evidence_submission_receipt_draft
    )
    assert module.__all__ == [
        "PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_ENTRYPOINT",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_STATUS",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_SURFACE",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_ARTIFACTS",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_FIELDS",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_ENTRYPOINT",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_STATUS",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_SURFACE",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_REQUIRED_ARTIFACTS",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_ENTRYPOINT",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_STATUS",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_SURFACE",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_ARTIFACTS",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_PAYLOAD_FIELDS",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_BLOCKED_ACTIONS",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_ENTRYPOINT",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_STATUS",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_SURFACE",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_ARTIFACTS",
        "PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_PAYLOAD_FIELDS",
        "PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS",
        "PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT",
        "PRODUCTION_IO_EVIDENCE_DRAFT_STATUS",
        "PRODUCTION_IO_EVIDENCE_DRAFT_SURFACE",
        "PRODUCTION_IO_EVIDENCE_REQUIRED_SECTIONS",
        "ProductionIOArtifactManifestDraft",
        "ProductionIOArtifactManifestDraftInput",
        "ProductionIOArtifactManifestSubmissionEvidenceDraft",
        "ProductionIOArtifactManifestSubmissionEvidenceDraftInput",
        "ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraft",
        "ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraftInput",
        "ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraft",
        "ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraftInput",
        "ProductionIOEvidenceDraft",
        "ProductionIOEvidenceDraftInput",
        "build_production_io_artifact_manifest_draft",
        "build_production_io_artifact_manifest_submission_evidence_draft",
        "build_production_io_artifact_manifest_submission_evidence_submission_draft",
        "build_production_io_artifact_manifest_submission_evidence_submission_receipt_draft",
        "build_production_io_evidence_draft",
    ]
