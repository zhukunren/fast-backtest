from __future__ import annotations

import importlib

import pandas as pd
import pytest

from engine_v2 import EngineRequest, RunSpec
from engine_v2.accounting import LongOnlyAccountingPolicy
from engine_v2.adapters import (
    ProductionBrokerRuleProfileContract,
    ProductionBrokerRuleProfileImplementationExecutionApprovalContract,
    ProductionBrokerRuleProfileImplementationPlanContract,
    ProductionCalendarCorporateActionAdapterContract,
    ProductionCalendarCorporateActionImplementationExecutionApprovalContract,
    ProductionCalendarCorporateActionImplementationPlanContract,
    ProductionExecutionApprovalGrantDiscussionContract,
    ProductionIOAdapterContract,
    ProductionIOImplementationExecutionApprovalContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract,
    ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract,
    ProductionIOImplementationPlanContract,
    ProductionRolloutObservabilityContract,
    ProductionRolloutObservabilityImplementationExecutionApprovalContract,
    ProductionRolloutObservabilityImplementationPlanContract,
    ProductionRuntimeConsumerOwnershipContract,
    ProductionRuntimeImplementationBoundaryContract,
    ProductionRuntimeSurfaceContract,
    RuntimeAdapterRequest,
    RuntimeAdapterResult,
    RuntimeSurfaceContract,
    describe_production_broker_rule_profile_contract,
    describe_production_broker_rule_profile_implementation_execution_approval_contract,
    describe_production_broker_rule_profile_implementation_plan_contract,
    describe_production_calendar_corporate_action_adapter_contract,
    describe_production_calendar_corporate_action_implementation_execution_approval_contract,
    describe_production_calendar_corporate_action_implementation_plan_contract,
    describe_production_execution_approval_grant_discussion_contract,
    describe_production_io_adapter_contract,
    describe_production_io_implementation_execution_approval_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract,
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract,
    describe_production_io_implementation_plan_contract,
    describe_production_rollout_observability_contract,
    describe_production_rollout_observability_implementation_execution_approval_contract,
    describe_production_rollout_observability_implementation_plan_contract,
    describe_production_runtime_consumer_ownership_contract,
    describe_production_runtime_implementation_boundary_contract,
    describe_production_runtime_surface_contract,
    describe_runtime_surface_contract,
    run_runtime_adapter,
)
from engine_v2.adapters.production_contracts import (
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract as describe_production_io_submission_evidence_submission_contract_from_split,
)
from engine_v2.adapters.production_io_contracts import (
    describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract as describe_production_io_submission_evidence_submission_contract_from_io_split,
)
from engine_v2.adapters.production_runtime_contracts import (
    describe_production_runtime_surface_contract as describe_production_runtime_surface_contract_from_runtime_split,
)
from engine_v2.adapters.runtime import (
    describe_production_runtime_surface_contract as describe_production_runtime_surface_contract_from_runtime,
)
from engine_v2.analytics import DefaultAnalyticsPolicy
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionTiming, Frequency
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
from engine_v2.portfolio import TopNEqualWeightPortfolioPolicy
from engine_v2.strategy import LegacySignalAdapter


pytestmark = pytest.mark.unit


PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION = (
    "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt"
)


@pytest.mark.parametrize(
    "module_name",
    [
        "engine_v2.adapters.production_boundary_contracts",
        "engine_v2.adapters.production_io_evidence",
        "engine_v2.adapters.production_io_contracts",
        "engine_v2.adapters.production_request_builder",
        "engine_v2.adapters.production_runtime_contracts",
        "engine_v2.adapters.production_contracts",
        "engine_v2.adapters.runtime",
        "engine_v2.adapters",
    ],
)
def test_adapter_public_all_exports_resolve(module_name: str) -> None:
    module = importlib.import_module(module_name)

    missing = [name for name in module.__all__ if not hasattr(module, name)]

    assert missing == []


def test_production_io_describe_reexports_match_split_manifests() -> None:
    split_module = importlib.import_module("engine_v2.adapters.production_io_contracts")
    reexport_modules = [
        importlib.import_module("engine_v2.adapters.production_contracts"),
        importlib.import_module("engine_v2.adapters.runtime"),
        importlib.import_module("engine_v2.adapters"),
    ]
    describe_names = [
        name
        for name in split_module.__all__
        if name.startswith("describe_production_io_")
    ]

    for name in describe_names:
        split_manifest = getattr(split_module, name)().to_manifest()
        for module in reexport_modules:
            assert getattr(module, name)().to_manifest() == split_manifest


def test_production_boundary_describe_reexports_match_split_manifests() -> None:
    split_module = importlib.import_module("engine_v2.adapters.production_boundary_contracts")
    reexport_modules = [
        importlib.import_module("engine_v2.adapters.production_contracts"),
        importlib.import_module("engine_v2.adapters.runtime"),
        importlib.import_module("engine_v2.adapters"),
    ]
    describe_names = [
        name
        for name in split_module.__all__
        if name.startswith("describe_production_calendar_")
        or name.startswith("describe_production_broker_")
        or name.startswith("describe_production_rollout_")
    ]

    for name in describe_names:
        split_manifest = getattr(split_module, name)().to_manifest()
        for module in reexport_modules:
            assert getattr(module, name)().to_manifest() == split_manifest


def test_production_runtime_describe_reexports_match_split_manifests() -> None:
    split_module = importlib.import_module("engine_v2.adapters.production_runtime_contracts")
    reexport_modules = [
        importlib.import_module("engine_v2.adapters.production_contracts"),
        importlib.import_module("engine_v2.adapters.runtime"),
        importlib.import_module("engine_v2.adapters"),
    ]
    describe_names = [
        name
        for name in split_module.__all__
        if name.startswith("describe_production_runtime_")
        or name.startswith("describe_production_execution_")
    ]

    for name in describe_names:
        split_manifest = getattr(split_module, name)().to_manifest()
        for module in reexport_modules:
            assert getattr(module, name)().to_manifest() == split_manifest


def _make_request() -> EngineRequest:
    market_data = MarketDataBundle(
        prices=PricePanel(
            frames={
                "AAA.SZ": pd.DataFrame(
                    {
                        "trade_date": [
                            pd.Timestamp("2024-01-02"),
                            pd.Timestamp("2024-01-03"),
                            pd.Timestamp("2024-01-04"),
                        ],
                        "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                        "direction": ["buy", "", ""],
                        "score": [3.0, 0.0, 0.0],
                        "open": [10.0, 10.0, 11.0],
                        "close": [10.0, 10.0, 11.0],
                        "volume": [1000, 1000, 1000],
                    }
                )
            }
        ),
        calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
    )
    return EngineRequest(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-04",
            universe=("AAA.SZ",),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=10_000.0,
        ),
        strategy=LegacySignalAdapter(legacy_strategy=lambda df: df),
        market_data=market_data,
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1),
        execution_policy=LongOnlyNextOpenExecutionPolicy(),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )


def _assert_production_approval_descriptor_closed(
    contract: object,
    *,
    surface: str,
    invocation_policy: str,
    next_required_decision: str,
) -> dict[str, object]:
    assert contract.approval_status == "not_approved"  # type: ignore[attr-defined]
    assert contract.execution_status == "not_started"  # type: ignore[attr-defined]
    assert contract.implementation_status == "not_executed"  # type: ignore[attr-defined]
    assert contract.implementation_entrypoint == "not_implemented"  # type: ignore[attr-defined]
    assert contract.callable_entrypoint == "not_open"  # type: ignore[attr-defined]
    assert contract.invocation_policy == invocation_policy  # type: ignore[attr-defined]
    assert contract.rollout_gate == "not_ready"  # type: ignore[attr-defined]
    assert "approval_does_not_open_default_entrypoint" in contract.rollback_guardrails  # type: ignore[attr-defined]
    assert "no_execution_approval_granted" in contract.non_goals  # type: ignore[attr-defined]
    assert "main_project_runtime_chain" in contract.blocked_callers  # type: ignore[attr-defined]

    manifest = contract.to_manifest()  # type: ignore[attr-defined]
    assert manifest["surface"] == surface
    assert manifest["approval_status"] == "not_approved"
    assert manifest["execution_status"] == "not_started"
    assert manifest["implementation_status"] == "not_executed"
    assert manifest["implementation_entrypoint"] == "not_implemented"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["approval_prerequisites"] == list(contract.approval_prerequisites)  # type: ignore[attr-defined]
    assert manifest["evidence_requirements"] == list(contract.evidence_requirements)  # type: ignore[attr-defined]
    assert manifest["validation_gates"] == list(contract.validation_gates)  # type: ignore[attr-defined]
    assert manifest["rollback_guardrails"] == list(contract.rollback_guardrails)  # type: ignore[attr-defined]
    assert manifest["non_goals"] == list(contract.non_goals)  # type: ignore[attr-defined]
    assert manifest["open_items"] == list(contract.open_items)  # type: ignore[attr-defined]
    assert manifest["blocked_callers"] == list(contract.blocked_callers)  # type: ignore[attr-defined]
    assert manifest["next_required_decision"] == next_required_decision
    return manifest


