from __future__ import annotations

import json

import pytest

from engine_v2.adapters.cli import list_shadow_case_ids, run_shadow_suite


pytestmark = pytest.mark.unit


PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt"
)

PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_NEXT_DECISION = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_review"
)


def test_shadow_suite_manifest_summarizes_coverage_contract(tmp_path) -> None:
    artifacts = run_shadow_suite(
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest_path = tmp_path / "shadow_suite_manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert artifacts.case_ids == list_shadow_case_ids()
    assert manifest["selected_case_ids"] == list(list_shadow_case_ids())
    assert manifest["summary"]["case_count"] == 117
    assert manifest["summary"]["case_status_counts"] == {
        "expected_parity_verified": 52,
        "intentional_divergence_verified": 65,
    }
    assert manifest["summary"]["comparison_status_counts"] == {
        "verified": 117,
    }
    assert manifest["summary"]["comparison_type_counts"] == {
        "expected_parity": 52,
        "intentional_divergence": 65,
    }
    assert manifest["summary"]["intentional_divergence_status_counts"] == {
        "not_applicable": 52,
        "verified": 65,
    }
    assert manifest["summary"]["intentional_divergence_reason_counts"] == {
        "ask_spread_cash_limit": 3,
        "bid_ask_round_trip_spread": 3,
        "day_buy_limit_not_marketable": 2,
        "day_sell_limit_not_marketable": 3,
        "fok_insufficient_depth": 3,
        "ioc_buy_limit_not_marketable": 3,
        "ioc_sell_limit_not_marketable": 2,
        "later_bar_gtc_limit_cross": 3,
        "open_only_volume_cap": 2,
        "orderbook_depth_vwap": 3,
        "run_end_pending_proceeds_carry": 2,
        "same_day_multi_order_funding_chain": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "sell_bid_depth_vwap": 3,
        "sell_open_only_volume_cap": 2,
        "settlement_lag_two_day_carry": 2,
        "topn_same_day_multi_order_funding_chain": 3,
        "sell_zero_volume_rejection": 3,
        "zero_volume_rejection": 3,
    }
    assert manifest["summary"]["bridge_gap_reason_counts"] == {}
    assert manifest["summary"]["unexpected_diff_total"] == 0
    assert manifest["summary"]["unexpected_diff_case_count"] == 0
    assert manifest["gate_assessment"]["evaluation_scope"] == "full_suite_v2_shadow"
    assert manifest["gate_assessment"]["stage"] == "rollout_gate_ready"
    assert manifest["gate_assessment"]["replace_gate"]["status"] == "ready"
    assert manifest["gate_assessment"]["replace_gate"]["blocking_reasons"] == []
    assert manifest["gate_assessment"]["replace_gate"]["evidence"]["replace_gate_contract_case_count"] == 117
    assert [item["item_id"] for item in manifest["gate_assessment"]["replace_gate"]["readiness_items"]] == [
        "replace_gate_contract_closed",
    ]
    assert [item["status"] for item in manifest["gate_assessment"]["replace_gate"]["readiness_items"]] == [
        "ready",
    ]
    assert manifest["gate_assessment"]["adapter_gate"]["status"] == "ready"
    assert manifest["gate_assessment"]["adapter_gate"]["evidence"]["shadow_entry_boundary"] == (
        "repo_local_cli_and_python_adapter"
    )
    assert manifest["gate_assessment"]["adapter_gate"]["evidence"]["allowed_shadow_entry_surfaces"] == [
        "repo_local_cli_v2_shadow",
        "repo_local_python_shadow_adapter",
    ]
    assert manifest["gate_assessment"]["adapter_gate"]["evidence"]["runtime_entry_boundary"] == (
        "v2_internal_non_fixed_runtime_adapter"
    )
    assert manifest["gate_assessment"]["adapter_gate"]["evidence"]["allowed_runtime_entry_surfaces"] == [
        "v2_internal_non_fixed_runtime_adapter",
    ]
    assert (
        manifest["gate_assessment"]["adapter_gate"]["evidence"]["runtime_adapter_contract"]
        == "RuntimeAdapterRequest_to_RuntimeAdapterResult"
    )
    assert (
        manifest["gate_assessment"]["adapter_gate"]["evidence"]["ledger_cash_policy"]
        == "adapter_consumer_caveat_frozen"
    )
    assert manifest["gate_assessment"]["adapter_gate"]["blocking_reasons"] == []
    assert [item["item_id"] for item in manifest["gate_assessment"]["adapter_gate"]["readiness_items"]] == [
        "replace_gate_boundary_closed",
        "fixed_shadow_only_boundary_lifted",
        "non_fixed_runtime_surface_contract_frozen",
        "suite_wide_ledger_cash_policy_decided",
        "adapter_input_contract_frozen",
        "adapter_output_contract_frozen",
        "adapter_consumer_boundary_frozen",
        "adapter_invocation_ownership_frozen",
    ]
    assert [item["status"] for item in manifest["gate_assessment"]["adapter_gate"]["readiness_items"]] == [
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
    ]
    fixed_boundary_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][1]
    assert fixed_boundary_item["item_id"] == "fixed_shadow_only_boundary_lifted"
    assert fixed_boundary_item["evidence"] == {
        "boundary_contract_status": "non_fixed_runtime_surface_contract_frozen",
        "evaluation_scope": "full_suite_v2_shadow",
        "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
        "adapter_invocation_surface_status": "v2_internal_cli_and_python_adapter_frozen",
        "allowed_shadow_entry_surfaces": [
            "repo_local_cli_v2_shadow",
            "repo_local_python_shadow_adapter",
        ],
        "current_boundary_surface": "repo_local_fixed_shadow_suite_plus_v2_internal_runtime_adapter",
        "runtime_boundary_status": "v2_internal_non_fixed_runtime_adapter_frozen",
        "runtime_entry_boundary": "v2_internal_non_fixed_runtime_adapter",
        "runtime_adapter_contract": "RuntimeAdapterRequest_to_RuntimeAdapterResult",
        "runtime_adapter_entrypoint": "engine_v2.adapters.runtime.run_runtime_adapter",
        "runtime_adapter_request_object": "RuntimeAdapterRequest",
        "runtime_adapter_result_object": "RuntimeAdapterResult",
        "runtime_adapter_underlying_runner": "run_backtest_v2",
        "boundary_lift_target": "adapter_facing_runtime_boundary",
        "covered_surfaces": [
            "repo_local_fixed_shadow_suite",
            "repo_local_cli_v2_shadow",
            "repo_local_python_shadow_adapter",
            "v2_internal_non_fixed_runtime_adapter",
        ],
        "uncovered_surfaces": [
            "production_runtime_surface",
            "default_entrypoint_surface",
        ],
        "surface_lift_matrix": [
            {
                "surface": "repo_local_fixed_shadow_suite",
                "status": "covered",
                "contract": "replace_gate_contract",
                "case_count": 117,
            },
            {
                "surface": "repo_local_cli_v2_shadow",
                "status": "covered",
                "contract": "cli_shadow_adapter_contract",
                "case_count": 117,
            },
            {
                "surface": "repo_local_python_shadow_adapter",
                "status": "covered",
                "contract": "ShadowAdapterRequest_to_ShadowAdapterResult",
                "case_count": 117,
            },
            {
                "surface": "non_fixed_input_space",
                "status": "covered",
                "contract": "RuntimeAdapterRequest_to_RuntimeAdapterResult",
                "entrypoint": "engine_v2.adapters.runtime.run_runtime_adapter",
                "request_object": "RuntimeAdapterRequest",
                "result_object": "RuntimeAdapterResult",
            },
            {
                "surface": "production_runtime_surface",
                "status": "contract_frozen_rollout_blocked",
                "contract": "production_runtime_surface_contract",
                "maturity": "production_runtime_surface_contract_frozen_rollout_closed",
                "callable_entrypoint": "not_open",
            },
            {
                "surface": "default_entrypoint_surface",
                "status": "blocked",
                "required_contract": "default_entrypoint_cutover_decision",
            },
        ],
        "required_next_surface": (
            PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
        ),
        "lift_decision_status": "non_fixed_runtime_surface_lifted",
        "full_suite_selector": "all",
        "replace_gate_selector": "replace_gate_contract",
        "runtime_contract_selector": "runtime_contract",
        "fixed_case_count": 117,
        "replace_gate_contract_case_count": 117,
        "runtime_contract_case_count": 111,
        "baseline_parity_floor_case_count": 6,
        "expected_parity_case_count": 52,
        "intentional_divergence_case_count": 65,
        "non_fixed_input_space": "v2_internal_runtime_adapter_frozen",
        "production_runtime_surface": "contract_frozen_not_open",
        "production_runtime_surface_contract": "production_runtime_surface_contract",
        "production_runtime_surface_maturity": "production_runtime_surface_contract_frozen_rollout_closed",
        "production_runtime_callable_entrypoint": "not_open",
        "production_runtime_implementation_boundary_contract": (
            "production_runtime_implementation_boundary_contract"
        ),
        "production_io_adapter_contract": "production_io_adapter_contract",
        "production_io_adapter_maturity": "production_io_adapter_contract_frozen_not_implemented",
        "production_io_evidence_draft_contract": "production_io_evidence_draft_contract",
        "production_io_evidence_draft_entrypoint": (
            "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
        ),
        "production_io_evidence_draft_status": "blocked_until_production_io_approval",
        "production_io_implementation_plan_contract": "production_io_implementation_plan_contract",
        "production_io_implementation_plan_maturity": (
            "production_io_implementation_plan_contract_frozen_not_executed"
        ),
        "production_io_implementation_plan_status": "not_executed",
        "production_io_implementation_execution_approval_contract": (
            "production_io_implementation_execution_approval_contract"
        ),
        "production_io_implementation_execution_approval_maturity": (
            "production_io_implementation_execution_approval_contract_frozen_not_approved"
        ),
        "production_io_implementation_execution_approval_status": "not_approved",
        "production_io_implementation_execution_approval_grant_evidence_contract": (
            "production_io_implementation_execution_approval_grant_evidence_contract"
        ),
        "production_io_implementation_execution_approval_grant_evidence_maturity": (
            "production_io_implementation_execution_approval_grant_evidence_contract_frozen_not_submitted"
        ),
        "production_io_implementation_execution_approval_grant_evidence_status": "not_submitted",
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_maturity": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract_frozen_not_submitted"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_status": (
            "not_submitted"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_maturity": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract_frozen_not_submitted"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_status": (
            "not_submitted"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_maturity": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract_frozen_not_submitted"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_status": (
            "not_submitted"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_maturity": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract_frozen_not_recorded"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_status": (
            "not_recorded"
        ),
        "production_calendar_corporate_action_adapter_contract": (
            "production_calendar_corporate_action_adapter_contract"
        ),
        "production_calendar_corporate_action_adapter_maturity": (
            "production_calendar_corporate_action_adapter_contract_frozen_not_implemented"
        ),
        "production_calendar_corporate_action_implementation_plan_contract": (
            "production_calendar_corporate_action_implementation_plan_contract"
        ),
        "production_calendar_corporate_action_implementation_plan_maturity": (
            "production_calendar_corporate_action_implementation_plan_contract_frozen_not_executed"
        ),
        "production_calendar_corporate_action_implementation_plan_status": "not_executed",
        "production_calendar_corporate_action_implementation_execution_approval_contract": (
            "production_calendar_corporate_action_implementation_execution_approval_contract"
        ),
        "production_calendar_corporate_action_implementation_execution_approval_maturity": (
            "production_calendar_corporate_action_implementation_execution_approval_contract_frozen_not_approved"
        ),
        "production_calendar_corporate_action_implementation_execution_approval_status": "not_approved",
        "production_broker_rule_profile_contract": "production_broker_rule_profile_contract",
        "production_broker_rule_profile_maturity": (
            "production_broker_rule_profile_contract_frozen_not_implemented"
        ),
        "production_broker_rule_profile_implementation_plan_contract": (
            "production_broker_rule_profile_implementation_plan_contract"
        ),
        "production_broker_rule_profile_implementation_plan_maturity": (
            "production_broker_rule_profile_implementation_plan_contract_frozen_not_executed"
        ),
        "production_broker_rule_profile_implementation_plan_status": "not_executed",
        "production_broker_rule_profile_implementation_execution_approval_contract": (
            "production_broker_rule_profile_implementation_execution_approval_contract"
        ),
        "production_broker_rule_profile_implementation_execution_approval_maturity": (
            "production_broker_rule_profile_implementation_execution_approval_contract_frozen_not_approved"
        ),
        "production_broker_rule_profile_implementation_execution_approval_status": "not_approved",
        "production_rollout_observability_contract": "production_rollout_observability_contract",
        "production_rollout_observability_maturity": (
            "production_rollout_observability_contract_frozen_not_implemented"
        ),
        "production_rollout_observability_implementation_plan_contract": (
            "production_rollout_observability_implementation_plan_contract"
        ),
        "production_rollout_observability_implementation_plan_maturity": (
            "production_rollout_observability_implementation_plan_contract_frozen_not_executed"
        ),
        "production_rollout_observability_implementation_plan_status": "not_executed",
        "production_rollout_observability_implementation_execution_approval_contract": (
            "production_rollout_observability_implementation_execution_approval_contract"
        ),
        "production_rollout_observability_implementation_execution_approval_maturity": (
            "production_rollout_observability_implementation_execution_approval_contract_frozen_not_approved"
        ),
        "production_rollout_observability_implementation_execution_approval_status": "not_approved",
        "production_execution_approval_grant_discussion_contract": (
            "production_execution_approval_grant_discussion_contract"
        ),
        "production_execution_approval_grant_discussion_maturity": (
            "production_execution_approval_grant_discussion_contract_frozen_pending_grant_sequence"
        ),
        "production_execution_approval_grant_discussion_status": "structured_pending",
        "production_execution_approval_grant_discussion_next_required_decision": (
            PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
        ),
        "production_runtime_consumer_ownership_contract": "production_runtime_consumer_ownership_contract",
        "production_request_builder_draft_contract": "production_request_builder_draft_contract",
        "production_request_builder_draft_entrypoint": (
            "engine_v2.adapters.production.request_builder.build_production_request_draft"
        ),
        "production_request_builder_draft_status": "blocked_until_production_io_approval",
        "production_runtime_frozen_child_contracts": [
            "production_runtime_implementation_boundary_contract",
            "production_runtime_consumer_ownership_contract",
            "production_request_builder_draft_contract",
        ],
        "production_runtime_required_boundaries": [
            "production_io_boundary",
            "calendar_corporate_action_boundary",
            "margin_short_borrow_house_rule_boundary",
            "global_expected_parity_scope_decision",
            "main_project_consumer_ownership_boundary",
            "rollout_approval_boundary",
        ],
        "default_entrypoint_surface": "not_frozen",
    }
    non_fixed_runtime_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][2]
    assert non_fixed_runtime_item["item_id"] == "non_fixed_runtime_surface_contract_frozen"
    assert non_fixed_runtime_item["evidence"] == {
        "runtime_contract_status": "v2_internal_runtime_adapter_frozen",
        "runtime_surface": "non_fixed_input_space",
        "adapter_surface": "v2_internal_non_fixed_runtime_adapter",
        "request_object": "RuntimeAdapterRequest",
        "request_payload": "EngineRequest",
        "result_object": "RuntimeAdapterResult",
        "run_result_surface": "RuntimeAdapterResult.run_result",
        "entrypoint": "engine_v2.adapters.runtime.run_runtime_adapter",
        "underlying_runner": "run_backtest_v2",
        "result_count_fields": [
            "order_count",
            "fill_count",
            "event_count",
            "ledger_row_count",
            "position_count",
            "rejection_count",
        ],
        "diagnostics_surface": "RuntimeAdapterResult.diagnostics",
        "production_runtime_surface": "contract_frozen_not_open",
        "production_runtime_surface_contract": "production_runtime_surface_contract",
        "production_runtime_implementation_boundary_contract": (
            "production_runtime_implementation_boundary_contract"
        ),
        "production_io_adapter_contract": "production_io_adapter_contract",
        "production_io_evidence_draft_contract": "production_io_evidence_draft_contract",
        "production_io_evidence_draft_entrypoint": (
            "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
        ),
        "production_io_evidence_draft_status": "blocked_until_production_io_approval",
        "production_io_implementation_plan_contract": "production_io_implementation_plan_contract",
        "production_io_implementation_execution_approval_contract": (
            "production_io_implementation_execution_approval_contract"
        ),
        "production_io_implementation_execution_approval_grant_evidence_contract": (
            "production_io_implementation_execution_approval_grant_evidence_contract"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
        ),
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract": (
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
        ),
        "production_calendar_corporate_action_adapter_contract": (
            "production_calendar_corporate_action_adapter_contract"
        ),
        "production_calendar_corporate_action_implementation_plan_contract": (
            "production_calendar_corporate_action_implementation_plan_contract"
        ),
        "production_calendar_corporate_action_implementation_execution_approval_contract": (
            "production_calendar_corporate_action_implementation_execution_approval_contract"
        ),
        "production_broker_rule_profile_contract": "production_broker_rule_profile_contract",
        "production_broker_rule_profile_implementation_plan_contract": (
            "production_broker_rule_profile_implementation_plan_contract"
        ),
        "production_broker_rule_profile_implementation_execution_approval_contract": (
            "production_broker_rule_profile_implementation_execution_approval_contract"
        ),
        "production_rollout_observability_contract": "production_rollout_observability_contract",
        "production_rollout_observability_implementation_plan_contract": (
            "production_rollout_observability_implementation_plan_contract"
        ),
        "production_rollout_observability_implementation_execution_approval_contract": (
            "production_rollout_observability_implementation_execution_approval_contract"
        ),
        "production_execution_approval_grant_discussion_contract": (
            "production_execution_approval_grant_discussion_contract"
        ),
        "production_runtime_consumer_ownership_contract": "production_runtime_consumer_ownership_contract",
        "production_request_builder_draft_contract": "production_request_builder_draft_contract",
        "production_request_builder_draft_entrypoint": (
            "engine_v2.adapters.production.request_builder.build_production_request_draft"
        ),
        "production_request_builder_draft_status": "blocked_until_production_io_approval",
        "default_entrypoint_surface": "not_frozen",
    }
    ledger_cash_policy_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][3]
    assert ledger_cash_policy_item["item_id"] == "suite_wide_ledger_cash_policy_decided"
    assert ledger_cash_policy_item["evidence"] == {
        "policy_decision_status": "adapter_consumer_policy_accepted",
        "suite_wide_cash_policy": "contract_scoped_only",
        "adapter_gate_policy": "ready_with_ledger_cash_caveat",
        "consumer_required_behavior": "do_not_assert_global_ledger_cash_parity",
        "global_ledger_cash_parity_required_for_adapter_gate": False,
        "relevant_contract_selectors": [
            "cash_runtime_contract",
            "portfolio_runtime_contract",
            "ledger_runtime_contract",
        ],
        "cash_runtime_contract_case_count": 25,
        "cash_runtime_contract_counts": {
            "benign_parity": 3,
            "divergence_only": 5,
            "divergence_then_convergence": 17,
        },
        "portfolio_runtime_contract_case_count": 10,
        "portfolio_runtime_contract_counts": {
            "benign_parity": 5,
            "divergence_then_convergence": 5,
        },
        "ledger_runtime_contract_case_count": 35,
        "ledger_runtime_contract_counts": {
            "benign_parity": 8,
            "divergence_only": 5,
            "divergence_then_convergence": 22,
        },
        "replace_gate_contract_case_count": 117,
        "runtime_contract_case_count": 111,
        "intermediate_ledger_rows_status": "contains_intentional_divergence_and_later_convergence",
        "global_expected_parity_contract": "not_frozen",
        "rollout_implication": "production_consumers_must_still_wait_for_rollout_gate",
    }
    input_contract_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][4]
    assert input_contract_item["item_id"] == "adapter_input_contract_frozen"
    assert input_contract_item["evidence"] == {
        "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
        "input_contract_status": "non_cli_request_object_frozen",
        "invocation_mode": "python_adapter",
        "request_object": "ShadowAdapterRequest",
        "request_entrypoint": "engine_v2.adapters.shadow.run_shadow_adapter",
        "selector_field": "selector",
        "selector_argument": "--case",
        "supported_selectors": [
            "all",
            "cash_runtime_contract",
            "portfolio_runtime_contract",
            "ledger_runtime_contract",
            "execution_runtime_contract",
            "control_runtime_contract",
            "runtime_contract",
            "replace_gate_contract",
            "exact_order_cash_runtime_contract",
            "exact_order_portfolio_runtime_contract",
            "exact_order_execution_runtime_contract",
            "exact_order_bridge_contract",
            "exact_order_multi_order_contract",
        ],
        "selector_contract_scope": "repo_local_case_id_or_selector",
        "full_suite_selector": "all",
        "partial_selector_support": "enabled",
        "engine_mode_field": "engine_mode",
        "engine_argument": "--engine",
        "supported_engine_modes": ["v1", "v2_shadow", "v2"],
        "output_root_field": "output_root",
        "output_directory_argument": "--output-dir",
        "default_output_root": "D:\\项目\\急速回测_重构版\\projects\\engine_v2\\out\\v2_shadow",
        "list_cases_flag": "--list-cases",
        "non_cli_request_object": "ShadowAdapterRequest",
    }
    output_contract_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][5]
    assert output_contract_item["item_id"] == "adapter_output_contract_frozen"
    assert output_contract_item["evidence"] == {
        "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
        "output_contract_status": "non_cli_result_object_frozen",
        "current_output_surface": "shadow_adapter_result_object",
        "result_object": "ShadowAdapterResult",
        "suite_manifest_surface": "ShadowAdapterResult.suite_manifest",
        "gate_assessment_surface": "ShadowAdapterResult.gate_assessment",
        "unexpected_diff_total_surface": "ShadowAdapterResult.unexpected_diff_total",
        "artifact_root_surface": "ShadowAdapterResult.output_root",
        "suite_level_artifacts": [
            "shadow_suite_manifest.json",
        ],
        "suite_manifest_sections": [
            "summary",
            "gate_assessment",
            "cases",
        ],
        "case_level_artifacts": [
            "case_manifest.json",
            "v1_result.json",
            "v2_result.json",
            "shadow_diff.json",
        ],
        "case_artifact_index_surface": "shadow_suite_manifest.cases[].artifacts",
        "case_artifact_presence_by_engine_mode": {
            "v1": [
                "case_manifest.json",
                "v1_result.json",
            ],
            "v2_shadow": [
                "case_manifest.json",
                "v1_result.json",
                "v2_result.json",
                "shadow_diff.json",
            ],
            "v2": [
                "case_manifest.json",
                "v2_result.json",
            ],
        },
        "shadow_diff_presence_by_engine_mode": {
            "v1": "absent",
            "v2_shadow": "present",
            "v2": "absent",
        },
        "non_cli_output_object": "ShadowAdapterResult",
    }
    consumer_boundary_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][6]
    assert consumer_boundary_item["item_id"] == "adapter_consumer_boundary_frozen"
    assert consumer_boundary_item["evidence"] == {
        "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
        "boundary_contract_status": "v2_internal_adapter_boundary_frozen",
        "allowed_consumer_surfaces": [
            "repo_local_cli_v2_shadow",
            "repo_local_python_shadow_adapter",
            "v2_internal_non_fixed_runtime_adapter",
        ],
        "blocked_consumer_surfaces": [
            "main_project_cli_entrypoint",
            "main_project_runtime_chain",
            "default_engine_entrypoint",
            "web_surface",
            "ai_surface",
        ],
        "current_consumer_boundary": "v2_internal_shadow_and_runtime_adapters_only",
        "default_entrypoint_status": "blocked",
        "main_project_runtime_chain_status": "blocked",
        "broader_non_cli_callers_status": "v2_internal_shadow_and_runtime_adapters_only",
    }
    invocation_ownership_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][7]
    assert invocation_ownership_item["item_id"] == "adapter_invocation_ownership_frozen"
    assert invocation_ownership_item["evidence"] == {
        "ownership_contract_status": "v2_internal_adapter_orchestration_frozen",
        "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
        "invocation_owner": "run_shadow_adapter",
        "request_validation_owner": "ShadowAdapterRequest",
        "case_selection_owner": "run_shadow_adapter",
        "output_root_owner": "run_shadow_suite",
        "case_output_directory_owner": "run_shadow_case",
        "json_persistence_owner": "_write_json",
        "suite_manifest_write_owner": "run_shadow_suite",
        "case_manifest_write_owner": "run_shadow_case",
        "stdout_progress_owner": "main",
        "list_cases_owner": "main",
        "unexpected_diff_exit_code_owner": "main",
        "unexpected_diff_exit_code_rule": "any_unexpected_diff_sets_exit_code_1",
        "non_cli_orchestrator": "run_shadow_adapter",
    }
    assert manifest["gate_assessment"]["rollout_gate"]["status"] == "ready"
    assert manifest["gate_assessment"]["rollout_gate"]["blocking_reasons"] == []
    assert [item["item_id"] for item in manifest["gate_assessment"]["rollout_gate"]["readiness_items"]] == [
        "adapter_gate_open",
        "production_runtime_surface_contract_frozen",
        "production_runtime_implementation_boundary_frozen",
        "production_runtime_consumer_ownership_frozen",
        "production_io_adapter_contract_frozen",
        "production_io_implementation_plan_contract_frozen",
        "production_io_implementation_execution_approval_contract_frozen",
        "production_io_implementation_execution_approval_grant_evidence_contract_frozen",
        (
            "production_io_implementation_execution_approval_grant_evidence_"
            "submission_artifact_manifest_contract_frozen"
        ),
        (
            "production_io_implementation_execution_approval_grant_evidence_"
            "submission_artifact_manifest_submission_evidence_contract_frozen"
        ),
        (
            "production_io_implementation_execution_approval_grant_evidence_"
            "submission_artifact_manifest_submission_evidence_submission_contract_frozen"
        ),
        (
            "production_io_implementation_execution_approval_grant_evidence_"
            "submission_artifact_manifest_submission_evidence_submission_receipt_contract_frozen"
        ),
        "production_calendar_corporate_action_adapter_contract_frozen",
        "production_calendar_corporate_action_implementation_plan_contract_frozen",
        "production_calendar_corporate_action_implementation_execution_approval_contract_frozen",
        "production_broker_rule_profile_contract_frozen",
        "production_broker_rule_profile_implementation_plan_contract_frozen",
        "production_broker_rule_profile_implementation_execution_approval_contract_frozen",
        "production_rollout_observability_contract_frozen",
        "production_rollout_observability_implementation_plan_contract_frozen",
        "production_rollout_observability_implementation_execution_approval_contract_frozen",
        "production_execution_approval_grant_discussion_contract_frozen",
        "production_runtime_surfaces_closed",
        "default_entrypoint_cutover_approved",
    ]
    assert [item["status"] for item in manifest["gate_assessment"]["rollout_gate"]["readiness_items"]] == [
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
    ]
    production_runtime_contract_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][1]
    assert production_runtime_contract_item["item_id"] == "production_runtime_surface_contract_frozen"
    assert production_runtime_contract_item["evidence"]["surface"] == "production_runtime_surface"
    assert production_runtime_contract_item["evidence"]["contract"] == "production_runtime_surface_contract"
    assert production_runtime_contract_item["evidence"]["maturity"] == (
        "production_runtime_surface_contract_frozen_rollout_closed"
    )
    assert production_runtime_contract_item["evidence"]["callable_entrypoint"] == "not_open"
    assert production_runtime_contract_item["evidence"]["frozen_child_contracts"] == [
        "production_runtime_implementation_boundary_contract",
        "production_runtime_consumer_ownership_contract",
        "production_request_builder_draft_contract",
    ]
    production_runtime_implementation_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][2]
    assert production_runtime_implementation_item["item_id"] == (
        "production_runtime_implementation_boundary_frozen"
    )
    assert production_runtime_implementation_item["evidence"]["contract"] == (
        "production_runtime_implementation_boundary_contract"
    )
    assert production_runtime_implementation_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_runtime_implementation_item["evidence"]["callable_entrypoint"] == "not_open"
    assert production_runtime_implementation_item["evidence"]["production_io_adapter_contract"] == (
        "production_io_adapter_contract"
    )
    assert production_runtime_implementation_item["evidence"]["production_io_implementation_plan_contract"] == (
        "production_io_implementation_plan_contract"
    )
    assert production_runtime_implementation_item["evidence"][
        "production_io_implementation_execution_approval_contract"
    ] == "production_io_implementation_execution_approval_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_contract"
    ] == "production_io_implementation_execution_approval_grant_evidence_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    ] == "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert production_runtime_implementation_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert production_runtime_implementation_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
    )
    assert production_runtime_implementation_item["evidence"][
        "production_request_builder_draft_contract"
    ] == "production_request_builder_draft_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_request_builder_draft_entrypoint"
    ] == "engine_v2.adapters.production.request_builder.build_production_request_draft"
    assert production_runtime_implementation_item["evidence"][
        "production_request_builder_draft_status"
    ] == "blocked_until_production_io_approval"
    assert production_runtime_implementation_item["evidence"][
        "production_calendar_corporate_action_adapter_contract"
    ] == "production_calendar_corporate_action_adapter_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_calendar_corporate_action_implementation_plan_contract"
    ] == "production_calendar_corporate_action_implementation_plan_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_calendar_corporate_action_implementation_execution_approval_contract"
    ] == "production_calendar_corporate_action_implementation_execution_approval_contract"
    assert production_runtime_implementation_item["evidence"]["production_broker_rule_profile_contract"] == (
        "production_broker_rule_profile_contract"
    )
    assert production_runtime_implementation_item["evidence"][
        "production_broker_rule_profile_implementation_plan_contract"
    ] == "production_broker_rule_profile_implementation_plan_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_broker_rule_profile_implementation_execution_approval_contract"
    ] == "production_broker_rule_profile_implementation_execution_approval_contract"
    assert production_runtime_implementation_item["evidence"]["production_rollout_observability_contract"] == (
        "production_rollout_observability_contract"
    )
    assert production_runtime_implementation_item["evidence"][
        "production_rollout_observability_implementation_plan_contract"
    ] == "production_rollout_observability_implementation_plan_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_rollout_observability_implementation_execution_approval_contract"
    ] == "production_rollout_observability_implementation_execution_approval_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_execution_approval_grant_discussion_contract"
    ] == "production_execution_approval_grant_discussion_contract"
    assert production_runtime_implementation_item["evidence"]["frozen_child_contracts"] == [
        "production_io_adapter_contract",
        "production_io_implementation_plan_contract",
        "production_io_implementation_execution_approval_contract",
        "production_io_implementation_execution_approval_grant_evidence_contract",
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract",
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract",
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract",
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract",
        "production_request_builder_draft_contract",
        "production_calendar_corporate_action_adapter_contract",
        "production_calendar_corporate_action_implementation_plan_contract",
        "production_calendar_corporate_action_implementation_execution_approval_contract",
        "production_broker_rule_profile_contract",
        "production_broker_rule_profile_implementation_plan_contract",
        "production_broker_rule_profile_implementation_execution_approval_contract",
        "production_rollout_observability_contract",
        "production_rollout_observability_implementation_plan_contract",
        "production_rollout_observability_implementation_execution_approval_contract",
        "production_execution_approval_grant_discussion_contract",
    ]
    assert "production_io_adapter_not_implemented" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_io_implementation_plan_not_executed" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_io_implementation_execution_approval_not_granted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_io_implementation_execution_approval_grant_evidence_not_submitted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_not_recorded" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_request_builder_draft_not_approved" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_calendar_corporate_action_implementation_plan_not_executed" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_calendar_corporate_action_implementation_execution_approval_not_granted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_broker_rule_profile_implementation_plan_not_executed" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_broker_rule_profile_implementation_execution_approval_not_granted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_rollout_observability_implementation_plan_not_executed" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_rollout_observability_implementation_execution_approval_not_granted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    production_runtime_ownership_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][3]
    assert production_runtime_ownership_item["item_id"] == "production_runtime_consumer_ownership_frozen"
    assert production_runtime_ownership_item["evidence"]["contract"] == (
        "production_runtime_consumer_ownership_contract"
    )
    assert production_runtime_ownership_item["evidence"]["consumer_policy"] == "pre_rollout_descriptor_only"
    assert "main_project_runtime_chain" in production_runtime_ownership_item["evidence"]["blocked_consumers"]
    production_io_adapter_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][4]
    assert production_io_adapter_item["item_id"] == "production_io_adapter_contract_frozen"
    assert production_io_adapter_item["evidence"]["surface"] == "production_io_adapter"
    assert production_io_adapter_item["evidence"]["contract"] == "production_io_adapter_contract"
    assert production_io_adapter_item["evidence"]["implementation_plan_contract"] == (
        "production_io_implementation_plan_contract"
    )
    assert production_io_adapter_item["evidence"]["evidence_draft_contract"] == (
        "production_io_evidence_draft_contract"
    )
    assert production_io_adapter_item["evidence"]["evidence_draft_entrypoint"] == (
        "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
    )
    assert production_io_adapter_item["evidence"]["evidence_draft_status"] == (
        "blocked_until_production_io_approval"
    )
    assert production_io_adapter_item["evidence"]["adapter_entrypoint"] == "not_implemented"
    assert production_io_adapter_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "market_data_source" in production_io_adapter_item["evidence"]["input_channels"]
    assert "diagnostics_audit_sink" in production_io_adapter_item["evidence"]["output_channels"]
    assert "sorted_file_lists_by_casefold" in production_io_adapter_item["evidence"]["determinism_requirements"]
    production_io_plan_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][5]
    assert production_io_plan_item["item_id"] == "production_io_implementation_plan_contract_frozen"
    assert production_io_plan_item["evidence"]["surface"] == "production_io_implementation_plan"
    assert production_io_plan_item["evidence"]["contract"] == "production_io_implementation_plan_contract"
    assert production_io_plan_item["evidence"]["maturity"] == (
        "production_io_implementation_plan_contract_frozen_not_executed"
    )
    assert production_io_plan_item["evidence"]["execution_approval_contract"] == (
        "production_io_implementation_execution_approval_contract"
    )
    assert production_io_plan_item["evidence"]["implementation_status"] == "not_executed"
    assert production_io_plan_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_io_plan_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "source_contract_binding_phase" in production_io_plan_item["evidence"]["implementation_phases"]
    assert "implement_run_result_and_diagnostics_sinks" in production_io_plan_item["evidence"][
        "required_work_items"
    ]
    assert "trade_date_sorting_guardrails_verified" in production_io_plan_item["evidence"]["validation_gates"]
    assert "do_not_open_default_entrypoint_before_rollout_approval" in production_io_plan_item["evidence"][
        "rollback_constraints"
    ]
    production_io_approval_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][6]
    assert production_io_approval_item["item_id"] == (
        "production_io_implementation_execution_approval_contract_frozen"
    )
    assert production_io_approval_item["evidence"]["surface"] == (
        "production_io_implementation_execution_approval"
    )
    assert production_io_approval_item["evidence"]["contract"] == (
        "production_io_implementation_execution_approval_contract"
    )
    assert production_io_approval_item["evidence"]["maturity"] == (
        "production_io_implementation_execution_approval_contract_frozen_not_approved"
    )
    assert production_io_approval_item["evidence"]["approval_status"] == "not_approved"
    assert production_io_approval_item["evidence"]["execution_status"] == "not_started"
    assert production_io_approval_item["evidence"]["implementation_status"] == "not_executed"
    assert production_io_approval_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_io_approval_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "source_sink_contract_inventory_defined" in (
        production_io_approval_item["evidence"]["approval_prerequisites"]
    )
    assert "implementation_plan_manifest_snapshot" in (
        production_io_approval_item["evidence"]["evidence_requirements"]
    )
    assert "no_secret_material_in_audit_artifacts" in (
        production_io_approval_item["evidence"]["validation_gates"]
    )
    assert "approval_does_not_open_default_entrypoint" in (
        production_io_approval_item["evidence"]["rollback_guardrails"]
    )
    assert "no_execution_approval_granted" in production_io_approval_item["evidence"]["non_goals"]
    assert production_io_approval_item["evidence"]["grant_evidence_contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_contract"
    )
    production_io_grant_evidence_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][7]
    assert production_io_grant_evidence_item["item_id"] == (
        "production_io_implementation_execution_approval_grant_evidence_contract_frozen"
    )
    assert production_io_grant_evidence_item["evidence"]["surface"] == (
        "production_io_implementation_execution_approval_grant_evidence"
    )
    assert production_io_grant_evidence_item["evidence"]["contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_contract"
    )
    assert production_io_grant_evidence_item["evidence"]["maturity"] == (
        "production_io_implementation_execution_approval_grant_evidence_contract_frozen_not_submitted"
    )
    assert production_io_grant_evidence_item["evidence"]["evidence_status"] == "not_submitted"
    assert production_io_grant_evidence_item["evidence"]["approval_status"] == "not_approved"
    assert production_io_grant_evidence_item["evidence"]["execution_status"] == "not_started"
    assert "source_sink_contract_inventory_manifest" in (
        production_io_grant_evidence_item["evidence"]["required_artifacts"]
    )
    assert "no_secret_material_in_artifacts" in (
        production_io_grant_evidence_item["evidence"]["acceptance_gates"]
    )
    assert "do_not_grant_production_io_implementation_execution_approval" in (
        production_io_grant_evidence_item["evidence"]["blocked_actions"]
    )
    assert "no_evidence_submission_completed" in (
        production_io_grant_evidence_item["evidence"]["non_goals"]
    )
    assert production_io_grant_evidence_item["evidence"]["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )
    production_io_submission_artifact_manifest_item = (
        manifest["gate_assessment"]["rollout_gate"]["readiness_items"][8]
    )
    assert production_io_submission_artifact_manifest_item["item_id"] == (
        "production_io_implementation_execution_approval_grant_evidence_"
        "submission_artifact_manifest_contract_frozen"
    )
    assert production_io_submission_artifact_manifest_item["evidence"]["surface"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest"
    )
    assert production_io_submission_artifact_manifest_item["evidence"]["contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    )
    assert production_io_submission_artifact_manifest_item["evidence"]["manifest_status"] == "not_submitted"
    assert production_io_submission_artifact_manifest_item["evidence"]["evidence_status"] == "not_submitted"
    assert production_io_submission_artifact_manifest_item["evidence"]["approval_status"] == "not_approved"
    assert "required_artifact_index" in (
        production_io_submission_artifact_manifest_item["evidence"]["manifest_sections"]
    )
    assert "do_not_mark_grant_evidence_submitted" in (
        production_io_submission_artifact_manifest_item["evidence"]["blocked_actions"]
    )
    assert production_io_submission_artifact_manifest_item["evidence"]["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )
    production_io_submission_evidence_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][9]
    assert production_io_submission_evidence_item["item_id"] == (
        "production_io_implementation_execution_approval_grant_evidence_"
        "submission_artifact_manifest_submission_evidence_contract_frozen"
    )
    assert production_io_submission_evidence_item["evidence"]["surface"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence"
    )
    assert production_io_submission_evidence_item["evidence"]["contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert production_io_submission_evidence_item["evidence"]["submission_evidence_status"] == "not_submitted"
    assert production_io_submission_evidence_item["evidence"]["manifest_status"] == "not_submitted"
    assert production_io_submission_evidence_item["evidence"]["evidence_status"] == "not_submitted"
    assert "submission_artifact_manifest_draft_snapshot" in (
        production_io_submission_evidence_item["evidence"]["required_artifacts"]
    )
    assert "manifest_schema_validation_report_present" in (
        production_io_submission_evidence_item["evidence"]["acceptance_checks"]
    )
    assert "do_not_submit_artifact_manifest" in (
        production_io_submission_evidence_item["evidence"]["blocked_actions"]
    )
    assert production_io_submission_evidence_item["evidence"]["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )
    production_io_submission_evidence_submission_item = (
        manifest["gate_assessment"]["rollout_gate"]["readiness_items"][10]
    )
    assert production_io_submission_evidence_submission_item["item_id"] == (
        "production_io_implementation_execution_approval_grant_evidence_"
        "submission_artifact_manifest_submission_evidence_submission_contract_frozen"
    )
    assert production_io_submission_evidence_submission_item["evidence"]["surface"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission"
    )
    assert production_io_submission_evidence_submission_item["evidence"]["contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert (
        production_io_submission_evidence_submission_item["evidence"][
            "submission_evidence_submission_status"
        ]
        == "not_submitted"
    )
    assert production_io_submission_evidence_submission_item["evidence"][
        "submission_evidence_status"
    ] == "not_submitted"
    assert production_io_submission_evidence_submission_item["evidence"]["manifest_status"] == (
        "not_submitted"
    )
    assert "submission_evidence_payload_snapshot" in (
        production_io_submission_evidence_submission_item["evidence"]["required_artifacts"]
    )
    assert "submission_payload_references_submission_evidence_contract" in (
        production_io_submission_evidence_submission_item["evidence"]["acceptance_checks"]
    )
    assert "do_not_submit_artifact_manifest_submission_evidence" in (
        production_io_submission_evidence_submission_item["evidence"]["blocked_actions"]
    )
    assert production_io_submission_evidence_submission_item["evidence"]["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )
    production_io_submission_receipt_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][11]
    assert production_io_submission_receipt_item["item_id"] == (
        "production_io_implementation_execution_approval_grant_evidence_"
        "submission_artifact_manifest_submission_evidence_submission_receipt_contract_frozen"
    )
    assert production_io_submission_receipt_item["evidence"]["surface"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt"
    )
    assert production_io_submission_receipt_item["evidence"]["contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
    )
    assert production_io_submission_receipt_item["evidence"]["submission_receipt_status"] == "not_recorded"
    assert production_io_submission_receipt_item["evidence"][
        "submission_evidence_submission_status"
    ] == "not_submitted"
    assert production_io_submission_receipt_item["evidence"]["approval_status"] == "not_approved"
    assert "submission_receipt_payload_snapshot" in (
        production_io_submission_receipt_item["evidence"]["required_artifacts"]
    )
    assert "receipt_payload_references_submission_evidence_submission_contract" in (
        production_io_submission_receipt_item["evidence"]["acceptance_checks"]
    )
    assert "do_not_record_submission_receipt" in (
        production_io_submission_receipt_item["evidence"]["blocked_actions"]
    )
    assert production_io_submission_receipt_item["evidence"]["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_RECEIPT_NEXT_DECISION
    )
    production_calendar_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][12]
    assert production_calendar_item["item_id"] == "production_calendar_corporate_action_adapter_contract_frozen"
    assert production_calendar_item["evidence"]["surface"] == "production_calendar_corporate_action_adapter"
    assert production_calendar_item["evidence"]["contract"] == (
        "production_calendar_corporate_action_adapter_contract"
    )
    assert production_calendar_item["evidence"]["implementation_plan_contract"] == (
        "production_calendar_corporate_action_implementation_plan_contract"
    )
    assert production_calendar_item["evidence"]["adapter_entrypoint"] == "not_implemented"
    assert production_calendar_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "trading_calendar_source" in production_calendar_item["evidence"]["input_channels"]
    assert "corporate_action_events_surface" in (
        production_calendar_item["evidence"]["normalized_output_surfaces"]
    )
    assert "explicit_adjustment_policy" in production_calendar_item["evidence"]["determinism_requirements"]
    production_calendar_plan_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][13]
    assert production_calendar_plan_item["item_id"] == (
        "production_calendar_corporate_action_implementation_plan_contract_frozen"
    )
    assert production_calendar_plan_item["evidence"]["surface"] == (
        "production_calendar_corporate_action_implementation_plan"
    )
    assert production_calendar_plan_item["evidence"]["contract"] == (
        "production_calendar_corporate_action_implementation_plan_contract"
    )
    assert production_calendar_plan_item["evidence"]["maturity"] == (
        "production_calendar_corporate_action_implementation_plan_contract_frozen_not_executed"
    )
    assert production_calendar_plan_item["evidence"]["execution_approval_contract"] == (
        "production_calendar_corporate_action_implementation_execution_approval_contract"
    )
    assert production_calendar_plan_item["evidence"]["implementation_status"] == "not_executed"
    assert production_calendar_plan_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_calendar_plan_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "calendar_provider_contract_binding_phase" in (
        production_calendar_plan_item["evidence"]["implementation_phases"]
    )
    assert "bind_adjustment_factor_and_corporate_action_sources" in (
        production_calendar_plan_item["evidence"]["required_work_items"]
    )
    assert "corporate_action_effective_date_order_snapshot_passes" in (
        production_calendar_plan_item["evidence"]["validation_gates"]
    )
    assert "retain_last_known_adjustment_policy_reference" in (
        production_calendar_plan_item["evidence"]["rollback_constraints"]
    )
    production_calendar_approval_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][14]
    assert production_calendar_approval_item["item_id"] == (
        "production_calendar_corporate_action_implementation_execution_approval_contract_frozen"
    )
    assert production_calendar_approval_item["evidence"]["surface"] == (
        "production_calendar_corporate_action_implementation_execution_approval"
    )
    assert production_calendar_approval_item["evidence"]["contract"] == (
        "production_calendar_corporate_action_implementation_execution_approval_contract"
    )
    assert production_calendar_approval_item["evidence"]["maturity"] == (
        "production_calendar_corporate_action_implementation_execution_approval_contract_frozen_not_approved"
    )
    assert production_calendar_approval_item["evidence"]["approval_status"] == "not_approved"
    assert production_calendar_approval_item["evidence"]["execution_status"] == "not_started"
    assert production_calendar_approval_item["evidence"]["implementation_status"] == "not_executed"
    assert production_calendar_approval_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_calendar_approval_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "calendar_provider_contract_inventory_defined" in (
        production_calendar_approval_item["evidence"]["approval_prerequisites"]
    )
    assert "corporate_action_effective_date_order_review" in (
        production_calendar_approval_item["evidence"]["evidence_requirements"]
    )
    assert "adjustment_policy_fixture_snapshot_passes" in (
        production_calendar_approval_item["evidence"]["validation_gates"]
    )
    assert "approval_does_not_bind_real_calendar_or_corporate_action_providers" in (
        production_calendar_approval_item["evidence"]["rollback_guardrails"]
    )
    assert "no_execution_approval_granted" in production_calendar_approval_item["evidence"]["non_goals"]
    production_broker_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][15]
    assert production_broker_item["item_id"] == "production_broker_rule_profile_contract_frozen"
    assert production_broker_item["evidence"]["surface"] == "production_broker_rule_profile"
    assert production_broker_item["evidence"]["contract"] == "production_broker_rule_profile_contract"
    assert production_broker_item["evidence"]["implementation_plan_contract"] == (
        "production_broker_rule_profile_implementation_plan_contract"
    )
    assert production_broker_item["evidence"]["provider_entrypoint"] == "not_implemented"
    assert production_broker_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "margin_rate_source" in production_broker_item["evidence"]["input_channels"]
    assert "short_borrow_policy_surface" in production_broker_item["evidence"]["normalized_rule_surfaces"]
    assert "explicit_rounding_policy" in production_broker_item["evidence"]["determinism_requirements"]
    production_broker_plan_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][16]
    assert production_broker_plan_item["item_id"] == (
        "production_broker_rule_profile_implementation_plan_contract_frozen"
    )
    assert production_broker_plan_item["evidence"]["surface"] == (
        "production_broker_rule_profile_implementation_plan"
    )
    assert production_broker_plan_item["evidence"]["contract"] == (
        "production_broker_rule_profile_implementation_plan_contract"
    )
    assert production_broker_plan_item["evidence"]["maturity"] == (
        "production_broker_rule_profile_implementation_plan_contract_frozen_not_executed"
    )
    assert production_broker_plan_item["evidence"]["execution_approval_contract"] == (
        "production_broker_rule_profile_implementation_execution_approval_contract"
    )
    assert production_broker_plan_item["evidence"]["implementation_status"] == "not_executed"
    assert production_broker_plan_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_broker_plan_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "broker_rule_provider_contract_binding_phase" in (
        production_broker_plan_item["evidence"]["implementation_phases"]
    )
    assert "bind_fee_tax_margin_and_borrow_sources" in (
        production_broker_plan_item["evidence"]["required_work_items"]
    )
    assert "rule_effective_date_order_snapshot_passes" in (
        production_broker_plan_item["evidence"]["validation_gates"]
    )
    assert "retain_last_known_fee_tax_schedule_reference" in (
        production_broker_plan_item["evidence"]["rollback_constraints"]
    )
    production_broker_approval_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][17]
    assert production_broker_approval_item["item_id"] == (
        "production_broker_rule_profile_implementation_execution_approval_contract_frozen"
    )
    assert production_broker_approval_item["evidence"]["surface"] == (
        "production_broker_rule_profile_implementation_execution_approval"
    )
    assert production_broker_approval_item["evidence"]["contract"] == (
        "production_broker_rule_profile_implementation_execution_approval_contract"
    )
    assert production_broker_approval_item["evidence"]["maturity"] == (
        "production_broker_rule_profile_implementation_execution_approval_contract_frozen_not_approved"
    )
    assert production_broker_approval_item["evidence"]["approval_status"] == "not_approved"
    assert production_broker_approval_item["evidence"]["execution_status"] == "not_started"
    assert production_broker_approval_item["evidence"]["implementation_status"] == "not_executed"
    assert production_broker_approval_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_broker_approval_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "broker_rule_provider_contract_inventory_defined" in (
        production_broker_approval_item["evidence"]["approval_prerequisites"]
    )
    assert "rule_effective_date_order_review" in (
        production_broker_approval_item["evidence"]["evidence_requirements"]
    )
    assert "broker_rule_schema_contract_tests_pass" in (
        production_broker_approval_item["evidence"]["validation_gates"]
    )
    assert "approval_does_not_bind_real_broker_rule_providers" in (
        production_broker_approval_item["evidence"]["rollback_guardrails"]
    )
    assert "no_execution_approval_granted" in production_broker_approval_item["evidence"]["non_goals"]
    production_observability_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][18]
    assert production_observability_item["item_id"] == "production_rollout_observability_contract_frozen"
    assert production_observability_item["evidence"]["surface"] == "production_rollout_observability"
    assert production_observability_item["evidence"]["contract"] == "production_rollout_observability_contract"
    assert production_observability_item["evidence"]["implementation_plan_contract"] == (
        "production_rollout_observability_implementation_plan_contract"
    )
    assert production_observability_item["evidence"]["pipeline_entrypoint"] == "not_implemented"
    assert production_observability_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "parity_drift_signal" in production_observability_item["evidence"]["signal_channels"]
    assert "rollback_decision_log_artifact" in production_observability_item["evidence"]["audit_artifacts"]
    assert "rollback_required_alert" in production_observability_item["evidence"]["alert_surfaces"]
    assert "rollback_owner_acknowledgement" in production_observability_item["evidence"]["rollback_evidence"]
    production_observability_plan_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][19]
    assert production_observability_plan_item["item_id"] == (
        "production_rollout_observability_implementation_plan_contract_frozen"
    )
    assert production_observability_plan_item["evidence"]["surface"] == (
        "production_rollout_observability_implementation_plan"
    )
    assert production_observability_plan_item["evidence"]["contract"] == (
        "production_rollout_observability_implementation_plan_contract"
    )
    assert production_observability_plan_item["evidence"]["maturity"] == (
        "production_rollout_observability_implementation_plan_contract_frozen_not_executed"
    )
    assert production_observability_plan_item["evidence"]["execution_approval_contract"] == (
        "production_rollout_observability_implementation_execution_approval_contract"
    )
    assert production_observability_plan_item["evidence"]["implementation_status"] == "not_executed"
    assert production_observability_plan_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_observability_plan_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "signal_pipeline_contract_binding_phase" in (
        production_observability_plan_item["evidence"]["implementation_phases"]
    )
    assert "implement_rollback_evidence_store_contract" in (
        production_observability_plan_item["evidence"]["required_work_items"]
    )
    assert "alert_threshold_fixture_snapshot_passes" in (
        production_observability_plan_item["evidence"]["validation_gates"]
    )
    assert "retain_last_known_rollout_decision_log_reference" in (
        production_observability_plan_item["evidence"]["rollback_constraints"]
    )
    production_observability_approval_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][20]
    assert production_observability_approval_item["item_id"] == (
        "production_rollout_observability_implementation_execution_approval_contract_frozen"
    )
    assert production_observability_approval_item["evidence"]["surface"] == (
        "production_rollout_observability_implementation_execution_approval"
    )
    assert production_observability_approval_item["evidence"]["contract"] == (
        "production_rollout_observability_implementation_execution_approval_contract"
    )
    assert production_observability_approval_item["evidence"]["maturity"] == (
        "production_rollout_observability_implementation_execution_approval_contract_frozen_not_approved"
    )
    assert production_observability_approval_item["evidence"]["approval_status"] == "not_approved"
    assert production_observability_approval_item["evidence"]["execution_status"] == "not_started"
    assert production_observability_approval_item["evidence"]["implementation_status"] == "not_executed"
    assert production_observability_approval_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_observability_approval_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "observability_signal_contract_inventory_defined" in (
        production_observability_approval_item["evidence"]["approval_prerequisites"]
    )
    assert "rollback_evidence_store_contract_snapshot" in (
        production_observability_approval_item["evidence"]["evidence_requirements"]
    )
    assert "approval_evidence_manifest_complete" in (
        production_observability_approval_item["evidence"]["validation_gates"]
    )
    assert "approval_does_not_bind_real_monitoring_or_alerting_systems" in (
        production_observability_approval_item["evidence"]["rollback_guardrails"]
    )
    assert "no_execution_approval_granted" in production_observability_approval_item["evidence"]["non_goals"]
    production_grant_discussion_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][21]
    assert production_grant_discussion_item["item_id"] == (
        "production_execution_approval_grant_discussion_contract_frozen"
    )
    assert production_grant_discussion_item["evidence"]["surface"] == (
        "production_execution_approval_grant_discussion"
    )
    assert production_grant_discussion_item["evidence"]["contract"] == (
        "production_execution_approval_grant_discussion_contract"
    )
    assert production_grant_discussion_item["evidence"]["maturity"] == (
        "production_execution_approval_grant_discussion_contract_frozen_pending_grant_sequence"
    )
    assert production_grant_discussion_item["evidence"]["approval_owner"] == "rollout_gate"
    assert production_grant_discussion_item["evidence"]["discussion_status"] == "structured_pending"
    assert production_grant_discussion_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "production_io_implementation_execution_approval_contract" in (
        production_grant_discussion_item["evidence"]["approval_contracts"]
    )
    assert "production_io_implementation_execution_approval_grant" in (
        production_grant_discussion_item["evidence"]["required_grant_decisions"]
    )
    assert "grant_sequence_defined" in (
        production_grant_discussion_item["evidence"]["discussion_prerequisites"]
    )
    assert "review_rollout_observability_grant_scope_and_blockers" in (
        production_grant_discussion_item["evidence"]["discussion_agenda"]
    )
    assert "review_io_grant_evidence_pack_requirements" in (
        production_grant_discussion_item["evidence"]["discussion_agenda"]
    )
    assert "do_not_open_rollout_gate" in production_grant_discussion_item["evidence"]["blocked_actions"]
    assert "no_execution_approval_granted" in production_grant_discussion_item["evidence"]["non_goals"]
    assert production_grant_discussion_item["evidence"]["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )
    production_runtime_surfaces_closed_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][22]
    assert production_runtime_surfaces_closed_item["item_id"] == "production_runtime_surfaces_closed"
    assert production_runtime_surfaces_closed_item["status"] == "ready"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_rollout_observability_implementation_execution_approval_contract"
    ] == "production_rollout_observability_implementation_execution_approval_contract"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_rollout_observability_implementation_execution_approval_status"
    ] == "not_approved"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_rollout_observability_implementation_execution_status"
    ] == "not_started"
    assert "observability_schema_contract_tests_pass" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_rollout_observability_implementation_execution_approval_validation_gates"
        ]
    )
    assert "rollback_evidence_store_contract_snapshot" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_rollout_observability_implementation_execution_approval_evidence_requirements"
        ]
    )
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_execution_approval_grant_discussion_contract"
    ] == "production_execution_approval_grant_discussion_contract"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_execution_approval_grant_discussion_status"
    ] == "structured_pending"
    assert "grant_sequence_defined" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_execution_approval_grant_discussion_prerequisites"
        ]
    )
    assert "do_not_open_rollout_gate" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_execution_approval_grant_discussion_blocked_actions"
        ]
    )
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_execution_approval_grant_discussion_next_required_decision"
    ] == PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_contract"
    ] == "production_io_implementation_execution_approval_grant_evidence_contract"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_status"
    ] == "not_submitted"
    assert "source_sink_contract_inventory_manifest" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_io_implementation_execution_approval_grant_evidence_required_artifacts"
        ]
    )
    assert "do_not_grant_production_io_implementation_execution_approval" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_io_implementation_execution_approval_grant_evidence_blocked_actions"
        ]
    )
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    ] == "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_status"
    ] == "not_submitted"
    assert "do_not_mark_grant_evidence_submitted" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_blocked_actions"
        ]
    )
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_next_required_decision"
    ] == PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_status"
    ] == "not_submitted"
    assert "artifact_hash_integrity_report" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_required_artifacts"
        ]
    )
    assert "do_not_submit_artifact_manifest" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_blocked_actions"
        ]
    )
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_next_required_decision"
    ] == PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_status"
    ] == "not_submitted"
    assert "submission_evidence_payload_hash_integrity_report" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_required_artifacts"
        ]
    )
    assert "do_not_submit_artifact_manifest_submission_evidence" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_blocked_actions"
        ]
    )
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_next_required_decision"
    ] == PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_request_builder_draft_contract"
    ] == "production_request_builder_draft_contract"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_request_builder_draft_entrypoint"
    ] == "engine_v2.adapters.production.request_builder.build_production_request_draft"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_request_builder_draft_status"
    ] == "blocked_until_production_io_approval"
    rollout_implementation = production_runtime_surfaces_closed_item["evidence"]["rollout_implementation"]
    expected_rollout_fields = {
        "ai_entrypoint": "engine_v2.adapters.production.ai.run_ai_runtime",
        "approval_model": "ProductionRuntimeApproval",
        "broker_rule_profile_status": "implemented_in_repo_local_runtime",
        "calendar_corporate_action_status": "implemented_in_repo_local_runtime",
        "callable_surfaces": [
            "production_runtime_surface",
            "default_entrypoint_surface",
            "web_surface",
            "ai_surface",
        ],
        "default_entrypoint": "engine_v2.adapters.production.app.run_default_engine_entrypoint",
        "default_entrypoint_status": "callable_with_cutover_approval",
        "io_bundle_object": "ProductionIOBundle",
        "observability_status": "implemented_in_repo_local_runtime",
        "production_io_status": "implemented_in_repo_local_runtime",
        "production_runtime_status": "callable_with_explicit_approval",
        "remaining_blockers": [],
        "rules_entry_status": "compiled_rule_runtime_bundle_supported",
        "rollout_gate": "ready",
        "runtime_entrypoint": "engine_v2.adapters.production.runtime.run_production_runtime",
        "runtime_request_object": "ProductionRuntimeRequest",
        "runtime_result_object": "ProductionRuntimeResult",
        "web_entrypoint": "engine_v2.adapters.production.web.run_web_runtime",
    }
    for key, value in expected_rollout_fields.items():
        assert rollout_implementation[key] == value
    assert rollout_implementation["main_project_consumer_cutover_status"] == (
        "root_default_entrypoint_cutover_applied"
    )
    assert rollout_implementation["main_project_consumer_cutover_entrypoint"] == (
        "engine_v2.adapters.production.consumer_cutover.describe_main_project_consumer_cutover"
    )
    cutover = rollout_implementation["main_project_consumer_cutover"]
    assert cutover["first_patch_boundary"] == "session_engine_selector"
    assert cutover["first_patch_policy"] == "v1_default_v2_opt_in_mapper_landed"
    assert cutover["ordered_steps"][0]["consumer_surface"] == "main_project_session_engine_selector"
    assert cutover["ordered_steps"][1]["consumer_surface"] == "multi_start_diagnostics"
    assert cutover["ordered_steps"][-1]["consumer_surface"] == "root_default_entrypoint_cutover"
    assert cutover["default_entrypoint_cutover_approval_evidence"]["status"] == "submitted"
    assert (
        cutover["default_entrypoint_cutover_approval_evidence"]["default_switch_applied"]
        is True
    )
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_evidence_draft_contract"
    ] == "production_io_evidence_draft_contract"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_evidence_draft_entrypoint"
    ] == "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_io_evidence_draft_status"
    ] == "blocked_until_production_io_approval"
    assert "production_request_builder_draft_contract" in (
        production_runtime_surfaces_closed_item["evidence"]["production_runtime_frozen_child_contracts"]
    )
    assert "production_request_builder_draft_not_approved" in (
        production_runtime_surfaces_closed_item["evidence"]["remaining_blockers"]
    )
    default_entrypoint_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][23]
    assert default_entrypoint_item["item_id"] == "default_entrypoint_cutover_approved"
    assert default_entrypoint_item["status"] == "ready"
    assert default_entrypoint_item["evidence"] == {
        "adapter_gate_status": "ready",
        "default_entrypoint_surface": "callable_with_cutover_approval",
    }
    assert manifest["summary"]["cash_runtime_contract_case_count"] == 25
    assert manifest["summary"]["cash_runtime_contract_counts"] == {
        "benign_parity": 3,
        "divergence_only": 5,
        "divergence_then_convergence": 17,
    }
    assert manifest["summary"]["cash_runtime_contract_focus_counts"] == {
        "run_end_pending_proceeds_carry": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_reuse": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "settlement_lag_two_day_carry": 2,
    }
    assert manifest["summary"]["portfolio_runtime_contract_case_count"] == 10
    assert manifest["summary"]["portfolio_runtime_contract_counts"] == {
        "benign_parity": 5,
        "divergence_then_convergence": 5,
    }
    assert manifest["summary"]["portfolio_runtime_contract_focus_counts"] == {
        "rank_competition_candidate_filter": 3,
        "same_day_cash_chain_partial_fill": 2,
        "same_day_multi_order_funding_chain": 2,
        "topn_same_day_multi_order_funding_chain": 3,
    }
    assert manifest["summary"]["ledger_runtime_contract_case_count"] == 35
    assert manifest["summary"]["ledger_runtime_contract_counts"] == {
        "benign_parity": 8,
        "divergence_only": 5,
        "divergence_then_convergence": 22,
    }
    assert manifest["summary"]["ledger_runtime_contract_focus_counts"] == {
        "rank_competition_candidate_filter": 3,
        "run_end_pending_proceeds_carry": 2,
        "same_day_cash_chain_partial_fill": 2,
        "same_day_multi_order_funding_chain": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_reuse": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "settlement_lag_two_day_carry": 2,
        "topn_same_day_multi_order_funding_chain": 3,
    }
    assert manifest["summary"]["execution_runtime_contract_case_count"] == 42
    assert manifest["summary"]["execution_runtime_contract_counts"] == {
        "benign_parity": 4,
        "divergence_only": 38,
    }
    assert manifest["summary"]["execution_runtime_contract_focus_counts"] == {
        "minimum_order_intent_runtime": 6,
        "open_only_liquidity_guardrail": 12,
        "pure_orderbook_price_path": 12,
        "sell_side_position_limit_guardrail": 1,
        "shared_bar_liquidity_queue": 1,
        "side_specific_limit_marketability": 10,
    }
    assert manifest["summary"]["control_runtime_contract_case_count"] == 34
    assert manifest["summary"]["control_runtime_contract_counts"] == {
        "benign_parity": 34,
    }
    assert manifest["summary"]["control_runtime_contract_focus_counts"] == {
        "control_event_acknowledgement": 2,
        "mixed_cancel_terminal_branch": 3,
        "mixed_lineage_runtime": 4,
        "post_cancel_target_resolution": 2,
        "queue_priority_lineage_semantics": 2,
        "stale_lineage_ignore": 3,
        "terminal_higher_order_multibranch": 6,
        "terminal_target_boundary": 2,
        "terminal_target_kind_action_matrix": 6,
        "terminal_target_precedence": 4,
    }
    assert manifest["summary"]["runtime_contract_case_count"] == 111
    assert manifest["summary"]["runtime_contract_counts"] == {
        "benign_parity": 46,
        "divergence_only": 43,
        "divergence_then_convergence": 22,
    }
    assert manifest["summary"]["runtime_contract_focus_counts"] == {
        "control_event_acknowledgement": 2,
        "minimum_order_intent_runtime": 6,
        "mixed_cancel_terminal_branch": 3,
        "mixed_lineage_runtime": 4,
        "open_only_liquidity_guardrail": 12,
        "post_cancel_target_resolution": 2,
        "pure_orderbook_price_path": 12,
        "queue_priority_lineage_semantics": 2,
        "rank_competition_candidate_filter": 3,
        "run_end_pending_proceeds_carry": 2,
        "same_day_cash_chain_partial_fill": 2,
        "same_day_multi_order_funding_chain": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_reuse": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "sell_side_position_limit_guardrail": 1,
        "settlement_lag_two_day_carry": 2,
        "shared_bar_liquidity_queue": 1,
        "side_specific_limit_marketability": 10,
        "stale_lineage_ignore": 3,
        "terminal_higher_order_multibranch": 6,
        "terminal_target_boundary": 2,
        "terminal_target_kind_action_matrix": 6,
        "terminal_target_precedence": 4,
        "topn_same_day_multi_order_funding_chain": 3,
    }
    assert manifest["summary"]["replace_gate_contract_case_count"] == 117
    assert manifest["summary"]["replace_gate_contract_counts"] == {
        "benign_parity": 52,
        "divergence_only": 43,
        "divergence_then_convergence": 22,
    }
    assert manifest["summary"]["replace_gate_contract_focus_counts"] == {
        "baseline_parity_floor": 6,
        "control_event_acknowledgement": 2,
        "minimum_order_intent_runtime": 6,
        "mixed_cancel_terminal_branch": 3,
        "mixed_lineage_runtime": 4,
        "open_only_liquidity_guardrail": 12,
        "post_cancel_target_resolution": 2,
        "pure_orderbook_price_path": 12,
        "queue_priority_lineage_semantics": 2,
        "rank_competition_candidate_filter": 3,
        "run_end_pending_proceeds_carry": 2,
        "same_day_cash_chain_partial_fill": 2,
        "same_day_multi_order_funding_chain": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_reuse": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "sell_side_position_limit_guardrail": 1,
        "settlement_lag_two_day_carry": 2,
        "shared_bar_liquidity_queue": 1,
        "side_specific_limit_marketability": 10,
        "stale_lineage_ignore": 3,
        "terminal_higher_order_multibranch": 6,
        "terminal_target_boundary": 2,
        "terminal_target_kind_action_matrix": 6,
        "terminal_target_precedence": 4,
        "topn_same_day_multi_order_funding_chain": 3,
    }
    assert manifest["summary"]["exact_order_cash_runtime_contract_case_count"] == 9
    assert manifest["summary"]["exact_order_cash_runtime_contract_counts"] == {
        "benign_parity": 1,
        "divergence_only": 2,
        "divergence_then_convergence": 6,
    }
    assert manifest["summary"]["exact_order_cash_runtime_contract_focus_counts"] == {
        "run_end_pending_proceeds_carry": 1,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 1,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 1,
        "same_day_proceeds_partial_reuse_settlement_mix": 1,
        "same_day_proceeds_pending_bucket_order": 1,
        "same_day_proceeds_reuse": 1,
        "same_day_proceeds_run_end_carry": 1,
        "same_day_proceeds_settlement_lag_runtime": 1,
        "settlement_lag_two_day_carry": 1,
    }
    assert manifest["summary"]["exact_order_portfolio_runtime_contract_case_count"] == 4
    assert manifest["summary"]["exact_order_portfolio_runtime_contract_counts"] == {
        "benign_parity": 2,
        "divergence_then_convergence": 2,
    }
    assert manifest["summary"]["exact_order_portfolio_runtime_contract_focus_counts"] == {
        "rank_competition_candidate_filter": 1,
        "same_day_cash_chain_partial_fill": 1,
        "same_day_multi_order_funding_chain": 1,
        "topn_same_day_multi_order_funding_chain": 1,
    }
    assert manifest["summary"]["exact_order_execution_runtime_contract_case_count"] == 14
    assert manifest["summary"]["exact_order_execution_runtime_contract_counts"] == {
        "benign_parity": 2,
        "divergence_only": 12,
    }
    assert manifest["summary"]["exact_order_execution_runtime_contract_focus_counts"] == {
        "minimum_order_intent_runtime": 2,
        "open_only_liquidity_guardrail": 4,
        "pure_orderbook_price_path": 4,
        "side_specific_limit_marketability": 4,
    }
    assert manifest["summary"]["exact_order_bridge_contract_case_count"] == 27
    assert manifest["summary"]["exact_order_bridge_contract_counts"] == {
        "benign_parity": 5,
        "divergence_only": 14,
        "divergence_then_convergence": 8,
    }
    assert manifest["summary"]["exact_order_bridge_contract_focus_counts"] == {
        "cash_runtime_bridge": 9,
        "execution_runtime_bridge": 14,
        "portfolio_runtime_bridge": 4,
    }
    assert manifest["summary"]["exact_order_multi_order_contract_case_count"] == 2
    assert manifest["summary"]["exact_order_multi_order_contract_counts"] == {
        "benign_parity": 1,
        "divergence_then_convergence": 1,
    }
    assert manifest["summary"]["exact_order_multi_order_contract_focus_counts"] == {
        "same_day_cash_chain_partial_fill": 1,
        "same_day_multi_order_funding_chain": 1,
    }
    assert manifest["summary"]["coverage_counts"]["portfolio_shape"] == {
        "multi_order_same_day_cash_chain": 2,
        "multi_order_same_day_funding_chain": 2,
        "multi_order_shared_bar_liquidity_queue": 1,
        "multi_symbol_exact_order_rank_competition": 1,
        "multi_symbol_exact_order_rotation": 7,
        "multi_symbol_rank_competition": 2,
        "multi_symbol_topn_rotation": 14,
        "multi_symbol_topn_same_day_funding_chain": 3,
        "single_symbol": 32,
        "single_symbol_fok_insufficient_depth": 3,
        "single_symbol_gtc_cancel_ack": 1,
        "single_symbol_gtc_modify_ack": 1,
        "single_symbol_gtc_modify_replace_cancel_same_day": 1,
        "single_symbol_gtc_modify_replace_crossover": 1,
        "single_symbol_gtc_multi_modify_cancel": 1,
        "single_symbol_gtc_multi_replace_chain": 1,
        "single_symbol_gtc_post_cancel_future_incompatible_target_modify_rejected": 1,
        "single_symbol_gtc_post_cancel_future_incompatible_target_replace_rejected": 1,
        "single_symbol_gtc_post_cancel_future_target_cancel_rejected": 1,
        "single_symbol_gtc_post_cancel_future_target_modify_rejected": 1,
        "single_symbol_gtc_post_cancel_future_target_replace_rejected": 1,
        "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected": 1,
        "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected": 1,
        "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected": 1,
        "single_symbol_gtc_post_cancel_future_unsupported_target_cancel_rejected": 1,
        "single_symbol_gtc_post_cancel_missing_target_cancel_rejected": 1,
        "single_symbol_gtc_post_cancel_missing_target_replace_rejected": 1,
        "single_symbol_gtc_post_cancel_missing_target_modify_rejected": 1,
        "single_symbol_gtc_post_cancel_unsupported_target_cancel_rejected": 1,
        "single_symbol_gtc_post_cancel_unsupported_target_modify_rejected": 1,
        "single_symbol_gtc_post_cancel_unsupported_target_replace_rejected": 1,
        "single_symbol_gtc_replace_cancel_incompatible_stale_root_replace_rejected": 1,
        "single_symbol_gtc_replace_cancel_stale_root_rejected": 1,
        "single_symbol_gtc_replace_cancel_stale_root_replace_rejected": 1,
        "single_symbol_gtc_replace_modify_cancel_inactive_leaf_rejected": 1,
        "single_symbol_gtc_replace_modify_cancel_inactive_leaf_replace_rejected": 1,
        "single_symbol_gtc_queue_priority": 1,
        "single_symbol_gtc_replace_modify_cancel_residual": 1,
        "single_symbol_gtc_replace_modify_residual": 1,
        "single_symbol_gtc_replace_cancel_leaf": 1,
        "single_symbol_gtc_replace_priority_reset": 1,
        "single_symbol_gtc_stale_cancel_ignore": 1,
        "single_symbol_gtc_stale_competing_replace": 1,
        "single_symbol_gtc_stale_modify_ignore": 1,
        "single_symbol_limit_day_buy_not_marketable": 2,
        "single_symbol_limit_day_sell_not_marketable": 3,
        "single_symbol_limit_gtc_later_bar_cross": 3,
        "single_symbol_limit_ioc_buy_not_marketable": 3,
        "single_symbol_limit_ioc_sell_not_marketable": 2,
        "single_symbol_pending_proceeds_run_end": 1,
        "single_symbol_position_limit_guardrail": 1,
        "single_symbol_settlement_lag_runtime": 1,
    }
    assert manifest["summary"]["coverage_counts"]["trade_pattern"] == {
        "limit_day_buy_not_marketable": 2,
        "limit_day_sell_not_marketable": 3,
        "fok_insufficient_depth": 3,
        "gtc_cancel_ack": 1,
        "gtc_modify_in_place": 1,
        "gtc_modify_replace_cancel_same_day": 1,
        "gtc_modify_then_replace_same_day": 1,
        "gtc_multi_modify_then_cancel": 1,
        "gtc_multi_replace_chain": 1,
        "gtc_post_cancel_future_incompatible_target_modify_rejected": 1,
        "gtc_post_cancel_future_incompatible_target_replace_rejected": 1,
        "gtc_post_cancel_future_target_cancel_rejected": 1,
        "gtc_post_cancel_future_target_modify_rejected": 1,
        "gtc_post_cancel_future_target_replace_rejected": 1,
        "gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected": 1,
        "gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected": 1,
        "gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected": 1,
        "gtc_post_cancel_future_unsupported_target_cancel_rejected": 1,
        "gtc_post_cancel_missing_target_cancel_rejected": 1,
        "gtc_post_cancel_missing_target_replace_rejected": 1,
        "gtc_post_cancel_missing_target_modify_rejected": 1,
        "gtc_post_cancel_unsupported_target_cancel_rejected": 1,
        "gtc_post_cancel_unsupported_target_modify_rejected": 1,
        "gtc_post_cancel_unsupported_target_replace_rejected": 1,
        "gtc_replace_cancel_incompatible_stale_root_replace_rejected": 1,
        "gtc_replace_cancel_stale_root_rejected": 1,
        "gtc_replace_cancel_stale_root_replace_rejected": 1,
        "gtc_replace_modify_cancel_inactive_leaf_rejected": 1,
        "gtc_replace_modify_cancel_inactive_leaf_replace_rejected": 1,
        "gtc_replace_modify_cancel_residual": 1,
        "gtc_replace_modify_residual": 1,
        "gtc_replace_priority_reset": 1,
        "gtc_replace_then_cancel_new_leaf": 1,
        "gtc_resting_queue": 1,
        "gtc_stale_cancel_ignored": 1,
        "gtc_stale_competing_replace_ignored": 1,
        "gtc_stale_modify_ignored": 1,
        "hold": 17,
        "limit_gtc_later_bar_cross": 3,
        "limit_ioc_buy_not_marketable": 3,
        "limit_ioc_sell_not_marketable": 2,
        "round_trip": 23,
        "run_end_pending_proceeds_carry": 2,
        "same_day_multi_order_funding_chain": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "settlement_lag_two_day_carry": 2,
        "topn_same_day_multi_order_funding_chain": 3,
    }
    assert manifest["summary"]["coverage_counts"]["cash_shape"] == {
        "cash_limit_partial_fill": 3,
        "day_single_bar_expiry": 5,
        "fok_full_or_kill": 3,
        "full_fill": 69,
        "ioc_immediate_cancel": 5,
        "run_end_pending_proceeds_carry": 2,
        "same_day_cash_chain_partial_fill": 2,
        "same_day_multi_order_funding_chain": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_reuse": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "settlement_lag_two_day_carry": 2,
        "topn_same_day_multi_order_funding_chain": 3,
    }
    assert manifest["summary"]["coverage_counts"]["orderbook_shape"] == {
        "ask_spread": 3,
        "bid_ask_spread": 3,
        "day_ask_above_limit": 2,
        "day_bid_below_limit": 3,
        "fok_multi_level_ask_depth": 3,
        "ioc_ask_above_limit": 3,
        "ioc_bid_below_limit": 2,
        "later_bar_limit_cross": 3,
        "multi_level_ask_depth_vwap": 3,
        "neutral_bid_ask": 2,
        "open_only": 66,
        "open_only_volume_cap": 12,
        "sell_bid_depth_vwap": 3,
        "sell_open_only_volume_cap": 3,
        "sell_zero_volume_open_only": 3,
        "zero_volume_open_only": 3,
    }
    assert manifest["summary"]["unsupported_section_counts"] == {}
    first_case = manifest["cases"][0]
    assert first_case["case_id"] == "legacy_next_open_ask_spread_cash_limit_hold_divergence"
    assert first_case["case_status"] == "intentional_divergence_verified"
    assert first_case["comparison_status"] == "verified"
    assert first_case["intentional_divergence_status"] == "verified"
    assert first_case["coverage"]["cash_shape"] == "cash_limit_partial_fill"
    assert first_case["cash_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["cash_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["portfolio_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["portfolio_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["ledger_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["ledger_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["execution_runtime_contract"]["kind"] == "divergence_only"
    assert first_case["execution_runtime_contract"]["focus"] == "pure_orderbook_price_path"
    assert first_case["control_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["control_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["runtime_contract"]["kind"] == "divergence_only"
    assert first_case["runtime_contract"]["focus"] == "pure_orderbook_price_path"
    assert first_case["replace_gate_contract"]["kind"] == "divergence_only"
    assert first_case["replace_gate_contract"]["focus"] == "pure_orderbook_price_path"
    assert first_case["exact_order_cash_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["exact_order_cash_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["exact_order_portfolio_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["exact_order_portfolio_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["exact_order_execution_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["exact_order_execution_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["exact_order_bridge_contract"]["kind"] == "not_applicable"
    assert first_case["exact_order_bridge_contract"]["focus"] == "not_applicable"
    assert first_case["exact_order_multi_order_contract"]["kind"] == "not_applicable"
    assert first_case["exact_order_multi_order_contract"]["focus"] == "not_applicable"
    assert first_case["unsupported_reason_codes"] == {}
    assert first_case["unexpected_bug_checks"] == []
    assert first_case["artifacts"]["case_manifest"] == (
        "legacy_next_open_ask_spread_cash_limit_hold_divergence/case_manifest.json"
    )
    assert first_case["artifacts"]["shadow_diff"] == (
        "legacy_next_open_ask_spread_cash_limit_hold_divergence/shadow_diff.json"
    )
