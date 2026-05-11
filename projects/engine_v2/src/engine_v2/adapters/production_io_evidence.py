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
        "metadata_keys": sorted((str(key) for key in payload.metadata), key=str.casefold),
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


__all__ = [
    "PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS",
    "PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT",
    "PRODUCTION_IO_EVIDENCE_DRAFT_STATUS",
    "PRODUCTION_IO_EVIDENCE_DRAFT_SURFACE",
    "PRODUCTION_IO_EVIDENCE_REQUIRED_SECTIONS",
    "ProductionIOEvidenceDraft",
    "ProductionIOEvidenceDraftInput",
    "build_production_io_evidence_draft",
]