def test_runtime_adapter_runs_non_fixed_engine_request() -> None:
    request = RuntimeAdapterRequest(engine_request=_make_request())

    result = run_runtime_adapter(request)

    assert isinstance(result, RuntimeAdapterResult)
    assert result.surface == "v2_internal_non_fixed_runtime_adapter"
    assert result.run_result.request is request.engine_request
    assert result.run_id.startswith("engine_v2:")
    assert result.order_count == 1
    assert result.fill_count == 1
    assert result.ledger_row_count == 3
    assert result.position_count == 1
    assert result.rejection_count == 0
    assert result.has_activity is True
    assert result.diagnostics["status"] == "ok"


def test_production_descriptor_split_preserves_runtime_reexport() -> None:
    split_contract = describe_production_runtime_surface_contract_from_runtime_split()
    runtime_reexport_contract = describe_production_runtime_surface_contract_from_runtime()

    assert split_contract.to_manifest() == runtime_reexport_contract.to_manifest()


def test_production_io_descriptor_split_preserves_compat_reexport() -> None:
    split_contract = describe_production_io_submission_evidence_submission_contract_from_io_split()
    compat_contract = describe_production_io_submission_evidence_submission_contract_from_split()

    assert split_contract.to_manifest() == compat_contract.to_manifest()


def test_runtime_surface_contract_freezes_internal_boundary() -> None:
    contract = describe_runtime_surface_contract()

    assert isinstance(contract, RuntimeSurfaceContract)
    assert contract.surface == "v2_internal_non_fixed_runtime_adapter"
    assert contract.contract == "RuntimeAdapterRequest_to_RuntimeAdapterResult"
    assert contract.maturity == "internal_runtime_surface_contract_frozen"
    assert contract.request_payload == "EngineRequest"
    assert contract.result_object == "RuntimeAdapterResult"
    assert contract.entrypoint == "engine_v2.adapters.runtime.run_runtime_adapter"
    assert contract.underlying_runner == "run_backtest_v2"
    assert contract.result_count_fields == (
        "order_count",
        "fill_count",
        "event_count",
        "ledger_row_count",
        "position_count",
        "rejection_count",
    )
    assert contract.rollout_gate == "not_ready"
    assert contract.production_runtime_surface == "not_open"
    assert contract.default_entrypoint_surface == "not_open"
    assert "production_runtime_surface" in contract.blocked_surfaces
    assert "default_entrypoint_surface" in contract.blocked_surfaces
    assert "web_surface" in contract.blocked_surfaces
    assert "ai_surface" in contract.blocked_surfaces

    manifest = contract.to_manifest()
    assert manifest["surface"] == "v2_internal_non_fixed_runtime_adapter"
    assert manifest["result_count_fields"] == list(contract.result_count_fields)
    assert manifest["blocked_surfaces"] == list(contract.blocked_surfaces)
    assert manifest["consumer_policy"] == "v2_internal_only_until_rollout_gate_opens"


