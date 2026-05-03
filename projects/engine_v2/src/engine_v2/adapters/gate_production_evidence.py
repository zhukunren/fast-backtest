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
    ProductionIOAdapterContract,
    ProductionIOImplementationExecutionApprovalContract,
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
    describe_production_io_adapter_contract,
    describe_production_io_implementation_execution_approval_contract,
    describe_production_io_implementation_plan_contract,
    describe_production_rollout_observability_contract,
    describe_production_rollout_observability_implementation_execution_approval_contract,
    describe_production_rollout_observability_implementation_plan_contract,
    describe_production_runtime_consumer_ownership_contract,
    describe_production_runtime_implementation_boundary_contract,
    describe_production_runtime_surface_contract,
)


@dataclass(frozen=True, slots=True)
class ProductionGateContracts:
    """Production descriptor bundle used by gate assessment evidence builders."""

    runtime_surface: ProductionRuntimeSurfaceContract
    runtime_implementation_boundary: ProductionRuntimeImplementationBoundaryContract
    runtime_consumer_ownership: ProductionRuntimeConsumerOwnershipContract
    io_adapter: ProductionIOAdapterContract
    io_implementation_plan: ProductionIOImplementationPlanContract
    io_implementation_execution_approval: ProductionIOImplementationExecutionApprovalContract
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


def _build_approval_execution_closed_evidence(*, prefix: str, approval: Any) -> dict[str, Any]:
    return {
        f"{prefix}_contract": approval.contract,
        f"{prefix}_maturity": approval.maturity,
        f"{prefix}_status": approval.approval_status,
        f"{prefix.removesuffix('_approval')}_status": approval.execution_status,
        f"{prefix}_validation_gates": list(approval.validation_gates),
        f"{prefix}_evidence_requirements": list(approval.evidence_requirements),
    }


