"""Production IO descriptor contracts for Engine V2 pre-rollout gates."""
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


_PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT = (
    "production_runtime_implementation_boundary_contract"
)
_PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT = (
    "production_execution_approval_grant_discussion_contract"
)
_PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS = (
    "projects_engine_v2_contract_tests",
    "projects_engine_v2_shadow_manifest",
)
_PRODUCTION_RUNTIME_BLOCKED_CALLERS = (
    MAIN_PROJECT_RUNTIME_CHAIN_SURFACE,
    MAIN_PROJECT_CLI_ENTRYPOINT_SURFACE,
    DEFAULT_ENTRYPOINT_SURFACE,
    WEB_SURFACE,
    AI_SURFACE,
)

PRODUCTION_IO_ADAPTER_CONTRACT = "production_io_adapter_contract"
PRODUCTION_IO_ADAPTER_MATURITY = "production_io_adapter_contract_frozen_not_implemented"
PRODUCTION_IO_ADAPTER_INPUT_CHANNELS = (
    "run_spec_source",
    "strategy_signal_source",
    "market_data_source",
    "trading_calendar_source",
    "corporate_action_source",
    "broker_rule_profile_source",
    "config_policy_source",
)
PRODUCTION_IO_ADAPTER_OUTPUT_CHANNELS = (
    "run_result_sink",
    "orders_sink",
    "fills_sink",
    "events_sink",
    "ledger_sink",
    "positions_sink",
    "rejections_sink",
    "diagnostics_audit_sink",
)
PRODUCTION_IO_ADAPTER_DETERMINISM_REQUIREMENTS = (
    "sorted_file_lists_by_casefold",
    "trade_date_sorted_before_shift_or_rolling",
    "stable_universe_ordering",
    "explicit_timezone_and_calendar_policy",
)
PRODUCTION_IO_ADAPTER_OPEN_ITEMS = (
    "production_source_binding_not_implemented",
    "production_schema_validation_not_implemented",
    "production_result_persistence_not_implemented",
    "production_audit_redaction_not_implemented",
)
PRODUCTION_IO_EVIDENCE_DRAFT_CONTRACT = "production_io_evidence_draft_contract"
PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT = (
    "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
)
PRODUCTION_IO_EVIDENCE_DRAFT_STATUS = "blocked_until_production_io_approval"
PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT = "production_io_implementation_plan_contract"
PRODUCTION_IO_IMPLEMENTATION_PLAN_MATURITY = "production_io_implementation_plan_contract_frozen_not_executed"
PRODUCTION_IO_IMPLEMENTATION_PLAN_PHASES = (
    "source_contract_binding_phase",
    "schema_validation_phase",
    "deterministic_ordering_phase",
    "result_persistence_phase",
    "audit_redaction_phase",
    "shadow_reconciliation_dry_run_phase",
)
PRODUCTION_IO_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS = (
    "bind_run_spec_and_config_policy_sources",
    "bind_strategy_signal_and_market_data_sources",
    "define_engine_request_builder_validation",
    "implement_run_result_and_diagnostics_sinks",
    "implement_audit_redaction_before_persistence",
    "record_shadow_reconciliation_evidence",
)
PRODUCTION_IO_IMPLEMENTATION_PLAN_VALIDATION_GATES = (
    "offline_smoke_passes_without_db",
    "schema_contract_tests_pass",
    "deterministic_file_order_snapshot_passes",
    "trade_date_sorting_guardrails_verified",
    "full_shadow_gate_contract_unchanged",
    "rollback_evidence_dry_run_recorded",
)
PRODUCTION_IO_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS = (
    "do_not_open_default_entrypoint_before_rollout_approval",
    "keep_v1_default_entrypoint_until_cutover_approval",
    "persist_only_under_configured_output_roots",
    "redact_secrets_before_audit_artifacts",
    "retain_last_known_v1_baseline_reference",
)
PRODUCTION_IO_IMPLEMENTATION_PLAN_NON_GOALS = (
    "no_real_production_source_binding",
    "no_real_production_sink_persistence",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT = (
    "production_io_implementation_execution_approval_contract"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY = (
    "production_io_implementation_execution_approval_contract_frozen_not_approved"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES = (
    "production_io_implementation_plan_contract_frozen",
    "adapter_gate_ready",
    "source_sink_contract_inventory_defined",
    "schema_validation_fixture_scope_defined",
    "deterministic_ordering_guardrails_reviewed",
    "rollback_owner_and_evidence_store_identified",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS = (
    "implementation_plan_manifest_snapshot",
    "source_sink_contract_inventory",
    "schema_validation_fixture_snapshot",
    "determinism_guardrail_review",
    "shadow_reconciliation_dry_run_plan",
    "rollback_evidence_pack",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES = (
    "offline_smoke_passes_without_db",
    "schema_contract_tests_pass",
    "deterministic_file_order_snapshot_passes",
    "trade_date_sorting_guardrails_verified",
    "approval_evidence_manifest_complete",
    "no_secret_material_in_audit_artifacts",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS = (
    "approval_does_not_open_default_entrypoint",
    "approval_does_not_bind_real_production_sources",
    "keep_v1_default_entrypoint_until_cutover_approval",
    "retain_last_known_v1_baseline_reference",
    "require_explicit_rollback_owner_acknowledgement",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS = (
    "no_execution_approval_granted",
    "no_production_io_adapter_implementation",
    "no_real_source_or_sink_binding",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT = (
    "production_io_implementation_execution_approval_grant_evidence_contract"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_MATURITY = (
    "production_io_implementation_execution_approval_grant_evidence_contract_frozen_not_submitted"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_MATURITY = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract_frozen_not_submitted"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_MATURITY = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract_frozen_not_submitted"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_MATURITY = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract_frozen_not_submitted"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NEXT_DECISION = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_CONTRACT = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_MATURITY = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract_frozen_not_recorded"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_NEXT_DECISION = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_review"
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_REQUIRED_ARTIFACTS = (
    "production_io_implementation_plan_manifest_snapshot",
    "source_sink_contract_inventory_manifest",
    "schema_validation_fixture_manifest",
    "determinism_guardrail_review_manifest",
    "shadow_reconciliation_dry_run_manifest",
    "rollback_evidence_pack_manifest",
    "secret_redaction_attestation",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_ACCEPTANCE_GATES = (
    "all_required_artifacts_present",
    "artifact_schema_contract_tests_pass",
    "deterministic_file_order_snapshot_passes",
    "trade_date_sorting_guardrails_verified",
    "no_secret_material_in_artifacts",
    "approval_contract_status_still_not_approved_before_grant",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_BLOCKED_ACTIONS = (
    "do_not_grant_production_io_implementation_execution_approval",
    "do_not_execute_production_io_implementation_plan",
    "do_not_bind_real_production_sources_or_sinks",
    "do_not_open_default_entrypoint",
    "do_not_open_rollout_gate",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_NON_GOALS = (
    "no_execution_approval_granted",
    "no_artifact_manifest_submission_evidence_submission_completed",
    "no_evidence_submission_completed",
    "no_production_io_adapter_implementation",
    "no_real_source_or_sink_binding",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_OPEN_ITEMS = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_not_recorded",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_not_submitted",
    "production_io_implementation_execution_approval_not_granted",
    "production_io_implementation_plan_not_executed",
    "production_io_adapter_not_implemented",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SECTIONS = (
    "manifest_metadata",
    "required_artifact_index",
    "artifact_schema_contracts",
    "determinism_guardrail_evidence",
    "secret_redaction_attestation",
    "rollback_reference_index",
    "submission_blockers",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_ARTIFACT_FIELDS = (
    "artifact_id",
    "artifact_type",
    "contract_reference",
    "content_hash",
    "created_at_utc",
    "storage_scope",
    "redaction_status",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_ACCEPTANCE_CHECKS = (
    "manifest_lists_every_required_artifact",
    "artifact_content_hashes_recorded",
    "artifact_schema_contract_references_recorded",
    "determinism_guardrail_evidence_referenced",
    "secret_redaction_attestation_referenced",
    "rollback_reference_index_recorded",
    "approval_contract_status_still_not_approved_before_submission",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_BLOCKED_ACTIONS = (
    "do_not_mark_grant_evidence_submitted",
    "do_not_grant_production_io_implementation_execution_approval",
    "do_not_execute_production_io_implementation_plan",
    "do_not_bind_real_production_sources_or_sinks",
    "do_not_open_default_entrypoint",
    "do_not_open_rollout_gate",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_NON_GOALS = (
    "no_artifact_manifest_submission_evidence_submission_completed",
    "no_submission_artifact_manifest_submitted",
    "no_grant_evidence_submitted",
    "no_execution_approval_granted",
    "no_production_io_adapter_implementation",
    "no_real_source_or_sink_binding",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_OPEN_ITEMS = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_not_recorded",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_not_submitted",
    "production_io_implementation_execution_approval_not_granted",
    "production_io_implementation_plan_not_executed",
    "production_io_adapter_not_implemented",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_REQUIRED_ARTIFACTS = (
    "submission_artifact_manifest_draft_snapshot",
    "artifact_manifest_schema_validation_report",
    "artifact_hash_integrity_report",
    "artifact_storage_scope_attestation",
    "secret_redaction_review_attestation",
    "rollback_reference_reachability_report",
    "approval_status_pre_submission_snapshot",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_ACCEPTANCE_CHECKS = (
    "submission_evidence_references_manifest_contract",
    "manifest_schema_validation_report_present",
    "all_artifact_hashes_recomputed",
    "storage_scope_confined_to_configured_output_roots",
    "secret_redaction_attestation_signed",
    "rollback_reference_reachability_confirmed",
    "approval_contract_status_still_not_approved_before_submission_evidence",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_BLOCKED_ACTIONS = (
    "do_not_submit_artifact_manifest_submission_evidence",
    "do_not_submit_artifact_manifest",
    "do_not_mark_grant_evidence_submitted",
    "do_not_grant_production_io_implementation_execution_approval",
    "do_not_execute_production_io_implementation_plan",
    "do_not_bind_real_production_sources_or_sinks",
    "do_not_open_default_entrypoint",
    "do_not_open_rollout_gate",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NON_GOALS = (
    "no_artifact_manifest_submission_evidence_submission_completed",
    "no_artifact_manifest_submission_evidence_submitted",
    "no_submission_artifact_manifest_submitted",
    "no_grant_evidence_submitted",
    "no_execution_approval_granted",
    "no_production_io_adapter_implementation",
    "no_real_source_or_sink_binding",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_OPEN_ITEMS = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_not_recorded",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_not_submitted",
    "production_io_implementation_execution_approval_not_granted",
    "production_io_implementation_plan_not_executed",
    "production_io_adapter_not_implemented",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_ARTIFACTS = (
    "submission_evidence_payload_snapshot",
    "submission_evidence_schema_validation_report",
    "submission_evidence_payload_hash_integrity_report",
    "submission_channel_scope_attestation",
    "submission_authorization_owner_acknowledgement",
    "submission_secret_redaction_attestation",
    "approval_status_pre_submission_snapshot",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_ACCEPTANCE_CHECKS = (
    "submission_payload_references_submission_evidence_contract",
    "submission_evidence_schema_validation_report_present",
    "submission_payload_hashes_recomputed",
    "submission_channel_confined_to_configured_output_roots",
    "submission_authorization_owner_acknowledged",
    "secret_redaction_attestation_signed",
    "approval_contract_status_still_not_approved_before_submission_evidence_submission",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_BLOCKED_ACTIONS = (
    "do_not_submit_artifact_manifest_submission_evidence",
    "do_not_submit_artifact_manifest",
    "do_not_mark_grant_evidence_submitted",
    "do_not_grant_production_io_implementation_execution_approval",
    "do_not_execute_production_io_implementation_plan",
    "do_not_bind_real_production_sources_or_sinks",
    "do_not_open_default_entrypoint",
    "do_not_open_rollout_gate",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NON_GOALS = (
    "no_artifact_manifest_submission_evidence_submission_completed",
    "no_artifact_manifest_submission_evidence_submitted",
    "no_submission_artifact_manifest_submitted",
    "no_grant_evidence_submitted",
    "no_execution_approval_granted",
    "no_production_io_adapter_implementation",
    "no_real_source_or_sink_binding",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_OPEN_ITEMS = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_not_recorded",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_not_submitted",
    "production_io_implementation_execution_approval_not_granted",
    "production_io_implementation_plan_not_executed",
    "production_io_adapter_not_implemented",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_ARTIFACTS = (
    "submission_evidence_submission_payload_snapshot",
    "submission_receipt_payload_snapshot",
    "submission_receipt_schema_validation_report",
    "submission_receipt_hash_integrity_report",
    "submission_receipt_storage_scope_attestation",
    "submission_receipt_secret_redaction_attestation",
    "approval_status_post_receipt_snapshot",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_ACCEPTANCE_CHECKS = (
    "receipt_payload_references_submission_evidence_submission_contract",
    "receipt_schema_validation_report_present",
    "receipt_hashes_recomputed",
    "receipt_channel_confined_to_configured_output_roots",
    "receipt_authorization_owner_acknowledged",
    "secret_redaction_attestation_signed",
    "approval_contract_status_still_not_approved_after_receipt_draft",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_BLOCKED_ACTIONS = (
    "do_not_record_submission_receipt",
    "do_not_mark_submission_evidence_submission_receipted",
    "do_not_submit_artifact_manifest_submission_evidence",
    "do_not_submit_artifact_manifest",
    "do_not_mark_grant_evidence_submitted",
    "do_not_grant_production_io_implementation_execution_approval",
    "do_not_execute_production_io_implementation_plan",
    "do_not_bind_real_production_sources_or_sinks",
    "do_not_open_default_entrypoint",
    "do_not_open_rollout_gate",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_NON_GOALS = (
    "no_submission_receipt_recorded",
    "no_artifact_manifest_submission_evidence_submission_completed",
    "no_artifact_manifest_submission_evidence_submitted",
    "no_submission_artifact_manifest_submitted",
    "no_grant_evidence_submitted",
    "no_execution_approval_granted",
    "no_production_io_adapter_implementation",
    "no_real_source_or_sink_binding",
    "no_main_project_consumer_invocation",
    "no_default_entrypoint_cutover",
)
PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_OPEN_ITEMS = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_not_recorded",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted",
    "production_io_implementation_execution_approval_grant_evidence_not_submitted",
    "production_io_implementation_execution_approval_not_granted",
    "production_io_implementation_plan_not_executed",
    "production_io_adapter_not_implemented",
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
class ProductionIOAdapterContract:
    """Descriptor for the future production IO adapter boundary."""

    surface: str = "production_io_adapter"
    contract: str = PRODUCTION_IO_ADAPTER_CONTRACT
    maturity: str = PRODUCTION_IO_ADAPTER_MATURITY
    depends_on_contract: str = _PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    implementation_plan_contract: str = PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    request_payload: str = "EngineRequest"
    result_payload: str = "RunResult"
    evidence_draft_contract: str = PRODUCTION_IO_EVIDENCE_DRAFT_CONTRACT
    evidence_draft_entrypoint: str = PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT
    evidence_draft_status: str = PRODUCTION_IO_EVIDENCE_DRAFT_STATUS
    adapter_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "descriptor_only_no_production_io"
    rollout_gate: str = "not_ready"
    input_channels: tuple[str, ...] = PRODUCTION_IO_ADAPTER_INPUT_CHANNELS
    output_channels: tuple[str, ...] = PRODUCTION_IO_ADAPTER_OUTPUT_CHANNELS
    determinism_requirements: tuple[str, ...] = PRODUCTION_IO_ADAPTER_DETERMINISM_REQUIREMENTS
    open_items: tuple[str, ...] = PRODUCTION_IO_ADAPTER_OPEN_ITEMS
    pre_rollout_allowed_consumers: tuple[str, ...] = _PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = _PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = "production_io_adapter_implementation_plan"

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "implementation_plan_contract": self.implementation_plan_contract,
            "runtime_surface": self.runtime_surface,
            "request_payload": self.request_payload,
            "result_payload": self.result_payload,
            "evidence_draft_contract": self.evidence_draft_contract,
            "evidence_draft_entrypoint": self.evidence_draft_entrypoint,
            "evidence_draft_status": self.evidence_draft_status,
            "adapter_entrypoint": self.adapter_entrypoint,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "input_channels": list(self.input_channels),
            "output_channels": list(self.output_channels),
            "determinism_requirements": list(self.determinism_requirements),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionIOImplementationPlanContract:
    """Descriptor for the future production IO implementation execution plan."""

    surface: str = "production_io_implementation_plan"
    contract: str = PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT
    maturity: str = PRODUCTION_IO_IMPLEMENTATION_PLAN_MATURITY
    depends_on_contract: str = PRODUCTION_IO_ADAPTER_CONTRACT
    implementation_boundary_contract: str = _PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_IO_ADAPTER_CONTRACT
    execution_approval_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    implementation_status: str = "not_executed"
    implementation_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "plan_descriptor_only_no_production_io"
    rollout_gate: str = "not_ready"
    implementation_phases: tuple[str, ...] = PRODUCTION_IO_IMPLEMENTATION_PLAN_PHASES
    required_work_items: tuple[str, ...] = PRODUCTION_IO_IMPLEMENTATION_PLAN_REQUIRED_WORK_ITEMS
    validation_gates: tuple[str, ...] = PRODUCTION_IO_IMPLEMENTATION_PLAN_VALIDATION_GATES
    rollback_constraints: tuple[str, ...] = PRODUCTION_IO_IMPLEMENTATION_PLAN_ROLLBACK_CONSTRAINTS
    non_goals: tuple[str, ...] = PRODUCTION_IO_IMPLEMENTATION_PLAN_NON_GOALS
    open_items: tuple[str, ...] = PRODUCTION_IO_ADAPTER_OPEN_ITEMS
    pre_rollout_allowed_consumers: tuple[str, ...] = _PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = _PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = "production_io_implementation_execution_approval"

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
class ProductionIOImplementationExecutionApprovalContract:
    """Descriptor for approval evidence before any production IO plan execution."""

    surface: str = "production_io_implementation_execution_approval"
    contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    maturity: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_MATURITY
    depends_on_contract: str = PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT
    implementation_boundary_contract: str = _PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_IO_ADAPTER_CONTRACT
    implementation_plan_contract: str = PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT
    grant_evidence_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    approval_status: str = "not_approved"
    execution_status: str = "not_started"
    implementation_status: str = "not_executed"
    implementation_entrypoint: str = "not_implemented"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "approval_descriptor_only_no_production_io_execution"
    rollout_gate: str = "not_ready"
    approval_prerequisites: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES
    )
    evidence_requirements: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS
    )
    validation_gates: tuple[str, ...] = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_VALIDATION_GATES
    rollback_guardrails: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_ROLLBACK_GUARDRAILS
    )
    non_goals: tuple[str, ...] = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_NON_GOALS
    open_items: tuple[str, ...] = (
        "production_io_implementation_execution_approval_not_granted",
        "production_io_adapter_not_implemented",
        "production_source_binding_not_implemented",
        "production_result_persistence_not_implemented",
    )
    pre_rollout_allowed_consumers: tuple[str, ...] = _PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = _PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NEXT_DECISION
    )

    def to_manifest(self) -> dict[str, Any]:
        manifest = _build_implementation_execution_approval_manifest(self)
        manifest["grant_evidence_contract"] = self.grant_evidence_contract
        return manifest


@dataclass(frozen=True, slots=True)
class ProductionIOImplementationExecutionApprovalGrantEvidenceContract:
    """Descriptor for the evidence pack required before the first production IO approval grant."""

    surface: str = "production_io_implementation_execution_approval_grant_evidence"
    contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT
    maturity: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_MATURITY
    depends_on_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    grant_discussion_contract: str = _PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT
    submission_artifact_manifest_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT
    )
    submission_artifact_manifest_submission_evidence_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT
    )
    submission_artifact_manifest_submission_evidence_submission_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT
    )
    submission_artifact_manifest_submission_evidence_submission_receipt_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_CONTRACT
    )
    implementation_boundary_contract: str = _PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_IO_ADAPTER_CONTRACT
    implementation_plan_contract: str = PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT
    execution_approval_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    evidence_status: str = "not_submitted"
    approval_status: str = "not_approved"
    execution_status: str = "not_started"
    implementation_status: str = "not_executed"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "grant_evidence_descriptor_only_no_approval_granted"
    rollout_gate: str = "not_ready"
    required_artifacts: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_REQUIRED_ARTIFACTS
    )
    source_approval_prerequisites: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_PREREQUISITES
    )
    source_evidence_requirements: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_EVIDENCE_REQUIREMENTS
    )
    acceptance_gates: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_ACCEPTANCE_GATES
    )
    blocked_actions: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_BLOCKED_ACTIONS
    )
    non_goals: tuple[str, ...] = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_NON_GOALS
    open_items: tuple[str, ...] = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_OPEN_ITEMS
    pre_rollout_allowed_consumers: tuple[str, ...] = _PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = _PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NEXT_DECISION
    )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "grant_discussion_contract": self.grant_discussion_contract,
            "submission_artifact_manifest_contract": self.submission_artifact_manifest_contract,
            "submission_artifact_manifest_submission_evidence_contract": (
                self.submission_artifact_manifest_submission_evidence_contract
            ),
            "submission_artifact_manifest_submission_evidence_submission_contract": (
                self.submission_artifact_manifest_submission_evidence_submission_contract
            ),
            "submission_artifact_manifest_submission_evidence_submission_receipt_contract": (
                self.submission_artifact_manifest_submission_evidence_submission_receipt_contract
            ),
            "implementation_boundary_contract": self.implementation_boundary_contract,
            "adapter_contract": self.adapter_contract,
            "implementation_plan_contract": self.implementation_plan_contract,
            "execution_approval_contract": self.execution_approval_contract,
            "runtime_surface": self.runtime_surface,
            "evidence_status": self.evidence_status,
            "approval_status": self.approval_status,
            "execution_status": self.execution_status,
            "implementation_status": self.implementation_status,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "required_artifacts": list(self.required_artifacts),
            "source_approval_prerequisites": list(self.source_approval_prerequisites),
            "source_evidence_requirements": list(self.source_evidence_requirements),
            "acceptance_gates": list(self.acceptance_gates),
            "blocked_actions": list(self.blocked_actions),
            "non_goals": list(self.non_goals),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract:
    """Descriptor for the artifact manifest required before evidence can be submitted."""

    surface: str = "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest"
    contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT
    )
    maturity: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_MATURITY
    )
    depends_on_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT
    grant_evidence_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT
    submission_artifact_manifest_submission_evidence_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT
    )
    submission_artifact_manifest_submission_evidence_submission_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT
    )
    submission_artifact_manifest_submission_evidence_submission_receipt_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_CONTRACT
    )
    execution_approval_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    grant_discussion_contract: str = _PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT
    implementation_boundary_contract: str = _PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_IO_ADAPTER_CONTRACT
    implementation_plan_contract: str = PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    manifest_status: str = "not_submitted"
    evidence_status: str = "not_submitted"
    approval_status: str = "not_approved"
    execution_status: str = "not_started"
    implementation_status: str = "not_executed"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "submission_artifact_manifest_descriptor_only_no_evidence_submission"
    rollout_gate: str = "not_ready"
    required_artifacts: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_REQUIRED_ARTIFACTS
    )
    manifest_sections: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SECTIONS
    )
    artifact_fields: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_ARTIFACT_FIELDS
    )
    acceptance_checks: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_ACCEPTANCE_CHECKS
    )
    blocked_actions: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_BLOCKED_ACTIONS
    )
    non_goals: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_NON_GOALS
    )
    open_items: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_OPEN_ITEMS
    )
    pre_rollout_allowed_consumers: tuple[str, ...] = _PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = _PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NEXT_DECISION
    )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "grant_evidence_contract": self.grant_evidence_contract,
            "submission_artifact_manifest_submission_evidence_contract": (
                self.submission_artifact_manifest_submission_evidence_contract
            ),
            "submission_artifact_manifest_submission_evidence_submission_contract": (
                self.submission_artifact_manifest_submission_evidence_submission_contract
            ),
            "submission_artifact_manifest_submission_evidence_submission_receipt_contract": (
                self.submission_artifact_manifest_submission_evidence_submission_receipt_contract
            ),
            "execution_approval_contract": self.execution_approval_contract,
            "grant_discussion_contract": self.grant_discussion_contract,
            "implementation_boundary_contract": self.implementation_boundary_contract,
            "adapter_contract": self.adapter_contract,
            "implementation_plan_contract": self.implementation_plan_contract,
            "runtime_surface": self.runtime_surface,
            "manifest_status": self.manifest_status,
            "evidence_status": self.evidence_status,
            "approval_status": self.approval_status,
            "execution_status": self.execution_status,
            "implementation_status": self.implementation_status,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "required_artifacts": list(self.required_artifacts),
            "manifest_sections": list(self.manifest_sections),
            "artifact_fields": list(self.artifact_fields),
            "acceptance_checks": list(self.acceptance_checks),
            "blocked_actions": list(self.blocked_actions),
            "non_goals": list(self.non_goals),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract:
    """Descriptor for evidence required before the artifact manifest can be submitted."""

    surface: str = (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence"
    )
    contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT
    )
    maturity: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_MATURITY
    )
    depends_on_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT
    )
    submission_artifact_manifest_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT
    )
    submission_evidence_submission_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT
    )
    submission_evidence_submission_receipt_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_CONTRACT
    )
    grant_evidence_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT
    execution_approval_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    grant_discussion_contract: str = _PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT
    implementation_boundary_contract: str = _PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_IO_ADAPTER_CONTRACT
    implementation_plan_contract: str = PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    submission_evidence_status: str = "not_submitted"
    manifest_status: str = "not_submitted"
    evidence_status: str = "not_submitted"
    approval_status: str = "not_approved"
    execution_status: str = "not_started"
    implementation_status: str = "not_executed"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "artifact_manifest_submission_evidence_descriptor_only_no_submission"
    rollout_gate: str = "not_ready"
    required_artifacts: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_REQUIRED_ARTIFACTS
    )
    acceptance_checks: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_ACCEPTANCE_CHECKS
    )
    blocked_actions: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_BLOCKED_ACTIONS
    )
    non_goals: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NON_GOALS
    )
    open_items: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_OPEN_ITEMS
    )
    pre_rollout_allowed_consumers: tuple[str, ...] = _PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = _PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NEXT_DECISION
    )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "submission_artifact_manifest_contract": self.submission_artifact_manifest_contract,
            "submission_evidence_submission_contract": self.submission_evidence_submission_contract,
            "submission_evidence_submission_receipt_contract": (
                self.submission_evidence_submission_receipt_contract
            ),
            "grant_evidence_contract": self.grant_evidence_contract,
            "execution_approval_contract": self.execution_approval_contract,
            "grant_discussion_contract": self.grant_discussion_contract,
            "implementation_boundary_contract": self.implementation_boundary_contract,
            "adapter_contract": self.adapter_contract,
            "implementation_plan_contract": self.implementation_plan_contract,
            "runtime_surface": self.runtime_surface,
            "submission_evidence_status": self.submission_evidence_status,
            "manifest_status": self.manifest_status,
            "evidence_status": self.evidence_status,
            "approval_status": self.approval_status,
            "execution_status": self.execution_status,
            "implementation_status": self.implementation_status,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "required_artifacts": list(self.required_artifacts),
            "acceptance_checks": list(self.acceptance_checks),
            "blocked_actions": list(self.blocked_actions),
            "non_goals": list(self.non_goals),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract:
    """Descriptor for submitting artifact-manifest submission evidence without performing the submission."""

    surface: str = (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission"
    )
    contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT
    )
    maturity: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_MATURITY
    )
    depends_on_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT
    )
    submission_evidence_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT
    )
    submission_artifact_manifest_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT
    )
    submission_receipt_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_CONTRACT
    )
    grant_evidence_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT
    execution_approval_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    grant_discussion_contract: str = _PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT
    implementation_boundary_contract: str = _PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_IO_ADAPTER_CONTRACT
    implementation_plan_contract: str = PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    submission_evidence_submission_status: str = "not_submitted"
    submission_evidence_status: str = "not_submitted"
    manifest_status: str = "not_submitted"
    evidence_status: str = "not_submitted"
    approval_status: str = "not_approved"
    execution_status: str = "not_started"
    implementation_status: str = "not_executed"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "artifact_manifest_submission_evidence_submission_descriptor_only_no_submission"
    rollout_gate: str = "not_ready"
    required_artifacts: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_REQUIRED_ARTIFACTS
    )
    acceptance_checks: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_ACCEPTANCE_CHECKS
    )
    blocked_actions: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_BLOCKED_ACTIONS
    )
    non_goals: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NON_GOALS
    )
    open_items: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_OPEN_ITEMS
    )
    pre_rollout_allowed_consumers: tuple[str, ...] = _PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = _PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_NEXT_DECISION
    )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "submission_evidence_contract": self.submission_evidence_contract,
            "submission_artifact_manifest_contract": self.submission_artifact_manifest_contract,
            "submission_receipt_contract": self.submission_receipt_contract,
            "grant_evidence_contract": self.grant_evidence_contract,
            "execution_approval_contract": self.execution_approval_contract,
            "grant_discussion_contract": self.grant_discussion_contract,
            "implementation_boundary_contract": self.implementation_boundary_contract,
            "adapter_contract": self.adapter_contract,
            "implementation_plan_contract": self.implementation_plan_contract,
            "runtime_surface": self.runtime_surface,
            "submission_evidence_submission_status": self.submission_evidence_submission_status,
            "submission_evidence_status": self.submission_evidence_status,
            "manifest_status": self.manifest_status,
            "evidence_status": self.evidence_status,
            "approval_status": self.approval_status,
            "execution_status": self.execution_status,
            "implementation_status": self.implementation_status,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "required_artifacts": list(self.required_artifacts),
            "acceptance_checks": list(self.acceptance_checks),
            "blocked_actions": list(self.blocked_actions),
            "non_goals": list(self.non_goals),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


