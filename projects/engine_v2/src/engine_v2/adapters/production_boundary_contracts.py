"""Production boundary descriptor contracts for Engine V2 pre-rollout gates."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from engine_v2.adapters.runtime_surfaces import (
    AI_SURFACE,
    DEFAULT_ENTRYPOINT_SURFACE,
    MAIN_PROJECT_CLI_ENTRYPOINT_SURFACE,
    MAIN_PROJECT_RUNTIME_CHAIN_SURFACE,
    PRODUCTION_RUNTIME_SURFACE,
    WEB_SURFACE,
)


PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT = (
    "production_runtime_implementation_boundary_contract"
)
PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS = (
    "projects_engine_v2_contract_tests",
    "projects_engine_v2_shadow_manifest",
)
PRODUCTION_RUNTIME_BLOCKED_CALLERS = (
    MAIN_PROJECT_RUNTIME_CHAIN_SURFACE,
    MAIN_PROJECT_CLI_ENTRYPOINT_SURFACE,
    DEFAULT_ENTRYPOINT_SURFACE,
    WEB_SURFACE,
    AI_SURFACE,
)

PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT = (
    "production_calendar_corporate_action_adapter_contract"
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_MATURITY = (
    "production_calendar_corporate_action_adapter_contract_frozen_not_implemented"
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_INPUT_CHANNELS = (
    "trading_calendar_source",
    "session_metadata_source",
    "suspension_source",
    "limit_status_source",
    "adjustment_factor_source",
    "corporate_action_source",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_OUTPUT_SURFACES = (
    "trading_calendar_surface",
    "session_flags_surface",
    "tradability_flags_surface",
    "limit_status_surface",
    "adjustment_factor_surface",
    "corporate_action_events_surface",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_DETERMINISM_REQUIREMENTS = (
    "trade_date_sorted_before_shift_or_rolling",
    "stable_corporate_action_effective_date_ordering",
    "explicit_adjustment_policy",
    "explicit_missing_calendar_policy",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_OPEN_ITEMS = (
    "calendar_provider_binding_not_implemented",
    "corporate_action_provider_binding_not_implemented",
    "adjustment_policy_not_implemented",
    "suspension_limit_status_policy_not_implemented",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT = (
    "production_calendar_corporate_action_implementation_plan_contract"
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_MATURITY = (
    "production_calendar_corporate_action_implementation_plan_contract_frozen_not_executed"
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_PHASES = (
    "calendar_provider_contract_binding_phase",
    "corporate_action_provider_contract_binding_phase",
    "session_normalization_phase",
    "tradability_limit_status_phase",
    "adjustment_factor_policy_phase",
    "corporate_action_event_projection_phase",
    "shadow_reconciliation_dry_run_phase",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS = (
    "bind_calendar_and_session_metadata_sources",
    "bind_suspension_and_limit_status_sources",
    "bind_adjustment_factor_and_corporate_action_sources",
    "define_calendar_corporate_action_validation",
    "implement_adjustment_policy_projection",
    "record_calendar_reconciliation_evidence",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_VALIDATION_GATES = (
    "offline_smoke_passes_without_db",
    "calendar_schema_contract_tests_pass",
    "trade_date_sorting_guardrails_verified",
    "corporate_action_effective_date_order_snapshot_passes",
    "adjustment_policy_fixture_snapshot_passes",
    "full_shadow_gate_contract_unchanged",
    "rollback_evidence_dry_run_recorded",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS = (
    "do_not_open_default_entrypoint_before_rollout_approval",
    "keep_v1_calendar_policy_until_cutover_approval",
    "retain_last_known_calendar_snapshot_reference",
    "retain_last_known_adjustment_policy_reference",
    "redact_vendor_identifiers_before_audit_artifacts",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_NON_GOALS = (
    "no_real_calendar_provider_binding",
    "no_real_corporate_action_provider_binding",
    "no_adjusted_price_cutover",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT = (
    "production_calendar_corporate_action_implementation_execution_approval_contract"
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY = (
    "production_calendar_corporate_action_implementation_execution_approval_contract_frozen_not_approved"
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES = (
    "production_calendar_corporate_action_implementation_plan_contract_frozen",
    "adapter_gate_ready",
    "calendar_provider_contract_inventory_defined",
    "corporate_action_provider_contract_inventory_defined",
    "adjustment_policy_fixture_scope_defined",
    "trade_date_and_effective_date_ordering_reviewed",
    "rollback_owner_and_calendar_snapshot_identified",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS = (
    "implementation_plan_manifest_snapshot",
    "calendar_provider_contract_inventory",
    "corporate_action_provider_contract_inventory",
    "adjustment_policy_fixture_snapshot",
    "trade_date_sorting_guardrail_review",
    "corporate_action_effective_date_order_review",
    "rollback_evidence_pack",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES = (
    "offline_smoke_passes_without_db",
    "calendar_schema_contract_tests_pass",
    "trade_date_sorting_guardrails_verified",
    "corporate_action_effective_date_order_snapshot_passes",
    "adjustment_policy_fixture_snapshot_passes",
    "approval_evidence_manifest_complete",
    "no_vendor_secret_material_in_audit_artifacts",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS = (
    "approval_does_not_open_default_entrypoint",
    "approval_does_not_bind_real_calendar_or_corporate_action_providers",
    "keep_v1_calendar_policy_until_cutover_approval",
    "retain_last_known_calendar_snapshot_reference",
    "retain_last_known_adjustment_policy_reference",
    "require_explicit_rollback_owner_acknowledgement",
)
PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS = (
    "no_execution_approval_granted",
    "no_calendar_corporate_action_adapter_implementation",
    "no_real_calendar_provider_binding",
    "no_real_corporate_action_provider_binding",
    "no_adjusted_price_cutover",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_BROKER_RULE_PROFILE_CONTRACT = "production_broker_rule_profile_contract"
PRODUCTION_BROKER_RULE_PROFILE_MATURITY = "production_broker_rule_profile_contract_frozen_not_implemented"
PRODUCTION_BROKER_RULE_PROFILE_INPUT_CHANNELS = (
    "commission_fee_schedule_source",
    "stamp_tax_schedule_source",
    "margin_rate_source",
    "short_borrow_rate_source",
    "lot_size_tick_size_source",
    "price_limit_rule_source",
    "order_type_tif_policy_source",
    "account_constraint_source",
)
PRODUCTION_BROKER_RULE_PROFILE_OUTPUT_SURFACES = (
    "fee_tax_policy_surface",
    "margin_requirement_surface",
    "short_borrow_policy_surface",
    "order_validation_rule_surface",
    "lot_tick_rounding_surface",
    "price_limit_rule_surface",
    "forced_liquidation_policy_surface",
)
PRODUCTION_BROKER_RULE_PROFILE_DETERMINISM_REQUIREMENTS = (
    "stable_rule_effective_date_ordering",
    "explicit_rounding_policy",
    "explicit_missing_rule_policy",
    "trade_date_sorted_before_rule_application",
)
PRODUCTION_BROKER_RULE_PROFILE_OPEN_ITEMS = (
    "broker_rule_provider_binding_not_implemented",
    "fee_tax_schedule_validation_not_implemented",
    "margin_short_borrow_policy_not_implemented",
    "order_constraint_policy_not_implemented",
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT = (
    "production_broker_rule_profile_implementation_plan_contract"
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_MATURITY = (
    "production_broker_rule_profile_implementation_plan_contract_frozen_not_executed"
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_PHASES = (
    "broker_rule_provider_contract_binding_phase",
    "fee_tax_schedule_validation_phase",
    "margin_short_borrow_policy_phase",
    "lot_tick_rounding_policy_phase",
    "price_limit_order_constraint_phase",
    "account_constraint_projection_phase",
    "shadow_reconciliation_dry_run_phase",
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS = (
    "bind_fee_tax_margin_and_borrow_sources",
    "bind_lot_tick_price_limit_and_order_policy_sources",
    "bind_account_constraint_sources",
    "define_broker_rule_validation",
    "implement_rounding_and_missing_rule_policy",
    "record_broker_rule_reconciliation_evidence",
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_VALIDATION_GATES = (
    "offline_smoke_passes_without_db",
    "broker_rule_schema_contract_tests_pass",
    "rule_effective_date_order_snapshot_passes",
    "rounding_policy_fixture_snapshot_passes",
    "trade_date_sorting_guardrails_verified",
    "full_shadow_gate_contract_unchanged",
    "rollback_evidence_dry_run_recorded",
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS = (
    "do_not_open_default_entrypoint_before_rollout_approval",
    "keep_v1_broker_rule_policy_until_cutover_approval",
    "retain_last_known_broker_rule_snapshot_reference",
    "retain_last_known_fee_tax_schedule_reference",
    "redact_account_identifiers_before_audit_artifacts",
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_NON_GOALS = (
    "no_real_broker_rule_provider_binding",
    "no_fee_tax_policy_cutover",
    "no_margin_short_borrow_policy_cutover",
    "no_account_constraint_cutover",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT = (
    "production_broker_rule_profile_implementation_execution_approval_contract"
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY = (
    "production_broker_rule_profile_implementation_execution_approval_contract_frozen_not_approved"
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES = (
    "production_broker_rule_profile_implementation_plan_contract_frozen",
    "adapter_gate_ready",
    "broker_rule_provider_contract_inventory_defined",
    "fee_tax_schedule_fixture_scope_defined",
    "margin_short_borrow_policy_fixture_scope_defined",
    "rule_effective_date_and_trade_date_ordering_reviewed",
    "rollback_owner_and_broker_rule_snapshot_identified",
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS = (
    "implementation_plan_manifest_snapshot",
    "broker_rule_provider_contract_inventory",
    "fee_tax_schedule_fixture_snapshot",
    "margin_short_borrow_policy_fixture_snapshot",
    "rule_effective_date_order_review",
    "trade_date_sorting_guardrail_review",
    "rollback_evidence_pack",
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES = (
    "offline_smoke_passes_without_db",
    "broker_rule_schema_contract_tests_pass",
    "rule_effective_date_order_snapshot_passes",
    "rounding_policy_fixture_snapshot_passes",
    "trade_date_sorting_guardrails_verified",
    "approval_evidence_manifest_complete",
    "no_account_identifier_material_in_audit_artifacts",
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS = (
    "approval_does_not_open_default_entrypoint",
    "approval_does_not_bind_real_broker_rule_providers",
    "keep_v1_broker_rule_policy_until_cutover_approval",
    "retain_last_known_broker_rule_snapshot_reference",
    "retain_last_known_fee_tax_schedule_reference",
    "require_explicit_rollback_owner_acknowledgement",
)
PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS = (
    "no_execution_approval_granted",
    "no_broker_rule_profile_implementation",
    "no_real_broker_rule_provider_binding",
    "no_fee_tax_policy_cutover",
    "no_margin_short_borrow_policy_cutover",
    "no_account_constraint_cutover",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT = "production_rollout_observability_contract"
PRODUCTION_ROLLOUT_OBSERVABILITY_MATURITY = "production_rollout_observability_contract_frozen_not_implemented"
PRODUCTION_ROLLOUT_OBSERVABILITY_SIGNAL_CHANNELS = (
    "runtime_status_signal",
    "parity_drift_signal",
    "order_fill_rejection_signal",
    "ledger_cash_drift_signal",
    "latency_resource_signal",
    "data_quality_signal",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_AUDIT_ARTIFACTS = (
    "run_manifest_audit_artifact",
    "input_contract_snapshot_artifact",
    "output_result_snapshot_artifact",
    "gate_assessment_snapshot_artifact",
    "rollback_decision_log_artifact",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_ALERT_SURFACES = (
    "unexpected_diff_alert",
    "data_quality_alert",
    "runtime_exception_alert",
    "latency_budget_alert",
    "rollback_required_alert",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_ROLLBACK_EVIDENCE = (
    "last_known_v1_baseline_reference",
    "v2_run_manifest_reference",
    "diff_summary_reference",
    "consumer_impact_scope_reference",
    "rollback_owner_acknowledgement",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_OPEN_ITEMS = (
    "observability_pipeline_not_implemented",
    "alert_threshold_policy_not_implemented",
    "audit_redaction_policy_not_implemented",
    "rollback_evidence_store_not_implemented",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT = (
    "production_rollout_observability_implementation_plan_contract"
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_MATURITY = (
    "production_rollout_observability_implementation_plan_contract_frozen_not_executed"
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_PHASES = (
    "signal_pipeline_contract_binding_phase",
    "audit_artifact_schema_phase",
    "alert_threshold_policy_phase",
    "rollback_evidence_store_phase",
    "redaction_privacy_policy_phase",
    "rollout_decision_record_phase",
    "shadow_reconciliation_dry_run_phase",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS = (
    "bind_runtime_status_and_parity_drift_signals",
    "define_audit_artifact_schema_and_retention",
    "define_alert_threshold_and_escalation_policy",
    "implement_rollback_evidence_store_contract",
    "implement_redaction_policy_before_audit_persistence",
    "record_rollout_decision_evidence",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_VALIDATION_GATES = (
    "offline_smoke_passes_without_monitoring_system",
    "observability_schema_contract_tests_pass",
    "alert_threshold_fixture_snapshot_passes",
    "rollback_evidence_dry_run_recorded",
    "audit_redaction_fixture_snapshot_passes",
    "full_shadow_gate_contract_unchanged",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS = (
    "do_not_open_default_entrypoint_before_rollout_approval",
    "keep_v1_monitoring_and_rollback_policy_until_cutover_approval",
    "retain_last_known_v1_baseline_reference",
    "retain_last_known_rollout_decision_log_reference",
    "redact_sensitive_run_metadata_before_audit_artifacts",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_NON_GOALS = (
    "no_real_monitoring_system_binding",
    "no_real_alert_dispatch",
    "no_real_rollback_store_persistence",
    "no_incident_system_integration",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT = (
    "production_rollout_observability_implementation_execution_approval_contract"
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY = (
    "production_rollout_observability_implementation_execution_approval_contract_frozen_not_approved"
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES = (
    "production_rollout_observability_implementation_plan_contract_frozen",
    "adapter_gate_ready",
    "observability_signal_contract_inventory_defined",
    "audit_artifact_schema_scope_defined",
    "alert_threshold_policy_fixture_scope_defined",
    "rollback_evidence_store_contract_reviewed",
    "redaction_privacy_guardrails_reviewed",
    "rollback_owner_and_decision_log_identified",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS = (
    "implementation_plan_manifest_snapshot",
    "observability_signal_contract_inventory",
    "audit_artifact_schema_snapshot",
    "alert_threshold_policy_fixture_snapshot",
    "rollback_evidence_store_contract_snapshot",
    "redaction_privacy_guardrail_review",
    "rollback_decision_evidence_pack",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES = (
    "offline_smoke_passes_without_monitoring_system",
    "observability_schema_contract_tests_pass",
    "alert_threshold_fixture_snapshot_passes",
    "rollback_evidence_dry_run_recorded",
    "audit_redaction_fixture_snapshot_passes",
    "approval_evidence_manifest_complete",
    "no_sensitive_run_metadata_in_audit_artifacts",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS = (
    "approval_does_not_open_default_entrypoint",
    "approval_does_not_bind_real_monitoring_or_alerting_systems",
    "keep_v1_monitoring_and_rollback_policy_until_cutover_approval",
    "retain_last_known_v1_baseline_reference",
    "retain_last_known_rollout_decision_log_reference",
    "require_explicit_rollback_owner_acknowledgement",
)
PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS = (
    "no_execution_approval_granted",
    "no_rollout_observability_implementation",
    "no_real_monitoring_system_binding",
    "no_real_alert_dispatch",
    "no_real_rollback_store_persistence",
    "no_incident_system_integration",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)

def _build_implementation_execution_approval_manifest(contract: Any) -> dict[str, Any]:
    return {
        "surface": contract.surface,
        "contract": contract.contract,
        "maturity": contract.maturity,
        "depends_on_contract": contract.depends_on_contract,
        "implementation_boundary_contract": contract.implementation_boundary_contract,
        "adapter_contract": contract.adapter_contract,
        "implementation_plan_contract": contract.implementation_plan_contract,
        "runtime_surface": contract.runtime_surface,
        "approval_status": contract.approval_status,
        "execution_status": contract.execution_status,
        "implementation_status": contract.implementation_status,
        "implementation_entrypoint": contract.implementation_entrypoint,
        "callable_entrypoint": contract.callable_entrypoint,
        "invocation_policy": contract.invocation_policy,
        "rollout_gate": contract.rollout_gate,
        "approval_prerequisites": list(contract.approval_prerequisites),
        "evidence_requirements": list(contract.evidence_requirements),
        "validation_gates": list(contract.validation_gates),
        "rollback_guardrails": list(contract.rollback_guardrails),
        "non_goals": list(contract.non_goals),
        "open_items": list(contract.open_items),
        "pre_rollout_allowed_consumers": list(contract.pre_rollout_allowed_consumers),
        "blocked_callers": list(contract.blocked_callers),
        "next_required_decision": contract.next_required_decision,
    }



@dataclass(frozen=True, slots=True)
class ProductionCalendarCorporateActionAdapterContract:
    """Descriptor for the future production calendar and corporate action adapter."""

    surface: str = "production_calendar_corporate_action_adapter"
    contract: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT
    maturity: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_MATURITY
    depends_on_contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    implementation_plan_contract: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    adapter_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "descriptor_only_no_calendar_or_corporate_action_provider"
    rollout_gate: str = "not_ready"
    input_channels: tuple[str, ...] = PRODUCTION_CALENDAR_CORPORATE_ACTION_INPUT_CHANNELS
    normalized_output_surfaces: tuple[str, ...] = PRODUCTION_CALENDAR_CORPORATE_ACTION_OUTPUT_SURFACES
    determinism_requirements: tuple[str, ...] = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_DETERMINISM_REQUIREMENTS
    )
    open_items: tuple[str, ...] = PRODUCTION_CALENDAR_CORPORATE_ACTION_OPEN_ITEMS
    pre_rollout_allowed_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = "production_calendar_corporate_action_adapter_implementation_plan"

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "implementation_plan_contract": self.implementation_plan_contract,
            "runtime_surface": self.runtime_surface,
            "adapter_entrypoint": self.adapter_entrypoint,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "input_channels": list(self.input_channels),
            "normalized_output_surfaces": list(self.normalized_output_surfaces),
            "determinism_requirements": list(self.determinism_requirements),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionCalendarCorporateActionImplementationPlanContract:
    """Descriptor for the future production calendar and corporate action implementation plan."""

    surface: str = "production_calendar_corporate_action_implementation_plan"
    contract: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT
    maturity: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_MATURITY
    depends_on_contract: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT
    implementation_boundary_contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT
    execution_approval_contract: str = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    )
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    implementation_status: str = "not_executed"
    implementation_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "plan_descriptor_only_no_calendar_or_corporate_action_provider"
    rollout_gate: str = "not_ready"
    implementation_phases: tuple[str, ...] = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_PHASES
    )
    required_work_items: tuple[str, ...] = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS
    )
    validation_gates: tuple[str, ...] = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_VALIDATION_GATES
    )
    rollback_constraints: tuple[str, ...] = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS
    )
    non_goals: tuple[str, ...] = PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_NON_GOALS
    open_items: tuple[str, ...] = PRODUCTION_CALENDAR_CORPORATE_ACTION_OPEN_ITEMS
    pre_rollout_allowed_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = "production_calendar_corporate_action_implementation_execution_approval"

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "implementation_boundary_contract": self.implementation_boundary_contract,
            "adapter_contract": self.adapter_contract,
            "execution_approval_contract": self.execution_approval_contract,
            "runtime_surface": self.runtime_surface,
            "implementation_status": self.implementation_status,
            "implementation_entrypoint": self.implementation_entrypoint,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "implementation_phases": list(self.implementation_phases),
            "required_work_items": list(self.required_work_items),
            "validation_gates": list(self.validation_gates),
            "rollback_constraints": list(self.rollback_constraints),
            "non_goals": list(self.non_goals),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionCalendarCorporateActionImplementationExecutionApprovalContract:
    """Descriptor for approval evidence before calendar/corporate-action plan execution."""

    surface: str = "production_calendar_corporate_action_implementation_execution_approval"
    contract: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    maturity: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY
    depends_on_contract: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT
    implementation_boundary_contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT
    implementation_plan_contract: str = PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    approval_status: str = "not_approved"
    execution_status: str = "not_started"
    implementation_status: str = "not_executed"
    implementation_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "approval_descriptor_only_no_calendar_or_corporate_action_execution"
    rollout_gate: str = "not_ready"
    approval_prerequisites: tuple[str, ...] = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES
    )
    evidence_requirements: tuple[str, ...] = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS
    )
    validation_gates: tuple[str, ...] = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES
    )
    rollback_guardrails: tuple[str, ...] = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS
    )
    non_goals: tuple[str, ...] = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS
    )
    open_items: tuple[str, ...] = (
        "production_calendar_corporate_action_implementation_execution_approval_not_granted",
        "calendar_provider_binding_not_implemented",
        "corporate_action_provider_binding_not_implemented",
        "adjustment_policy_not_implemented",
    )
    pre_rollout_allowed_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = (
        "production_calendar_corporate_action_implementation_execution_approval_grant"
    )

    def to_manifest(self) -> dict[str, Any]:
        return _build_implementation_execution_approval_manifest(self)


@dataclass(frozen=True, slots=True)
class ProductionBrokerRuleProfileContract:
    """Descriptor for the future production broker rule profile boundary."""

    surface: str = "production_broker_rule_profile"
    contract: str = PRODUCTION_BROKER_RULE_PROFILE_CONTRACT
    maturity: str = PRODUCTION_BROKER_RULE_PROFILE_MATURITY
    depends_on_contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    implementation_plan_contract: str = PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    provider_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "descriptor_only_no_broker_rule_provider"
    rollout_gate: str = "not_ready"
    input_channels: tuple[str, ...] = PRODUCTION_BROKER_RULE_PROFILE_INPUT_CHANNELS
    normalized_rule_surfaces: tuple[str, ...] = PRODUCTION_BROKER_RULE_PROFILE_OUTPUT_SURFACES
    determinism_requirements: tuple[str, ...] = PRODUCTION_BROKER_RULE_PROFILE_DETERMINISM_REQUIREMENTS
    open_items: tuple[str, ...] = PRODUCTION_BROKER_RULE_PROFILE_OPEN_ITEMS
    pre_rollout_allowed_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = "production_broker_rule_profile_implementation_plan"

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "implementation_plan_contract": self.implementation_plan_contract,
            "runtime_surface": self.runtime_surface,
            "provider_entrypoint": self.provider_entrypoint,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "input_channels": list(self.input_channels),
            "normalized_rule_surfaces": list(self.normalized_rule_surfaces),
            "determinism_requirements": list(self.determinism_requirements),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionBrokerRuleProfileImplementationPlanContract:
    """Descriptor for the future production broker rule profile implementation plan."""

    surface: str = "production_broker_rule_profile_implementation_plan"
    contract: str = PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT
    maturity: str = PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_MATURITY
    depends_on_contract: str = PRODUCTION_BROKER_RULE_PROFILE_CONTRACT
    implementation_boundary_contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_BROKER_RULE_PROFILE_CONTRACT
    execution_approval_contract: str = (
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    )
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    implementation_status: str = "not_executed"
    implementation_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "plan_descriptor_only_no_broker_rule_provider"
    rollout_gate: str = "not_ready"
    implementation_phases: tuple[str, ...] = PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_PHASES
    required_work_items: tuple[str, ...] = (
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS
    )
    validation_gates: tuple[str, ...] = PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_VALIDATION_GATES
    rollback_constraints: tuple[str, ...] = (
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS
    )
    non_goals: tuple[str, ...] = PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_NON_GOALS
    open_items: tuple[str, ...] = PRODUCTION_BROKER_RULE_PROFILE_OPEN_ITEMS
    pre_rollout_allowed_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = "production_broker_rule_profile_implementation_execution_approval"

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "implementation_boundary_contract": self.implementation_boundary_contract,
            "adapter_contract": self.adapter_contract,
            "execution_approval_contract": self.execution_approval_contract,
            "runtime_surface": self.runtime_surface,
            "implementation_status": self.implementation_status,
            "implementation_entrypoint": self.implementation_entrypoint,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "implementation_phases": list(self.implementation_phases),
            "required_work_items": list(self.required_work_items),
            "validation_gates": list(self.validation_gates),
            "rollback_constraints": list(self.rollback_constraints),
            "non_goals": list(self.non_goals),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionBrokerRuleProfileImplementationExecutionApprovalContract:
    """Descriptor for approval evidence before broker rule profile plan execution."""

    surface: str = "production_broker_rule_profile_implementation_execution_approval"
    contract: str = PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    maturity: str = PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY
    depends_on_contract: str = PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT
    implementation_boundary_contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_BROKER_RULE_PROFILE_CONTRACT
    implementation_plan_contract: str = PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    approval_status: str = "not_approved"
    execution_status: str = "not_started"
    implementation_status: str = "not_executed"
    implementation_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "approval_descriptor_only_no_broker_rule_execution"
    rollout_gate: str = "not_ready"
    approval_prerequisites: tuple[str, ...] = (
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES
    )
    evidence_requirements: tuple[str, ...] = (
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS
    )
    validation_gates: tuple[str, ...] = (
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES
    )
    rollback_guardrails: tuple[str, ...] = (
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS
    )
    non_goals: tuple[str, ...] = (
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS
    )
    open_items: tuple[str, ...] = (
        "production_broker_rule_profile_implementation_execution_approval_not_granted",
        "broker_rule_provider_binding_not_implemented",
        "fee_tax_schedule_validation_not_implemented",
        "margin_short_borrow_policy_not_implemented",
        "order_constraint_policy_not_implemented",
    )
    pre_rollout_allowed_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = (
        "production_broker_rule_profile_implementation_execution_approval_grant"
    )

    def to_manifest(self) -> dict[str, Any]:
        return _build_implementation_execution_approval_manifest(self)


@dataclass(frozen=True, slots=True)
class ProductionRolloutObservabilityContract:
    """Descriptor for future production rollout observability and rollback evidence."""

    surface: str = "production_rollout_observability"
    contract: str = PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT
    maturity: str = PRODUCTION_ROLLOUT_OBSERVABILITY_MATURITY
    depends_on_contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    implementation_plan_contract: str = PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    pipeline_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "descriptor_only_no_observability_pipeline"
    rollout_gate: str = "not_ready"
    signal_channels: tuple[str, ...] = PRODUCTION_ROLLOUT_OBSERVABILITY_SIGNAL_CHANNELS
    audit_artifacts: tuple[str, ...] = PRODUCTION_ROLLOUT_OBSERVABILITY_AUDIT_ARTIFACTS
    alert_surfaces: tuple[str, ...] = PRODUCTION_ROLLOUT_OBSERVABILITY_ALERT_SURFACES
    rollback_evidence: tuple[str, ...] = PRODUCTION_ROLLOUT_OBSERVABILITY_ROLLBACK_EVIDENCE
    open_items: tuple[str, ...] = PRODUCTION_ROLLOUT_OBSERVABILITY_OPEN_ITEMS
    pre_rollout_allowed_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = "production_rollout_observability_implementation_plan"

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "implementation_plan_contract": self.implementation_plan_contract,
            "runtime_surface": self.runtime_surface,
            "pipeline_entrypoint": self.pipeline_entrypoint,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "signal_channels": list(self.signal_channels),
            "audit_artifacts": list(self.audit_artifacts),
            "alert_surfaces": list(self.alert_surfaces),
            "rollback_evidence": list(self.rollback_evidence),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionRolloutObservabilityImplementationPlanContract:
    """Descriptor for the future production rollout observability implementation plan."""

    surface: str = "production_rollout_observability_implementation_plan"
    contract: str = PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT
    maturity: str = PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_MATURITY
    depends_on_contract: str = PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT
    implementation_boundary_contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT
    execution_approval_contract: str = (
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    )
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    implementation_status: str = "not_executed"
    implementation_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "plan_descriptor_only_no_observability_pipeline"
    rollout_gate: str = "not_ready"
    implementation_phases: tuple[str, ...] = (
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_PHASES
    )
    required_work_items: tuple[str, ...] = (
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS
    )
    validation_gates: tuple[str, ...] = PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_VALIDATION_GATES
    rollback_constraints: tuple[str, ...] = (
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS
    )
    non_goals: tuple[str, ...] = PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_NON_GOALS
    open_items: tuple[str, ...] = PRODUCTION_ROLLOUT_OBSERVABILITY_OPEN_ITEMS
    pre_rollout_allowed_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = "production_rollout_observability_implementation_execution_approval"

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "implementation_boundary_contract": self.implementation_boundary_contract,
            "adapter_contract": self.adapter_contract,
            "execution_approval_contract": self.execution_approval_contract,
            "runtime_surface": self.runtime_surface,
            "implementation_status": self.implementation_status,
            "implementation_entrypoint": self.implementation_entrypoint,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "implementation_phases": list(self.implementation_phases),
            "required_work_items": list(self.required_work_items),
            "validation_gates": list(self.validation_gates),
            "rollback_constraints": list(self.rollback_constraints),
            "non_goals": list(self.non_goals),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionRolloutObservabilityImplementationExecutionApprovalContract:
    """Descriptor for approval evidence before rollout observability plan execution."""

    surface: str = "production_rollout_observability_implementation_execution_approval"
    contract: str = PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    maturity: str = PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY
    depends_on_contract: str = PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT
    implementation_boundary_contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT
    implementation_plan_contract: str = PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    approval_status: str = "not_approved"
    execution_status: str = "not_started"
    implementation_status: str = "not_executed"
    implementation_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "approval_descriptor_only_no_observability_execution"
    rollout_gate: str = "not_ready"
    approval_prerequisites: tuple[str, ...] = (
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES
    )
    evidence_requirements: tuple[str, ...] = (
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS
    )
    validation_gates: tuple[str, ...] = (
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES
    )
    rollback_guardrails: tuple[str, ...] = (
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS
    )
    non_goals: tuple[str, ...] = (
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS
    )
    open_items: tuple[str, ...] = (
        "production_rollout_observability_implementation_execution_approval_not_granted",
        "observability_pipeline_not_implemented",
        "alert_threshold_policy_not_implemented",
        "audit_redaction_policy_not_implemented",
        "rollback_evidence_store_not_implemented",
    )
    pre_rollout_allowed_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = (
        "production_rollout_observability_implementation_execution_approval_grant"
    )

    def to_manifest(self) -> dict[str, Any]:
        return _build_implementation_execution_approval_manifest(self)



def describe_production_calendar_corporate_action_adapter_contract(
) -> ProductionCalendarCorporateActionAdapterContract:
    return ProductionCalendarCorporateActionAdapterContract()


def describe_production_calendar_corporate_action_implementation_plan_contract(
) -> ProductionCalendarCorporateActionImplementationPlanContract:
    return ProductionCalendarCorporateActionImplementationPlanContract()


def describe_production_calendar_corporate_action_implementation_execution_approval_contract(
) -> ProductionCalendarCorporateActionImplementationExecutionApprovalContract:
    return ProductionCalendarCorporateActionImplementationExecutionApprovalContract()


def describe_production_broker_rule_profile_contract() -> ProductionBrokerRuleProfileContract:
    return ProductionBrokerRuleProfileContract()


def describe_production_broker_rule_profile_implementation_plan_contract(
) -> ProductionBrokerRuleProfileImplementationPlanContract:
    return ProductionBrokerRuleProfileImplementationPlanContract()


def describe_production_broker_rule_profile_implementation_execution_approval_contract(
) -> ProductionBrokerRuleProfileImplementationExecutionApprovalContract:
    return ProductionBrokerRuleProfileImplementationExecutionApprovalContract()


def describe_production_rollout_observability_contract() -> ProductionRolloutObservabilityContract:
    return ProductionRolloutObservabilityContract()


def describe_production_rollout_observability_implementation_plan_contract(
) -> ProductionRolloutObservabilityImplementationPlanContract:
    return ProductionRolloutObservabilityImplementationPlanContract()


def describe_production_rollout_observability_implementation_execution_approval_contract(
) -> ProductionRolloutObservabilityImplementationExecutionApprovalContract:
    return ProductionRolloutObservabilityImplementationExecutionApprovalContract()



__all__ = [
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
    "PRODUCTION_ROLLOUT_OBSERVABILITY_ALERT_SURFACES",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_AUDIT_ARTIFACTS",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS",
    "PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES",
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
    "ProductionBrokerRuleProfileContract",
    "ProductionBrokerRuleProfileImplementationExecutionApprovalContract",
    "ProductionBrokerRuleProfileImplementationPlanContract",
    "ProductionCalendarCorporateActionAdapterContract",
    "ProductionCalendarCorporateActionImplementationExecutionApprovalContract",
    "ProductionCalendarCorporateActionImplementationPlanContract",
    "ProductionRolloutObservabilityContract",
    "ProductionRolloutObservabilityImplementationExecutionApprovalContract",
    "ProductionRolloutObservabilityImplementationPlanContract",
    "describe_production_broker_rule_profile_contract",
    "describe_production_broker_rule_profile_implementation_execution_approval_contract",
    "describe_production_broker_rule_profile_implementation_plan_contract",
    "describe_production_calendar_corporate_action_adapter_contract",
    "describe_production_calendar_corporate_action_implementation_execution_approval_contract",
    "describe_production_calendar_corporate_action_implementation_plan_contract",
    "describe_production_rollout_observability_contract",
    "describe_production_rollout_observability_implementation_execution_approval_contract",
    "describe_production_rollout_observability_implementation_plan_contract",
]