def test_production_runtime_surface_contract_freezes_rollout_closed_descriptor() -> None:
    contract = describe_production_runtime_surface_contract()

    assert isinstance(contract, ProductionRuntimeSurfaceContract)
    assert contract.surface == "production_runtime_surface"
    assert contract.contract == "production_runtime_surface_contract"
    assert contract.maturity == "production_runtime_surface_contract_frozen_rollout_closed"
    assert contract.depends_on_surface == "v2_internal_non_fixed_runtime_adapter"
    assert contract.depends_on_contract == "RuntimeAdapterRequest_to_RuntimeAdapterResult"
    assert contract.request_payload == "EngineRequest"
    assert contract.result_payload == "RunResult"
    assert contract.internal_adapter_entrypoint == "engine_v2.adapters.runtime.run_runtime_adapter"
    assert contract.underlying_runner == "run_backtest_v2"
    assert contract.callable_entrypoint == "not_open"
    assert contract.implementation_boundary_contract == "production_runtime_implementation_boundary_contract"
    assert contract.consumer_ownership_contract == "production_runtime_consumer_ownership_contract"
    assert contract.request_builder_draft_contract == "production_request_builder_draft_contract"
    assert contract.request_builder_draft_entrypoint == (
        "engine_v2.adapters.production_request_builder.build_production_request_draft"
    )
    assert contract.request_builder_draft_status == "blocked_until_production_io_approval"
    assert contract.frozen_child_contracts == (
        "production_runtime_implementation_boundary_contract",
        "production_runtime_consumer_ownership_contract",
        "production_request_builder_draft_contract",
    )
    assert contract.adapter_gate == "ready"
    assert contract.rollout_gate == "not_ready"
    assert contract.production_runtime_surface == "contract_frozen_not_open"
    assert contract.default_entrypoint_surface == "not_open"
    assert contract.main_project_runtime_chain == "not_open"
    assert contract.consumer_policy == "contract_descriptor_only_no_runtime_invocation"
    assert "production_io_boundary" in contract.required_boundaries
    assert "calendar_corporate_action_boundary" in contract.required_boundaries
    assert "margin_short_borrow_house_rule_boundary" in contract.required_boundaries
    assert "global_expected_parity_scope_decision" in contract.required_boundaries
    assert "production_io_adapter_not_implemented" in contract.remaining_blockers
    assert "production_io_implementation_plan_not_executed" in contract.remaining_blockers
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted"
        in contract.remaining_blockers
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted"
        in contract.remaining_blockers
    )
    assert "production_io_implementation_execution_approval_not_granted" in contract.remaining_blockers
    assert "production_request_builder_draft_not_approved" in contract.remaining_blockers
    assert "trading_calendar_corporate_action_adapter_not_implemented" in contract.remaining_blockers
    assert (
        "production_calendar_corporate_action_implementation_plan_not_executed"
        in contract.remaining_blockers
    )
    assert (
        "production_calendar_corporate_action_implementation_execution_approval_not_granted"
        in contract.remaining_blockers
    )
    assert "broker_rule_profile_not_implemented" in contract.remaining_blockers
    assert "production_broker_rule_profile_implementation_plan_not_executed" in contract.remaining_blockers
    assert (
        "production_broker_rule_profile_implementation_execution_approval_not_granted"
        in contract.remaining_blockers
    )
    assert "production_rollout_observability_implementation_plan_not_executed" in contract.remaining_blockers
    assert (
        "production_rollout_observability_implementation_execution_approval_not_granted"
        in contract.remaining_blockers
    )
    assert "main_project_consumer_invocation_not_approved" in contract.remaining_blockers
    assert "rollout_gate_not_ready" in contract.remaining_blockers
    assert "main_project_runtime_chain" in contract.blocked_callers
    assert "web_surface" in contract.blocked_callers
    assert "production_runtime_surface" in contract.blocked_runtime_surfaces

    manifest = contract.to_manifest()
    assert manifest["surface"] == "production_runtime_surface"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["implementation_boundary_contract"] == contract.implementation_boundary_contract
    assert manifest["consumer_ownership_contract"] == contract.consumer_ownership_contract
    assert manifest["request_builder_draft_contract"] == contract.request_builder_draft_contract
    assert manifest["request_builder_draft_entrypoint"] == contract.request_builder_draft_entrypoint
    assert manifest["request_builder_draft_status"] == "blocked_until_production_io_approval"
    assert manifest["frozen_child_contracts"] == list(contract.frozen_child_contracts)
    assert manifest["required_boundaries"] == list(contract.required_boundaries)
    assert manifest["remaining_blockers"] == list(contract.remaining_blockers)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["approval_grant_discussion_contract"] == (
        "production_execution_approval_grant_discussion_contract"
    )
    assert manifest["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )


def test_production_runtime_implementation_boundary_contract_freezes_non_callable_plan() -> None:
    contract = describe_production_runtime_implementation_boundary_contract()

    assert isinstance(contract, ProductionRuntimeImplementationBoundaryContract)
    assert contract.surface == "production_runtime_surface"
    assert contract.contract == "production_runtime_implementation_boundary_contract"
    assert contract.maturity == "production_runtime_implementation_boundary_contract_frozen_rollout_closed"
    assert contract.depends_on_contract == "production_runtime_surface_contract"
    assert contract.internal_adapter_surface == "v2_internal_non_fixed_runtime_adapter"
    assert contract.internal_adapter_entrypoint == "engine_v2.adapters.runtime.run_runtime_adapter"
    assert contract.underlying_runner == "run_backtest_v2"
    assert contract.implementation_entrypoint == "not_implemented"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == "descriptor_only_no_runtime_invocation"
    assert contract.rollout_gate == "not_ready"
    assert "production_request_validation_boundary" in contract.boundary_components
    assert "production_io_adapter_boundary" in contract.boundary_components
    assert "trading_calendar_corporate_action_adapter_boundary" in contract.boundary_components
    assert "broker_rule_profile_boundary" in contract.boundary_components
    assert contract.production_io_adapter_contract == "production_io_adapter_contract"
    assert contract.production_io_implementation_plan_contract == "production_io_implementation_plan_contract"
    assert contract.production_io_implementation_execution_approval_contract == (
        "production_io_implementation_execution_approval_contract"
    )
    assert contract.production_io_implementation_execution_approval_grant_evidence_contract == (
        "production_io_implementation_execution_approval_grant_evidence_contract"
    )
    assert (
        contract.production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract
        == "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    )
    assert (
        contract.production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract
        == "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert (
        contract.production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract
        == "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert (
        contract.production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract
        == "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_contract"
    )
    assert (
        contract.production_request_builder_draft_contract
        == "production_request_builder_draft_contract"
    )
    assert contract.production_request_builder_draft_entrypoint == (
        "engine_v2.adapters.production_request_builder.build_production_request_draft"
    )
    assert contract.production_request_builder_draft_status == (
        "blocked_until_production_io_approval"
    )
    assert contract.production_calendar_corporate_action_adapter_contract == (
        "production_calendar_corporate_action_adapter_contract"
    )
    assert contract.production_calendar_corporate_action_implementation_plan_contract == (
        "production_calendar_corporate_action_implementation_plan_contract"
    )
    assert contract.production_calendar_corporate_action_implementation_execution_approval_contract == (
        "production_calendar_corporate_action_implementation_execution_approval_contract"
    )
    assert contract.production_broker_rule_profile_contract == "production_broker_rule_profile_contract"
    assert contract.production_broker_rule_profile_implementation_plan_contract == (
        "production_broker_rule_profile_implementation_plan_contract"
    )
    assert contract.production_broker_rule_profile_implementation_execution_approval_contract == (
        "production_broker_rule_profile_implementation_execution_approval_contract"
    )
    assert contract.production_rollout_observability_contract == "production_rollout_observability_contract"
    assert contract.production_rollout_observability_implementation_plan_contract == (
        "production_rollout_observability_implementation_plan_contract"
    )
    assert contract.production_rollout_observability_implementation_execution_approval_contract == (
        "production_rollout_observability_implementation_execution_approval_contract"
    )
    assert contract.production_execution_approval_grant_discussion_contract == (
        "production_execution_approval_grant_discussion_contract"
    )
    assert contract.frozen_child_contracts == (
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
    )
    assert "production_io_adapter_not_implemented" in contract.open_implementation_items
    assert "production_io_implementation_plan_not_executed" in contract.open_implementation_items
    assert (
        "production_io_implementation_execution_approval_not_granted"
        in contract.open_implementation_items
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted"
        in contract.open_implementation_items
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted"
        in contract.open_implementation_items
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt_not_recorded"
        in contract.open_implementation_items
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted"
        in contract.open_implementation_items
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_not_submitted"
        in contract.open_implementation_items
    )
    assert "production_request_builder_draft_not_approved" in contract.open_implementation_items
    assert "trading_calendar_corporate_action_adapter_not_implemented" in contract.open_implementation_items
    assert (
        "production_calendar_corporate_action_implementation_plan_not_executed"
        in contract.open_implementation_items
    )
    assert (
        "production_calendar_corporate_action_implementation_execution_approval_not_granted"
        in contract.open_implementation_items
    )
    assert "broker_rule_profile_not_implemented" in contract.open_implementation_items
    assert "production_broker_rule_profile_implementation_plan_not_executed" in contract.open_implementation_items
    assert (
        "production_broker_rule_profile_implementation_execution_approval_not_granted"
        in contract.open_implementation_items
    )
    assert (
        "production_rollout_observability_implementation_plan_not_executed"
        in contract.open_implementation_items
    )
    assert (
        "production_rollout_observability_implementation_execution_approval_not_granted"
        in contract.open_implementation_items
    )
    assert "route_main_project_directly_to_run_runtime_adapter" in contract.disallowed_shortcuts

    manifest = contract.to_manifest()
    assert manifest["implementation_entrypoint"] == "not_implemented"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["boundary_components"] == list(contract.boundary_components)
    assert manifest["production_io_adapter_contract"] == "production_io_adapter_contract"
    assert manifest["production_io_implementation_plan_contract"] == (
        "production_io_implementation_plan_contract"
    )
    assert manifest["production_io_implementation_execution_approval_contract"] == (
        "production_io_implementation_execution_approval_contract"
    )
    assert manifest["production_io_implementation_execution_approval_grant_evidence_contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_contract"
    )
    assert manifest[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    ] == "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    assert manifest[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert manifest[
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    ] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert manifest["production_request_builder_draft_contract"] == (
        "production_request_builder_draft_contract"
    )
    assert manifest["production_request_builder_draft_entrypoint"] == (
        "engine_v2.adapters.production_request_builder.build_production_request_draft"
    )
    assert manifest["production_request_builder_draft_status"] == (
        "blocked_until_production_io_approval"
    )
    assert manifest["production_calendar_corporate_action_adapter_contract"] == (
        "production_calendar_corporate_action_adapter_contract"
    )
    assert manifest["production_calendar_corporate_action_implementation_plan_contract"] == (
        "production_calendar_corporate_action_implementation_plan_contract"
    )
    assert manifest["production_calendar_corporate_action_implementation_execution_approval_contract"] == (
        "production_calendar_corporate_action_implementation_execution_approval_contract"
    )
    assert manifest["production_broker_rule_profile_contract"] == "production_broker_rule_profile_contract"
    assert manifest["production_broker_rule_profile_implementation_plan_contract"] == (
        "production_broker_rule_profile_implementation_plan_contract"
    )
    assert manifest["production_broker_rule_profile_implementation_execution_approval_contract"] == (
        "production_broker_rule_profile_implementation_execution_approval_contract"
    )
    assert manifest["production_rollout_observability_contract"] == "production_rollout_observability_contract"
    assert manifest["production_rollout_observability_implementation_plan_contract"] == (
        "production_rollout_observability_implementation_plan_contract"
    )
    assert manifest["production_rollout_observability_implementation_execution_approval_contract"] == (
        "production_rollout_observability_implementation_execution_approval_contract"
    )
    assert manifest["production_execution_approval_grant_discussion_contract"] == (
        "production_execution_approval_grant_discussion_contract"
    )
    assert manifest["frozen_child_contracts"] == list(contract.frozen_child_contracts)
    assert manifest["open_implementation_items"] == list(contract.open_implementation_items)
    assert manifest["disallowed_shortcuts"] == list(contract.disallowed_shortcuts)


def test_production_execution_approval_grant_discussion_contract_freezes_structured_discussion() -> None:
    contract = describe_production_execution_approval_grant_discussion_contract()

    assert isinstance(contract, ProductionExecutionApprovalGrantDiscussionContract)
    assert contract.surface == "production_execution_approval_grant_discussion"
    assert contract.contract == "production_execution_approval_grant_discussion_contract"
    assert contract.maturity == (
        "production_execution_approval_grant_discussion_contract_frozen_pending_grant_sequence"
    )
    assert contract.depends_on_contract == "production_runtime_implementation_boundary_contract"
    assert contract.runtime_surface == "production_runtime_surface"
    assert contract.approval_owner == "rollout_gate"
    assert contract.discussion_status == "structured_pending"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == "discussion_descriptor_only_no_execution_approval_granted"
    assert contract.rollout_gate == "not_ready"
    assert contract.approval_contracts == (
        "production_io_implementation_execution_approval_contract",
        "production_calendar_corporate_action_implementation_execution_approval_contract",
        "production_broker_rule_profile_implementation_execution_approval_contract",
        "production_rollout_observability_implementation_execution_approval_contract",
    )
    assert contract.required_grant_decisions == (
        "production_io_implementation_execution_approval_grant",
        "production_calendar_corporate_action_implementation_execution_approval_grant",
        "production_broker_rule_profile_implementation_execution_approval_grant",
        "production_rollout_observability_implementation_execution_approval_grant",
    )
    assert "grant_sequence_defined" in contract.discussion_prerequisites
    assert "review_io_grant_scope_and_blockers" in contract.discussion_agenda
    assert "review_io_grant_evidence_pack_requirements" in contract.discussion_agenda
    assert "do_not_open_rollout_gate" in contract.blocked_actions
    assert "no_execution_approval_granted" in contract.non_goals
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted"
        in contract.open_items
    )
    assert "production_io_implementation_execution_approval_grant_evidence_not_submitted" in contract.open_items
    assert "production_io_implementation_execution_approval_not_granted" in contract.open_items
    assert "main_project_runtime_chain" in contract.blocked_callers
    assert contract.next_required_decision == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )

    manifest = contract.to_manifest()
    assert manifest["surface"] == "production_execution_approval_grant_discussion"
    assert manifest["approval_owner"] == "rollout_gate"
    assert manifest["discussion_status"] == "structured_pending"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["approval_contracts"] == list(contract.approval_contracts)
    assert manifest["required_grant_decisions"] == list(contract.required_grant_decisions)
    assert manifest["discussion_prerequisites"] == list(contract.discussion_prerequisites)
    assert manifest["discussion_agenda"] == list(contract.discussion_agenda)
    assert manifest["blocked_actions"] == list(contract.blocked_actions)
    assert manifest["non_goals"] == list(contract.non_goals)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )


