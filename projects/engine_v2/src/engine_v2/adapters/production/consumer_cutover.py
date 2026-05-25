"""Main-project consumer cutover contract for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass

from engine_v2.adapters.production.default_entrypoint_approval import (
    DefaultEntrypointCutoverApprovalEvidence,
    describe_default_entrypoint_cutover_approval_evidence,
)


MAIN_PROJECT_CONSUMER_CUTOVER_SURFACE = "main_project_consumer_cutover"
MAIN_PROJECT_CONSUMER_CUTOVER_STATUS = "root_default_entrypoint_cutover_applied"
MAIN_PROJECT_CONSUMER_CUTOVER_ENTRYPOINT = (
    "engine_v2.adapters.production.consumer_cutover.describe_main_project_consumer_cutover"
)
MAIN_PROJECT_ROOT_ENTRYPOINT = "main.py -> app.run_application"
MAIN_PROJECT_RUNTIME_CHAIN_TARGET = "app.backtest_session_service.run_backtest_session"
MAIN_PROJECT_EXECUTION_TARGET = "app.backtest_session_service._run_backtest_execution"
PRODUCTION_RUNTIME_ENTRYPOINT = "engine_v2.adapters.production.runtime.run_production_runtime"


@dataclass(frozen=True, slots=True)
class MainProjectConsumerInventoryItem:
    """Discovered root-project consumer that can reach the backtest runtime."""

    consumer_surface: str
    current_entrypoint: str
    current_engine_path: str
    target_v2_path: str
    integration_policy: str
    owner: str

    def to_manifest(self) -> dict[str, str]:
        return {
            "consumer_surface": self.consumer_surface,
            "current_entrypoint": self.current_entrypoint,
            "current_engine_path": self.current_engine_path,
            "target_v2_path": self.target_v2_path,
            "integration_policy": self.integration_policy,
            "owner": self.owner,
        }


@dataclass(frozen=True, slots=True)
class MainProjectConsumerCutoverStep:
    """Ordered cutover step for one root-project consumer surface."""

    order: int
    consumer_surface: str
    status: str
    target_files: tuple[str, ...]
    target_entrypoint: str
    v2_entrypoint: str
    switch_mode: str
    rollback_policy: str
    validation_gates: tuple[str, ...]

    def to_manifest(self) -> dict[str, object]:
        return {
            "order": self.order,
            "consumer_surface": self.consumer_surface,
            "status": self.status,
            "target_files": sorted(self.target_files, key=str.casefold),
            "target_entrypoint": self.target_entrypoint,
            "v2_entrypoint": self.v2_entrypoint,
            "switch_mode": self.switch_mode,
            "rollback_policy": self.rollback_policy,
            "validation_gates": list(self.validation_gates),
        }


@dataclass(frozen=True, slots=True)
class MainProjectConsumerCutoverPlan:
    """Machine-readable handoff plan for moving root-project consumers to V2."""

    surface: str = MAIN_PROJECT_CONSUMER_CUTOVER_SURFACE
    status: str = MAIN_PROJECT_CONSUMER_CUTOVER_STATUS
    callable_entrypoint: str = MAIN_PROJECT_CONSUMER_CUTOVER_ENTRYPOINT
    root_entrypoint: str = MAIN_PROJECT_ROOT_ENTRYPOINT
    central_runtime_target: str = MAIN_PROJECT_RUNTIME_CHAIN_TARGET
    central_execution_target: str = MAIN_PROJECT_EXECUTION_TARGET
    production_runtime_entrypoint: str = PRODUCTION_RUNTIME_ENTRYPOINT
    first_patch_boundary: str = "session_engine_selector"
    first_patch_policy: str = "v1_default_v2_native_runner_landed"
    default_cutover_policy: str = "default_engine_config_switched_to_v2_with_v1_rollback"
    inventory: tuple[MainProjectConsumerInventoryItem, ...] = ()
    ordered_steps: tuple[MainProjectConsumerCutoverStep, ...] = ()
    root_patch_required_before_invocation: tuple[str, ...] = (
        "app/backtest_session_service.py",
        "config/models.py",
        "config/sections_runtime.py",
        "config/config.ini",
    )
    blocked_default_cutover_until: tuple[str, ...] = ()
    pending_default_cutover_actions: tuple[str, ...] = (
        "run_default_entrypoint_v2_smoke",
        "run_rollback_to_v1_default_smoke",
        "update_default_engine_contract_tests",
        "update_user_facing_default_engine_documentation",
    )
    default_entrypoint_cutover_approval_evidence: (
        DefaultEntrypointCutoverApprovalEvidence | None
    ) = None

    def to_manifest(self) -> dict[str, object]:
        steps = sorted(self.ordered_steps, key=lambda step: step.order)
        return {
            "surface": self.surface,
            "status": self.status,
            "callable_entrypoint": self.callable_entrypoint,
            "root_entrypoint": self.root_entrypoint,
            "central_runtime_target": self.central_runtime_target,
            "central_execution_target": self.central_execution_target,
            "production_runtime_entrypoint": self.production_runtime_entrypoint,
            "first_patch_boundary": self.first_patch_boundary,
            "first_patch_policy": self.first_patch_policy,
            "default_cutover_policy": self.default_cutover_policy,
            "inventory": [item.to_manifest() for item in self.inventory],
            "ordered_steps": [step.to_manifest() for step in steps],
            "root_patch_required_before_invocation": sorted(
                self.root_patch_required_before_invocation,
                key=str.casefold,
            ),
            "blocked_default_cutover_until": list(self.blocked_default_cutover_until),
            "pending_default_cutover_actions": list(self.pending_default_cutover_actions),
            "default_entrypoint_cutover_approval_evidence": (
                self.default_entrypoint_cutover_approval_evidence.to_manifest()
                if self.default_entrypoint_cutover_approval_evidence is not None
                else None
            ),
        }


def describe_main_project_consumer_cutover() -> MainProjectConsumerCutoverPlan:
    """Return the current clean cutover path for root-project V2 consumers."""

    return MainProjectConsumerCutoverPlan(
        inventory=_build_consumer_inventory(),
        ordered_steps=_build_ordered_steps(),
        default_entrypoint_cutover_approval_evidence=(
            describe_default_entrypoint_cutover_approval_evidence()
        ),
    )


def _build_consumer_inventory() -> tuple[MainProjectConsumerInventoryItem, ...]:
    return (
        MainProjectConsumerInventoryItem(
            consumer_surface="main_project_default_cli",
            current_entrypoint=MAIN_PROJECT_ROOT_ENTRYPOINT,
            current_engine_path="app.backtest_session_service -> backtest.portfolio_runner.run_portfolio_backtest_result",
            target_v2_path=PRODUCTION_RUNTIME_ENTRYPOINT,
            integration_policy="central_session_selector_no_per_consumer_fork",
            owner="main_project_runtime_chain",
        ),
        MainProjectConsumerInventoryItem(
            consumer_surface="ai_strategy_backtest_executor",
            current_entrypoint="ai.backtest_executor.BacktestExecutor.run",
            current_engine_path="app.backtest_session_service.run_backtest_session_with_overrides",
            target_v2_path="same_session_selector_as_main_project_default_cli",
            integration_policy="inherit_session_selector_do_not_create_ai_specific_runtime_fork",
            owner="ai_runtime_consumer",
        ),
        MainProjectConsumerInventoryItem(
            consumer_surface="strategy_validation_service",
            current_entrypoint="app.strategy_validation_service.StrategyValidationService",
            current_engine_path="app.backtest_session_service.run_backtest_session",
            target_v2_path="same_session_selector_as_main_project_default_cli",
            integration_policy="inherit_session_selector_for_validation_parity",
            owner="validation_consumer",
        ),
        MainProjectConsumerInventoryItem(
            consumer_surface="web_execution",
            current_entrypoint="web.execution.execute_web_backtest",
            current_engine_path="app.backtest_session_service.run_backtest_session_with_overrides",
            target_v2_path="same_session_selector_as_main_project_default_cli",
            integration_policy="inherit_session_selector_for_web_execution",
            owner="web_runtime_consumer",
        ),
        MainProjectConsumerInventoryItem(
            consumer_surface="web_read_model",
            current_entrypoint="web.data_reader",
            current_engine_path="reads completed run artifacts",
            target_v2_path="v2_output_artifact_contract_after_cli_optional_switch",
            integration_policy="consume_artifacts_after_runtime_switch_not_before",
            owner="web_runtime_consumer",
        ),
        MainProjectConsumerInventoryItem(
            consumer_surface="multi_start_diagnostics",
            current_entrypoint="app.diagnostics.multi_start.run_multi_start_window_metrics",
            current_engine_path="app.backtest_session_service.run_backtest_session_with_overrides",
            target_v2_path="same_session_selector_as_main_project_default_cli",
            integration_policy="inherit_session_selector_and_disable_nested_diagnostics",
            owner="diagnostics_consumer",
        ),
    )


def _build_ordered_steps() -> tuple[MainProjectConsumerCutoverStep, ...]:
    return (
        MainProjectConsumerCutoverStep(
            order=1,
            consumer_surface="main_project_session_engine_selector",
            status="landed_v2_runtime_smoke_and_rollback_passed",
            target_files=(
                "app/engine_v2_session_runner.py",
                "app/session_engine_selector.py",
                "app/backtest_session_service.py",
                "config/models.py",
                "config/sections_runtime.py",
                "config/config.ini",
            ),
            target_entrypoint=MAIN_PROJECT_RUNTIME_CHAIN_TARGET,
            v2_entrypoint=PRODUCTION_RUNTIME_ENTRYPOINT,
            switch_mode="v1_default_v2_opt_in",
            rollback_policy="set run.engine back to v1 without changing callers",
            validation_gates=(
                "python tests/test_offline_smoke.py",
                "main_project_cli_v1_default_smoke",
                "main_project_cli_v2_native_session_smoke_passed",
                "tests/test_engine_v2_session_runner.py::test_run_backtest_session_v2_returns_native_engine_v2_result",
            ),
        ),
        MainProjectConsumerCutoverStep(
            order=2,
            consumer_surface="multi_start_diagnostics",
            status="landed_selector_inheritance_smoke_passed",
            target_files=(
                "app/diagnostics/multi_start.py",
                "app/diagnostics_service.py",
            ),
            target_entrypoint="app.diagnostics.multi_start.run_multi_start_window_metrics",
            v2_entrypoint="same_session_selector_as_main_project_default_cli",
            switch_mode="inherits_session_engine_selector",
            rollback_policy="session selector rollback covers diagnostics window reruns",
            validation_gates=(
                "tests/test_application_diagnostics.py::test_multi_start_rerun_cfg_preserves_engine_and_disables_nested_diagnostics",
                "tests/test_application_diagnostics.py::test_run_multi_start_window_metrics_uses_session_runner_and_selector_config",
                "tests/test_application_diagnostics.py::test_run_multi_start_window_metrics_surfaces_session_failure_reason",
            ),
        ),
        MainProjectConsumerCutoverStep(
            order=3,
            consumer_surface="ai_strategy_backtest_executor",
            status="v2_runtime_smoke_passed",
            target_files=("ai/backtest_executor.py",),
            target_entrypoint="ai.backtest_executor.BacktestExecutor.run",
            v2_entrypoint="same_session_selector_as_main_project_default_cli",
            switch_mode="inherits_session_engine_selector",
            rollback_policy="session selector rollback covers AI path",
            validation_gates=(
                "ai_executor_v1_default_smoke",
                "tests/test_backtest_executor_diagnostics.py::test_backtest_executor_v2_opt_in_reaches_shared_session_selector",
                "tests/test_backtest_executor_diagnostics.py::test_backtest_executor_v2_runtime_smoke_uses_offline_fixture",
            ),
        ),
        MainProjectConsumerCutoverStep(
            order=4,
            consumer_surface="strategy_validation_service",
            status="v2_runtime_smoke_passed",
            target_files=("app/strategy_validation_service.py",),
            target_entrypoint="app.strategy_validation_service.StrategyValidationService",
            v2_entrypoint="same_session_selector_as_main_project_default_cli",
            switch_mode="inherits_session_engine_selector",
            rollback_policy="session selector rollback covers validation path",
            validation_gates=(
                "tests/test_strategy_validation_service.py::test_run_validation_case_v2_opt_in_reaches_shared_session_selector",
                "tests/test_strategy_validation_service.py::test_strategy_validation_service_v2_runtime_smoke_uses_offline_fixture",
            ),
        ),
        MainProjectConsumerCutoverStep(
            order=5,
            consumer_surface="web_execution",
            status="v2_runtime_smoke_passed",
            target_files=("web/execution.py",),
            target_entrypoint="web.execution.execute_web_backtest",
            v2_entrypoint="same_session_selector_as_main_project_default_cli",
            switch_mode="inherits_session_engine_selector",
            rollback_policy="session selector rollback covers web execution path",
            validation_gates=(
                "tests/test_web_execution.py::test_execute_web_backtest_v2_opt_in_reaches_shared_session_selector",
                "tests/test_web_execution.py::test_execute_web_backtest_v2_runtime_smoke_uses_offline_fixture",
            ),
        ),
        MainProjectConsumerCutoverStep(
            order=6,
            consumer_surface="web_read_model",
            status="v2_artifact_contract_smoke_passed",
            target_files=(
                "app/engine_v2_session_runner.py",
                "tests/test_web_execution.py",
                "web/data_reader.py",
                "web/exporter.py",
            ),
            target_entrypoint="web.data_reader",
            v2_entrypoint="v2_output_artifact_contract",
            switch_mode="consume_existing_web_artifact_contract_without_v2_reader_fork",
            rollback_policy="session selector rollback keeps V1 artifacts readable with same read model",
            validation_gates=(
                "tests/test_web_execution.py::test_execute_web_backtest_v2_runtime_exports_readable_web_artifacts",
            ),
        ),
        MainProjectConsumerCutoverStep(
            order=7,
            consumer_surface="root_default_entrypoint_cutover",
            status="default_switch_patch_applied",
            target_files=(
                "README.md",
                "config/config.ini",
                "config/sections_runtime.py",
                "tests/test_config_sections.py",
            ),
            target_entrypoint=MAIN_PROJECT_ROOT_ENTRYPOINT,
            v2_entrypoint=PRODUCTION_RUNTIME_ENTRYPOINT,
            switch_mode="config_default_v2_with_explicit_v1_rollback",
            rollback_policy="set RUN_ENGINE=v1 or restore run.engine=v1 default",
            validation_gates=(
                "default_entrypoint_v2_smoke",
                "rollback_to_v1_smoke",
                "rollout_observability_snapshot_verified",
            ),
        ),
    )


__all__ = [
    "MAIN_PROJECT_CONSUMER_CUTOVER_ENTRYPOINT",
    "MAIN_PROJECT_CONSUMER_CUTOVER_STATUS",
    "MAIN_PROJECT_CONSUMER_CUTOVER_SURFACE",
    "MAIN_PROJECT_EXECUTION_TARGET",
    "MAIN_PROJECT_ROOT_ENTRYPOINT",
    "MAIN_PROJECT_RUNTIME_CHAIN_TARGET",
    "PRODUCTION_RUNTIME_ENTRYPOINT",
    "MainProjectConsumerCutoverPlan",
    "MainProjectConsumerCutoverStep",
    "MainProjectConsumerInventoryItem",
    "describe_main_project_consumer_cutover",
]
