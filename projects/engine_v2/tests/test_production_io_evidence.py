from __future__ import annotations

import importlib

import pytest

from engine_v2.adapters import (
    PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS,
    PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT,
    PRODUCTION_IO_EVIDENCE_DRAFT_STATUS,
    PRODUCTION_IO_EVIDENCE_DRAFT_SURFACE,
    PRODUCTION_IO_EVIDENCE_REQUIRED_SECTIONS,
    ProductionIOEvidenceDraft,
    ProductionIOEvidenceDraftInput,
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


def test_production_io_evidence_public_exports_resolve() -> None:
    assert PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT == (
        "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
    )
    module_name, _, attribute_name = PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT.rpartition(".")
    module = importlib.import_module(module_name)

    assert getattr(module, attribute_name) is build_production_io_evidence_draft
    assert module.__all__ == [
        "PRODUCTION_IO_EVIDENCE_BLOCKED_ACTIONS",
        "PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT",
        "PRODUCTION_IO_EVIDENCE_DRAFT_STATUS",
        "PRODUCTION_IO_EVIDENCE_DRAFT_SURFACE",
        "PRODUCTION_IO_EVIDENCE_REQUIRED_SECTIONS",
        "ProductionIOEvidenceDraft",
        "ProductionIOEvidenceDraftInput",
        "build_production_io_evidence_draft",
    ]