@dataclass(frozen=True, slots=True)
class ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionReceiptContract:
    """Descriptor for receipt evidence after submission-evidence submission, without recording it."""

    surface: str = (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt"
    )
    contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_CONTRACT
    )
    maturity: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_MATURITY
    )
    depends_on_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT
    )
    submission_evidence_submission_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT
    )
    submission_evidence_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT
    )
    submission_artifact_manifest_contract: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT
    )
    grant_evidence_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT
    execution_approval_contract: str = PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT
    grant_discussion_contract: str = _PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT
    implementation_boundary_contract: str = _PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_CONTRACT
    adapter_contract: str = PRODUCTION_IO_ADAPTER_CONTRACT
    implementation_plan_contract: str = PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT
    runtime_surface: str = PRODUCTION_RUNTIME_SURFACE
    submission_receipt_status: str = "not_recorded"
    submission_evidence_submission_status: str = "not_submitted"
    submission_evidence_status: str = "not_submitted"
    manifest_status: str = "not_submitted"
    evidence_status: str = "not_submitted"
    approval_status: str = "not_approved"
    execution_status: str = "not_started"
    implementation_status: str = "not_executed"
    callable_entrypoint: str = "not_open"
    invocation_policy: str = "artifact_manifest_submission_evidence_submission_receipt_descriptor_only_no_recording"
    rollout_gate: str = "not_ready"
    required_artifacts: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_ARTIFACTS
    )
    acceptance_checks: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_ACCEPTANCE_CHECKS
    )
    blocked_actions: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_BLOCKED_ACTIONS
    )
    non_goals: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_NON_GOALS
    )
    open_items: tuple[str, ...] = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_OPEN_ITEMS
    )
    pre_rollout_allowed_consumers: tuple[str, ...] = _PRODUCTION_RUNTIME_PRE_ROLLOUT_ALLOWED_CONSUMERS
    blocked_callers: tuple[str, ...] = _PRODUCTION_RUNTIME_BLOCKED_CALLERS
    next_required_decision: str = (
        PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_NEXT_DECISION
    )

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "depends_on_contract": self.depends_on_contract,
            "submission_evidence_submission_contract": (
                self.submission_evidence_submission_contract
            ),
            "submission_evidence_contract": self.submission_evidence_contract,
            "submission_artifact_manifest_contract": self.submission_artifact_manifest_contract,
            "grant_evidence_contract": self.grant_evidence_contract,
            "execution_approval_contract": self.execution_approval_contract,
            "grant_discussion_contract": self.grant_discussion_contract,
            "implementation_boundary_contract": self.implementation_boundary_contract,
            "adapter_contract": self.adapter_contract,
            "implementation_plan_contract": self.implementation_plan_contract,
            "runtime_surface": self.runtime_surface,
            "submission_receipt_status": self.submission_receipt_status,
            "submission_evidence_submission_status": self.submission_evidence_submission_status,
            "submission_evidence_status": self.submission_evidence_status,
            "manifest_status": self.manifest_status,
            "evidence_status": self.evidence_status,
            "approval_status": self.approval_status,
            "execution_status": self.execution_status,
            "implementation_status": self.implementation_status,
            "callable_entrypoint": self.callable_entrypoint,
            "invocation_policy": self.invocation_policy,
            "rollout_gate": self.rollout_gate,
            "required_artifacts": list(self.required_artifacts),
            "acceptance_checks": list(self.acceptance_checks),
            "blocked_actions": list(self.blocked_actions),
            "non_goals": list(self.non_goals),
            "open_items": list(self.open_items),
            "pre_rollout_allowed_consumers": list(self.pre_rollout_allowed_consumers),
            "blocked_callers": list(self.blocked_callers),
            "next_required_decision": self.next_required_decision,
        }


