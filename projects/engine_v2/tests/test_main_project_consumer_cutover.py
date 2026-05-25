from __future__ import annotations

import importlib

import pytest

from engine_v2.adapters import (
    DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_DECISION,
    DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_ENTRYPOINT,
    DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_STATUS,
    DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_SURFACE,
    MAIN_PROJECT_CONSUMER_CUTOVER_ENTRYPOINT,
    MAIN_PROJECT_CONSUMER_CUTOVER_STATUS,
    MAIN_PROJECT_CONSUMER_CUTOVER_SURFACE,
    MAIN_PROJECT_ROOT_ENTRYPOINT,
    MAIN_PROJECT_RUNTIME_CHAIN_TARGET,
    PRODUCTION_RUNTIME_ENTRYPOINT,
    describe_default_entrypoint_cutover_approval_evidence,
    describe_main_project_consumer_cutover,
    describe_production_rollout_implementation,
)


pytestmark = pytest.mark.unit


def test_main_project_consumer_cutover_manifest_freezes_root_consumer_order() -> None:
    manifest = describe_main_project_consumer_cutover().to_manifest()

    assert manifest["surface"] == MAIN_PROJECT_CONSUMER_CUTOVER_SURFACE
    assert manifest["status"] == MAIN_PROJECT_CONSUMER_CUTOVER_STATUS
    assert manifest["callable_entrypoint"] == MAIN_PROJECT_CONSUMER_CUTOVER_ENTRYPOINT
    assert manifest["root_entrypoint"] == MAIN_PROJECT_ROOT_ENTRYPOINT
    assert manifest["central_runtime_target"] == MAIN_PROJECT_RUNTIME_CHAIN_TARGET
    assert manifest["production_runtime_entrypoint"] == PRODUCTION_RUNTIME_ENTRYPOINT
    assert manifest["first_patch_boundary"] == "session_engine_selector"
    assert manifest["first_patch_policy"] == "v1_default_v2_native_runner_landed"
    assert manifest["default_cutover_policy"] == (
        "default_engine_config_switched_to_v2_with_v1_rollback"
    )

    ordered_surfaces = [step["consumer_surface"] for step in manifest["ordered_steps"]]
    assert ordered_surfaces == [
        "main_project_session_engine_selector",
        "multi_start_diagnostics",
        "ai_strategy_backtest_executor",
        "strategy_validation_service",
        "web_execution",
        "web_read_model",
        "root_default_entrypoint_cutover",
    ]
    assert manifest["ordered_steps"][0]["status"] == "landed_v2_runtime_smoke_and_rollback_passed"
    assert manifest["ordered_steps"][0]["switch_mode"] == "v1_default_v2_opt_in"
    assert manifest["ordered_steps"][1]["status"] == "landed_selector_inheritance_smoke_passed"
    assert manifest["ordered_steps"][2]["status"] == "v2_runtime_smoke_passed"
    assert manifest["ordered_steps"][5]["status"] == "v2_artifact_contract_smoke_passed"
    assert manifest["ordered_steps"][5]["switch_mode"] == (
        "consume_existing_web_artifact_contract_without_v2_reader_fork"
    )
    assert manifest["ordered_steps"][-1]["status"] == (
        "default_switch_patch_applied"
    )
    assert manifest["ordered_steps"][-1]["target_files"] == [
        "config/config.ini",
        "config/sections_runtime.py",
        "README.md",
        "tests/test_config_sections.py",
    ]
    assert manifest["ordered_steps"][-1]["switch_mode"] == (
        "config_default_v2_with_explicit_v1_rollback"
    )
    assert "app/backtest_session_service.py" in manifest["root_patch_required_before_invocation"]
    assert "engine_v2_session_runner_lands_in_root_project" not in manifest["blocked_default_cutover_until"]
    assert "ai_executor_optional_switch_smoke_passes" not in manifest["blocked_default_cutover_until"]
    assert "strategy_validation_v2_opt_in_smoke_passes" not in manifest["blocked_default_cutover_until"]
    assert "web_execution_v2_runtime_smoke_passes" not in manifest["blocked_default_cutover_until"]
    assert "rollback_to_v1_verified" not in manifest["blocked_default_cutover_until"]
    assert "web_read_model_v2_artifact_smoke_passes" not in manifest["blocked_default_cutover_until"]
    assert "default_entrypoint_cutover_approval_evidence_submitted" not in (
        manifest["blocked_default_cutover_until"]
    )
    assert manifest["pending_default_cutover_actions"] == [
        "run_default_entrypoint_v2_smoke",
        "run_rollback_to_v1_default_smoke",
        "update_default_engine_contract_tests",
        "update_user_facing_default_engine_documentation",
    ]
    evidence = manifest["default_entrypoint_cutover_approval_evidence"]
    assert evidence["surface"] == DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_SURFACE
    assert evidence["status"] == DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_STATUS
    assert evidence["callable_entrypoint"] == DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_ENTRYPOINT
    assert evidence["decision"] == DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_DECISION
    assert evidence["current_root_default"] == "run.engine=v2"
    assert evidence["target_root_default"] == "run.engine=v2"
    assert evidence["default_switch_applied"] is True
    assert evidence["cutover_patch_required"] is False
    assert "do_not_edit_main_py_or_app_init_for_cutover" in evidence["non_goals"]


