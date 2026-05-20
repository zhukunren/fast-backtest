"""Interleaved runner default-switch approval evidence for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass

from engine_v2.adapters.production.runtime import (
    PRODUCTION_RUNNER_MODE_BATCH,
    PRODUCTION_RUNNER_MODE_INTERLEAVED,
    describe_runner_mode_decision,
)


INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_SURFACE = (
    "interleaved_default_switch_approval_evidence"
)
INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_STATUS = "approved_applied"
INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_ENTRYPOINT = (
    "engine_v2.adapters.production.interleaved_default_switch_approval."
    "describe_interleaved_default_switch_approval_evidence"
)
INTERLEAVED_DEFAULT_SWITCH_DECISION = "approved"


@dataclass(frozen=True, slots=True)
class InterleavedDefaultSwitchApprovalEvidence:
    """Machine-readable evidence for deciding the V2 runner default switch."""

    surface: str = INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_SURFACE
    status: str = INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_STATUS
    callable_entrypoint: str = INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_ENTRYPOINT
    approval_scope: str = "v2_runner_mode_default_switch"
    approval_reference: str = "operator_dialog_2026-05-20"
    approval_status: str = INTERLEAVED_DEFAULT_SWITCH_DECISION
    current_default_runner_mode: str = PRODUCTION_RUNNER_MODE_INTERLEAVED
    target_default_runner_mode: str = PRODUCTION_RUNNER_MODE_INTERLEAVED
    default_switch_applied: bool = True
    target_config_key: str = "run.v2_runner_mode"
    target_env_override: str = "RUN_V2_RUNNER_MODE"
    target_files: tuple[str, ...] = (
        "config/config.ini",
        "config/sections_runtime.py",
        "tests/test_config_sections.py",
        "projects/engine_v2/docs/ENGINE_V2_MAIN_PROJECT_CONSUMER_CUTOVER_PLAN_2026-05-18.md",
    )
    prerequisite_gates: tuple[str, ...] = (
        "interleaved_prefix_evaluation_performance_optimized",
        "interleaved_202503_202508_real_window_probe_completed",
        "root_calendar_price_read_end_extends_for_next_open_and_settlement",
        "interleaved_default_candidate_gate_passed",
        "runner_mode_product_decision_contract_passed",
        "root_ai_validation_web_interleaved_smoke_passed",
        "interleaved_202508_default_switch_probe_completed",
    )
    required_acceptance_statements: tuple[str, ...] = (
        "accept_daily_ledger_state_sizing_as_v2_canonical_runner_semantics",
        "accept_expected_order_differences_from_batch_when_prior_ledger_state_changes_sizing",
        "keep_batch_rollback_via_RUN_V2_RUNNER_MODE_or_config",
        "do_not_require_batch_interleaved_order_parity_for_known_ledger_state_sizing_cases",
    )
    validation_commands: tuple[str, ...] = (
        "python -m pytest projects/engine_v2/tests/test_production_runtime.py "
        "projects/engine_v2/tests/test_production_request_builder.py -q -p no:cacheprovider",
        "python -m pytest tests/test_v2_request_mapper.py::test_build_v2_runtime_request_from_offline_fixture "
        "tests/test_v2_request_mapper.py::test_run_v2_session_offline_smoke_returns_root_portfolio_result "
        "tests/test_v2_request_mapper.py::test_run_backtest_session_v2_batch_rollback_offline_smoke "
        "tests/test_config_sections.py::test_build_run_supports_v2_runner_mode_env_override -q -p no:cacheprovider",
    )
    blocked_actions: tuple[str, ...] = (
        "do_not_remove_batch_runner_mode",
        "do_not_treat_interleaved_batch_order_differences_as_unexpected_drift_without_classification",
    )
    rollback_policy: str = "set RUN_V2_RUNNER_MODE=batch or restore run.v2_runner_mode=batch"
    next_required_actions: tuple[str, ...] = (
        "monitor_default_interleaved_runs",
        "use_RUN_V2_RUNNER_MODE_batch_for_rollback_if_needed",
        "classify_any_batch_interleaved_order_differences_before_treating_as_regression",
    )

    def to_manifest(self) -> dict[str, object]:
        current_decision = describe_runner_mode_decision(self.current_default_runner_mode)
        target_decision = describe_runner_mode_decision(self.target_default_runner_mode)
        return {
            "surface": self.surface,
            "status": self.status,
            "callable_entrypoint": self.callable_entrypoint,
            "approval_scope": self.approval_scope,
            "approval_reference": self.approval_reference,
            "approval_status": self.approval_status,
            "current_default_runner_mode": self.current_default_runner_mode,
            "target_default_runner_mode": self.target_default_runner_mode,
            "default_switch_applied": self.default_switch_applied,
            "target_config_key": self.target_config_key,
            "target_env_override": self.target_env_override,
            "current_runner_mode_decision": dict(current_decision),
            "target_runner_mode_decision": dict(target_decision),
            "target_files": sorted(self.target_files, key=str.casefold),
            "prerequisite_gates": list(self.prerequisite_gates),
            "required_acceptance_statements": list(self.required_acceptance_statements),
            "validation_commands": list(self.validation_commands),
            "blocked_actions": list(self.blocked_actions),
            "rollback_policy": self.rollback_policy,
            "next_required_actions": list(self.next_required_actions),
        }


def describe_interleaved_default_switch_approval_evidence() -> (
    InterleavedDefaultSwitchApprovalEvidence
):
    """Return the approved evidence snapshot for the interleaved default switch."""

    return InterleavedDefaultSwitchApprovalEvidence()


__all__ = [
    "INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_ENTRYPOINT",
    "INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_STATUS",
    "INTERLEAVED_DEFAULT_SWITCH_APPROVAL_EVIDENCE_SURFACE",
    "INTERLEAVED_DEFAULT_SWITCH_DECISION",
    "InterleavedDefaultSwitchApprovalEvidence",
    "describe_interleaved_default_switch_approval_evidence",
]
