"""Standalone default entrypoint approval evidence for Engine V2."""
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
    """Machine-readable evidence for the standalone Engine V2 default entrypoint."""

    surface: str = DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_SURFACE
    status: str = DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_STATUS
    callable_entrypoint: str = DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_ENTRYPOINT
    approval_scope: str = "standalone_default_entrypoint"
    approval_reference: str = "operator_dialog_2026-05-19"
    decision: str = DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_DECISION
    current_root_default: str = "engine_v2"
    target_root_default: str = "engine_v2"
    default_switch_applied: bool = True
    cutover_patch_required: bool = False
    target_files: tuple[str, ...] = (
        "projects/engine_v2/src/engine_v2/adapters/production/app.py",
        "projects/engine_v2/src/engine_v2/adapters/production/runtime.py",
        "projects/engine_v2/tests/test_production_runtime.py",
    )
    prerequisite_gates: tuple[str, ...] = (
        "engine_v2_production_runtime_smoke_passed",
        "engine_v2_default_entrypoint_smoke_passed",
        "engine_v2_web_entrypoint_smoke_passed",
        "rollout_observability_snapshot_verified",
    )
    evidence_artifacts: tuple[str, ...] = (
        "projects/engine_v2/tests/test_production_runtime.py",
        "projects/engine_v2/tests/test_gate_production_evidence.py",
    )
    rollback_policy: str = "disable standalone default entrypoint invocation"
    non_goals: tuple[str, ...] = (
        "do_not_modify_main_project_entrypoints",
        "do_not_add_main_project_runtime_imports",
    )
    next_required_actions: tuple[str, ...] = (
        "run_engine_v2_production_runtime_smoke",
        "update_engine_v2_standalone_documentation",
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
    """Return the submitted evidence snapshot for the standalone default entrypoint."""

    return DefaultEntrypointCutoverApprovalEvidence()


__all__ = [
    "DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_DECISION",
    "DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_ENTRYPOINT",
    "DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_STATUS",
    "DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_SURFACE",
    "DefaultEntrypointCutoverApprovalEvidence",
    "describe_default_entrypoint_cutover_approval_evidence",
]
