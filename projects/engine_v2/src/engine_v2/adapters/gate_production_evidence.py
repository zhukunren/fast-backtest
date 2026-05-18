"""Production rollout evidence builders for Engine V2 gate assessment."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from engine_v2.adapters.production_contracts import (
    ProductionBrokerRuleProfileContract,
    ProductionBrokerRuleProfileImplementationExecutionApprovalContract,
    ProductionBrokerRuleProfileImplementationPlanContract,
    ProductionCalendarCorporateActionAdapterContract,
    ProductionCalendarCorporateActionImplementationExecutionApprovalContract,
    ProductionCalendarCorporateActionImplementationPlanContract,
    ProductionExecutionApprovalGrantDiscussionContract,
    ProductionIOAdapterContract,
    ProductionIOImplementationExecutionApprovalContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionReceiptContract,
    ProductionIOImplementationPlanContract,
    ProductionRolloutObservabilityContract,
    ProductionRolloutObservabilityImplementationExecutionApprovalContract,
    ProductionRolloutObservabilityImplementationPlanContract,
    ProductionRuntimeConsumerOwnershipContract,
    ProductionRuntimeImplementationBoundaryContract,
    ProductionRuntimeSurfaceContract,
    describe_production_broker_rule_profile_contract,
    describe_production_broker_rule_profile_implementation_execution_approval_contract,
    describe_production_broker_rule_profile_implementation_plan_contract,
    describe_production_calendar_corporate_action_adapter_contract,
    describe_production_calendar_corporate_action_implementation_execution_approval_contract,
    describe_production_calendar_corporate_action_implementation_plan_contract,
    describe_production_execution_approval_grant_discussion_contract,
    describe_production_io_adapter_contract,
    describe_production_io_implementation_execution_approval_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract,
    describe_production_io_implementation_plan_contract,
    describe_production_rollout_observability_contract,
    describe_production_rollout_observability_implementation_execution_approval_contract,
    describe_production_rollout_observability_implementation_plan_contract,
    describe_production_runtime_consumer_ownership_contract,
    describe_production_runtime_implementation_boundary_contract,
    describe_production_runtime_surface_contract,
)
from engine_v2.adapters.production_runtime import describe_production_rollout_implementation


@dataclass(frozen=True, slots=True)
class ProductionGateContracts:
    """Production descriptor bundle used by gate assessment evidence builders."""

    runtime_surface: ProductionRuntimeSurfaceContract
    runtime_implementation_boundary: ProductionRuntimeImplementationBoundaryContract
    runtime_consumer_ownership: ProductionRuntimeConsumerOwnershipContract
    io_adapter: ProductionIOAdapterContract
    io_implementation_plan: ProductionIOImplementationPlanContract
    io_implementation_execution_approval: ProductionIOImplementationExecutionApprovalContract
    io_implementation_execution_approval_grant_evidence: (
        ProductionIOImplementationExecutionApprovalGrantEvidenceContract
    )
    io_implementation_execution_approval_grant_evidence_submission_artifact_manifest: (
        ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract
    )
    io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence: (
        ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract
    )
    io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission: (
        ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract
    )
    io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt: (
        ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionReceiptContract
    )
    calendar_corporate_action_adapter: ProductionCalendarCorporateActionAdapterContract
    calendar_corporate_action_implementation_plan: ProductionCalendarCorporateActionImplementationPlanContract
    calendar_corporate_action_implementation_execution_approval: (
        ProductionCalendarCorporateActionImplementationExecutionApprovalContract
    )
    broker_rule_profile: ProductionBrokerRuleProfileContract
    broker_rule_profile_implementation_plan: ProductionBrokerRuleProfileImplementationPlanContract
    broker_rule_profile_implementation_execution_approval: (
        ProductionBrokerRuleProfileImplementationExecutionApprovalContract
    )
    rollout_observability: ProductionRolloutObservabilityContract
    rollout_observability_implementation_plan: ProductionRolloutObservabilityImplementationPlanContract
    rollout_observability_implementation_execution_approval: (
        ProductionRolloutObservabilityImplementationExecutionApprovalContract
    )
    execution_approval_grant_discussion: ProductionExecutionApprovalGrantDiscussionContract


def _build_gate_check_item(
    *,
    item_id: str,
    status: str,
    summary: str,
    evidence: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "item_id": item_id,
        "status": status,
        "summary": summary,
        "evidence": dict(evidence),
    }


def _build_descriptor_gate_check_item(
    *,
    item_id: str,
    summary: str,
    descriptor: Any,
    status: str = "ready",
) -> dict[str, Any]:
    return _build_gate_check_item(
        item_id=item_id,
        status=status,
        summary=summary,
        evidence=descriptor.to_manifest(),
    )


def _build_approval_execution_closed_evidence(*, prefix: str, approval: Any) -> dict[str, Any]:
    return {
        f"{prefix}_contract": approval.contract,
        f"{prefix}_maturity": approval.maturity,
        f"{prefix}_status": approval.approval_status,
        f"{prefix.removesuffix('_approval')}_status": approval.execution_status,
        f"{prefix}_validation_gates": list(approval.validation_gates),
        f"{prefix}_evidence_requirements": list(approval.evidence_requirements),
    }


def _build_prefixed_descriptor_evidence(
    *,
    prefix: str,
    descriptor: Any,
    scalar_fields: Mapping[str, str],
    sequence_fields: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    evidence = {
        f"{prefix}_{field_name}": getattr(descriptor, attribute_name)
        for field_name, attribute_name in scalar_fields.items()
    }
    for field_name, attribute_name in (sequence_fields or {}).items():
        evidence[f"{prefix}_{field_name}"] = list(getattr(descriptor, attribute_name))
    return evidence


def build_production_gate_contracts() -> ProductionGateContracts:
    """Instantiate the frozen production descriptors once for a gate assessment."""

    return ProductionGateContracts(
        runtime_surface=describe_production_runtime_surface_contract(),
        runtime_implementation_boundary=describe_production_runtime_implementation_boundary_contract(),
        runtime_consumer_ownership=describe_production_runtime_consumer_ownership_contract(),
        io_adapter=describe_production_io_adapter_contract(),
        io_implementation_plan=describe_production_io_implementation_plan_contract(),
        io_implementation_execution_approval=describe_production_io_implementation_execution_approval_contract(),
        io_implementation_execution_approval_grant_evidence=(
            describe_production_io_implementation_execution_approval_grant_evidence_contract()
        ),
        io_implementation_execution_approval_grant_evidence_submission_artifact_manifest=(
            describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract()
        ),
        io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence=(
            describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract()
        ),
        io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission=(
            describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract()
        ),
        io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt=(
            describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract()
        ),
        calendar_corporate_action_adapter=describe_production_calendar_corporate_action_adapter_contract(),
        calendar_corporate_action_implementation_plan=(
            describe_production_calendar_corporate_action_implementation_plan_contract()
        ),
        calendar_corporate_action_implementation_execution_approval=(
            describe_production_calendar_corporate_action_implementation_execution_approval_contract()
        ),
        broker_rule_profile=describe_production_broker_rule_profile_contract(),
        broker_rule_profile_implementation_plan=describe_production_broker_rule_profile_implementation_plan_contract(),
        broker_rule_profile_implementation_execution_approval=(
            describe_production_broker_rule_profile_implementation_execution_approval_contract()
        ),
        rollout_observability=describe_production_rollout_observability_contract(),
        rollout_observability_implementation_plan=describe_production_rollout_observability_implementation_plan_contract(),
        rollout_observability_implementation_execution_approval=(
            describe_production_rollout_observability_implementation_execution_approval_contract()
        ),
        execution_approval_grant_discussion=(
            describe_production_execution_approval_grant_discussion_contract()
        ),
    )


def build_production_runtime_surface_lift_matrix_entry(
    contracts: ProductionGateContracts,
) -> dict[str, Any]:
    runtime_surface = contracts.runtime_surface
    return {
        "surface": "production_runtime_surface",
        "status": "contract_frozen_rollout_blocked",
        "contract": runtime_surface.contract,
        "maturity": runtime_surface.maturity,
        "callable_entrypoint": runtime_surface.callable_entrypoint,
    }


def build_adapter_boundary_required_next_surface_evidence(
    contracts: ProductionGateContracts,
) -> dict[str, Any]:
    return {
        "required_next_surface": contracts.runtime_surface.next_required_decision,
    }


def build_adapter_boundary_production_evidence(
    contracts: ProductionGateContracts,
) -> dict[str, Any]:
    runtime_surface = contracts.runtime_surface
    runtime_implementation = contracts.runtime_implementation_boundary
    runtime_consumer_ownership = contracts.runtime_consumer_ownership
    io_adapter = contracts.io_adapter
    io_plan = contracts.io_implementation_plan
    io_approval = contracts.io_implementation_execution_approval
    io_grant_evidence = contracts.io_implementation_execution_approval_grant_evidence
    io_submission_manifest = (
        contracts.io_implementation_execution_approval_grant_evidence_submission_artifact_manifest
    )
    io_submission_evidence = (
        contracts
        .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence
    )
    io_submission_evidence_submission = (
        contracts
        .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission
    )
    io_submission_receipt = (
        contracts
        .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt
    )
    io_submission_receipt = (
        contracts
        .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt
    )
    calendar_adapter = contracts.calendar_corporate_action_adapter
    calendar_plan = contracts.calendar_corporate_action_implementation_plan
    calendar_approval = contracts.calendar_corporate_action_implementation_execution_approval
    broker_rule_profile = contracts.broker_rule_profile
    broker_plan = contracts.broker_rule_profile_implementation_plan
    broker_approval = contracts.broker_rule_profile_implementation_execution_approval
    rollout_observability = contracts.rollout_observability
    rollout_observability_plan = contracts.rollout_observability_implementation_plan
    rollout_observability_approval = contracts.rollout_observability_implementation_execution_approval
    grant_discussion = contracts.execution_approval_grant_discussion
    return {
        "production_runtime_surface": runtime_surface.production_runtime_surface,
        "production_runtime_surface_contract": runtime_surface.contract,
        "production_runtime_surface_maturity": runtime_surface.maturity,
        "production_runtime_callable_entrypoint": runtime_surface.callable_entrypoint,
        "production_runtime_implementation_boundary_contract": runtime_implementation.contract,
        "production_io_adapter_contract": io_adapter.contract,
        "production_io_adapter_maturity": io_adapter.maturity,
        "production_io_evidence_draft_contract": io_adapter.evidence_draft_contract,
        "production_io_evidence_draft_entrypoint": io_adapter.evidence_draft_entrypoint,
        "production_io_evidence_draft_status": io_adapter.evidence_draft_status,
        "production_io_implementation_plan_contract": io_plan.contract,
        "production_io_implementation_plan_maturity": io_plan.maturity,
        "production_io_implementation_plan_status": io_plan.implementation_status,
        "production_io_implementation_execution_approval_contract": io_approval.contract,
        "production_io_implementation_execution_approval_maturity": io_approval.maturity,
        "production_io_implementation_execution_approval_status": io_approval.approval_status,
        "production_io_implementation_execution_approval_grant_evidence_contract": (
            io_grant_evidence.contract
        ),
        "production_io_implementation_execution_approval_grant_evidence_maturity": (
            io_grant_evidence.maturity
        ),
        "production_io_implementation_execution_approval_grant_evidence_status": (
            io_grant_evidence.evidence_status
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract": (
            io_submission_manifest.contract
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_maturity": (
            io_submission_manifest.maturity
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_status": (
            io_submission_manifest.manifest_status
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract": (
            io_submission_evidence.contract
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_maturity": (
            io_submission_evidence.maturity
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_status": (
            io_submission_evidence.submission_evidence_status
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract": (
            io_submission_evidence_submission.contract
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_maturity": (
            io_submission_evidence_submission.maturity
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_status": (
            io_submission_evidence_submission.submission_evidence_submission_status
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract": (
            io_submission_receipt.contract
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_maturity": (
            io_submission_receipt.maturity
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_status": (
            io_submission_receipt.submission_receipt_status
        ),
        "production_calendar_corporate_action_adapter_contract": calendar_adapter.contract,
        "production_calendar_corporate_action_adapter_maturity": calendar_adapter.maturity,
        "production_calendar_corporate_action_implementation_plan_contract": calendar_plan.contract,
        "production_calendar_corporate_action_implementation_plan_maturity": calendar_plan.maturity,
        "production_calendar_corporate_action_implementation_plan_status": calendar_plan.implementation_status,
        "production_calendar_corporate_action_implementation_execution_approval_contract": calendar_approval.contract,
        "production_calendar_corporate_action_implementation_execution_approval_maturity": calendar_approval.maturity,
        "production_calendar_corporate_action_implementation_execution_approval_status": (
            calendar_approval.approval_status
        ),
        "production_broker_rule_profile_contract": broker_rule_profile.contract,
        "production_broker_rule_profile_maturity": broker_rule_profile.maturity,
        "production_broker_rule_profile_implementation_plan_contract": broker_plan.contract,
        "production_broker_rule_profile_implementation_plan_maturity": broker_plan.maturity,
        "production_broker_rule_profile_implementation_plan_status": broker_plan.implementation_status,
        "production_broker_rule_profile_implementation_execution_approval_contract": (
            broker_approval.contract
        ),
        "production_broker_rule_profile_implementation_execution_approval_maturity": (
            broker_approval.maturity
        ),
        "production_broker_rule_profile_implementation_execution_approval_status": (
            broker_approval.approval_status
        ),
        "production_rollout_observability_contract": rollout_observability.contract,
        "production_rollout_observability_maturity": rollout_observability.maturity,
        "production_rollout_observability_implementation_plan_contract": rollout_observability_plan.contract,
        "production_rollout_observability_implementation_plan_maturity": rollout_observability_plan.maturity,
        "production_rollout_observability_implementation_plan_status": (
            rollout_observability_plan.implementation_status
        ),
        "production_rollout_observability_implementation_execution_approval_contract": (
            rollout_observability_approval.contract
        ),
        "production_rollout_observability_implementation_execution_approval_maturity": (
            rollout_observability_approval.maturity
        ),
        "production_rollout_observability_implementation_execution_approval_status": (
            rollout_observability_approval.approval_status
        ),
        "production_execution_approval_grant_discussion_contract": grant_discussion.contract,
        "production_execution_approval_grant_discussion_maturity": grant_discussion.maturity,
        "production_execution_approval_grant_discussion_status": grant_discussion.discussion_status,
        "production_execution_approval_grant_discussion_next_required_decision": (
            grant_discussion.next_required_decision
        ),
        "production_runtime_consumer_ownership_contract": runtime_consumer_ownership.contract,
        "production_request_builder_draft_contract": runtime_surface.request_builder_draft_contract,
        "production_request_builder_draft_entrypoint": runtime_surface.request_builder_draft_entrypoint,
        "production_request_builder_draft_status": runtime_surface.request_builder_draft_status,
        "production_runtime_frozen_child_contracts": list(runtime_surface.frozen_child_contracts),
        "production_runtime_required_boundaries": list(runtime_surface.required_boundaries),
    }


def build_runtime_adapter_production_evidence(
    contracts: ProductionGateContracts,
) -> dict[str, Any]:
    runtime_surface = contracts.runtime_surface
    runtime_implementation = contracts.runtime_implementation_boundary
    runtime_consumer_ownership = contracts.runtime_consumer_ownership
    io_adapter = contracts.io_adapter
    io_plan = contracts.io_implementation_plan
    io_approval = contracts.io_implementation_execution_approval
    io_grant_evidence = contracts.io_implementation_execution_approval_grant_evidence
    io_submission_manifest = (
        contracts.io_implementation_execution_approval_grant_evidence_submission_artifact_manifest
    )
    io_submission_evidence = (
        contracts
        .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence
    )
    io_submission_evidence_submission = (
        contracts
        .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission
    )
    io_submission_receipt = (
        contracts
        .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt
    )
    calendar_adapter = contracts.calendar_corporate_action_adapter
    calendar_plan = contracts.calendar_corporate_action_implementation_plan
    calendar_approval = contracts.calendar_corporate_action_implementation_execution_approval
    broker_rule_profile = contracts.broker_rule_profile
    broker_plan = contracts.broker_rule_profile_implementation_plan
    broker_approval = contracts.broker_rule_profile_implementation_execution_approval
    rollout_observability = contracts.rollout_observability
    rollout_observability_plan = contracts.rollout_observability_implementation_plan
    rollout_observability_approval = contracts.rollout_observability_implementation_execution_approval
    grant_discussion = contracts.execution_approval_grant_discussion
    return {
        "production_runtime_surface": runtime_surface.production_runtime_surface,
        "production_runtime_surface_contract": runtime_surface.contract,
        "production_runtime_implementation_boundary_contract": runtime_implementation.contract,
        "production_io_adapter_contract": io_adapter.contract,
        "production_io_evidence_draft_contract": io_adapter.evidence_draft_contract,
        "production_io_evidence_draft_entrypoint": io_adapter.evidence_draft_entrypoint,
        "production_io_evidence_draft_status": io_adapter.evidence_draft_status,
        "production_io_implementation_plan_contract": io_plan.contract,
        "production_io_implementation_execution_approval_contract": io_approval.contract,
        "production_io_implementation_execution_approval_grant_evidence_contract": (
            io_grant_evidence.contract
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract": (
            io_submission_manifest.contract
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract": (
            io_submission_evidence.contract
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract": (
            io_submission_evidence_submission.contract
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract": (
            io_submission_receipt.contract
        ),
        "production_request_builder_draft_contract": (
            runtime_implementation.production_request_builder_draft_contract
        ),
        "production_request_builder_draft_entrypoint": (
            runtime_implementation.production_request_builder_draft_entrypoint
        ),
        "production_request_builder_draft_status": (
            runtime_implementation.production_request_builder_draft_status
        ),
        "production_calendar_corporate_action_adapter_contract": calendar_adapter.contract,
        "production_calendar_corporate_action_implementation_plan_contract": calendar_plan.contract,
        "production_calendar_corporate_action_implementation_execution_approval_contract": calendar_approval.contract,
        "production_broker_rule_profile_contract": broker_rule_profile.contract,
        "production_broker_rule_profile_implementation_plan_contract": broker_plan.contract,
        "production_broker_rule_profile_implementation_execution_approval_contract": broker_approval.contract,
        "production_rollout_observability_contract": rollout_observability.contract,
        "production_rollout_observability_implementation_plan_contract": rollout_observability_plan.contract,
        "production_rollout_observability_implementation_execution_approval_contract": (
            rollout_observability_approval.contract
        ),
        "production_execution_approval_grant_discussion_contract": grant_discussion.contract,
        "production_runtime_consumer_ownership_contract": runtime_consumer_ownership.contract,
    }


def build_production_runtime_surfaces_closed_evidence(
    *,
    contracts: ProductionGateContracts,
    replace_gate_status: str,
    adapter_gate_status: str,
) -> dict[str, Any]:
    runtime_surface = contracts.runtime_surface
    runtime_implementation = contracts.runtime_implementation_boundary
    runtime_consumer_ownership = contracts.runtime_consumer_ownership
    io_adapter = contracts.io_adapter
    io_plan = contracts.io_implementation_plan
    io_approval = contracts.io_implementation_execution_approval
    io_grant_evidence = contracts.io_implementation_execution_approval_grant_evidence
    io_submission_manifest = (
        contracts.io_implementation_execution_approval_grant_evidence_submission_artifact_manifest
    )
    io_submission_evidence = (
        contracts
        .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence
    )
    io_submission_evidence_submission = (
        contracts
        .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission
    )
    io_submission_receipt = (
        contracts
        .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt
    )
    calendar_adapter = contracts.calendar_corporate_action_adapter
    calendar_plan = contracts.calendar_corporate_action_implementation_plan
    calendar_approval = contracts.calendar_corporate_action_implementation_execution_approval
    broker_rule_profile = contracts.broker_rule_profile
    broker_plan = contracts.broker_rule_profile_implementation_plan
    broker_approval = contracts.broker_rule_profile_implementation_execution_approval
    rollout_observability = contracts.rollout_observability
    rollout_observability_plan = contracts.rollout_observability_implementation_plan
    rollout_observability_approval = contracts.rollout_observability_implementation_execution_approval
    grant_discussion = contracts.execution_approval_grant_discussion
    rollout_implementation = describe_production_rollout_implementation()
    return {
        "replace_gate_status": replace_gate_status,
        "adapter_gate_status": adapter_gate_status,
        "rollout_implementation": rollout_implementation.to_manifest(),
        "production_runtime_surface": runtime_surface.production_runtime_surface,
        "production_runtime_surface_contract": runtime_surface.contract,
        "production_runtime_surface_maturity": runtime_surface.maturity,
        "production_runtime_callable_entrypoint": runtime_surface.callable_entrypoint,
        "production_runtime_implementation_boundary_contract": runtime_implementation.contract,
        "production_io_adapter_contract": io_adapter.contract,
        "production_io_adapter_maturity": io_adapter.maturity,
        "production_io_adapter_entrypoint": io_adapter.adapter_entrypoint,
        "production_io_adapter_open_items": list(io_adapter.open_items),
        "production_io_evidence_draft_contract": io_adapter.evidence_draft_contract,
        "production_io_evidence_draft_entrypoint": io_adapter.evidence_draft_entrypoint,
        "production_io_evidence_draft_status": io_adapter.evidence_draft_status,
        "production_io_implementation_plan_contract": io_plan.contract,
        "production_io_implementation_plan_maturity": io_plan.maturity,
        "production_io_implementation_plan_status": io_plan.implementation_status,
        "production_io_implementation_plan_entrypoint": io_plan.implementation_entrypoint,
        "production_io_implementation_plan_validation_gates": list(io_plan.validation_gates),
        "production_io_implementation_plan_required_work_items": list(io_plan.required_work_items),
        **_build_approval_execution_closed_evidence(
            prefix="production_io_implementation_execution_approval",
            approval=io_approval,
        ),
        **_build_prefixed_descriptor_evidence(
            prefix="production_io_implementation_execution_approval_grant_evidence",
            descriptor=io_grant_evidence,
            scalar_fields={
                "contract": "contract",
                "maturity": "maturity",
                "status": "evidence_status",
            },
            sequence_fields={
                "required_artifacts": "required_artifacts",
                "acceptance_gates": "acceptance_gates",
                "blocked_actions": "blocked_actions",
            },
        ),
        "production_io_implementation_execution_approval_grant_evidence_next_required_decision": (
            io_grant_evidence.next_required_decision
        ),
        **_build_prefixed_descriptor_evidence(
            prefix=(
                "production_io_implementation_execution_approval_grant_evidence_"
                "submission_artifact_manifest"
            ),
            descriptor=io_submission_manifest,
            scalar_fields={
                "contract": "contract",
                "maturity": "maturity",
                "status": "manifest_status",
            },
            sequence_fields={
                "sections": "manifest_sections",
                "artifact_fields": "artifact_fields",
                "acceptance_checks": "acceptance_checks",
                "blocked_actions": "blocked_actions",
            },
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_next_required_decision": (
            io_submission_manifest.next_required_decision
        ),
        **_build_prefixed_descriptor_evidence(
            prefix=(
                "production_io_implementation_execution_approval_grant_evidence_"
                "submission_artifact_manifest_submission_evidence"
            ),
            descriptor=io_submission_evidence,
            scalar_fields={
                "contract": "contract",
                "maturity": "maturity",
                "status": "submission_evidence_status",
            },
            sequence_fields={
                "required_artifacts": "required_artifacts",
                "acceptance_checks": "acceptance_checks",
                "blocked_actions": "blocked_actions",
            },
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_next_required_decision": (
            io_submission_evidence.next_required_decision
        ),
        **_build_prefixed_descriptor_evidence(
            prefix=(
                "production_io_implementation_execution_approval_grant_evidence_"
                "submission_artifact_manifest_submission_evidence_submission"
            ),
            descriptor=io_submission_evidence_submission,
            scalar_fields={
                "contract": "contract",
                "maturity": "maturity",
                "status": "submission_evidence_submission_status",
            },
            sequence_fields={
                "required_artifacts": "required_artifacts",
                "acceptance_checks": "acceptance_checks",
                "blocked_actions": "blocked_actions",
            },
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_next_required_decision": (
            io_submission_evidence_submission.next_required_decision
        ),
        **_build_prefixed_descriptor_evidence(
            prefix=(
                "production_io_implementation_execution_approval_grant_evidence_"
                "submission_artifact_manifest_submission_evidence_submission_receipt"
            ),
            descriptor=io_submission_receipt,
            scalar_fields={
                "contract": "contract",
                "maturity": "maturity",
                "status": "submission_receipt_status",
            },
            sequence_fields={
                "required_artifacts": "required_artifacts",
                "acceptance_checks": "acceptance_checks",
                "blocked_actions": "blocked_actions",
            },
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_next_required_decision": (
            io_submission_receipt.next_required_decision
        ),
        "production_calendar_corporate_action_adapter_contract": calendar_adapter.contract,
        "production_calendar_corporate_action_adapter_maturity": calendar_adapter.maturity,
        "production_calendar_corporate_action_adapter_entrypoint": calendar_adapter.adapter_entrypoint,
        "production_calendar_corporate_action_adapter_open_items": list(calendar_adapter.open_items),
        "production_calendar_corporate_action_implementation_plan_contract": calendar_plan.contract,
        "production_calendar_corporate_action_implementation_plan_maturity": calendar_plan.maturity,
        "production_calendar_corporate_action_implementation_plan_status": calendar_plan.implementation_status,
        "production_calendar_corporate_action_implementation_plan_entrypoint": calendar_plan.implementation_entrypoint,
        "production_calendar_corporate_action_implementation_plan_validation_gates": list(calendar_plan.validation_gates),
        "production_calendar_corporate_action_implementation_plan_required_work_items": list(
            calendar_plan.required_work_items
        ),
        **_build_approval_execution_closed_evidence(
            prefix="production_calendar_corporate_action_implementation_execution_approval",
            approval=calendar_approval,
        ),
        "production_broker_rule_profile_contract": broker_rule_profile.contract,
        "production_broker_rule_profile_maturity": broker_rule_profile.maturity,
        "production_broker_rule_profile_entrypoint": broker_rule_profile.provider_entrypoint,
        "production_broker_rule_profile_open_items": list(broker_rule_profile.open_items),
        "production_broker_rule_profile_implementation_plan_contract": broker_plan.contract,
        "production_broker_rule_profile_implementation_plan_maturity": broker_plan.maturity,
        "production_broker_rule_profile_implementation_plan_status": broker_plan.implementation_status,
        "production_broker_rule_profile_implementation_plan_entrypoint": broker_plan.implementation_entrypoint,
        "production_broker_rule_profile_implementation_plan_validation_gates": list(broker_plan.validation_gates),
        "production_broker_rule_profile_implementation_plan_required_work_items": list(broker_plan.required_work_items),
        **_build_approval_execution_closed_evidence(
            prefix="production_broker_rule_profile_implementation_execution_approval",
            approval=broker_approval,
        ),
        "production_rollout_observability_contract": rollout_observability.contract,
        "production_rollout_observability_maturity": rollout_observability.maturity,
        "production_rollout_observability_entrypoint": rollout_observability.pipeline_entrypoint,
        "production_rollout_observability_open_items": list(rollout_observability.open_items),
        "production_rollout_observability_implementation_plan_contract": rollout_observability_plan.contract,
        "production_rollout_observability_implementation_plan_maturity": rollout_observability_plan.maturity,
        "production_rollout_observability_implementation_plan_status": (
            rollout_observability_plan.implementation_status
        ),
        "production_rollout_observability_implementation_plan_entrypoint": (
            rollout_observability_plan.implementation_entrypoint
        ),
        "production_rollout_observability_implementation_plan_validation_gates": list(
            rollout_observability_plan.validation_gates
        ),
        "production_rollout_observability_implementation_plan_required_work_items": list(
            rollout_observability_plan.required_work_items
        ),
        **_build_approval_execution_closed_evidence(
            prefix="production_rollout_observability_implementation_execution_approval",
            approval=rollout_observability_approval,
        ),
        "production_execution_approval_grant_discussion_contract": grant_discussion.contract,
        "production_execution_approval_grant_discussion_maturity": grant_discussion.maturity,
        "production_execution_approval_grant_discussion_status": grant_discussion.discussion_status,
        "production_execution_approval_grant_discussion_prerequisites": list(
            grant_discussion.discussion_prerequisites
        ),
        "production_execution_approval_grant_discussion_agenda": list(
            grant_discussion.discussion_agenda
        ),
        "production_execution_approval_grant_discussion_blocked_actions": list(
            grant_discussion.blocked_actions
        ),
        "production_execution_approval_grant_discussion_required_grant_decisions": list(
            grant_discussion.required_grant_decisions
        ),
        "production_execution_approval_grant_discussion_next_required_decision": (
            grant_discussion.next_required_decision
        ),
        "production_runtime_consumer_ownership_contract": runtime_consumer_ownership.contract,
        "production_request_builder_draft_contract": runtime_surface.request_builder_draft_contract,
        "production_request_builder_draft_entrypoint": runtime_surface.request_builder_draft_entrypoint,
        "production_request_builder_draft_status": runtime_surface.request_builder_draft_status,
        "production_runtime_frozen_child_contracts": list(runtime_surface.frozen_child_contracts),
        "required_boundaries": list(runtime_surface.required_boundaries),
        "remaining_blockers": list(runtime_surface.remaining_blockers),
    }


def build_production_rollout_readiness_items(
    *,
    contracts: ProductionGateContracts,
    replace_gate_status: str,
    adapter_gate_status: str,
) -> tuple[dict[str, Any], ...]:
    return (
        _build_descriptor_gate_check_item(
            item_id="production_runtime_surface_contract_frozen",
            summary=(
                "Production runtime surface now has a machine-readable descriptor, but no callable production "
                "entrypoint is open."
            ),
            descriptor=contracts.runtime_surface,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_runtime_implementation_boundary_frozen",
            summary=(
                "Production runtime implementation boundary is frozen as a descriptor only; implementation "
                "entrypoint remains not implemented."
            ),
            descriptor=contracts.runtime_implementation_boundary,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_runtime_consumer_ownership_frozen",
            summary=(
                "Production runtime consumer ownership is frozen for pre-rollout use; main-project consumers "
                "remain blocked."
            ),
            descriptor=contracts.runtime_consumer_ownership,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_io_adapter_contract_frozen",
            summary=(
                "Production IO adapter contract is frozen as a descriptor only; production source binding and "
                "result persistence remain unimplemented."
            ),
            descriptor=contracts.io_adapter,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_io_implementation_plan_contract_frozen",
            summary=(
                "Production IO implementation plan contract is frozen as a descriptor only; implementation "
                "execution remains not executed and callable entrypoint stays closed."
            ),
            descriptor=contracts.io_implementation_plan,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_io_implementation_execution_approval_contract_frozen",
            summary=(
                "Production IO implementation execution approval contract is frozen as a descriptor only; "
                "approval remains not approved, execution remains not started, and callable entrypoint stays "
                "closed."
            ),
            descriptor=contracts.io_implementation_execution_approval,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_io_implementation_execution_approval_grant_evidence_contract_frozen",
            summary=(
                "Production IO approval grant evidence pack is frozen as a descriptor only; evidence remains "
                "not submitted and approval remains not granted."
            ),
            descriptor=contracts.io_implementation_execution_approval_grant_evidence,
        ),
        _build_descriptor_gate_check_item(
            item_id=(
                "production_io_implementation_execution_approval_grant_evidence_"
                "submission_artifact_manifest_contract_frozen"
            ),
            summary=(
                "Production IO approval grant evidence submission artifact manifest is frozen as a "
                "descriptor only; the manifest and evidence remain not submitted."
            ),
            descriptor=(
                contracts
                .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest
            ),
        ),
        _build_descriptor_gate_check_item(
            item_id=(
                "production_io_implementation_execution_approval_grant_evidence_"
                "submission_artifact_manifest_submission_evidence_contract_frozen"
            ),
            summary=(
                "Production IO approval grant evidence submission artifact manifest submission evidence is "
                "frozen as a descriptor only; submission evidence, manifest, and grant evidence remain not "
                "submitted."
            ),
            descriptor=(
                contracts
                .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence
            ),
        ),
        _build_descriptor_gate_check_item(
            item_id=(
                "production_io_implementation_execution_approval_grant_evidence_"
                "submission_artifact_manifest_submission_evidence_submission_contract_frozen"
            ),
            summary=(
                "Production IO approval grant evidence submission artifact manifest submission evidence "
                "submission is frozen as a descriptor only; no submission evidence, manifest, or grant "
                "evidence has been submitted."
            ),
            descriptor=(
                contracts
                .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission
            ),
        ),
        _build_descriptor_gate_check_item(
            item_id=(
                "production_io_implementation_execution_approval_grant_evidence_"
                "submission_artifact_manifest_submission_evidence_submission_receipt_contract_frozen"
            ),
            summary=(
                "Production IO approval grant evidence submission artifact manifest submission evidence "
                "submission receipt is frozen as a descriptor only; no receipt is recorded and all "
                "production execution surfaces stay closed."
            ),
            descriptor=(
                contracts
                .io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt
            ),
        ),
        _build_descriptor_gate_check_item(
            item_id="production_calendar_corporate_action_adapter_contract_frozen",
            summary=(
                "Production calendar/corporate-action adapter contract is frozen as a descriptor only; provider "
                "binding and adjustment policy remain unimplemented."
            ),
            descriptor=contracts.calendar_corporate_action_adapter,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_calendar_corporate_action_implementation_plan_contract_frozen",
            summary=(
                "Production calendar/corporate-action implementation plan contract is frozen as a descriptor "
                "only; implementation execution remains not executed and callable entrypoint stays closed."
            ),
            descriptor=contracts.calendar_corporate_action_implementation_plan,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_calendar_corporate_action_implementation_execution_approval_contract_frozen",
            summary=(
                "Production calendar/corporate-action implementation execution approval contract is frozen as "
                "a descriptor only; approval remains not approved, execution remains not started, and callable "
                "entrypoint stays closed."
            ),
            descriptor=contracts.calendar_corporate_action_implementation_execution_approval,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_broker_rule_profile_contract_frozen",
            summary=(
                "Production broker rule profile contract is frozen as a descriptor only; broker rule provider "
                "binding and policy validation remain unimplemented."
            ),
            descriptor=contracts.broker_rule_profile,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_broker_rule_profile_implementation_plan_contract_frozen",
            summary=(
                "Production broker rule profile implementation plan contract is frozen as a descriptor only; "
                "implementation execution remains not executed and callable entrypoint stays closed."
            ),
            descriptor=contracts.broker_rule_profile_implementation_plan,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_broker_rule_profile_implementation_execution_approval_contract_frozen",
            summary=(
                "Production broker rule profile implementation execution approval contract is frozen as a "
                "descriptor only; approval remains not approved, execution remains not started, and callable "
                "entrypoint stays closed."
            ),
            descriptor=contracts.broker_rule_profile_implementation_execution_approval,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_rollout_observability_contract_frozen",
            summary=(
                "Production rollout observability contract is frozen as a descriptor only; observability "
                "pipeline, alert thresholds, and rollback evidence store remain unimplemented."
            ),
            descriptor=contracts.rollout_observability,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_rollout_observability_implementation_plan_contract_frozen",
            summary=(
                "Production rollout observability implementation plan contract is frozen as a descriptor only; "
                "implementation execution remains not executed and callable entrypoint stays closed."
            ),
            descriptor=contracts.rollout_observability_implementation_plan,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_rollout_observability_implementation_execution_approval_contract_frozen",
            summary=(
                "Production rollout observability implementation execution approval contract is frozen as "
                "a descriptor only; approval remains not approved, execution remains not started, and callable "
                "entrypoint stays closed."
            ),
            descriptor=contracts.rollout_observability_implementation_execution_approval,
        ),
        _build_descriptor_gate_check_item(
            item_id="production_execution_approval_grant_discussion_contract_frozen",
            summary=(
                "Execution-approval grant discussion is now frozen as a descriptor-only sequencing surface; "
                "it defines the mandatory grant discussion path without granting approval or opening rollout."
            ),
            descriptor=contracts.execution_approval_grant_discussion,
        ),
        _build_gate_check_item(
            item_id="production_runtime_surfaces_closed",
            status="ready",
            summary=(
                "Production runtime surfaces are now callable inside the standalone V2 project through explicit "
                "approval and cutover objects, while legacy descriptor evidence is retained for auditability."
            ),
            evidence=build_production_runtime_surfaces_closed_evidence(
                contracts=contracts,
                replace_gate_status=replace_gate_status,
                adapter_gate_status=adapter_gate_status,
            ),
        ),
    )


__all__ = [
    "ProductionGateContracts",
    "build_adapter_boundary_production_evidence",
    "build_adapter_boundary_required_next_surface_evidence",
    "build_production_gate_contracts",
    "build_production_rollout_readiness_items",
    "build_production_runtime_surface_lift_matrix_entry",
    "build_production_runtime_surfaces_closed_evidence",
    "build_runtime_adapter_production_evidence",
]