def test_production_io_adapter_contract_freezes_descriptor_not_implementation() -> None:
    contract = describe_production_io_adapter_contract()

    assert isinstance(contract, ProductionIOAdapterContract)
    assert contract.surface == "production_io_adapter"
    assert contract.contract == "production_io_adapter_contract"
    assert contract.maturity == "production_io_adapter_contract_frozen_not_implemented"
    assert contract.depends_on_contract == "production_runtime_implementation_boundary_contract"
    assert contract.implementation_plan_contract == "production_io_implementation_plan_contract"
    assert contract.runtime_surface == "production_runtime_surface"
    assert contract.request_payload == "EngineRequest"
    assert contract.result_payload == "RunResult"
    assert contract.evidence_draft_contract == "production_io_evidence_draft_contract"
    assert contract.evidence_draft_entrypoint == (
        "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
    )
    assert contract.evidence_draft_status == "blocked_until_production_io_approval"
    assert contract.adapter_entrypoint == "not_implemented"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == "descriptor_only_no_production_io"
    assert contract.rollout_gate == "not_ready"
    assert "run_spec_source" in contract.input_channels
    assert "market_data_source" in contract.input_channels
    assert "trading_calendar_source" in contract.input_channels
    assert "corporate_action_source" in contract.input_channels
    assert "broker_rule_profile_source" in contract.input_channels
    assert "run_result_sink" in contract.output_channels
    assert "ledger_sink" in contract.output_channels
    assert "diagnostics_audit_sink" in contract.output_channels
    assert "sorted_file_lists_by_casefold" in contract.determinism_requirements
    assert "trade_date_sorted_before_shift_or_rolling" in contract.determinism_requirements
    assert "production_source_binding_not_implemented" in contract.open_items
    assert "production_result_persistence_not_implemented" in contract.open_items
    assert "main_project_runtime_chain" in contract.blocked_callers
    assert "web_surface" in contract.blocked_callers

    manifest = contract.to_manifest()
    assert manifest["surface"] == "production_io_adapter"
    assert manifest["implementation_plan_contract"] == "production_io_implementation_plan_contract"
    assert manifest["evidence_draft_contract"] == "production_io_evidence_draft_contract"
    assert manifest["evidence_draft_entrypoint"] == (
        "engine_v2.adapters.production_io_evidence.build_production_io_evidence_draft"
    )
    assert manifest["evidence_draft_status"] == "blocked_until_production_io_approval"
    assert manifest["adapter_entrypoint"] == "not_implemented"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["input_channels"] == list(contract.input_channels)
    assert manifest["output_channels"] == list(contract.output_channels)
    assert manifest["determinism_requirements"] == list(contract.determinism_requirements)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == "production_io_adapter_implementation_plan"


def test_production_io_implementation_plan_contract_freezes_descriptor_not_execution() -> None:
    contract = describe_production_io_implementation_plan_contract()

    assert isinstance(contract, ProductionIOImplementationPlanContract)
    assert contract.surface == "production_io_implementation_plan"
    assert contract.contract == "production_io_implementation_plan_contract"
    assert contract.maturity == "production_io_implementation_plan_contract_frozen_not_executed"
    assert contract.depends_on_contract == "production_io_adapter_contract"
    assert contract.implementation_boundary_contract == "production_runtime_implementation_boundary_contract"
    assert contract.adapter_contract == "production_io_adapter_contract"
    assert contract.execution_approval_contract == "production_io_implementation_execution_approval_contract"
    assert contract.runtime_surface == "production_runtime_surface"
    assert contract.implementation_status == "not_executed"
    assert contract.implementation_entrypoint == "not_implemented"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == "plan_descriptor_only_no_production_io"
    assert contract.rollout_gate == "not_ready"
    assert "source_contract_binding_phase" in contract.implementation_phases
    assert "schema_validation_phase" in contract.implementation_phases
    assert "shadow_reconciliation_dry_run_phase" in contract.implementation_phases
    assert "bind_run_spec_and_config_policy_sources" in contract.required_work_items
    assert "implement_run_result_and_diagnostics_sinks" in contract.required_work_items
    assert "offline_smoke_passes_without_db" in contract.validation_gates
    assert "deterministic_file_order_snapshot_passes" in contract.validation_gates
    assert "trade_date_sorting_guardrails_verified" in contract.validation_gates
    assert "do_not_open_default_entrypoint_before_rollout_approval" in contract.rollback_constraints
    assert "redact_secrets_before_audit_artifacts" in contract.rollback_constraints
    assert "no_real_production_source_binding" in contract.non_goals
    assert "production_source_binding_not_implemented" in contract.open_items
    assert "production_result_persistence_not_implemented" in contract.open_items
    assert "main_project_runtime_chain" in contract.blocked_callers

    manifest = contract.to_manifest()
    assert manifest["surface"] == "production_io_implementation_plan"
    assert manifest["execution_approval_contract"] == "production_io_implementation_execution_approval_contract"
    assert manifest["implementation_status"] == "not_executed"
    assert manifest["implementation_entrypoint"] == "not_implemented"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["implementation_phases"] == list(contract.implementation_phases)
    assert manifest["required_work_items"] == list(contract.required_work_items)
    assert manifest["validation_gates"] == list(contract.validation_gates)
    assert manifest["rollback_constraints"] == list(contract.rollback_constraints)
    assert manifest["non_goals"] == list(contract.non_goals)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == "production_io_implementation_execution_approval"


def test_production_io_implementation_execution_approval_contract_freezes_not_approved_descriptor() -> None:
    contract = describe_production_io_implementation_execution_approval_contract()

    assert isinstance(contract, ProductionIOImplementationExecutionApprovalContract)
    assert contract.surface == "production_io_implementation_execution_approval"
    assert contract.contract == "production_io_implementation_execution_approval_contract"
    assert contract.maturity == "production_io_implementation_execution_approval_contract_frozen_not_approved"
    assert contract.depends_on_contract == "production_io_implementation_plan_contract"
    assert contract.implementation_boundary_contract == "production_runtime_implementation_boundary_contract"
    assert contract.adapter_contract == "production_io_adapter_contract"
    assert contract.implementation_plan_contract == "production_io_implementation_plan_contract"
    assert contract.grant_evidence_contract == (
        "production_io_implementation_execution_approval_grant_evidence_contract"
    )
    assert "source_sink_contract_inventory_defined" in contract.approval_prerequisites
    assert "deterministic_ordering_guardrails_reviewed" in contract.approval_prerequisites
    assert "implementation_plan_manifest_snapshot" in contract.evidence_requirements
    assert "rollback_evidence_pack" in contract.evidence_requirements
    assert "offline_smoke_passes_without_db" in contract.validation_gates
    assert "no_secret_material_in_audit_artifacts" in contract.validation_gates
    assert "approval_does_not_bind_real_production_sources" in contract.rollback_guardrails
    assert "production_io_implementation_execution_approval_not_granted" in contract.open_items

    manifest = _assert_production_approval_descriptor_closed(
        contract,
        surface="production_io_implementation_execution_approval",
        invocation_policy="approval_descriptor_only_no_production_io_execution",
        next_required_decision=(
            PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
        ),
    )
    assert manifest["grant_evidence_contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_contract"
    )


