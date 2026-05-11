"""Pre-rollout production descriptor contracts for Engine V2 adapters."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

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
from engine_v2.adapters.production_io_contracts import (
    PRODUCTION_IO_ADAPTER_CONTRACT,
    PRODUCTION_IO_ADAPTER_DETERMINISM_REQUIREMENTS,
    PRODUCTION_IO_ADAPTER_INPUT_CHANNELS,
    PRODUCTION_IO_ADAPTER_MATURITY,
    PRODUCTION_IO_ADAPTER_OPEN_ITEMS,
    PRODUCTION_IO_ADAPTER_OUTPUT_CHANNELS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_ACCEPTANCE_GATES,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_BLOCKED_ACTIONS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_MATURITY,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_NON_GOALS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_OPEN_ITEMS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_REQUIRED_ARTIFACTS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_ACCEPTANCE_CHECKS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_ARTIFACT_FIELDS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_BLOCKED_ACTIONS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_MATURITY,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_NON_GOALS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_OPEN_ITEMS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SECTIONS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_ACCEPTANCE_CHECKS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_BLOCKED_ACTIONS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_MATURITY,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NON_GOALS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_OPEN_ITEMS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_REQUIRED_ARTIFACTS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_ACCEPTANCE_CHECKS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_BLOCKED_ACTIONS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_MATURITY,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NEXT_DECISION,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NON_GOALS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_OPEN_ITEMS,
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_ARTIFACTS,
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
    ProductionIOAdapterContract,
    ProductionIOImplementationExecutionApprovalContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract,
    ProductionIOImplementationPlanContract,
    describe_production_io_adapter_contract,
    describe_production_io_implementation_execution_approval_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract,
    describe_production_io_implementation_plan_contract,
)


PRODUCTION_RUNTIME_SURFACE_CONTRACT = "production_runtime_surface_contract"
PRODUCTION_RUNTIME_SURFACE_MATURITY = "production_runtime_surface_contract_frozen_rollout_closed"
PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT = "production_runtime_implementation_boundary_contract"
PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_MATURITY = (
    "production_runtime_implementation_boundary_contract_frozen_rollout_closed"
)
PRODUCTION_RUNTIME_CONSUMER_OWNERSHIP_CONTRACT = "production_runtime_consumer_ownership_contract"
PRODUCTION_RUNTIME_CONSUMER_OWNERSHIP_MATURITY = (
    "production_runtime_consumer_ownership_contract_frozen_rollout_closed"
)
PRODUCTION_RUNTIME_FROZEN_CHILD_CONTRACTS = (
    PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT,
    PRODUCTION_RUNTIME_CONSUMER_OWNERSHIP_CONTRACT,
)
PRODUCTION_RUNTIME_IMPLEMENTATION_COMPONENTS = (
    "production_request_validation_boundary",
    "production_io_adapter_boundary",
    "trading_calendar_corporate_action_adapter_boundary",
    "broker_rule_profile_boundary",
    "runtime_result_mapping_boundary",
    "rollout_observability_boundary",
)
PRODUCTION_RUNTIME_IMPLEMENTATION_OPEN_ITEMS = (
    "production_io_adapter_not_implemented",
    "production_io_implementation_plan_not_executed",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_not_submitted",
    "production_io_implementation_execution_approval_not_granted",
    "trading_calendar_corporate_action_adapter_not_implemented",
    "production_calendar_corporate_action_implementation_plan_not_executed",
    "production_calendar_corporate_action_implementation_execution_approval_not_granted",
    "broker_rule_profile_not_implemented",
    "production_broker_rule_profile_implementation_plan_not_executed",
    "production_broker_rule_profile_implementation_execution_approval_not_granted",
    "rollout_observability_not_implemented",
    "production_rollout_observability_implementation_plan_not_executed",
    "production_rollout_observability_implementation_execution_approval_not_granted",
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
PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT = (
    "production_execution_approval_grant_discussion_contract"
)
PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_MATURITY = (
    "production_execution_approval_grant_discussion_contract_frozen_pending_grant_sequence"
)
PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_APPROVAL_CONTRACTS = (
    PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
    PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
    PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
    PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
)
PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_REQUIRED_DECISIONS = (
    "production_io_implementation_execution_approval_grant",
    "production_calendar_corporate_action_implementation_execution_approval_grant",
    "production_broker_rule_profile_implementation_execution_approval_grant",
    "production_rollout_observability_implementation_execution_approval_grant",
)
PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_PREREQUISITES = (
    "execution_approval_contracts_frozen",
    "approval_owner_identified",
    "grant_sequence_defined",
    "cross_contract_evidence_pack_index_defined",
    "default_entrypoint_cutover_remains_blocked",
)
PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_AGENDA = (
    "review_io_grant_scope_and_blockers",
    "review_io_grant_evidence_pack_requirements",
    "review_calendar_corporate_action_grant_scope_and_blockers",
    "review_broker_rule_profile_grant_scope_and_blockers",
    "review_rollout_observability_grant_scope_and_blockers",
    "confirm_grant_sequence_and_non_grant_exit_rules",
)
PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_BLOCKED_ACTIONS = (
    "do_not_grant_any_execution_approval_inside_discussion_descriptor",
    "do_not_execute_implementation_plans",
    "do_not_bind_real_production_sources_or_providers",
    "do_not_open_default_entrypoint",
    "do_not_open_rollout_gate",
)
PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_NON_GOALS = (
    "no_execution_approval_granted",
    "no_implementation_plan_execution",
    "no_real_provider_or_monitoring_binding",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
    "no_rollout_gate_open",
)
PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_OPEN_ITEMS = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_not_submitted",
    "production_io_implementation_execution_approval_not_granted",
    "production_calendar_corporate_action_implementation_execution_approval_not_granted",
    "production_broker_rule_profile_implementation_execution_approval_not_granted",
    "production_rollout_observability_implementation_execution_approval_not_granted",
)
PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS = (
    "projects_engine_v2_contract_tests",
    "projects_engine_v2_shadow_manifest",
)
PRODUCTION_RUNTIME_REQUIRED_BOUNDARIES = (
    "production_io_boundary",
    "calendar_corporate_action_boundary",
    "margin_short_borrow_house_rule_boundary",
    "global_expected_parity_scope_decision",
    "main_project_consumer_ownership_boundary",
    "rollout_approval_boundary",
)
PRODUCTION_RUNTIME_REMAINING_BLOCKERS = (
    "production_io_adapter_not_implemented",
    "production_io_implementation_plan_not_executed",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_not_submitted",
    "production_io_implementation_execution_approval_not_granted",
    "trading_calendar_corporate_action_adapter_not_implemented",
    "production_calendar_corporate_action_implementation_plan_not_executed",
    "production_calendar_corporate_action_implementation_execution_approval_not_granted",
    "broker_rule_profile_not_implemented",
    "production_broker_rule_profile_implementation_plan_not_executed",
    "production_broker_rule_profile_implementation_execution_approval_not_granted",
    "global_expected_parity_scope_not_frozen",
    "production_rollout_observability_implementation_plan_not_executed",
    "production_rollout_observability_implementation_execution_approval_not_granted",
    "main_project_consumer_invocation_not_approved",
    "rollout_gate_not_ready",
)
PRODUCTION_RUNTIME_BLOCKED_CALLERS = (
    MAIN_PROJECT_RUNTIME_CHAIN_SURFACE,
    MAIN_PROJECT_CLI_ENTRYPOINT_SURFACE,
    DEFAULT_ENTRYPOINT_SURFACE,
    WEB_SURFACE,
    AI_SURFACE,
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
class ProductionRuntimeSurfaceContract:
    """Machine-readable descriptor for the future production runtime surface."""

    surface: str = PRODUCTION_RUNTIME_SURFACE
    contract: str = PRODUCTION_RUNTIME_SURFACE_CONTRACT
    maturity: str = PRODUCTION_RUNTIME_SURFACE_MATURITY
    depends_on_surface: str = RUNTIME_ADAPTER_SURFACE
    depends_on_contract: str = RUNTIME_ADAPTER_CONTRACT
    request_payload: str = "EngineRequest"
    result_payload: str = "RunResult"
    internal_adapter_entrypoint: str = RUNTIME_ADAPTER_ENTRYPOINT
    underlying_runner: str = RUNTIME_UNDERLYING_RUNNER
    callable_entrypoint: str = "not_open"
    implementation_boundary_contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    consumer_ownership_contract: str = PRODUCTION_RUNTIME_CONSUMER_OWNERSHIP_CONTRACT
    approval_grant_discussion_contract: str = PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT
    frozen_child_contracts: tuple[str, ...] = PRODUCTION_RUNTIME_FROZEN_CHILD_CONTRACTS
    adapter_gate: str = "ready"
    rollout_gate: str = "not_ready"
    production_runtime_surface: str = "contract_frozen_not_open"
    default_entrypoint_surface: str = "not_open"
    main_project_runtime_chain: str = "not_open"
    consumer_policy: str = "contract_descriptor_only_no_runtime_invocation"
    required_boundaries: tuple[str, ...] = PRODUCTION_RUNTIME_REQUIRED_BOUNDARIES
    remaining_blockers: tuple[str, ...] = PRODUCTION_RUNTIME_REMAINING_BLOCKERS
    blocked_callers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    blocked_runtime_surfaces: tuple[str, ...] = BLOCKED_RUNTIME_SURFACES
    next_required_decision: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NEXT_DECISION
    )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_surface": self.depends_on_surface,
            "depends_on_contract": self.depends_on_contract,
            "request_payload": self.request_payload,
            "result_payload": self.result_payload,
            "internal_adapter_entrypoint": self.internal_adapter_entrypoint,
            "underlying_runner": self.underlying_runner,
            "callable_entrypoint": self.callable_entrypoint,
            "implementation_boundary_contract": self.implementation_boundary_contract,
            "consumer_ownership_contract": self.consumer_ownership_contract,
            "approval_grant_discussion_contract": self.approval_grant_discussion_contract,
            "frozen_child_contracts": list(self.frozen_child_contracts),
            "adapter_gate": self.adapter_gate,
            "rollout_gate": self.rollout_gate,
            "production_runtime_surface": self.production_runtime_surface,
            "default_entrypoint_surface": self.default_entrypoint_surface,
            "main_project_runtime_chain": self.main_project_runtime_chain,
            "consumer_policy": self.consumer_policy,
            "required_boundaries": list(self.required_boundaries),
            "remaining_blockers": list(self.remaining_blockers),
            "blocked_callers": list(self.blocked_callers),
            "blocked_runtime_surfaces": list(self.blocked_runtime_surfaces),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionRuntimeImplementationBoundaryContract:
    """Descriptor for the future production implementation boundary."""

    surface: str = PRODUCTION_RUNTIME_SURFACE
    contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    maturity: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_MATURITY
    depends_on_contract: str = PRODUCTION_RUNTIME_SURFACE_CONTRACT
    internal_adapter_surface: str = RUNTIME_ADAPTER_SURFACE
    internal_adapter_entrypoint: str = RUNTIME_ADAPTER_ENTRYPOINT
    underlying_runner: str = RUNTIME_UNDERLYING_RUNNER
    implementation_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "descriptor_only_no_runtime_invocation"
    rollout_gate: str = "not_ready"
    boundary_components: tuple[str, ...] = PRODUCTION_RUNTIME_IMPLEMENTATION_COMPONENTS
    production_io_adapter_contract: str = PRODUCTION_IO_ADAPTER_CONTRACT
    production_io_implementation_plan_contract: str = PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT
    production_io_implementation_execution_approval_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    )
    production_io_implementation_execution_approval_grant_evidence_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT
    )
    production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT
    )
    production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT
    )
    production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT
    )
    production_calendar_corporate_action_adapter_contract: str = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT
    )
    production_calendar_corporate_action_implementation_plan_contract: str = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT
    )
    production_calendar_corporate_action_implementation_execution_approval_contract: str = (
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    )
    production_broker_rule_profile_contract: str = PRODUCTION_BROKER_RULE_PROFILE_CONTRACT
    production_broker_rule_profile_implementation_plan_contract: str = (
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT
    )
    production_broker_rule_profile_implementation_execution_approval_contract: str = (
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    )
    production_rollout_observability_contract: str = PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT
    production_rollout_observability_implementation_plan_contract: str = (
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT
    )
    production_rollout_observability_implementation_execution_approval_contract: str = (
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    )
    production_execution_approval_grant_discussion_contract: str = (
        PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT
    )
    frozen_child_contracts: tuple[str, ...] = (
        PRODUCTION_IO_ADAPTER_CONTRACT,
        PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT,
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT,
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT,
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT,
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT,
        PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT,
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT,
        PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
        PRODUCTION_BROKER_RULE_PROFILE_CONTRACT,
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT,
        PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
        PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT,
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT,
        PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT,
        PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT,
    )
    open_implementation_items: tuple[str, ...] = PRODUCTION_RUNTIME_IMPLEMENTATION_OPEN_ITEMS
    disallowed_shortcuts: tuple[str, ...] = (
        "reuse_shadow_cli_as_production_entrypoint",
        "route_main_project_directly_to_run_runtime_adapter",
        "treat_v2_internal_adapter_as_default_engine",
    )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "internal_adapter_surface": self.internal_adapter_surface,
            "internal_adapter_entrypoint": self.internal_adapter_entrypoint,
            "underlying_runner": self.underlying_runner,
            "implementation_entrypoint": self.implementation_entrypoint,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "boundary_components": list(self.boundary_components),
            "production_io_adapter_contract": self.production_io_adapter_contract,
            "production_io_implementation_plan_contract": self.production_io_implementation_plan_contract,
            "production_io_implementation_execution_approval_contract": (
                self.production_io_implementation_execution_approval_contract
            ),
            "production_io_implementation_execution_approval_grant_evidence_contract": (
                self.production_io_implementation_execution_approval_grant_evidence_contract
            ),
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract": (
                self.production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract
            ),
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract": (
                self.production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract
            ),
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract": (
                self.production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract
            ),
            "production_calendar_corporate_action_adapter_contract": (
                self.production_calendar_corporate_action_adapter_contract
            ),
            "production_calendar_corporate_action_implementation_plan_contract": (
                self.production_calendar_corporate_action_implementation_plan_contract
            ),
            "production_calendar_corporate_action_implementation_execution_approval_contract": (
                self.production_calendar_corporate_action_implementation_execution_approval_contract
            ),
            "production_broker_rule_profile_contract": self.production_broker_rule_profile_contract,
            "production_broker_rule_profile_implementation_plan_contract": (
                self.production_broker_rule_profile_implementation_plan_contract
            ),
            "production_broker_rule_profile_implementation_execution_approval_contract": (
                self.production_broker_rule_profile_implementation_execution_approval_contract
            ),
            "production_rollout_observability_contract": self.production_rollout_observability_contract,
            "production_rollout_observability_implementation_plan_contract": (
                self.production_rollout_observability_implementation_plan_contract
            ),
            "production_rollout_observability_implementation_execution_approval_contract": (
                self.production_rollout_observability_implementation_execution_approval_contract
            ),
            "production_execution_approval_grant_discussion_contract": (
                self.production_execution_approval_grant_discussion_contract
            ),
            "frozen_child_contracts": list(self.frozen_child_contracts),
            "open_implementation_items": list(self.open_implementation_items),
            "disallowed_shortcuts": list(self.disallowed_shortcuts),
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


@dataclass(frozen=True, slots=True)
class ProductionExecutionApprovalGrantDiscussionContract:
    """Descriptor for the explicit pre-rollout execution-approval grant discussion."""

    surface: str = "production_execution_approval_grant_discussion"
    contract: str = PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT
    maturity: str = PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_MATURITY
    depends_on_contract: str = PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    approval_owner: str = "rollout_gate"
    discussion_status: str = "structured_pending"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "discussion_descriptor_only_no_execution_approval_granted"
    rollout_gate: str = "not_ready"
    approval_contracts: tuple[str, ...] = (
        PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_APPROVAL_CONTRACTS
    )
    required_grant_decisions: tuple[str, ...] = (
        PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_REQUIRED_DECISIONS
    )
    discussion_prerequisites: tuple[str, ...] = (
        PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_PREREQUISITES
    )
    discussion_agenda: tuple[str, ...] = PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_AGENDA
    blocked_actions: tuple[str, ...] = PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_BLOCKED_ACTIONS
    non_goals: tuple[str, ...] = PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_NON_GOALS
    open_items: tuple[str, ...] = PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_OPEN_ITEMS
    pre_rollout_allowed_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NEXT_DECISION
    )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "runtime_surface": self.runtime_surface,
            "approval_owner": self.approval_owner,
            "discussion_status": self.discussion_status,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "approval_contracts": list(self.approval_contracts),
            "required_grant_decisions": list(self.required_grant_decisions),
            "discussion_prerequisites": list(self.discussion_prerequisites),
            "discussion_agenda": list(self.discussion_agenda),
            "blocked_actions": list(self.blocked_actions),
            "non_goals": list(self.non_goals),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionRuntimeConsumerOwnershipContract:
    """Descriptor for pre-rollout production consumer ownership."""

    surface: str = PRODUCTION_RUNTIME_SURFACE
    contract: str = PRODUCTION_RUNTIME_CONSUMER_OWNERSHIP_CONTRACT
    maturity: str = PRODUCTION_RUNTIME_CONSUMER_OWNERSHIP_MATURITY
    depends_on_contract: str = PRODUCTION_RUNTIME_SURFACE_CONTRACT
    runtime_contract_owner: str = "projects_engine_v2"
    invocation_owner: str = "not_open_until_rollout_gate"
    main_project_integration_owner: str = "not_assigned_until_rollout_approval"
    default_entrypoint_owner: str = "not_approved"
    approval_owner: str = "rollout_gate"
    consumer_policy: str = "pre_rollout_descriptor_only"
    pre_rollout_allowed_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_consumers: tuple[str, ...] = PRODUCTION_RUNTIME_BLOCKED_CALLERS
    handoff_required_before_rollout: tuple[str, ...] = (
        "main_project_runtime_chain_owner_assigned",
        "production_monitoring_owner_assigned",
        "rollback_owner_assigned",
        "default_entrypoint_cutover_approved",
    )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "runtime_contract_owner": self.runtime_contract_owner,
            "invocation_owner": self.invocation_owner,
            "main_project_integration_owner": self.main_project_integration_owner,
            "default_entrypoint_owner": self.default_entrypoint_owner,
            "approval_owner": self.approval_owner,
            "consumer_policy": self.consumer_policy,
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_consumers": list(self.blocked_consumers),
            "handoff_required_before_rollout": list(self.handoff_required_before_rollout),
        }


def describe_production_runtime_surface_contract() -> ProductionRuntimeSurfaceContract:
    return ProductionRuntimeSurfaceContract()


def describe_production_runtime_implementation_boundary_contract(
) -> ProductionRuntimeImplementationBoundaryContract:
    return ProductionRuntimeImplementationBoundaryContract()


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


def describe_production_execution_approval_grant_discussion_contract(
) -> ProductionExecutionApprovalGrantDiscussionContract:
    return ProductionExecutionApprovalGrantDiscussionContract()


def describe_production_runtime_consumer_ownership_contract() -> ProductionRuntimeConsumerOwnershipContract:
    return ProductionRuntimeConsumerOwnershipContract()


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
    "PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_AGENDA",
    "PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_APPROVAL_CONTRACTS",
    "PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_BLOCKED_ACTIONS",
    "PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT",
    "PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_MATURITY",
    "PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_NON_GOALS",
    "PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_OPEN_ITEMS",
    "PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_PREREQUISITES",
    "PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_REQUIRED_DECISIONS",
    "PRODUCTION_IO_ADAPTER_CONTRACT",
    "PRODUCTION_IO_ADAPTER_DETERMINISM_REQUIREMENTS",
    "PRODUCTION_IO_ADAPTER_INPUT_CHANNELS",
    "PRODUCTION_IO_ADAPTER_MATURITY",
    "PRODUCTION_IO_ADAPTER_OPEN_ITEMS",
    "PRODUCTION_IO_ADAPTER_OUTPUT_CHANNELS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_ACCEPTANCE_GATES",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_BLOCKED_ACTIONS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_MATURITY",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_NON_GOALS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_OPEN_ITEMS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_REQUIRED_ARTIFACTS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_ACCEPTANCE_CHECKS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_ARTIFACT_FIELDS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_BLOCKED_ACTIONS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_MATURITY",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_NON_GOALS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_OPEN_ITEMS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SECTIONS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_ACCEPTANCE_CHECKS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_BLOCKED_ACTIONS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_MATURITY",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NON_GOALS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_OPEN_ITEMS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_REQUIRED_ARTIFACTS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_ACCEPTANCE_CHECKS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_BLOCKED_ACTIONS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_MATURITY",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NEXT_DECISION",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NON_GOALS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_OPEN_ITEMS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_ARTIFACTS",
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
    "PRODUCTION_RUNTIME_SURFACE_CONTRACT",
    "PRODUCTION_RUNTIME_SURFACE_MATURITY",
    "ProductionBrokerRuleProfileContract",
    "ProductionBrokerRuleProfileImplementationExecutionApprovalContract",
    "ProductionBrokerRuleProfileImplementationPlanContract",
    "ProductionCalendarCorporateActionAdapterContract",
    "ProductionCalendarCorporateActionImplementationExecutionApprovalContract",
    "ProductionCalendarCorporateActionImplementationPlanContract",
    "ProductionExecutionApprovalGrantDiscussionContract",
    "ProductionIOAdapterContract",
    "ProductionIOImplementationExecutionApprovalContract",
    "ProductionIOImplementationExecutionApprovalGrantEvidenceContract",
    "ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract",
    "ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract",
    "ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract",
    "ProductionIOImplementationPlanContract",
    "ProductionRuntimeConsumerOwnershipContract",
    "ProductionRuntimeImplementationBoundaryContract",
    "ProductionRolloutObservabilityContract",
    "ProductionRolloutObservabilityImplementationExecutionApprovalContract",
    "ProductionRolloutObservabilityImplementationPlanContract",
    "ProductionRuntimeSurfaceContract",
    "describe_production_broker_rule_profile_contract",
    "describe_production_broker_rule_profile_implementation_execution_approval_contract",
    "describe_production_broker_rule_profile_implementation_plan_contract",
    "describe_production_calendar_corporate_action_adapter_contract",
    "describe_production_calendar_corporate_action_implementation_execution_approval_contract",
    "describe_production_calendar_corporate_action_implementation_plan_contract",
    "describe_production_execution_approval_grant_discussion_contract",
    "describe_production_io_adapter_contract",
    "describe_production_io_implementation_execution_approval_contract",
    "describe_production_io_implementation_execution_approval_grant_evidence_contract",
    "describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract",
    "describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract",
    "describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract",
    "describe_production_io_implementation_plan_contract",
    "describe_production_runtime_consumer_ownership_contract",
    "describe_production_runtime_implementation_boundary_contract",
    "describe_production_rollout_observability_contract",
    "describe_production_rollout_observability_implementation_execution_approval_contract",
    "describe_production_rollout_observability_implementation_plan_contract",
    "describe_production_runtime_surface_contract",
]
