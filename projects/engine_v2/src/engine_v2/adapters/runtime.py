"""In-process runtime adapter API for arbitrary Engine V2 requests."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from engine_v2.api.models import EngineRequest, RunResult
from engine_v2.api.runner import run_backtest_v2
from engine_v2.adapters.production_contracts import (
    PRODUCTION_BROKER_RULE_PROFILE_CONTRACT,
    PRODUCTION_BROKER_RULE_PROFILE_DETERMINISM_REQUIREMENTS,
    PRODUCTION_BROKER_RULE_PROFILE_INPUT_CHANNELS,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_MATURITY,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_NON_GOALS,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_PHASES,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_VALIDATION_GATES,
    PRODUCTION_BROKER_RULE_PROFILE_MATURITY,
    PRODUCTION_BROKER_RULE_PROFILE_OPEN_ITEMS,
    PRODUCTION_BROKER_RULE_PROFILE_OUTPUT_SURFACES,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_MATURITY,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_DETERMINISM_REQUIREMENTS,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_MATURITY,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_NON_GOALS,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_PHASES,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_VALIDATION_GATES,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_INPUT_CHANNELS,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_OPEN_ITEMS,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_OUTPUT_SURFACES,
    PRODUCTION_IO_ADAPTER_CONTRACT,
    PRODUCTION_IO_ADAPTER_DETERMINISM_REQUIREMENTS,
    PRODUCTION_IO_ADAPTER_INPUT_CHANNELS,
    PRODUCTION_IO_ADAPTER_MATURITY,
    PRODUCTION_IO_ADAPTER_OPEN_ITEMS,
    PRODUCTION_IO_ADAPTER_OUTPUT_CHANNELS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES,
    PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT,
    PRODUCTION_IO_IMPLEMENTATION_PLAN_MATURITY,
    PRODUCTION_IO_IMPLEMENTATION_PLAN_NON_GOALS,
    PRODUCTION_IO_IMPLEMENTATION_PLAN_PHASES,
    PRODUCTION_IO_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS,
    PRODUCTION_IO_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS,
    PRODUCTION_IO_IMPLEMENTATION_PLAN_VALIDATION_GATES,
    PRODUCTION_RUNTIME_BLOCKED_CALLERS,
    PRODUCTION_RUNTIME_CONSUMER_OWNERSHIP_CONTRACT,
    PRODUCTION_RUNTIME_CONSUMER_OWNERSHIP_MATURITY,
    PRODUCTION_RUNTIME_FROZEN_CHILD_CONTRACTS,
    PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT,
    PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_MATURITY,
    PRODUCTION_RUNTIME_IMPLEMENTATION_COMPONENTS,
    PRODUCTION_RUNTIME_IMPLEMENTATION_OPEN_ITEMS,
    PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS,
    PRODUCTION_RUNTIME_REMAINING_BLOCKERS,
    PRODUCTION_RUNTIME_REQUIRED_BOUNDARIES,
    PRODUCTION_ROLLOUT_OBSERVABILITY_ALERT_SURFACES,
    PRODUCTION_ROLLOUT_OBSERVABILITY_AUDIT_ARTIFACTS,
    PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT,
    PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT,
    PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_MATURITY,
    PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_NON_GOALS,
    PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_PHASES,
    PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS,
    PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS,
    PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_VALIDATION_GATES,
    PRODUCTION_ROLLOUT_OBSERVABILITY_MATURITY,
    PRODUCTION_ROLLOUT_OBSERVABILITY_OPEN_ITEMS,
    PRODUCTION_ROLLOUT_OBSERVABILITY_ROLLBACK_EVIDENCE,
    PRODUCTION_ROLLOUT_OBSERVABILITY_SIGNAL_CHANNELS,
    PRODUCTION_RUNTIME_SURFACE_CONTRACT,
    PRODUCTION_RUNTIME_SURFACE_MATURITY,
    ProductionBrokerRuleProfileContract,
    ProductionBrokerRuleProfileImplementationExecutionApprovalContract,
    ProductionBrokerRuleProfileImplementationPlanContract,
    ProductionCalendarCorporateActionAdapterContract,
    ProductionCalendarCorporateActionImplementationExecutionApprovalContract,
    ProductionCalendarCorporateActionImplementationPlanContract,
    ProductionIOAdapterContract,
    ProductionIOImplementationExecutionApprovalContract,
    ProductionIOImplementationPlanContract,
    ProductionRuntimeConsumerOwnershipContract,
    ProductionRuntimeImplementationBoundaryContract,
    ProductionRolloutObservabilityContract,
    ProductionRolloutObservabilityImplementationPlanContract,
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
    describe_production_runtime_consumer_ownership_contract,
    describe_production_runtime_implementation_boundary_contract,
    describe_production_rollout_observability_contract,
    describe_production_rollout_observability_implementation_plan_contract,
    describe_production_runtime_surface_contract,
)
from engine_v2.adapters.runtime_surfaces import (
    AI_SURFACE,
    BLOCKED_RUNTIME_SURFACES,
    DEFAULT_ENTRYPOINT_SURFACE,
    MAIN_PROJECT_CLI_ENTRYPOINT_SURFACE,
    MAIN_PROJECT_RUNTIME_CHAIN_SURFACE,
    PRODUCTION_RUNTIME_SURFACE,
    RUNTIME_ADAPTER_CONTRACT,
    RUNTIME_ADAPTER_ENTRYPOINT,
    RUNTIME_ADAPTER_SURFACE,
    RUNTIME_RESULT_COUNT_FIELDS,
    RUNTIME_UNDERLYING_RUNNER,
    WEB_SURFACE,
)


@dataclass(frozen=True, slots=True)
class RuntimeSurfaceContract:
    """Machine-readable boundary for the V2-internal runtime adapter surface."""

    surface: str = RUNTIME_ADAPTER_SURFACE
    contract: str = RUNTIME_ADAPTER_CONTRACT
    maturity: str = "internal_runtime_surface_contract_frozen"
    request_object: str = "RuntimeAdapterRequest"
    request_payload: str = "EngineRequest"
    result_object: str = "RuntimeAdapterResult"
    run_result_surface: str = "RuntimeAdapterResult.run_result"
    entrypoint: str = RUNTIME_ADAPTER_ENTRYPOINT
    underlying_runner: str = RUNTIME_UNDERLYING_RUNNER
    diagnostics_surface: str = "RuntimeAdapterResult.diagnostics"
    result_count_fields: tuple[str, ...] = RUNTIME_RESULT_COUNT_FIELDS
    allowed_callers: tuple[str, ...] = (
        "projects_engine_v2_internal_adapters",
        "repo_local_tests",
    )
    blocked_surfaces: tuple[str, ...] = BLOCKED_RUNTIME_SURFACES
    rollout_gate: str = "not_ready"
    production_runtime_surface: str = "not_open"
    default_entrypoint_surface: str = "not_open"
    consumer_policy: str = "v2_internal_only_until_rollout_gate_opens"

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "request_object": self.request_object,
            "request_payload": self.request_payload,
            "result_object": self.result_object,
            "run_result_surface": self.run_result_surface,
            "entrypoint": self.entrypoint,
            "underlying_runner": self.underlying_runner,
            "diagnostics_surface": self.diagnostics_surface,
            "result_count_fields": list(self.result_count_fields),
            "allowed_callers": list(self.allowed_callers),
            "blocked_surfaces": list(self.blocked_surfaces),
            "rollout_gate": self.rollout_gate,
            "production_runtime_surface": self.production_runtime_surface,
            "default_entrypoint_surface": self.default_entrypoint_surface,
            "consumer_policy": self.consumer_policy,
        }


@dataclass(frozen=True, slots=True)
class RuntimeAdapterRequest:
    """Stable non-fixed request object for V2 runtime adapter calls."""

    engine_request: EngineRequest
    surface: str = RUNTIME_ADAPTER_SURFACE

    def __post_init__(self) -> None:
        if not isinstance(self.engine_request, EngineRequest):
            raise TypeError("RuntimeAdapterRequest.engine_request must be an EngineRequest.")
        normalized_surface = self.surface.strip()
        if not normalized_surface:
            raise ValueError("RuntimeAdapterRequest.surface must be non-empty.")
        if normalized_surface in BLOCKED_RUNTIME_SURFACES:
            raise ValueError(
                f"RuntimeAdapterRequest.surface={normalized_surface!r} is blocked until rollout gate opens."
            )


@dataclass(frozen=True, slots=True)
class RuntimeAdapterResult:
    """Stable non-fixed result object for V2 runtime adapter calls."""

    surface: str
    run_id: str
    run_result: RunResult
    diagnostics: Mapping[str, Any]
    order_count: int
    fill_count: int
    event_count: int
    ledger_row_count: int
    position_count: int
    rejection_count: int
    has_activity: bool


def describe_runtime_surface_contract() -> RuntimeSurfaceContract:
    return RuntimeSurfaceContract()


def run_runtime_adapter(request: RuntimeAdapterRequest) -> RuntimeAdapterResult:
    if not isinstance(request, RuntimeAdapterRequest):
        raise TypeError("run_runtime_adapter() expects a RuntimeAdapterRequest.")

    result = run_backtest_v2(request.engine_request)
    return RuntimeAdapterResult(
        surface=request.surface,
        run_id=result.run_id,
        run_result=result,
        diagnostics=result.diagnostics,
        order_count=len(result.orders),
        fill_count=len(result.fills),
        event_count=len(result.events),
        ledger_row_count=len(result.ledger),
        position_count=len(result.positions_end),
        rejection_count=len(result.rejections),
        has_activity=result.has_activity(),
    )


__all__ = [
    "AI_SURFACE",
    "BLOCKED_RUNTIME_SURFACES",
    "DEFAULT_ENTRYPOINT_SURFACE",
    "MAIN_PROJECT_CLI_ENTRYPOINT_SURFACE",
    "MAIN_PROJECT_RUNTIME_CHAIN_SURFACE",
    "PRODUCTION_BROKER_RULE_PROFILE_CONTRACT",
    "PRODUCTION_BROKER_RULE_PROFILE_DETERMINISM_REQUIREMENTS",
    "PRODUCTION_BROKER_RULE_PROFILE_INPUT_CHANNELS",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_MATURITY",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_NON_GOALS",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_PHASES",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS",
    "PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_VALIDATION_GATES",
    "PRODUCTION_BROKER_RULE_PROFILE_MATURITY",
    "PRODUCTION_BROKER_RULE_PROFILE_OPEN_ITEMS",
    "PRODUCTION_BROKER_RULE_PROFILE_OUTPUT_SURFACES",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_MATURITY",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_DETERMINISM_REQUIREMENTS",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_MATURITY",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_NON_GOALS",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_PHASES",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_VALIDATION_GATES",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_INPUT_CHANNELS",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_OPEN_ITEMS",
    "PRODUCTION_CALENDAR_CORPORATE_ACTION_OUTPUT_SURFACES",
    "PRODUCTION_IO_ADAPTER_CONTRACT",
    "PRODUCTION_IO_ADAPTER_DETERMINISM_REQUIREMENTS",
    "PRODUCTION_IO_ADAPTER_INPUT_CHANNELS",
    "PRODUCTION_IO_ADAPTER_MATURITY",
    "PRODUCTION_IO_ADAPTER_OPEN_ITEMS",
    "PRODUCTION_IO_ADAPTER_OUTPUT_CHANNELS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES",
    "PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT",
    "PRODUCTION_IO_IMPLEMENTATION_PLAN_MATURITY",
    "PRODUCTION_IO_IMPLEMENTATION_PLAN_NON_GOALS",
    "PRODUCTION_IO_IMPLEMENTATION_PLAN_PHASES",
    "PRODUCTION_IO_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS",
    "PRODUCTION_IO_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS",
    "PRODUCTION_IO_IMPLEMENTATION_PLAN_VALIDATION_GATES",
    "PRODUCTION_RUNTIME_BLOCKED_CALLERS",
    "PRODUCTION_RUNTIME_CONSUMER_OWNERSHIP_CONTRACT",
    "PRODUCTION_RUNTIME_CONSUMER_OWNERSHIP_MATURITY",
    "PRODUCTION_RUNTIME_FROZEN_CHILD_CONTRACTS",
    "PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT",
    "PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_MATURITY",
    "PRODUCTION_RUNTIME_IMPLEMENTATION_COMPONENTS",
    "PRODUCTION_RUNTIME_IMPLEMENTATION_OPEN_ITEMS",
    "PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS",
    "PRODUCTION_RUNTIME_REMAINING_BLOCKERS",
    "PRODUCTION_RUNTIME_REQUIRED_BOUNDARIES",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_ALERT_SURFACES",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_AUDIT_ARTIFACTS",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_MATURITY",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_NON_GOALS",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_PHASES",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_VALIDATION_GATES",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_MATURITY",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_OPEN_ITEMS",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_ROLLBACK_EVIDENCE",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_SIGNAL_CHANNELS",
    "PRODUCTION_RUNTIME_SURFACE",
    "PRODUCTION_RUNTIME_SURFACE_CONTRACT",
    "PRODUCTION_RUNTIME_SURFACE_MATURITY",
    "RUNTIME_ADAPTER_CONTRACT",
    "RUNTIME_ADAPTER_ENTRYPOINT",
    "RUNTIME_ADAPTER_SURFACE",
    "RUNTIME_RESULT_COUNT_FIELDS",
    "WEB_SURFACE",
    "ProductionBrokerRuleProfileContract",
    "ProductionBrokerRuleProfileImplementationExecutionApprovalContract",
    "ProductionBrokerRuleProfileImplementationPlanContract",
    "ProductionCalendarCorporateActionAdapterContract",
    "ProductionCalendarCorporateActionImplementationExecutionApprovalContract",
    "ProductionCalendarCorporateActionImplementationPlanContract",
    "ProductionIOAdapterContract",
    "ProductionIOImplementationExecutionApprovalContract",
    "ProductionIOImplementationPlanContract",
    "ProductionRuntimeConsumerOwnershipContract",
    "ProductionRuntimeImplementationBoundaryContract",
    "ProductionRolloutObservabilityContract",
    "ProductionRolloutObservabilityImplementationPlanContract",
    "ProductionRuntimeSurfaceContract",
    "RuntimeSurfaceContract",
    "RuntimeAdapterRequest",
    "RuntimeAdapterResult",
    "describe_production_broker_rule_profile_contract",
    "describe_production_broker_rule_profile_implementation_execution_approval_contract",
    "describe_production_broker_rule_profile_implementation_plan_contract",
    "describe_production_calendar_corporate_action_adapter_contract",
    "describe_production_calendar_corporate_action_implementation_execution_approval_contract",
    "describe_production_calendar_corporate_action_implementation_plan_contract",
    "describe_production_io_adapter_contract",
    "describe_production_io_implementation_execution_approval_contract",
    "describe_production_io_implementation_plan_contract",
    "describe_production_runtime_consumer_ownership_contract",
    "describe_production_runtime_implementation_boundary_contract",
    "describe_production_rollout_observability_contract",
    "describe_production_rollout_observability_implementation_plan_contract",
    "describe_production_runtime_surface_contract",
    "describe_runtime_surface_contract",
    "run_runtime_adapter",
]
