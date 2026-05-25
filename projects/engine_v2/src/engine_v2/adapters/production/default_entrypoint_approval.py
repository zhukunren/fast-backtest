"""Default entrypoint cutover approval evidence for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass


DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_SURFACE = (
    "default_entrypoint_cutover_approval_evidence"
)
DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_STATUS = "submitted"
DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_ENTRYPOINT = (
    "engine_v2.adapters.production.default_entrypoint_approval."
    "describe_default_entrypoint_cutover_approval_evidence"
)
DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_DECISION = "default_switch_patch_applied"


@dataclass(frozen=True, slots=True)
class DefaultEntrypointCutoverApprovalEvidence:
    """Machine-readable evidence for deciding the root default-engine cutover."""

    surface: str = DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_SURFACE
    status: str = DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_STATUS
    callable_entrypoint: str = DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_ENTRYPOINT
    approval_scope: str = "default_entrypoint_cutover"
    approval_reference: str = "operator_dialog_2026-05-19"
    decision: str = DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_DECISION
    current_root_default: str = "run.engine=v2"
    target_root_default: str = "run.engine=v2"
    default_switch_applied: bool = True
    cutover_patch_required: bool = False
    target_files: tuple[str, ...] = (
        "config/config.ini",
        "config/sections_runtime.py",
        "README.md",
        "tests/test_config_sections.py",
    )
    prerequisite_gates: tuple[str, ...] = (
        "root_session_selector_v1_default_v2_opt_in_smoke_passed",
        "root_engine_v2_session_runner_runtime_smoke_passed",
        "ai_executor_v2_runtime_smoke_passed",
        "strategy_validation_v2_runtime_smoke_passed",
        "web_execution_v2_runtime_smoke_passed",
        "web_read_model_v2_artifact_smoke_passed",
        "rollback_to_v1_same_entrypoint_smoke_passed",
        "rollout_observability_snapshot_verified",
        "offline_smoke_passed",
    )
    evidence_artifacts: tuple[str, ...] = (
        "projects/engine_v2/docs/ENGINE_V2_MAIN_PROJECT_CONSUMER_CUTOVER_PLAN_2026-05-18.md",
        "projects/engine_v2/tests/test_main_project_consumer_cutover.py",
        "tests/test_engine_v2_session_runner.py",
        "tests/test_backtest_executor_diagnostics.py",
        "tests/test_strategy_validation_service.py",
        "tests/test_web_execution.py",
    )
    rollback_policy: str = "set RUN_ENGINE=v1 or restore run.engine=v1 default"
    non_goals: tuple[str, ...] = (
        "do_not_delete_v1_engine",
        "do_not_edit_main_py_or_app_init_for_cutover",
        "do_not_add_ai_web_or_validation_v2_runtime_forks",
    )
    next_required_actions: tuple[str, ...] = (
        "run_default_entrypoint_v2_smoke",
        "run_rollback_to_v1_default_smoke",
        "update_default_engine_contract_tests",
        "update_user_facing_default_engine_documentation",
    )

    def to_manifest(self) -> dict[str, object]:
        return {
            "surface": self.surface,
            "status": self.status,
            "callable_entrypoint": self.callable_entrypoint,
            "approval_scope": self.approval_scope,
            "approval_reference": self.approval_reference,
            "decision": self.decision,
            "current_root_default": self.current_root_default,
            "target_root_default": self.target_root_default,
            "default_switch_applied": self.default_switch_applied,
            "cutover_patch_required": self.cutover_patch_required,
            "target_files": sorted(self.target_files, key=str.casefold),
            "prerequisite_gates": list(self.prerequisite_gates),
            "evidence_artifacts": sorted(self.evidence_artifacts, key=str.casefold),
            "rollback_policy": self.rollback_policy,
            "non_goals": list(self.non_goals),
            "next_required_actions": list(self.next_required_actions),
        }


def describe_default_entrypoint_cutover_approval_evidence() -> (
    DefaultEntrypointCutoverApprovalEvidence
):
    """Return the submitted evidence snapshot for the root default cutover decision."""

    return DefaultEntrypointCutoverApprovalEvidence()


__all__ = [
    "DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_DECISION",
    "DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_ENTRYPOINT",
    "DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_STATUS",
    "DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_SURFACE",
    "DefaultEntrypointCutoverApprovalEvidence",
    "describe_default_entrypoint_cutover_approval_evidence",
]