def describe_production_io_adapter_contract() -> ProductionIOAdapterContract:
    return ProductionIOAdapterContract()


def describe_production_io_implementation_plan_contract() -> ProductionIOImplementationPlanContract:
    return ProductionIOImplementationPlanContract()


def describe_production_io_implementation_execution_approval_contract(
) -> ProductionIOImplementationExecutionApprovalContract:
    return ProductionIOImplementationExecutionApprovalContract()


def describe_production_io_implementation_execution_approval_grant_evidence_contract(
) -> ProductionIOImplementationExecutionApprovalGrantEvidenceContract:
    return ProductionIOImplementationExecutionApprovalGrantEvidenceContract()


def describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract(
) -> ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract:
    return ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract()


def describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract(
) -> ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract:
    return (
        ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract()
    )


def describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract(
) -> ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract:
    return (
        ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract()
    )


def describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract(
) -> ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionReceiptContract:
    return (
        ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionReceiptContract()
    )


__all__ = [
    "PRODUCTION_IO_ADAPTER_CONTRACT",
    "PRODUCTION_IO_ADAPTER_DETERMINISM_REQUIREMENTS",
    "PRODUCTION_IO_ADAPTER_INPUT_CHANNELS",
    "PRODUCTION_IO_ADAPTER_MATURITY",
    "PRODUCTION_IO_ADAPTER_OPEN_ITEMS",
    "PRODUCTION_IO_ADAPTER_OUTPUT_CHANNELS",
    "PRODUCTION_IO_EVIDENCE_DRAFT_CONTRACT",
    "PRODUCTION_IO_EVIDENCE_DRAFT_ENTRYPOINT",
    "PRODUCTION_IO_EVIDENCE_DRAFT_STATUS",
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
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_ACCEPTANCE_CHECKS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_BLOCKED_ACTIONS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_CONTRACT",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_MATURITY",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_NEXT_DECISION",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_NON_GOALS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_OPEN_ITEMS",
    "PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_REQUIRED_ARTIFACTS",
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
    "ProductionIOAdapterContract",
    "ProductionIOImplementationExecutionApprovalContract",
    "ProductionIOImplementationExecutionApprovalGrantEvidenceContract",
    "ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract",
    "ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract",
    "ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract",
    "ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionReceiptContract",
    "ProductionIOImplementationPlanContract",
    "describe_production_io_adapter_contract",
    "describe_production_io_implementation_execution_approval_contract",
    "describe_production_io_implementation_execution_approval_grant_evidence_contract",
    "describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract",
    "describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract",
    "describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract",
    "describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract",
    "describe_production_io_implementation_plan_contract",
]