def test_production_io_implementation_execution_approval_grant_evidence_contract_freezes_not_submitted_pack() -> None:
    contract = describe_production_io_implementation_execution_approval_grant_evidence_contract()

    assert isinstance(contract, ProductionIOImplementationExecutionApprovalGrantEvidenceContract)
    assert contract.surface == "production_io_implementation_execution_approval_grant_evidence"
    assert contract.contract == "production_io_implementation_execution_approval_grant_evidence_contract"
    assert contract.maturity == (
        "production_io_implementation_execution_approval_grant_evidence_contract_frozen_not_submitted"
    )
    assert contract.depends_on_contract == "production_io_implementation_execution_approval_contract"
    assert contract.grant_discussion_contract == "production_execution_approval_grant_discussion_contract"
    assert contract.submission_artifact_manifest_contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    )
    assert contract.submission_artifact_manifest_submission_evidence_contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert contract.submission_artifact_manifest_submission_evidence_submission_contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert contract.execution_approval_contract == "production_io_implementation_execution_approval_contract"
    assert contract.evidence_status == "not_submitted"
    assert contract.approval_status == "not_approved"
    assert contract.execution_status == "not_started"
    assert contract.implementation_status == "not_executed"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == "grant_evidence_descriptor_only_no_approval_granted"
    assert contract.rollout_gate == "not_ready"
    assert "source_sink_contract_inventory_manifest" in contract.required_artifacts
    assert "secret_redaction_attestation" in contract.required_artifacts
    assert "source_sink_contract_inventory_defined" in contract.source_approval_prerequisites
    assert "implementation_plan_manifest_snapshot" in contract.source_evidence_requirements
    assert "no_secret_material_in_artifacts" in contract.acceptance_gates
    assert "do_not_grant_production_io_implementation_execution_approval" in contract.blocked_actions
    assert "no_execution_approval_granted" in contract.non_goals
    assert "no_artifact_manifest_submission_evidence_submission_completed" in contract.non_goals
    assert "no_evidence_submission_completed" in contract.non_goals
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted"
        in contract.open_items
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted"
        in contract.open_items
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted"
        in contract.open_items
    )
    assert "production_io_implementation_execution_approval_grant_evidence_not_submitted" in (
        contract.open_items
    )
    assert "main_project_runtime_chain" in contract.blocked_callers
    assert contract.next_required_decision == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )

    manifest = contract.to_manifest()
    assert manifest["surface"] == "production_io_implementation_execution_approval_grant_evidence"
    assert manifest["submission_artifact_manifest_contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    )
    assert manifest["submission_artifact_manifest_submission_evidence_contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert manifest["submission_artifact_manifest_submission_evidence_submission_contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert manifest["evidence_status"] == "not_submitted"
    assert manifest["approval_status"] == "not_approved"
    assert manifest["execution_status"] == "not_started"
    assert manifest["implementation_status"] == "not_executed"
    assert manifest["required_artifacts"] == list(contract.required_artifacts)
    assert manifest["source_approval_prerequisites"] == list(contract.source_approval_prerequisites)
    assert manifest["source_evidence_requirements"] == list(contract.source_evidence_requirements)
    assert manifest["acceptance_gates"] == list(contract.acceptance_gates)
    assert manifest["blocked_actions"] == list(contract.blocked_actions)
    assert manifest["non_goals"] == list(contract.non_goals)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )


def test_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract_freezes_not_submitted_manifest() -> None:
    contract = (
        describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract()
    )

    assert isinstance(
        contract,
        ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract,
    )
    assert contract.surface == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest"
    )
    assert contract.contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    )
    assert contract.maturity == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract_frozen_not_submitted"
    )
    assert contract.depends_on_contract == (
        "production_io_implementation_execution_approval_grant_evidence_contract"
    )
    assert contract.submission_artifact_manifest_submission_evidence_contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert contract.submission_artifact_manifest_submission_evidence_submission_contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert contract.manifest_status == "not_submitted"
    assert contract.evidence_status == "not_submitted"
    assert contract.approval_status == "not_approved"
    assert contract.execution_status == "not_started"
    assert contract.implementation_status == "not_executed"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == (
        "submission_artifact_manifest_descriptor_only_no_evidence_submission"
    )
    assert "source_sink_contract_inventory_manifest" in contract.required_artifacts
    assert "required_artifact_index" in contract.manifest_sections
    assert "content_hash" in contract.artifact_fields
    assert "manifest_lists_every_required_artifact" in contract.acceptance_checks
    assert "do_not_mark_grant_evidence_submitted" in contract.blocked_actions
    assert "no_submission_artifact_manifest_submitted" in contract.non_goals
    assert "no_artifact_manifest_submission_evidence_submission_completed" in contract.non_goals
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted"
        in contract.open_items
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_not_submitted"
        in contract.open_items
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted"
        in contract.open_items
    )
    assert "main_project_runtime_chain" in contract.blocked_callers
    assert contract.next_required_decision == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )

    manifest = contract.to_manifest()
    assert manifest["surface"] == contract.surface
    assert manifest["submission_artifact_manifest_submission_evidence_contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert manifest["submission_artifact_manifest_submission_evidence_submission_contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert manifest["manifest_status"] == "not_submitted"
    assert manifest["evidence_status"] == "not_submitted"
    assert manifest["approval_status"] == "not_approved"
    assert manifest["execution_status"] == "not_started"
    assert manifest["implementation_status"] == "not_executed"
    assert manifest["required_artifacts"] == list(contract.required_artifacts)
    assert manifest["manifest_sections"] == list(contract.manifest_sections)
    assert manifest["artifact_fields"] == list(contract.artifact_fields)
    assert manifest["acceptance_checks"] == list(contract.acceptance_checks)
    assert manifest["blocked_actions"] == list(contract.blocked_actions)
    assert manifest["non_goals"] == list(contract.non_goals)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )


def test_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract_freezes_not_submitted_evidence() -> None:
    contract = (
        describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract()
    )

    assert isinstance(
        contract,
        ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract,
    )
    assert contract.surface == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence"
    )
    assert contract.contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert contract.maturity == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract_frozen_not_submitted"
    )
    assert contract.depends_on_contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    )
    assert contract.submission_artifact_manifest_contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    )
    assert contract.submission_evidence_submission_contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert contract.submission_evidence_status == "not_submitted"
    assert contract.manifest_status == "not_submitted"
    assert contract.evidence_status == "not_submitted"
    assert contract.approval_status == "not_approved"
    assert contract.execution_status == "not_started"
    assert contract.implementation_status == "not_executed"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == (
        "artifact_manifest_submission_evidence_descriptor_only_no_submission"
    )
    assert "submission_artifact_manifest_draft_snapshot" in contract.required_artifacts
    assert "artifact_hash_integrity_report" in contract.required_artifacts
    assert "manifest_schema_validation_report_present" in contract.acceptance_checks
    assert "all_artifact_hashes_recomputed" in contract.acceptance_checks
    assert "do_not_submit_artifact_manifest" in contract.blocked_actions
    assert "do_not_grant_production_io_implementation_execution_approval" in contract.blocked_actions
    assert "no_artifact_manifest_submission_evidence_submitted" in contract.non_goals
    assert "no_artifact_manifest_submission_evidence_submission_completed" in contract.non_goals
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted"
        in contract.open_items
    )
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_not_submitted"
        in contract.open_items
    )
    assert "main_project_runtime_chain" in contract.blocked_callers
    assert contract.next_required_decision == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )

    manifest = contract.to_manifest()
    assert manifest["surface"] == contract.surface
    assert manifest["submission_evidence_submission_contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert manifest["submission_evidence_status"] == "not_submitted"
    assert manifest["manifest_status"] == "not_submitted"
    assert manifest["evidence_status"] == "not_submitted"
    assert manifest["approval_status"] == "not_approved"
    assert manifest["execution_status"] == "not_started"
    assert manifest["implementation_status"] == "not_executed"
    assert manifest["required_artifacts"] == list(contract.required_artifacts)
    assert manifest["acceptance_checks"] == list(contract.acceptance_checks)
    assert manifest["blocked_actions"] == list(contract.blocked_actions)
    assert manifest["non_goals"] == list(contract.non_goals)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )


def test_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract_freezes_not_submitted_submission() -> None:
    contract = (
        describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract()
    )

    assert isinstance(
        contract,
        ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract,
    )
    assert contract.surface == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission"
    )
    assert contract.contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract"
    )
    assert contract.maturity == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract_frozen_not_submitted"
    )
    assert contract.depends_on_contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert contract.submission_evidence_contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert contract.submission_artifact_manifest_contract == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract"
    )
    assert contract.submission_evidence_submission_status == "not_submitted"
    assert contract.submission_evidence_status == "not_submitted"
    assert contract.manifest_status == "not_submitted"
    assert contract.evidence_status == "not_submitted"
    assert contract.approval_status == "not_approved"
    assert contract.execution_status == "not_started"
    assert contract.implementation_status == "not_executed"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == (
        "artifact_manifest_submission_evidence_submission_descriptor_only_no_submission"
    )
    assert "submission_evidence_payload_snapshot" in contract.required_artifacts
    assert "submission_evidence_payload_hash_integrity_report" in contract.required_artifacts
    assert "submission_payload_references_submission_evidence_contract" in contract.acceptance_checks
    assert (
        "approval_contract_status_still_not_approved_before_submission_evidence_submission"
        in contract.acceptance_checks
    )
    assert "do_not_submit_artifact_manifest_submission_evidence" in contract.blocked_actions
    assert "do_not_submit_artifact_manifest" in contract.blocked_actions
    assert "no_artifact_manifest_submission_evidence_submission_completed" in contract.non_goals
    assert (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_not_submitted"
        in contract.open_items
    )
    assert "main_project_runtime_chain" in contract.blocked_callers
    assert contract.next_required_decision == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )

    manifest = contract.to_manifest()
    assert manifest["surface"] == contract.surface
    assert manifest["submission_evidence_contract"] == (
        "production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract"
    )
    assert manifest["submission_evidence_submission_status"] == "not_submitted"
    assert manifest["submission_evidence_status"] == "not_submitted"
    assert manifest["manifest_status"] == "not_submitted"
    assert manifest["evidence_status"] == "not_submitted"
    assert manifest["approval_status"] == "not_approved"
    assert manifest["execution_status"] == "not_started"
    assert manifest["implementation_status"] == "not_executed"
    assert manifest["required_artifacts"] == list(contract.required_artifacts)
    assert manifest["acceptance_checks"] == list(contract.acceptance_checks)
    assert manifest["blocked_actions"] == list(contract.blocked_actions)
    assert manifest["non_goals"] == list(contract.non_goals)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == (
        PRODUCTION_IO_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_NEXT_DECISION
    )


