from __future__ import annotations

import pytest

from engine_v2.adapters.gates.production_evidence import (
    build_adapter_boundary_production_evidence,
    build_adapter_boundary_required_next_surface_evidence,
    build_production_gate_contracts,
    build_production_rollout_readiness_items,
    build_production_runtime_surfaces_closed_evidence,
    build_runtime_adapter_production_evidence,
)


pytestmark = pytest.mark.unit


NEXT_DECISION = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt"
)


def _item_by_id(items: tuple[dict[str, object], ...], item_id: str) -> dict[str, object]:
    matches = [item for item in items if item["item_id"] == item_id]
    assert len(matches) == 1
    return matches[0]


def test_production_rollout_readiness_items_include_submission_evidence_submission_before_calendar() -> None:
    contracts = build_production_gate_contracts()
    items = build_production_rollout_readiness_items(
        contracts=contracts,
        replace_gate_status="ready",
        adapter_gate_status="ready",
    )

    item_ids = [item["item_id"] for item in items]
    assert item_ids[:12] == [
        "production_runtime_surface_contract_frozen",
        "production_runtime_implementation_boundary_frozen",
        "production_runtime_consumer_ownership_frozen",
        "production_io_adapter_contract_frozen",
        "production_io_implementation_plan_contract_frozen",
        "production_io_implementation_execution_approval_contract_frozen",
        "production_io_implementation_execution_approval_grant_evidence_contract_frozen",
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract_frozen",
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract_frozen",
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract_frozen",
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract_frozen",
        "production_calendar_corporate_action_adapter_contract_frozen",
    ]
    assert item_ids[-1] == "production_runtime_surfaces_closed"

    submission_item = _item_by_id(
        items,
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract_frozen",
    )
    evidence = submission_item["evidence"]

    assert submission_item["status"] == "ready"
    assert evidence["contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    )
    assert evidence["manifest_status"] == "not_submitted"
    assert evidence["evidence_status"] == "not_submitted"
    assert evidence["approval_status"] == "not_approved"
    assert evidence["execution_status"] == "not_started"
    assert evidence["callable_entrypoint"] == "not_open"
    assert "required_artifact_index" in evidence["manifest_sections"]
    assert "content_hash" in evidence["artifact_fields"]
    assert "manifest_lists_every_required_artifact" in evidence["acceptance_checks"]
    assert "do_not_mark_grant_evidence_submitted" in evidence["blocked_actions"]
    assert evidence["next_required_decision"] == NEXT_DECISION

    submission_evidence_item = _item_by_id(
        items,
        (
            "production_io_implementation_execution_approval_grant_evidence_"
            "submission_artifact_manifest_submission_evidence_contract_frozen"
        ),
    )
    submission_evidence = submission_evidence_item["evidence"]

    assert submission_evidence_item["status"] == "ready"
    assert submission_evidence["contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert submission_evidence["submission_evidence_status"] == "not_submitted"
    assert submission_evidence["manifest_status"] == "not_submitted"
    assert submission_evidence["evidence_status"] == "not_submitted"
    assert "submission_artifact_manifest_draft_snapshot" in submission_evidence["required_artifacts"]
    assert "manifest_schema_validation_report_present" in submission_evidence["acceptance_checks"]
    assert submission_evidence["submission_evidence_submission_contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert "do_not_submit_artifact_manifest" in submission_evidence["blocked_actions"]
    assert submission_evidence["next_required_decision"] == NEXT_DECISION

    submission_evidence_submission_item = _item_by_id(
        items,
        (
            "production_io_implementation_execution_approval_grant_evidence_"
            "submission_artifact_manifest_submission_evidence_submission_contract_frozen"
        ),
    )
    submission_evidence_submission = submission_evidence_submission_item["evidence"]

    assert submission_evidence_submission_item["status"] == "ready"
    assert submission_evidence_submission["contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert submission_evidence_submission["submission_evidence_submission_status"] == "not_submitted"
    assert submission_evidence_submission["submission_evidence_status"] == "not_submitted"
    assert submission_evidence_submission["manifest_status"] == "not_submitted"
    assert "submission_evidence_payload_snapshot" in submission_evidence_submission["required_artifacts"]
    assert (
        "submission_payload_references_submission_evidence_contract"
        in submission_evidence_submission["acceptance_checks"]
    )
    assert (
        "do_not_submit_artifact_manifest_submission_evidence"
        in submission_evidence_submission["blocked_actions"]
    )
    assert submission_evidence_submission["next_required_decision"] == NEXT_DECISION

    submission_receipt_item = _item_by_id(
        items,
        (
            "production_io_implementation_execution_approval_grant_evidence_"
            "submission_artifact_manifest_submission_evidence_submission_receipt_contract_frozen"
        ),
    )
    submission_receipt = submission_receipt_item["evidence"]

    assert submission_receipt_item["status"] == "ready"
    assert submission_receipt["contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
    )
    assert submission_receipt["submission_receipt_status"] == "not_recorded"
    assert submission_receipt["submission_evidence_submission_status"] == "not_submitted"
    assert submission_receipt["approval_status"] == "not_approved"
    assert "submission_receipt_payload_snapshot" in submission_receipt["required_artifacts"]
    assert "receipt_payload_references_submission_evidence_submission_contract" in (
        submission_receipt["acceptance_checks"]
    )
    assert "do_not_record_submission_receipt" in submission_receipt["blocked_actions"]
    assert submission_receipt["next_required_decision"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_review"
    )


def test_adapter_boundary_production_evidence_exposes_submission_artifact_manifest_next_surface() -> None:
    contracts = build_production_gate_contracts()

    assert build_adapter_boundary_required_next_surface_evidence(contracts) == {
        "required_next_surface": NEXT_DECISION,
    }

    boundary_evidence = build_adapter_boundary_production_evidence(contracts)
    assert boundary_evidence["production_io_evidence_draft_contract"] == (
        "production_io_evidence_draft_contract"
    )
    assert boundary_evidence["production_io_evidence_draft_entrypoint"] == (
        "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
    )
    assert boundary_evidence["production_io_evidence_draft_status"] == (
        "blocked_until_production_io_approval"
    )
    assert boundary_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    ] == "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    assert boundary_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_status"
    ] == "not_submitted"
    assert boundary_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert boundary_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_status"
    ] == "not_submitted"
    assert boundary_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert boundary_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_status"
    ] == "not_submitted"
    assert boundary_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
    )
    assert boundary_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_status"
    ] == "not_recorded"

    runtime_evidence = build_runtime_adapter_production_evidence(contracts)
    assert runtime_evidence["production_io_evidence_draft_contract"] == (
        "production_io_evidence_draft_contract"
    )
    assert runtime_evidence["production_io_evidence_draft_entrypoint"] == (
        "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
    )
    assert runtime_evidence["production_io_evidence_draft_status"] == (
        "blocked_until_production_io_approval"
    )
    assert runtime_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    ] == "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    assert runtime_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert runtime_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert runtime_evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
    )
    assert runtime_evidence["production_request_builder_draft_contract"] == (
        "production_request_builder_draft_contract"
    )
    assert runtime_evidence["production_request_builder_draft_entrypoint"] == (
        "engine_v2.adapters.production.request_builder.build_production_request_draft"
    )
    assert runtime_evidence["production_request_builder_draft_status"] == (
        "blocked_until_production_io_approval"
    )


