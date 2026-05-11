"""Draft production IO evidence surface for pre-rollout Engine V2 gates."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence


PRODUCTION_IO_EVIDENCE_DRAFT_SURFACE = "production_io_evidence_draft"
PRODUCTION_IO_EVIDENCE_DRAFT_STATUS = "blocked_until_production_io_approval"
PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT = (
    "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
)
PRODUCTION_IO_EVIDENCE_REQUIRED_SECTIONS = (
    "source_contract_inventory",
    "sink_contract_inventory",
    "schema_validation_fixtures",
    "determinism_guardrails",
    "secret_redaction_attestation",
    "rollback_reference",
)
PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS = (
    "do_not_bind_real_production_sources_or_sinks",
    "do_not_persist_run_results",
    "do_not_mark_production_io_implemented",
    "do_not_open_default_entrypoint",
    "do_not_open_rollout_gate",
)
PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_SURFACE = "production_io_artifact_manifest_draft"
PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_STATUS = "blocked_until_artifact_manifest_submission"
PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_ENTRYPOINT = (
    "engine_v2.adapters.production_io_evidence.build_production_io_artifact_manifest_draft"
)
PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_ARTIFACTS = (
    "production_io_implementation_plan_manifest_snapshot",
    "source_sink_contract_inventory_manifest",
    "schema_validation_fixture_manifest",
    "determinism_guardrail_review_manifest",
    "shadow_reconciliation_dry_run_manifest",
    "rollback_evidence_pack_manifest",
    "secret_redaction_attestation",
)
PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_FIELDS = (
    "artifact_id",
    "artifact_type",
    "contract_reference",
    "content_hash",
    "created_at_utc",
    "storage_scope",
    "redaction_status",
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_SURFACE = (
    "production_io_artifact_manifest_submission_evidence_draft"
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_STATUS = (
    "blocked_until_artifact_manifest_submission_evidence_submission"
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_ENTRYPOINT = (
    "engine_v2.adapters.production_io_evidence."
    "build_production_io_artifact_manifest_submission_evidence_draft"
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_REQUIRED_ARTIFACTS = (
    "submission_artifact_manifest_draft_snapshot",
    "artifact_manifest_schema_validation_report",
    "artifact_hash_integrity_report",
    "artifact_storage_scope_attestation",
    "secret_redaction_review_attestation",
    "rollback_reference_reachability_report",
    "approval_status_pre_submission_snapshot",
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_SURFACE = (
    "production_io_artifact_manifest_submission_evidence_submission_draft"
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_STATUS = (
    "blocked_until_submission_evidence_submission_receipt"
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_ENTRYPOINT = (
    "engine_v2.adapters.production_io_evidence."
    "build_production_io_artifact_manifest_submission_evidence_submission_draft"
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_ARTIFACTS = (
    "submission_evidence_payload_snapshot",
    "submission_evidence_schema_validation_report",
    "submission_evidence_payload_hash_integrity_report",
    "submission_channel_scope_attestation",
    "submission_authorization_owner_acknowledgement",
    "submission_secret_redaction_attestation",
    "approval_status_pre_submission_snapshot",
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_PAYLOAD_FIELDS = (
    "submission_id",
    "submission_evidence_contract",
    "artifact_manifest_contract",
    "payload_hash",
    "created_at_utc",
    "submission_channel",
    "authorization_owner",
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_SURFACE = (
    "production_io_artifact_manifest_submission_evidence_submission_receipt_draft"
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_STATUS = (
    "blocked_until_submission_receipt_review"
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_ENTRYPOINT = (
    "engine_v2.adapters.production_io_evidence."
    "build_production_io_artifact_manifest_submission_evidence_submission_receipt_draft"
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_ARTIFACTS = (
    "submission_evidence_submission_payload_snapshot",
    "submission_receipt_payload_snapshot",
    "submission_receipt_schema_validation_report",
    "submission_receipt_hash_integrity_report",
    "submission_receipt_storage_scope_attestation",
    "submission_receipt_secret_redaction_attestation",
    "approval_status_post_receipt_snapshot",
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_PAYLOAD_FIELDS = (
    "receipt_id",
    "submission_id",
    "submission_evidence_submission_contract",
    "submission_evidence_contract",
    "artifact_manifest_contract",
    "receipt_hash",
    "received_at_utc",
    "receipt_channel",
    "authorization_owner",
)
PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_BLOCKED_ACTIONS = (
    "do_not_record_submission_receipt",
    "do_not_mark_submission_evidence_submission_receipted",
    "do_not_mark_artifact_manifest_submission_evidence_submitted",
    *PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS,
)


@dataclass(frozen=True, slots=True)
class ProductionIOEvidenceDraftInput:
    """Input envelope for validating production IO evidence readiness."""

    source_contract_inventory: Sequence[Mapping[str, Any]] = field(default_factory=tuple)
    sink_contract_inventory: Sequence[Mapping[str, Any]] = field(default_factory=tuple)
    schema_validation_fixtures: Sequence[str] = field(default_factory=tuple)
    determinism_guardrails: Sequence[str] = field(default_factory=tuple)
    secret_redaction_attestation: str | None = None
    rollback_reference: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProductionIOEvidenceDraft:
    """Auditable pre-rollout IO evidence draft; it never binds production IO."""

    surface: str
    status: str
    callable_entrypoint: str
    missing_sections: tuple[str, ...]
    blocked_actions: tuple[str, ...]
    evidence: Mapping[str, Any]

    @property
    def is_ready_for_approval_evidence(self) -> bool:
        return not self.missing_sections

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "status": self.status,
            "callable_entrypoint": self.callable_entrypoint,
            "missing_sections": list(self.missing_sections),
            "blocked_actions": list(self.blocked_actions),
            "evidence": dict(self.evidence),
            "is_ready_for_approval_evidence": self.is_ready_for_approval_evidence,
        }


@dataclass(frozen=True, slots=True)
class ProductionIOArtifactManifestDraftInput:
    """Input envelope for validating an evidence artifact manifest draft."""

    artifacts: Sequence[Mapping[str, Any]] = field(default_factory=tuple)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProductionIOArtifactManifestDraft:
    """Auditable artifact manifest draft; it is never a submitted evidence artifact."""

    surface: str
    status: str
    callable_entrypoint: str
    missing_required_artifacts: tuple[str, ...]
    incomplete_artifact_ids: tuple[str, ...]
    duplicate_artifact_ids: tuple[str, ...]
    blocked_actions: tuple[str, ...]
    evidence: Mapping[str, Any]

    @property
    def is_ready_for_submission_evidence(self) -> bool:
        return (
            not self.missing_required_artifacts
            and not self.incomplete_artifact_ids
            and not self.duplicate_artifact_ids
        )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "status": self.status,
            "callable_entrypoint": self.callable_entrypoint,
            "missing_required_artifacts": list(self.missing_required_artifacts),
            "incomplete_artifact_ids": list(self.incomplete_artifact_ids),
            "duplicate_artifact_ids": list(self.duplicate_artifact_ids),
            "blocked_actions": list(self.blocked_actions),
            "evidence": dict(self.evidence),
            "is_ready_for_submission_evidence": self.is_ready_for_submission_evidence,
        }


@dataclass(frozen=True, slots=True)
class ProductionIOArtifactManifestSubmissionEvidenceDraftInput:
    """Input envelope for validating evidence before artifact manifest submission."""

    artifact_manifest_ready: bool
    artifacts: Sequence[Mapping[str, Any]] = field(default_factory=tuple)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProductionIOArtifactManifestSubmissionEvidenceDraft:
    """Auditable submission-evidence draft; it never submits the artifact manifest."""

    surface: str
    status: str
    callable_entrypoint: str
    artifact_manifest_ready: bool
    missing_required_artifacts: tuple[str, ...]
    incomplete_artifact_ids: tuple[str, ...]
    duplicate_artifact_ids: tuple[str, ...]
    blocked_actions: tuple[str, ...]
    evidence: Mapping[str, Any]

    @property
    def is_ready_for_submission_evidence_submission(self) -> bool:
        return (
            self.artifact_manifest_ready
            and not self.missing_required_artifacts
            and not self.incomplete_artifact_ids
            and not self.duplicate_artifact_ids
        )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "status": self.status,
            "callable_entrypoint": self.callable_entrypoint,
            "artifact_manifest_ready": self.artifact_manifest_ready,
            "missing_required_artifacts": list(self.missing_required_artifacts),
            "incomplete_artifact_ids": list(self.incomplete_artifact_ids),
            "duplicate_artifact_ids": list(self.duplicate_artifact_ids),
            "blocked_actions": list(self.blocked_actions),
            "evidence": dict(self.evidence),
            "is_ready_for_submission_evidence_submission": (
                self.is_ready_for_submission_evidence_submission
            ),
        }


@dataclass(frozen=True, slots=True)
class ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraftInput:
    """Input envelope for validating the submission-evidence submission payload."""

    submission_evidence_ready: bool
    submission_payload: Mapping[str, Any] = field(default_factory=dict)
    artifacts: Sequence[Mapping[str, Any]] = field(default_factory=tuple)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraft:
    """Auditable final submission draft; it never submits production IO evidence."""

    surface: str
    status: str
    callable_entrypoint: str
    submission_evidence_ready: bool
    missing_payload_fields: tuple[str, ...]
    missing_required_artifacts: tuple[str, ...]
    incomplete_artifact_ids: tuple[str, ...]
    duplicate_artifact_ids: tuple[str, ...]
    blocked_actions: tuple[str, ...]
    evidence: Mapping[str, Any]

    @property
    def is_ready_for_submission_receipt(self) -> bool:
        return (
            self.submission_evidence_ready
            and not self.missing_payload_fields
            and not self.missing_required_artifacts
            and not self.incomplete_artifact_ids
            and not self.duplicate_artifact_ids
        )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "status": self.status,
            "callable_entrypoint": self.callable_entrypoint,
            "submission_evidence_ready": self.submission_evidence_ready,
            "missing_payload_fields": list(self.missing_payload_fields),
            "missing_required_artifacts": list(self.missing_required_artifacts),
            "incomplete_artifact_ids": list(self.incomplete_artifact_ids),
            "duplicate_artifact_ids": list(self.duplicate_artifact_ids),
            "blocked_actions": list(self.blocked_actions),
            "evidence": dict(self.evidence),
            "is_ready_for_submission_receipt": self.is_ready_for_submission_receipt,
        }


@dataclass(frozen=True, slots=True)
class ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraftInput:
    """Input envelope for validating a receipt draft after submission evidence submission."""

    submission_receipt_ready: bool
    receipt_payload: Mapping[str, Any] = field(default_factory=dict)
    artifacts: Sequence[Mapping[str, Any]] = field(default_factory=tuple)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraft:
    """Auditable receipt draft; it never records a production IO submission receipt."""

    surface: str
    status: str
    callable_entrypoint: str
    submission_receipt_ready: bool
    missing_payload_fields: tuple[str, ...]
    missing_required_artifacts: tuple[str, ...]
    incomplete_artifact_ids: tuple[str, ...]
    duplicate_artifact_ids: tuple[str, ...]
    blocked_actions: tuple[str, ...]
    evidence: Mapping[str, Any]

    @property
    def is_ready_for_receipt_review(self) -> bool:
        return (
            self.submission_receipt_ready
            and not self.missing_payload_fields
            and not self.missing_required_artifacts
            and not self.incomplete_artifact_ids
            and not self.duplicate_artifact_ids
        )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "status": self.status,
            "callable_entrypoint": self.callable_entrypoint,
            "submission_receipt_ready": self.submission_receipt_ready,
            "missing_payload_fields": list(self.missing_payload_fields),
            "missing_required_artifacts": list(self.missing_required_artifacts),
            "incomplete_artifact_ids": list(self.incomplete_artifact_ids),
            "duplicate_artifact_ids": list(self.duplicate_artifact_ids),
            "blocked_actions": list(self.blocked_actions),
            "evidence": dict(self.evidence),
            "is_ready_for_receipt_review": self.is_ready_for_receipt_review,
        }


@dataclass(frozen=True, slots=True)
class _ArtifactValidationResult:
    artifacts: tuple[Mapping[str, Any], ...]
    missing_required_artifacts: tuple[str, ...]
    incomplete_artifact_ids: tuple[str, ...]
    duplicate_artifact_ids: tuple[str, ...]
    evidence: Mapping[str, Any]


def _missing_sections(payload: ProductionIOEvidenceDraftInput) -> tuple[str, ...]:
    missing = []
    if not payload.source_contract_inventory:
        missing.append("source_contract_inventory")
    if not payload.sink_contract_inventory:
        missing.append("sink_contract_inventory")
    if not payload.schema_validation_fixtures:
        missing.append("schema_validation_fixtures")
    if not payload.determinism_guardrails:
        missing.append("determinism_guardrails")
    if payload.secret_redaction_attestation is None:
        missing.append("secret_redaction_attestation")
    if payload.rollback_reference is None:
        missing.append("rollback_reference")
    return tuple(missing)


def _artifact_id(artifact: Mapping[str, Any], index: int) -> str:
    artifact_id = artifact.get("artifact_id")
    if artifact_id is None:
        return f"missing_artifact_id_at_index_{index}"
    return str(artifact_id)


def _incomplete_artifact_ids(
    artifacts: Sequence[Mapping[str, Any]],
    required_fields: Sequence[str] = PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_FIELDS,
) -> tuple[str, ...]:
    incomplete = [
        _artifact_id(artifact, index)
        for index, artifact in enumerate(artifacts)
        if any(not artifact.get(field_name) for field_name in required_fields)
    ]
    return tuple(sorted(incomplete, key=str.casefold))


def _duplicate_artifact_ids(artifacts: Sequence[Mapping[str, Any]]) -> tuple[str, ...]:
    seen: set[str] = set()
    duplicates = set()
    for index, artifact in enumerate(artifacts):
        artifact_id = _artifact_id(artifact, index)
        if artifact_id in seen:
            duplicates.add(artifact_id)
        seen.add(artifact_id)
    return tuple(sorted(duplicates, key=str.casefold))


def _missing_required_artifacts(
    artifacts: Sequence[Mapping[str, Any]],
    required_artifacts: Sequence[str] = PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_ARTIFACTS,
) -> tuple[str, ...]:
    present_types = {str(artifact.get("artifact_type")) for artifact in artifacts}
    missing = [
        artifact_type
        for artifact_type in required_artifacts
        if artifact_type not in present_types
    ]
    return tuple(missing)


def _metadata_keys(metadata: Mapping[str, Any]) -> list[str]:
    return sorted((str(key) for key in metadata), key=str.casefold)


def _artifact_types(artifacts: Sequence[Mapping[str, Any]]) -> list[str]:
    return sorted(
        (str(artifact.get("artifact_type", "")) for artifact in artifacts),
        key=str.casefold,
    )


def _artifact_manifest_evidence(
    *,
    artifacts: Sequence[Mapping[str, Any]],
    metadata: Mapping[str, Any],
    required_artifacts: Sequence[str],
    status_fields: Mapping[str, Any],
) -> dict[str, Any]:
    evidence = {
        "required_artifacts": list(required_artifacts),
        "required_fields": list(PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_FIELDS),
        "artifact_count": len(artifacts),
        "artifact_types": _artifact_types(artifacts),
        "metadata_keys": _metadata_keys(metadata),
    }
    evidence.update(status_fields)
    return evidence


def _validate_artifact_manifest(
    *,
    artifacts: Sequence[Mapping[str, Any]],
    metadata: Mapping[str, Any],
    required_artifacts: Sequence[str],
    status_fields: Mapping[str, Any],
) -> _ArtifactValidationResult:
    artifact_tuple = tuple(artifacts)
    return _ArtifactValidationResult(
        artifacts=artifact_tuple,
        missing_required_artifacts=_missing_required_artifacts(
            artifact_tuple,
            required_artifacts,
        ),
        incomplete_artifact_ids=_incomplete_artifact_ids(artifact_tuple),
        duplicate_artifact_ids=_duplicate_artifact_ids(artifact_tuple),
        evidence=_artifact_manifest_evidence(
            artifacts=artifact_tuple,
            metadata=metadata,
            required_artifacts=required_artifacts,
            status_fields=status_fields,
        ),
    )


def _missing_payload_fields(
    payload: Mapping[str, Any],
    required_fields: Sequence[str] = (
        PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_PAYLOAD_FIELDS
    ),
) -> tuple[str, ...]:
    missing = [
        field_name
        for field_name in required_fields
        if not payload.get(field_name)
    ]
    return tuple(missing)


def build_production_io_evidence_draft(
    payload: ProductionIOEvidenceDraftInput,
) -> ProductionIOEvidenceDraft:
    """Summarize IO evidence readiness without binding sources, sinks, or persistence."""

    evidence = {
        "required_sections": list(PRODUCTION_IO_EVIDENCE_REQUIRED_SECTIONS),
        "source_contract_count": len(payload.source_contract_inventory),
        "sink_contract_count": len(payload.sink_contract_inventory),
        "schema_validation_fixture_count": len(payload.schema_validation_fixtures),
        "determinism_guardrail_count": len(payload.determinism_guardrails),
        "secret_redaction_attestation_status": (
            "present" if payload.secret_redaction_attestation is not None else "missing"
        ),
        "rollback_reference_status": "present" if payload.rollback_reference is not None else "missing",
        "metadata_keys": _metadata_keys(payload.metadata),
        "production_io_adapter_status": "not_implemented",
        "production_source_binding_status": "not_bound",
        "production_sink_persistence_status": "not_bound",
    }
    return ProductionIOEvidenceDraft(
        surface=PRODUCTION_IO_EVIDENCE_DRAFT_SURFACE,
        status=PRODUCTION_IO_EVIDENCE_DRAFT_STATUS,
        callable_entrypoint="not_open",
        missing_sections=_missing_sections(payload),
        blocked_actions=PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS,
        evidence=evidence,
    )


def build_production_io_artifact_manifest_draft(
    payload: ProductionIOArtifactManifestDraftInput,
) -> ProductionIOArtifactManifestDraft:
    """Validate artifact manifest structure without submitting production IO evidence."""

    validation = _validate_artifact_manifest(
        artifacts=payload.artifacts,
        metadata=payload.metadata,
        required_artifacts=PRODUCTION_IO_ARTIFACT_MANIFEST_REQUIRED_ARTIFACTS,
        status_fields={
            "manifest_status": "not_submitted",
            "evidence_status": "not_submitted",
            "approval_status": "not_approved",
        },
    )
    return ProductionIOArtifactManifestDraft(
        surface=PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_SURFACE,
        status=PRODUCTION_IO_ARTIFACT_MANIFEST_DRAFT_STATUS,
        callable_entrypoint="not_open",
        missing_required_artifacts=validation.missing_required_artifacts,
        incomplete_artifact_ids=validation.incomplete_artifact_ids,
        duplicate_artifact_ids=validation.duplicate_artifact_ids,
        blocked_actions=PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS,
        evidence=validation.evidence,
    )


def build_production_io_artifact_manifest_submission_evidence_draft(
    payload: ProductionIOArtifactManifestSubmissionEvidenceDraftInput,
) -> ProductionIOArtifactManifestSubmissionEvidenceDraft:
    """Validate submission evidence without submitting the artifact manifest."""

    validation = _validate_artifact_manifest(
        artifacts=payload.artifacts,
        metadata=payload.metadata,
        required_artifacts=PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_REQUIRED_ARTIFACTS,
        status_fields={
            "artifact_manifest_ready": payload.artifact_manifest_ready,
            "submission_evidence_status": "not_submitted",
            "manifest_status": "not_submitted",
            "evidence_status": "not_submitted",
            "approval_status": "not_approved",
        },
    )
    return ProductionIOArtifactManifestSubmissionEvidenceDraft(
        surface=PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_SURFACE,
        status=PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_DRAFT_STATUS,
        callable_entrypoint="not_open",
        artifact_manifest_ready=payload.artifact_manifest_ready,
        missing_required_artifacts=validation.missing_required_artifacts,
        incomplete_artifact_ids=validation.incomplete_artifact_ids,
        duplicate_artifact_ids=validation.duplicate_artifact_ids,
        blocked_actions=PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS,
        evidence=validation.evidence,
    )


def build_production_io_artifact_manifest_submission_evidence_submission_draft(
    payload: ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraftInput,
) -> ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraft:
    """Validate final submission payload without submitting production IO evidence."""

    validation = _validate_artifact_manifest(
        artifacts=payload.artifacts,
        metadata=payload.metadata,
        required_artifacts=(
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_ARTIFACTS
        ),
        status_fields={
            "submission_evidence_ready": payload.submission_evidence_ready,
            "submission_evidence_submission_status": "not_submitted",
            "submission_evidence_status": "not_submitted",
            "manifest_status": "not_submitted",
            "evidence_status": "not_submitted",
            "approval_status": "not_approved",
        },
    )
    evidence = {
        "required_payload_fields": list(
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_PAYLOAD_FIELDS
        ),
        **validation.evidence,
    }
    return ProductionIOArtifactManifestSubmissionEvidenceSubmissionDraft(
        surface=(
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_SURFACE
        ),
        status=(
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_DRAFT_STATUS
        ),
        callable_entrypoint="not_open",
        submission_evidence_ready=payload.submission_evidence_ready,
        missing_payload_fields=_missing_payload_fields(payload.submission_payload),
        missing_required_artifacts=validation.missing_required_artifacts,
        incomplete_artifact_ids=validation.incomplete_artifact_ids,
        duplicate_artifact_ids=validation.duplicate_artifact_ids,
        blocked_actions=PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS,
        evidence=evidence,
    )


def build_production_io_artifact_manifest_submission_evidence_submission_receipt_draft(
    payload: ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraftInput,
) -> ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraft:
    """Validate a receipt payload without recording the production IO receipt."""

    validation = _validate_artifact_manifest(
        artifacts=payload.artifacts,
        metadata=payload.metadata,
        required_artifacts=(
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_ARTIFACTS
        ),
        status_fields={
            "submission_receipt_ready": payload.submission_receipt_ready,
            "submission_receipt_status": "not_recorded",
            "submission_evidence_submission_status": "not_submitted",
            "submission_evidence_status": "not_submitted",
            "manifest_status": "not_submitted",
            "evidence_status": "not_submitted",
            "approval_status": "not_approved",
        },
    )
    evidence = {
        "required_payload_fields": list(
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_PAYLOAD_FIELDS
        ),
        **validation.evidence,
    }
    return ProductionIOArtifactManifestSubmissionEvidenceSubmissionReceiptDraft(
        surface=(
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_SURFACE
        ),
        status=(
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_DRAFT_STATUS
        ),
        callable_entrypoint="not_open",
        submission_receipt_ready=payload.submission_receipt_ready,
        missing_payload_fields=_missing_payload_fields(
            payload.receipt_payload,
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_PAYLOAD_FIELDS,
        ),
        missing_required_artifacts=validation.missing_required_artifacts,
        incomplete_artifact_ids=validation.incomplete_artifact_ids,
        duplicate_artifact_ids=validation.duplicate_artifact_ids,
        blocked_actions=(
            PRODUCTION_IO_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_BLOCKED_ACTIONS
        ),
        evidence=evidence,
    )


__all__ = [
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