def test_production_calendar_corporate_action_adapter_contract_freezes_descriptor() -> None:
    contract = describe_production_calendar_corporate_action_adapter_contract()

    assert isinstance(contract, ProductionCalendarCorporateActionAdapterContract)
    assert contract.surface == "production_calendar_corporate_action_adapter"
    assert contract.contract == "production_calendar_corporate_action_adapter_contract"
    assert contract.maturity == "production_calendar_corporate_action_adapter_contract_frozen_not_implemented"
    assert contract.depends_on_contract == "production_runtime_implementation_boundary_contract"
    assert contract.implementation_plan_contract == (
        "production_calendar_corporate_action_implementation_plan_contract"
    )
    assert contract.runtime_surface == "production_runtime_surface"
    assert contract.adapter_entrypoint == "not_implemented"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == "descriptor_only_no_calendar_or_corporate_action_provider"
    assert contract.rollout_gate == "not_ready"
    assert "trading_calendar_source" in contract.input_channels
    assert "session_metadata_source" in contract.input_channels
    assert "suspension_source" in contract.input_channels
    assert "limit_status_source" in contract.input_channels
    assert "adjustment_factor_source" in contract.input_channels
    assert "corporate_action_source" in contract.input_channels
    assert "trading_calendar_surface" in contract.normalized_output_surfaces
    assert "tradability_flags_surface" in contract.normalized_output_surfaces
    assert "adjustment_factor_surface" in contract.normalized_output_surfaces
    assert "corporate_action_events_surface" in contract.normalized_output_surfaces
    assert "trade_date_sorted_before_shift_or_rolling" in contract.determinism_requirements
    assert "stable_corporate_action_effective_date_ordering" in contract.determinism_requirements
    assert "explicit_adjustment_policy" in contract.determinism_requirements
    assert "calendar_provider_binding_not_implemented" in contract.open_items
    assert "corporate_action_provider_binding_not_implemented" in contract.open_items
    assert "adjustment_policy_not_implemented" in contract.open_items
    assert "main_project_runtime_chain" in contract.blocked_callers

    manifest = contract.to_manifest()
    assert manifest["surface"] == "production_calendar_corporate_action_adapter"
    assert manifest["implementation_plan_contract"] == (
        "production_calendar_corporate_action_implementation_plan_contract"
    )
    assert manifest["adapter_entrypoint"] == "not_implemented"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["input_channels"] == list(contract.input_channels)
    assert manifest["normalized_output_surfaces"] == list(contract.normalized_output_surfaces)
    assert manifest["determinism_requirements"] == list(contract.determinism_requirements)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == (
        "production_calendar_corporate_action_adapter_implementation_plan"
    )


def test_production_calendar_corporate_action_implementation_plan_contract_freezes_descriptor(
) -> None:
    contract = describe_production_calendar_corporate_action_implementation_plan_contract()

    assert isinstance(contract, ProductionCalendarCorporateActionImplementationPlanContract)
    assert contract.surface == "production_calendar_corporate_action_implementation_plan"
    assert contract.contract == "production_calendar_corporate_action_implementation_plan_contract"
    assert contract.maturity == (
        "production_calendar_corporate_action_implementation_plan_contract_frozen_not_executed"
    )
    assert contract.depends_on_contract == "production_calendar_corporate_action_adapter_contract"
    assert contract.implementation_boundary_contract == "production_runtime_implementation_boundary_contract"
    assert contract.adapter_contract == "production_calendar_corporate_action_adapter_contract"
    assert contract.execution_approval_contract == (
        "production_calendar_corporate_action_implementation_execution_approval_contract"
    )
    assert contract.runtime_surface == "production_runtime_surface"
    assert contract.implementation_status == "not_executed"
    assert contract.implementation_entrypoint == "not_implemented"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == "plan_descriptor_only_no_calendar_or_corporate_action_provider"
    assert contract.rollout_gate == "not_ready"
    assert "calendar_provider_contract_binding_phase" in contract.implementation_phases
    assert "corporate_action_provider_contract_binding_phase" in contract.implementation_phases
    assert "adjustment_factor_policy_phase" in contract.implementation_phases
    assert "bind_calendar_and_session_metadata_sources" in contract.required_work_items
    assert "bind_adjustment_factor_and_corporate_action_sources" in contract.required_work_items
    assert "offline_smoke_passes_without_db" in contract.validation_gates
    assert "trade_date_sorting_guardrails_verified" in contract.validation_gates
    assert "corporate_action_effective_date_order_snapshot_passes" in contract.validation_gates
    assert "do_not_open_default_entrypoint_before_rollout_approval" in contract.rollback_constraints
    assert "retain_last_known_adjustment_policy_reference" in contract.rollback_constraints
    assert "no_real_calendar_provider_binding" in contract.non_goals
    assert "calendar_provider_binding_not_implemented" in contract.open_items
    assert "adjustment_policy_not_implemented" in contract.open_items
    assert "main_project_runtime_chain" in contract.blocked_callers

    manifest = contract.to_manifest()
    assert manifest["surface"] == "production_calendar_corporate_action_implementation_plan"
    assert manifest["execution_approval_contract"] == (
        "production_calendar_corporate_action_implementation_execution_approval_contract"
    )
    assert manifest["implementation_status"] == "not_executed"
    assert manifest["implementation_entrypoint"] == "not_implemented"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["implementation_phases"] == list(contract.implementation_phases)
    assert manifest["required_work_items"] == list(contract.required_work_items)
    assert manifest["validation_gates"] == list(contract.validation_gates)
    assert manifest["rollback_constraints"] == list(contract.rollback_constraints)
    assert manifest["non_goals"] == list(contract.non_goals)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == (
        "production_calendar_corporate_action_implementation_execution_approval"
    )


def test_production_calendar_corporate_action_implementation_execution_approval_contract_freezes_descriptor(
) -> None:
    contract = describe_production_calendar_corporate_action_implementation_execution_approval_contract()

    assert isinstance(contract, ProductionCalendarCorporateActionImplementationExecutionApprovalContract)
    assert contract.surface == "production_calendar_corporate_action_implementation_execution_approval"
    assert contract.contract == (
        "production_calendar_corporate_action_implementation_execution_approval_contract"
    )
    assert contract.maturity == (
        "production_calendar_corporate_action_implementation_execution_approval_contract_frozen_not_approved"
    )
    assert contract.depends_on_contract == "production_calendar_corporate_action_implementation_plan_contract"
    assert contract.implementation_boundary_contract == "production_runtime_implementation_boundary_contract"
    assert contract.adapter_contract == "production_calendar_corporate_action_adapter_contract"
    assert contract.implementation_plan_contract == (
        "production_calendar_corporate_action_implementation_plan_contract"
    )
    assert "calendar_provider_contract_inventory_defined" in contract.approval_prerequisites
    assert "corporate_action_provider_contract_inventory_defined" in contract.approval_prerequisites
    assert "trade_date_and_effective_date_ordering_reviewed" in contract.approval_prerequisites
    assert "calendar_provider_contract_inventory" in contract.evidence_requirements
    assert "corporate_action_effective_date_order_review" in contract.evidence_requirements
    assert "calendar_schema_contract_tests_pass" in contract.validation_gates
    assert "adjustment_policy_fixture_snapshot_passes" in contract.validation_gates
    assert "approval_does_not_bind_real_calendar_or_corporate_action_providers" in (
        contract.rollback_guardrails
    )
    assert (
        "production_calendar_corporate_action_implementation_execution_approval_not_granted"
        in contract.open_items
    )

    _assert_production_approval_descriptor_closed(
        contract,
        surface="production_calendar_corporate_action_implementation_execution_approval",
        invocation_policy="approval_descriptor_only_no_calendar_or_corporate_action_execution",
        next_required_decision=(
            "production_calendar_corporate_action_implementation_execution_approval_grant"
        ),
    )