def build_production_gate_contracts() -> ProductionGateContracts:
    """Instantiate the frozen production descriptors once for a gate assessment."""

    return ProductionGateContracts(
        runtime_surface=describe_production_runtime_surface_contract(),
        runtime_implementation_boundary=describe_production_runtime_implementation_boundary_contract(),
        runtime_consumer_ownership=describe_production_runtime_consumer_ownership_contract(),
        io_adapter=describe_production_io_adapter_contract(),
        io_implementation_plan=describe_production_io_implementation_plan_contract(),
        io_implementation_execution_approval=describe_production_io_implementation_execution_approval_contract(),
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
    calendar_adapter = contracts.calendar_corporate_action_adapter
    calendar_plan = contracts.calendar_corporate_action_implementation_plan
    calendar_approval = contracts.calendar_corporate_action_implementation_execution_approval
    broker_rule_profile = contracts.broker_rule_profile
    broker_plan = contracts.broker_rule_profile_implementation_plan
    broker_approval = contracts.broker_rule_profile_implementation_execution_approval
    rollout_observability = contracts.rollout_observability
    rollout_observability_plan = contracts.rollout_observability_implementation_plan
    rollout_observability_approval = contracts.rollout_observability_implementation_execution_approval
    return {
        "production_runtime_surface": runtime_surface.production_runtime_surface,
        "production_runtime_surface_contract": runtime_surface.contract,
        "production_runtime_surface_maturity": runtime_surface.maturity,
        "production_runtime_callable_entrypoint": runtime_surface.callable_entrypoint,
        "production_runtime_implementation_boundary_contract": runtime_implementation.contract,
        "production_io_adapter_contract": io_adapter.contract,
        "production_io_adapter_maturity": io_adapter.maturity,
        "production_io_implementation_plan_contract": io_plan.contract,
        "production_io_implementation_plan_maturity": io_plan.maturity,
        "production_io_implementation_plan_status": io_plan.implementation_status,
        "production_io_implementation_execution_approval_contract": io_approval.contract,
        "production_io_implementation_execution_approval_maturity": io_approval.maturity,
        "production_io_implementation_execution_approval_status": io_approval.approval_status,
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
        "production_runtime_consumer_ownership_contract": runtime_consumer_ownership.contract,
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
    calendar_adapter = contracts.calendar_corporate_action_adapter
    calendar_plan = contracts.calendar_corporate_action_implementation_plan
    calendar_approval = contracts.calendar_corporate_action_implementation_execution_approval
    broker_rule_profile = contracts.broker_rule_profile
    broker_plan = contracts.broker_rule_profile_implementation_plan
    broker_approval = contracts.broker_rule_profile_implementation_execution_approval
    rollout_observability = contracts.rollout_observability
    rollout_observability_plan = contracts.rollout_observability_implementation_plan
    rollout_observability_approval = contracts.rollout_observability_implementation_execution_approval
    return {
        "production_runtime_surface": runtime_surface.production_runtime_surface,
        "production_runtime_surface_contract": runtime_surface.contract,
        "production_runtime_implementation_boundary_contract": runtime_implementation.contract,
        "production_io_adapter_contract": io_adapter.contract,
        "production_io_implementation_plan_contract": io_plan.contract,
        "production_io_implementation_execution_approval_contract": io_approval.contract,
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
    calendar_adapter = contracts.calendar_corporate_action_adapter
    calendar_plan = contracts.calendar_corporate_action_implementation_plan
    calendar_approval = contracts.calendar_corporate_action_implementation_execution_approval
    broker_rule_profile = contracts.broker_rule_profile
    broker_plan = contracts.broker_rule_profile_implementation_plan
    broker_approval = contracts.broker_rule_profile_implementation_execution_approval
    rollout_observability = contracts.rollout_observability
    rollout_observability_plan = contracts.rollout_observability_implementation_plan
    rollout_observability_approval = contracts.rollout_observability_implementation_execution_approval
    return {
        "replace_gate_status": replace_gate_status,
        "adapter_gate_status": adapter_gate_status,
        "production_runtime_surface": runtime_surface.production_runtime_surface,
        "production_runtime_surface_contract": runtime_surface.contract,
        "production_runtime_surface_maturity": runtime_surface.maturity,
        "production_runtime_callable_entrypoint": runtime_surface.callable_entrypoint,
        "production_runtime_implementation_boundary_contract": runtime_implementation.contract,
        "production_io_adapter_contract": io_adapter.contract,
        "production_io_adapter_maturity": io_adapter.maturity,
        "production_io_adapter_entrypoint": io_adapter.adapter_entrypoint,
        "production_io_adapter_open_items": list(io_adapter.open_items),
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
        "production_runtime_consumer_ownership_contract": runtime_consumer_ownership.contract,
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
    runtime_surface_manifest = contracts.runtime_surface.to_manifest()
    runtime_implementation_manifest = contracts.runtime_implementation_boundary.to_manifest()
    runtime_consumer_ownership_manifest = contracts.runtime_consumer_ownership.to_manifest()
    io_adapter_manifest = contracts.io_adapter.to_manifest()
    io_plan_manifest = contracts.io_implementation_plan.to_manifest()
    io_approval_manifest = contracts.io_implementation_execution_approval.to_manifest()
    calendar_adapter_manifest = contracts.calendar_corporate_action_adapter.to_manifest()
    calendar_plan_manifest = contracts.calendar_corporate_action_implementation_plan.to_manifest()
    calendar_approval_manifest = contracts.calendar_corporate_action_implementation_execution_approval.to_manifest()
    broker_rule_profile_manifest = contracts.broker_rule_profile.to_manifest()
    broker_plan_manifest = contracts.broker_rule_profile_implementation_plan.to_manifest()
    broker_approval_manifest = (
        contracts.broker_rule_profile_implementation_execution_approval.to_manifest()
    )
    rollout_observability_manifest = contracts.rollout_observability.to_manifest()
    rollout_observability_plan_manifest = contracts.rollout_observability_implementation_plan.to_manifest()
    rollout_observability_approval_manifest = (
        contracts.rollout_observability_implementation_execution_approval.to_manifest()
    )

    return (
        _build_gate_check_item(
            item_id="production_runtime_surface_contract_frozen",
            status="ready",
            summary=(
                "Production runtime surface now has a machine-readable descriptor, but no callable production "
                "entrypoint is open."
            ),
            evidence=runtime_surface_manifest,
        ),
        _build_gate_check_item(
            item_id="production_runtime_implementation_boundary_frozen",
            status="ready",
            summary=(
                "Production runtime implementation boundary is frozen as a descriptor only; implementation "
                "entrypoint remains not implemented."
            ),
            evidence=runtime_implementation_manifest,
        ),
        _build_gate_check_item(
            item_id="production_runtime_consumer_ownership_frozen",
            status="ready",
            summary=(
                "Production runtime consumer ownership is frozen for pre-rollout use; main-project consumers "
                "remain blocked."
            ),
            evidence=runtime_consumer_ownership_manifest,
        ),
        _build_gate_check_item(
            item_id="production_io_adapter_contract_frozen",
            status="ready",
            summary=(
                "Production IO adapter contract is frozen as a descriptor only; production source binding and "
                "result persistence remain unimplemented."
            ),
            evidence=io_adapter_manifest,
        ),
        _build_gate_check_item(
            item_id="production_io_implementation_plan_contract_frozen",
            status="ready",
            summary=(
                "Production IO implementation plan contract is frozen as a descriptor only; implementation "
                "execution remains not executed and callable entrypoint stays closed."
            ),
            evidence=io_plan_manifest,
        ),
        _build_gate_check_item(
            item_id="production_io_implementation_execution_approval_contract_frozen",
            status="ready",
            summary=(
                "Production IO implementation execution approval contract is frozen as a descriptor only; "
                "approval remains not approved, execution remains not started, and callable entrypoint stays "
                "closed."
            ),
            evidence=io_approval_manifest,
        ),
        _build_gate_check_item(
            item_id="production_calendar_corporate_action_adapter_contract_frozen",
            status="ready",
            summary=(
                "Production calendar/corporate-action adapter contract is frozen as a descriptor only; provider "
                "binding and adjustment policy remain unimplemented."
            ),
            evidence=calendar_adapter_manifest,
        ),
        _build_gate_check_item(
            item_id="production_calendar_corporate_action_implementation_plan_contract_frozen",
            status="ready",
            summary=(
                "Production calendar/corporate-action implementation plan contract is frozen as a descriptor "
                "only; implementation execution remains not executed and callable entrypoint stays closed."
            ),
            evidence=calendar_plan_manifest,
        ),
        _build_gate_check_item(
            item_id="production_calendar_corporate_action_implementation_execution_approval_contract_frozen",
            status="ready",
            summary=(
                "Production calendar/corporate-action implementation execution approval contract is frozen as "
                "a descriptor only; approval remains not approved, execution remains not started, and callable "
                "entrypoint stays closed."
            ),
            evidence=calendar_approval_manifest,
        ),
        _build_gate_check_item(
            item_id="production_broker_rule_profile_contract_frozen",
            status="ready",
            summary=(
                "Production broker rule profile contract is frozen as a descriptor only; broker rule provider "
                "binding and policy validation remain unimplemented."
            ),
            evidence=broker_rule_profile_manifest,
        ),
        _build_gate_check_item(
            item_id="production_broker_rule_profile_implementation_plan_contract_frozen",
            status="ready",
            summary=(
                "Production broker rule profile implementation plan contract is frozen as a descriptor only; "
                "implementation execution remains not executed and callable entrypoint stays closed."
            ),
            evidence=broker_plan_manifest,
        ),
        _build_gate_check_item(
            item_id="production_broker_rule_profile_implementation_execution_approval_contract_frozen",
            status="ready",
            summary=(
                "Production broker rule profile implementation execution approval contract is frozen as a "
                "descriptor only; approval remains not approved, execution remains not started, and callable "
                "entrypoint stays closed."
            ),
            evidence=broker_approval_manifest,
        ),
        _build_gate_check_item(
            item_id="production_rollout_observability_contract_frozen",
            status="ready",
            summary=(
                "Production rollout observability contract is frozen as a descriptor only; observability "
                "pipeline, alert thresholds, and rollback evidence store remain unimplemented."
            ),
            evidence=rollout_observability_manifest,
        ),
        _build_gate_check_item(
            item_id="production_rollout_observability_implementation_plan_contract_frozen",
            status="ready",
            summary=(
                "Production rollout observability implementation plan contract is frozen as a descriptor only; "
                "implementation execution remains not executed and callable entrypoint stays closed."
            ),
            evidence=rollout_observability_plan_manifest,
        ),
        _build_gate_check_item(
            item_id="production_rollout_observability_implementation_execution_approval_contract_frozen",
            status="ready",
            summary=(
                "Production rollout observability implementation execution approval contract is frozen as "
                "a descriptor only; approval remains not approved, execution remains not started, and callable "
                "entrypoint stays closed."
            ),
            evidence=rollout_observability_approval_manifest,
        ),
        _build_gate_check_item(
            item_id="production_runtime_surfaces_closed",
            status="blocked",
            summary=(
                "Broader production runtime surfaces remain closed until production IO and "
                "calendar/corporate-action approval/execution, broker rule-profile approval/execution, "
                "observability approval/execution, consumer invocation approval, and rollout approval are complete."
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