def test_production_runtime_surfaces_closed_evidence_reports_submission_manifest_blockers() -> None:
    contracts = build_production_gate_contracts()
    evidence = build_production_runtime_surfaces_closed_evidence(
        contracts=contracts,
        replace_gate_status="ready",
        adapter_gate_status="ready",
    )

    assert evidence["production_io_implementation_execution_approval_grant_evidence_status"] == (
        "not_submitted"
    )
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    ] == "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_status"
    ] == "not_submitted"
    assert "required_artifact_index" in evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_sections"
    ]
    assert "content_hash" in evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_artifact_fields"
    ]
    assert "do_not_mark_grant_evidence_submitted" in evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_blocked_actions"
    ]
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_next_required_decision"
    ] == NEXT_DECISION
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_status"
    ] == "not_submitted"
    assert "artifact_hash_integrity_report" in evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_required_artifacts"
    ]
    assert "do_not_submit_artifact_manifest" in evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_blocked_actions"
    ]
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_next_required_decision"
    ] == NEXT_DECISION
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_status"
    ] == "not_submitted"
    assert "submission_evidence_payload_hash_integrity_report" in evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_required_artifacts"
    ]
    assert "do_not_submit_artifact_manifest_submission_evidence" in evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_blocked_actions"
    ]
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_next_required_decision"
    ] == NEXT_DECISION
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
    )
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_status"
    ] == "not_recorded"
    assert "submission_receipt_hash_integrity_report" in evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_required_artifacts"
    ]
    assert "do_not_record_submission_receipt" in evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_blocked_actions"
    ]
    assert evidence[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_next_required_decision"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_review"
    )
    assert evidence["production_request_builder_draft_contract"] == (
        "production_request_builder_draft_contract"
    )
    assert evidence["production_request_builder_draft_entrypoint"] == (
        "engine_v2.adapters.production.request_builder.build_production_request_draft"
    )
    assert evidence["production_request_builder_draft_status"] == (
        "blocked_until_production_io_approval"
    )
    assert evidence["production_io_evidence_draft_contract"] == "production_io_evidence_draft_contract"
    assert evidence["production_io_evidence_draft_entrypoint"] == (
        "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
    )
    assert evidence["production_io_evidence_draft_status"] == (
        "blocked_until_production_io_approval"
    )
    assert "production_request_builder_draft_contract" in (
        evidence["production_runtime_frozen_child_contracts"]
    )
    assert evidence["production_execution_approval_grant_discussion_next_required_decision"] == NEXT_DECISION
    rollout_implementation = evidence["rollout_implementation"]
    expected_rollout_fields = {
        "ai_entrypoint": "engine_v2.adapters.production.ai.run_ai_runtime",
        "approval_model": "ProductionRuntimeApproval",
        "broker_rule_profile_status": "implemented_in_repo_local_runtime",
        "calendar_corporate_action_status": "implemented_in_repo_local_runtime",
        "callable_surfaces": [
            "production_runtime_surface",
            "default_entrypoint_surface",
            "web_surface",
            "ai_surface",
        ],
        "default_entrypoint": "engine_v2.adapters.production.app.run_default_engine_entrypoint",
        "default_entrypoint_status": "callable_with_cutover_approval",
        "io_bundle_object": "ProductionIOBundle",
        "observability_status": "implemented_in_repo_local_runtime",
        "production_io_status": "implemented_in_repo_local_runtime",
        "production_runtime_status": "callable_with_explicit_approval",
        "remaining_blockers": [],
        "rules_entry_status": "compiled_rule_runtime_bundle_supported",
        "rollout_gate": "ready",
        "runtime_entrypoint": "engine_v2.adapters.production.runtime.run_production_runtime",
        "runtime_request_object": "ProductionRuntimeRequest",
        "runtime_result_object": "ProductionRuntimeResult",
        "web_entrypoint": "engine_v2.adapters.production.web.run_web_runtime",
    }
    for key, value in expected_rollout_fields.items():
        assert rollout_implementation[key] == value
    assert rollout_implementation["main_project_consumer_cutover_status"] == (
        "root_default_entrypoint_cutover_applied"
    )
    assert rollout_implementation["main_project_consumer_cutover_entrypoint"] == (
        "engine_v2.adapters.production.consumer_cutover.describe_main_project_consumer_cutover"
    )
    cutover = rollout_implementation["main_project_consumer_cutover"]
    assert cutover["first_patch_boundary"] == "session_engine_selector"
    assert cutover["first_patch_policy"] == "v1_default_v2_opt_in_mapper_landed"
    assert cutover["ordered_steps"][0]["consumer_surface"] == "main_project_session_engine_selector"
    assert cutover["ordered_steps"][-1]["consumer_surface"] == "root_default_entrypoint_cutover"
    assert cutover["default_entrypoint_cutover_approval_evidence"]["status"] == "submitted"
    assert (
        cutover["default_entrypoint_cutover_approval_evidence"]["default_switch_applied"]
        is True
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_not_recorded"
        in evidence["remaining_blockers"]
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted"
        in evidence["remaining_blockers"]
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted"
        in evidence["remaining_blockers"]
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted"
        in evidence["remaining_blockers"]
    )
    assert "production_request_builder_draft_not_approved" in evidence["remaining_blockers"]