def test_production_broker_rule_profile_contract_freezes_descriptor() -> None:
    contract = describe_production_broker_rule_profile_contract()

    assert isinstance(contract, ProductionBrokerRuleProfileContract)
    assert contract.surface == "production_broker_rule_profile"
    assert contract.contract == "production_broker_rule_profile_contract"
    assert contract.maturity == "production_broker_rule_profile_contract_frozen_not_implemented"
    assert contract.depends_on_contract == "production_runtime_implementation_boundary_contract"
    assert contract.implementation_plan_contract == "production_broker_rule_profile_implementation_plan_contract"
    assert contract.runtime_surface == "production_runtime_surface"
    assert contract.provider_entrypoint == "not_implemented"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == "descriptor_only_no_broker_rule_provider"
    assert contract.rollout_gate == "not_ready"
    assert "commission_fee_schedule_source" in contract.input_channels
    assert "stamp_tax_schedule_source" in contract.input_channels
    assert "margin_rate_source" in contract.input_channels
    assert "short_borrow_rate_source" in contract.input_channels
    assert "lot_size_tick_size_source" in contract.input_channels
    assert "order_type_tif_policy_source" in contract.input_channels
    assert "fee_tax_policy_surface" in contract.normalized_rule_surfaces
    assert "margin_requirement_surface" in contract.normalized_rule_surfaces
    assert "short_borrow_policy_surface" in contract.normalized_rule_surfaces
    assert "order_validation_rule_surface" in contract.normalized_rule_surfaces
    assert "forced_liquidation_policy_surface" in contract.normalized_rule_surfaces
    assert "stable_rule_effective_date_ordering" in contract.determinism_requirements
    assert "explicit_rounding_policy" in contract.determinism_requirements
    assert "trade_date_sorted_before_rule_application" in contract.determinism_requirements
    assert "broker_rule_provider_binding_not_implemented" in contract.open_items
    assert "fee_tax_schedule_validation_not_implemented" in contract.open_items
    assert "margin_short_borrow_policy_not_implemented" in contract.open_items
    assert "order_constraint_policy_not_implemented" in contract.open_items
    assert "main_project_runtime_chain" in contract.blocked_callers

    manifest = contract.to_manifest()
    assert manifest["surface"] == "production_broker_rule_profile"
    assert manifest["implementation_plan_contract"] == "production_broker_rule_profile_implementation_plan_contract"
    assert manifest["provider_entrypoint"] == "not_implemented"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["input_channels"] == list(contract.input_channels)
    assert manifest["normalized_rule_surfaces"] == list(contract.normalized_rule_surfaces)
    assert manifest["determinism_requirements"] == list(contract.determinism_requirements)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == "production_broker_rule_profile_implementation_plan"


def test_production_broker_rule_profile_implementation_plan_contract_freezes_descriptor() -> None:
    contract = describe_production_broker_rule_profile_implementation_plan_contract()

    assert isinstance(contract, ProductionBrokerRuleProfileImplementationPlanContract)
    assert contract.surface == "production_broker_rule_profile_implementation_plan"
    assert contract.contract == "production_broker_rule_profile_implementation_plan_contract"
    assert contract.maturity == "production_broker_rule_profile_implementation_plan_contract_frozen_not_executed"
    assert contract.depends_on_contract == "production_broker_rule_profile_contract"
    assert contract.implementation_boundary_contract == "production_runtime_implementation_boundary_contract"
    assert contract.adapter_contract == "production_broker_rule_profile_contract"
    assert contract.execution_approval_contract == (
        "production_broker_rule_profile_implementation_execution_approval_contract"
    )
    assert contract.runtime_surface == "production_runtime_surface"
    assert contract.implementation_status == "not_executed"
    assert contract.implementation_entrypoint == "not_implemented"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == "plan_descriptor_only_no_broker_rule_provider"
    assert contract.rollout_gate == "not_ready"
    assert "broker_rule_provider_contract_binding_phase" in contract.implementation_phases
    assert "fee_tax_schedule_validation_phase" in contract.implementation_phases
    assert "price_limit_order_constraint_phase" in contract.implementation_phases
    assert "bind_fee_tax_margin_and_borrow_sources" in contract.required_work_items
    assert "bind_lot_tick_price_limit_and_order_policy_sources" in contract.required_work_items
    assert "offline_smoke_passes_without_db" in contract.validation_gates
    assert "rule_effective_date_order_snapshot_passes" in contract.validation_gates
    assert "rounding_policy_fixture_snapshot_passes" in contract.validation_gates
    assert "do_not_open_default_entrypoint_before_rollout_approval" in contract.rollback_constraints
    assert "retain_last_known_fee_tax_schedule_reference" in contract.rollback_constraints
    assert "no_real_broker_rule_provider_binding" in contract.non_goals
    assert "broker_rule_provider_binding_not_implemented" in contract.open_items
    assert "margin_short_borrow_policy_not_implemented" in contract.open_items
    assert "main_project_runtime_chain" in contract.blocked_callers

    manifest = contract.to_manifest()
    assert manifest["surface"] == "production_broker_rule_profile_implementation_plan"
    assert manifest["execution_approval_contract"] == (
        "production_broker_rule_profile_implementation_execution_approval_contract"
    )
    assert manifest["implementation_status"] == "not_executed"
    assert manifest["implementation_entrypoint"] == "not_implemented"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["implementation_phases"] == list(contract.implementation_phases)
    assert manifest["required_work_items"] == list(contract.required_work_items)
    assert manifest["validation_gates"] == list(contract.validation_gates)
    assert manifest["rollback_constraints"] == list(contract.rollback_constraints)
    assert manifest["non_goals"] == list(contract.non_goals)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == (
        "production_broker_rule_profile_implementation_execution_approval"
    )


def test_production_broker_rule_profile_implementation_execution_approval_contract_freezes_descriptor(
) -> None:
    contract = describe_production_broker_rule_profile_implementation_execution_approval_contract()

    assert isinstance(contract, ProductionBrokerRuleProfileImplementationExecutionApprovalContract)
    assert contract.surface == "production_broker_rule_profile_implementation_execution_approval"
    assert contract.contract == "production_broker_rule_profile_implementation_execution_approval_contract"
    assert contract.maturity == (
        "production_broker_rule_profile_implementation_execution_approval_contract_frozen_not_approved"
    )
    assert contract.depends_on_contract == "production_broker_rule_profile_implementation_plan_contract"
    assert contract.implementation_boundary_contract == "production_runtime_implementation_boundary_contract"
    assert contract.adapter_contract == "production_broker_rule_profile_contract"
    assert contract.implementation_plan_contract == (
        "production_broker_rule_profile_implementation_plan_contract"
    )
    assert "broker_rule_provider_contract_inventory_defined" in contract.approval_prerequisites
    assert "rule_effective_date_and_trade_date_ordering_reviewed" in contract.approval_prerequisites
    assert "broker_rule_provider_contract_inventory" in contract.evidence_requirements
    assert "rule_effective_date_order_review" in contract.evidence_requirements
    assert "broker_rule_schema_contract_tests_pass" in contract.validation_gates
    assert "rounding_policy_fixture_snapshot_passes" in contract.validation_gates
    assert "approval_does_not_bind_real_broker_rule_providers" in contract.rollback_guardrails
    assert (
        "production_broker_rule_profile_implementation_execution_approval_not_granted"
        in contract.open_items
    )

    _assert_production_approval_descriptor_closed(
        contract,
        surface="production_broker_rule_profile_implementation_execution_approval",
        invocation_policy="approval_descriptor_only_no_broker_rule_execution",
        next_required_decision=(
            "production_broker_rule_profile_implementation_execution_approval_grant"
        ),
    )


def test_production_rollout_observability_contract_freezes_descriptor() -> None:
    contract = describe_production_rollout_observability_contract()

    assert isinstance(contract, ProductionRolloutObservabilityContract)
    assert contract.surface == "production_rollout_observability"
    assert contract.contract == "production_rollout_observability_contract"
    assert contract.maturity == "production_rollout_observability_contract_frozen_not_implemented"
    assert contract.depends_on_contract == "production_runtime_implementation_boundary_contract"
    assert contract.implementation_plan_contract == "production_rollout_observability_implementation_plan_contract"
    assert contract.runtime_surface == "production_runtime_surface"
    assert contract.pipeline_entrypoint == "not_implemented"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == "descriptor_only_no_observability_pipeline"
    assert contract.rollout_gate == "not_ready"
    assert "runtime_status_signal" in contract.signal_channels
    assert "parity_drift_signal" in contract.signal_channels
    assert "ledger_cash_drift_signal" in contract.signal_channels
    assert "data_quality_signal" in contract.signal_channels
    assert "run_manifest_audit_artifact" in contract.audit_artifacts
    assert "gate_assessment_snapshot_artifact" in contract.audit_artifacts
    assert "rollback_decision_log_artifact" in contract.audit_artifacts
    assert "unexpected_diff_alert" in contract.alert_surfaces
    assert "rollback_required_alert" in contract.alert_surfaces
    assert "last_known_v1_baseline_reference" in contract.rollback_evidence
    assert "rollback_owner_acknowledgement" in contract.rollback_evidence
    assert "observability_pipeline_not_implemented" in contract.open_items
    assert "alert_threshold_policy_not_implemented" in contract.open_items
    assert "rollback_evidence_store_not_implemented" in contract.open_items
    assert "main_project_runtime_chain" in contract.blocked_callers

    manifest = contract.to_manifest()
    assert manifest["surface"] == "production_rollout_observability"
    assert manifest["implementation_plan_contract"] == (
        "production_rollout_observability_implementation_plan_contract"
    )
    assert manifest["pipeline_entrypoint"] == "not_implemented"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["signal_channels"] == list(contract.signal_channels)
    assert manifest["audit_artifacts"] == list(contract.audit_artifacts)
    assert manifest["alert_surfaces"] == list(contract.alert_surfaces)
    assert manifest["rollback_evidence"] == list(contract.rollback_evidence)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == "production_rollout_observability_implementation_plan"