def test_main_project_consumer_cutover_inventory_uses_central_session_selector() -> None:
    manifest = describe_main_project_consumer_cutover().to_manifest()
    inventory = {
        item["consumer_surface"]: item
        for item in manifest["inventory"]
    }

    assert inventory["main_project_default_cli"]["current_entrypoint"] == "main.py -> app.run_application"
    assert inventory["main_project_default_cli"]["target_v2_path"] == PRODUCTION_RUNTIME_ENTRYPOINT
    assert inventory["ai_strategy_backtest_executor"]["target_v2_path"] == (
        "same_session_selector_as_main_project_default_cli"
    )
    assert inventory["ai_strategy_backtest_executor"]["integration_policy"] == (
        "inherit_session_selector_do_not_create_ai_specific_runtime_fork"
    )
    assert inventory["web_execution"]["target_v2_path"] == (
        "same_session_selector_as_main_project_default_cli"
    )
    assert inventory["multi_start_diagnostics"]["integration_policy"] == (
        "inherit_session_selector_and_disable_nested_diagnostics"
    )
    assert inventory["web_read_model"]["integration_policy"] == (
        "consume_artifacts_after_runtime_switch_not_before"
    )


def test_main_project_consumer_cutover_public_entrypoint_resolves() -> None:
    module_name, _, attribute_name = MAIN_PROJECT_CONSUMER_CUTOVER_ENTRYPOINT.rpartition(".")
    module = importlib.import_module(module_name)

    assert getattr(module, attribute_name) is describe_main_project_consumer_cutover
    assert describe_main_project_consumer_cutover().callable_entrypoint == (
        MAIN_PROJECT_CONSUMER_CUTOVER_ENTRYPOINT
    )


def test_default_entrypoint_cutover_approval_evidence_public_entrypoint_resolves() -> None:
    module_name, _, attribute_name = (
        DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_ENTRYPOINT.rpartition(".")
    )
    module = importlib.import_module(module_name)

    evidence = describe_default_entrypoint_cutover_approval_evidence()

    assert getattr(module, attribute_name) is describe_default_entrypoint_cutover_approval_evidence
    assert evidence.surface == DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_SURFACE
    assert evidence.status == DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_EVIDENCE_STATUS
    assert evidence.decision == DEFAULT_ENTRYPOINT_CUTOVER_APPROVAL_DECISION
    assert evidence.default_switch_applied is True
    assert evidence.cutover_patch_required is False


def test_rollout_manifest_reports_root_consumer_not_yet_applied() -> None:
    manifest = describe_production_rollout_implementation().to_manifest()

    assert manifest["rollout_gate"] == "ready"
    assert manifest["main_project_consumer_cutover_status"] == (
        "root_default_entrypoint_cutover_applied"
    )
    cutover = manifest["main_project_consumer_cutover"]
    assert cutover["first_patch_boundary"] == "session_engine_selector"
    assert cutover["ordered_steps"][0]["target_entrypoint"] == MAIN_PROJECT_RUNTIME_CHAIN_TARGET
    assert cutover["ordered_steps"][-1]["consumer_surface"] == "root_default_entrypoint_cutover"
    evidence = cutover["default_entrypoint_cutover_approval_evidence"]
    assert evidence["status"] == "submitted"
    assert evidence["default_switch_applied"] is True