def test_production_rollout_observability_implementation_plan_contract_freezes_descriptor() -> None:
    contract = describe_production_rollout_observability_implementation_plan_contract()

    assert isinstance(contract, ProductionRolloutObservabilityImplementationPlanContract)
    assert contract.surface == "production_rollout_observability_implementation_plan"
    assert contract.contract == "production_rollout_observability_implementation_plan_contract"
    assert contract.maturity == (
        "production_rollout_observability_implementation_plan_contract_frozen_not_executed"
    )
    assert contract.depends_on_contract == "production_rollout_observability_contract"
    assert contract.implementation_boundary_contract == "production_runtime_implementation_boundary_contract"
    assert contract.adapter_contract == "production_rollout_observability_contract"
    assert contract.execution_approval_contract == (
        "production_rollout_observability_implementation_execution_approval_contract"
    )
    assert contract.runtime_surface == "production_runtime_surface"
    assert contract.implementation_status == "not_executed"
    assert contract.implementation_entrypoint == "not_implemented"
    assert contract.callable_entrypoint == "not_open"
    assert contract.invocation_policy == "plan_descriptor_only_no_observability_pipeline"
    assert contract.rollout_gate == "not_ready"
    assert "signal_pipeline_contract_binding_phase" in contract.implementation_phases
    assert "alert_threshold_policy_phase" in contract.implementation_phases
    assert "rollback_evidence_store_phase" in contract.implementation_phases
    assert "bind_runtime_status_and_parity_drift_signals" in contract.required_work_items
    assert "implement_rollback_evidence_store_contract" in contract.required_work_items
    assert "offline_smoke_passes_without_monitoring_system" in contract.validation_gates
    assert "alert_threshold_fixture_snapshot_passes" in contract.validation_gates
    assert "audit_redaction_fixture_snapshot_passes" in contract.validation_gates
    assert "do_not_open_default_entrypoint_before_rollout_approval" in contract.rollback_constraints
    assert "retain_last_known_rollout_decision_log_reference" in contract.rollback_constraints
    assert "no_real_monitoring_system_binding" in contract.non_goals
    assert "observability_pipeline_not_implemented" in contract.open_items
    assert "rollback_evidence_store_not_implemented" in contract.open_items
    assert "main_project_runtime_chain" in contract.blocked_callers

    manifest = contract.to_manifest()
    assert manifest["surface"] == "production_rollout_observability_implementation_plan"
    assert manifest["execution_approval_contract"] == (
        "production_rollout_observability_implementation_execution_approval_contract"
    )
    assert manifest["implementation_status"] == "not_executed"
    assert manifest["implementation_entrypoint"] == "not_implemented"
    assert manifest["callable_entrypoint"] == "not_open"
    assert manifest["implementation_phases"] == list(contract.implementation_phases)
    assert manifest["required_work_items"] == list(contract.required_work_items)
    assert manifest["validation_gates"] == list(contract.validation_gates)
    assert manifest["rollback_constraints"] == list(contract.rollback_constraints)
    assert manifest["non_goals"] == list(contract.non_goals)
    assert manifest["open_items"] == list(contract.open_items)
    assert manifest["blocked_callers"] == list(contract.blocked_callers)
    assert manifest["next_required_decision"] == (
        "production_rollout_observability_implementation_execution_approval"
    )


def test_production_rollout_observability_implementation_execution_approval_contract_freezes_descriptor(
) -> None:
    contract = describe_production_rollout_observability_implementation_execution_approval_contract()

    assert isinstance(contract, ProductionRolloutObservabilityImplementationExecutionApprovalContract)
    assert contract.surface == "production_rollout_observability_implementation_execution_approval"
    assert contract.contract == (
        "production_rollout_observability_implementation_execution_approval_contract"
    )
    assert contract.maturity == (
        "production_rollout_observability_implementation_execution_approval_contract_frozen_not_approved"
    )
    assert contract.depends_on_contract == "production_rollout_observability_implementation_plan_contract"
    assert contract.implementation_boundary_contract == "production_runtime_implementation_boundary_contract"
    assert contract.adapter_contract == "production_rollout_observability_contract"
    assert contract.implementation_plan_contract == (
        "production_rollout_observability_implementation_plan_contract"
    )
    assert "observability_signal_contract_inventory_defined" in contract.approval_prerequisites
    assert "alert_threshold_policy_fixture_scope_defined" in contract.approval_prerequisites
    assert "rollback_evidence_store_contract_reviewed" in contract.approval_prerequisites
    assert "observability_signal_contract_inventory" in contract.evidence_requirements
    assert "rollback_evidence_store_contract_snapshot" in contract.evidence_requirements
    assert "observability_schema_contract_tests_pass" in contract.validation_gates
    assert "approval_evidence_manifest_complete" in contract.validation_gates
    assert "approval_does_not_bind_real_monitoring_or_alerting_systems" in (
        contract.rollback_guardrails
    )
    assert (
        "production_rollout_observability_implementation_execution_approval_not_granted"
        in contract.open_items
    )
    assert "rollback_evidence_store_not_implemented" in contract.open_items

    _assert_production_approval_descriptor_closed(
        contract,
        surface="production_rollout_observability_implementation_execution_approval",
        invocation_policy="approval_descriptor_only_no_observability_execution",
        next_required_decision=(
            "production_rollout_observability_implementation_execution_approval_grant"
        ),
    )


def test_production_runtime_consumer_ownership_contract_freezes_pre_rollout_policy() -> None:
    contract = describe_production_runtime_consumer_ownership_contract()

    assert isinstance(contract, ProductionRuntimeConsumerOwnershipContract)
    assert contract.surface == "production_runtime_surface"
    assert contract.contract == "production_runtime_consumer_ownership_contract"
    assert contract.maturity == "production_runtime_consumer_ownership_contract_frozen_rollout_closed"
    assert contract.depends_on_contract == "production_runtime_surface_contract"
    assert contract.runtime_contract_owner == "projects_engine_v2"
    assert contract.invocation_owner == "not_open_until_rollout_gate"
    assert contract.main_project_integration_owner == "not_assigned_until_rollout_approval"
    assert contract.default_entrypoint_owner == "not_approved"
    assert contract.approval_owner == "rollout_gate"
    assert contract.consumer_policy == "pre_rollout_descriptor_only"
    assert contract.pre_rollout_allowed_consumers == (
        "projects_engine_v2_contract_tests",
        "projects_engine_v2_shadow_manifest",
    )
    assert "main_project_runtime_chain" in contract.blocked_consumers
    assert "main_project_cli_entrypoint" in contract.blocked_consumers
    assert "web_surface" in contract.blocked_consumers
    assert "default_entrypoint_cutover_approved" in contract.handoff_required_before_rollout

    manifest = contract.to_manifest()
    assert manifest["consumer_policy"] == "pre_rollout_descriptor_only"
    assert manifest["pre_rollout_allowed_consumers"] == list(contract.pre_rollout_allowed_consumers)
    assert manifest["blocked_consumers"] == list(contract.blocked_consumers)
    assert manifest["handoff_required_before_rollout"] == list(contract.handoff_required_before_rollout)


def test_runtime_adapter_rejects_blocked_rollout_surface_tags() -> None:
    request = _make_request()

    for blocked_surface in (
        "production_runtime_surface",
        "default_entrypoint_surface",
        "main_project_runtime_chain",
        "main_project_cli_entrypoint",
        "web_surface",
        "ai_surface",
    ):
        with pytest.raises(ValueError, match="blocked until rollout gate opens"):
            RuntimeAdapterRequest(engine_request=request, surface=blocked_surface)


def test_runtime_adapter_rejects_invalid_request_object() -> None:
    with pytest.raises(TypeError, match="RuntimeAdapterRequest"):
        run_runtime_adapter(_make_request())  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="EngineRequest"):
        RuntimeAdapterRequest(engine_request=object())  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="surface"):
        RuntimeAdapterRequest(engine_request=_make_request(), surface=" ")
