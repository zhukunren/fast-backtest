"""Gate assessment builder for Engine V2 shadow suite manifests."""
from __future__ import annotations

from dataclasses import asdict, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Sequence


def _to_jsonable(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return _to_jsonable(asdict(value))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_jsonable(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    return value


def _build_gate_blocker(*, reason_code: str, summary: str) -> dict[str, str]:
    return {
        "reason_code": reason_code,
        "summary": summary,
    }


def _build_gate_entry(
    *,
    status: str,
    summary: str,
    blocking_reasons: Sequence[Mapping[str, Any]],
    evidence: Mapping[str, Any],
    readiness_items: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    return {
        "status": status,
        "summary": summary,
        "blocking_reasons": [_to_jsonable(reason) for reason in blocking_reasons],
        "evidence": _to_jsonable(dict(evidence)),
        "readiness_items": [_to_jsonable(item) for item in readiness_items],
    }


def _build_gate_check_item(
    *,
    item_id: str,
    status: str,
    summary: str,
    evidence: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "item_id": item_id,
        "status": status,
        "summary": summary,
        "evidence": _to_jsonable(dict(evidence)),
    }


def build_shadow_gate_assessment(
    *,
    engine_mode: str,
    case_ids: Sequence[str],
    summary: Mapping[str, Any],
    full_suite_case_ids: Sequence[str],
    supported_selectors: Sequence[str],
    engine_modes: Sequence[str],
    default_output_root: Path | str,
) -> dict[str, Any]:
    full_suite_case_ids = list(full_suite_case_ids)
    full_suite_case_id_set = set(full_suite_case_ids)
    selected_case_id_set = {str(case_id) for case_id in case_ids}
    full_suite_case_count = len(full_suite_case_ids)
    selected_case_count = len(case_ids)
    full_suite_selected = (
        selected_case_count == full_suite_case_count
        and selected_case_id_set == full_suite_case_id_set
    )
    common_context = {
        "engine_mode": engine_mode,
        "selected_case_count": int(selected_case_count),
        "full_suite_case_count": int(full_suite_case_count),
        "full_suite_selected": bool(full_suite_selected),
    }

    if engine_mode != "v2_shadow" or not full_suite_selected:
        blockers: list[dict[str, str]] = []
        if engine_mode != "v2_shadow":
            blockers.append(
                _build_gate_blocker(
                    reason_code="shadow_diff_required",
                    summary=(
                        "Gate maturity is only evaluated on `v2_shadow` comparison runs, because formal `v1` "
                        "or standalone `v2` runs do not carry fixed-slice diff evidence."
                    ),
                )
            )
        if not full_suite_selected:
            blockers.append(
                _build_gate_blocker(
                    reason_code="full_suite_required",
                    summary=(
                        f"Gate maturity is only evaluated on the full 117-case fixed shadow suite, but the "
                        f"current selection only covers {selected_case_count} cases."
                    ),
                )
            )
        shared_summary = (
            "Formal gate maturity is not evaluated on this run because it is not a full-suite `v2_shadow` "
            "comparison."
        )
        entry = _build_gate_entry(
            status="not_evaluated",
            summary=shared_summary,
            blocking_reasons=blockers,
            evidence=common_context,
            readiness_items=(),
        )
        return {
            **common_context,
            "evaluation_scope": "not_evaluated",
            "stage": "not_evaluated",
            "replace_gate": entry,
            "adapter_gate": entry,
            "rollout_gate": entry,
        }

    replace_gate_contract_case_count = int(summary.get("replace_gate_contract_case_count", 0))
    runtime_contract_case_count = int(summary.get("runtime_contract_case_count", 0))
    cash_runtime_contract_case_count = int(summary.get("cash_runtime_contract_case_count", 0))
    portfolio_runtime_contract_case_count = int(summary.get("portfolio_runtime_contract_case_count", 0))
    ledger_runtime_contract_case_count = int(summary.get("ledger_runtime_contract_case_count", 0))
    baseline_parity_floor_case_count = max(0, replace_gate_contract_case_count - runtime_contract_case_count)
    expected_parity_case_count = int(summary.get("comparison_type_counts", {}).get("expected_parity", 0))
    intentional_divergence_case_count = int(summary.get("comparison_type_counts", {}).get("intentional_divergence", 0))
    from engine_v2.adapters.production_contracts import (
        describe_production_broker_rule_profile_contract,
        describe_production_broker_rule_profile_implementation_plan_contract,
        describe_production_calendar_corporate_action_adapter_contract,
        describe_production_calendar_corporate_action_implementation_execution_approval_contract,
        describe_production_calendar_corporate_action_implementation_plan_contract,
        describe_production_io_adapter_contract,
        describe_production_io_implementation_execution_approval_contract,
        describe_production_io_implementation_plan_contract,
        describe_production_rollout_observability_contract,
        describe_production_rollout_observability_implementation_plan_contract,
        describe_production_runtime_consumer_ownership_contract,
        describe_production_runtime_implementation_boundary_contract,
        describe_production_runtime_surface_contract,
    )

    production_runtime_contract = describe_production_runtime_surface_contract()
    production_runtime_contract_manifest = production_runtime_contract.to_manifest()
    production_runtime_implementation_contract = describe_production_runtime_implementation_boundary_contract()
    production_runtime_implementation_manifest = production_runtime_implementation_contract.to_manifest()
    production_runtime_consumer_ownership_contract = describe_production_runtime_consumer_ownership_contract()
    production_runtime_consumer_ownership_manifest = production_runtime_consumer_ownership_contract.to_manifest()
    production_io_adapter_contract = describe_production_io_adapter_contract()
    production_io_adapter_manifest = production_io_adapter_contract.to_manifest()
    production_io_implementation_plan_contract = describe_production_io_implementation_plan_contract()
    production_io_implementation_plan_manifest = production_io_implementation_plan_contract.to_manifest()
    production_io_implementation_execution_approval_contract = (
        describe_production_io_implementation_execution_approval_contract()
    )
    production_io_implementation_execution_approval_manifest = (
        production_io_implementation_execution_approval_contract.to_manifest()
    )
    production_calendar_corporate_action_contract = describe_production_calendar_corporate_action_adapter_contract()
    production_calendar_corporate_action_manifest = production_calendar_corporate_action_contract.to_manifest()
    production_calendar_corporate_action_implementation_plan_contract = (
        describe_production_calendar_corporate_action_implementation_plan_contract()
    )
    production_calendar_corporate_action_implementation_plan_manifest = (
        production_calendar_corporate_action_implementation_plan_contract.to_manifest()
    )
    production_calendar_corporate_action_implementation_execution_approval_contract = (
        describe_production_calendar_corporate_action_implementation_execution_approval_contract()
    )
    production_calendar_corporate_action_implementation_execution_approval_manifest = (
        production_calendar_corporate_action_implementation_execution_approval_contract.to_manifest()
    )
    production_broker_rule_profile_contract = describe_production_broker_rule_profile_contract()
    production_broker_rule_profile_manifest = production_broker_rule_profile_contract.to_manifest()
    production_broker_rule_profile_implementation_plan_contract = (
        describe_production_broker_rule_profile_implementation_plan_contract()
    )
    production_broker_rule_profile_implementation_plan_manifest = (
        production_broker_rule_profile_implementation_plan_contract.to_manifest()
    )
    production_rollout_observability_contract = describe_production_rollout_observability_contract()
    production_rollout_observability_manifest = production_rollout_observability_contract.to_manifest()
    production_rollout_observability_implementation_plan_contract = (
        describe_production_rollout_observability_implementation_plan_contract()
    )
    production_rollout_observability_implementation_plan_manifest = (
        production_rollout_observability_implementation_plan_contract.to_manifest()
    )

    replace_gate_blockers: list[dict[str, str]] = []
    if int(summary.get("unexpected_diff_total", 0)) != 0:
        replace_gate_blockers.append(
            _build_gate_blocker(
                reason_code="unexpected_diff_detected",
                summary=(
                    "Fixed shadow still reports unexpected diffs, so the top-level replace-gate boundary cannot "
                    "be treated as closed."
                ),
            )
        )
    if replace_gate_contract_case_count != full_suite_case_count:
        replace_gate_blockers.append(
            _build_gate_blocker(
                reason_code="replace_gate_contract_incomplete",
                summary=(
                    "The machine-readable replace-gate contract does not yet cover the full fixed shadow suite."
                ),
            )
        )
    comparison_status_counts = summary.get("comparison_status_counts", {})
    if comparison_status_counts != {"verified": full_suite_case_count}:
        replace_gate_blockers.append(
            _build_gate_blocker(
                reason_code="comparison_status_not_all_verified",
                summary=(
                    "Not every fixed shadow case is currently in the verified state, so replace-gate closure is "
                    "not yet stable."
                ),
            )
        )
    replace_gate_status = "ready" if not replace_gate_blockers else "not_ready"
    replace_gate = _build_gate_entry(
        status=replace_gate_status,
        summary=(
            "The fixed shadow suite is ready as a top-level replace-gate diagnostics boundary: all 117 cases are "
            "covered by `replace_gate_contract` and the suite currently reports zero unexpected diffs."
            if replace_gate_status == "ready"
            else "The fixed shadow suite is not yet stable enough to be treated as a closed replace-gate boundary."
        ),
        blocking_reasons=replace_gate_blockers,
        evidence={
            **common_context,
            "selector": "replace_gate_contract",
            "replace_gate_contract_case_count": replace_gate_contract_case_count,
            "replace_gate_contract_counts": summary.get("replace_gate_contract_counts", {}),
            "replace_gate_contract_focus_counts": summary.get("replace_gate_contract_focus_counts", {}),
            "unexpected_diff_total": int(summary.get("unexpected_diff_total", 0)),
        },
        readiness_items=(
            _build_gate_check_item(
                item_id="replace_gate_contract_closed",
                status="ready" if replace_gate_status == "ready" else "blocked",
                summary=(
                    "The fixed shadow suite itself is frozen as a closed top-level replace-gate boundary."
                    if replace_gate_status == "ready"
                    else "The fixed shadow suite is not yet frozen as a closed top-level replace-gate boundary."
                ),
                evidence={
                    "replace_gate_contract_case_count": replace_gate_contract_case_count,
                    "unexpected_diff_total": int(summary.get("unexpected_diff_total", 0)),
                },
            ),
        ),
    )

    adapter_gate = _build_gate_entry(
        status="ready" if replace_gate_status == "ready" else "not_ready",
        summary=(
            "Adapter gate is ready: replace-gate diagnostics, V2-internal shadow/runtime adapter contracts, and "
            "the adapter-facing ledger-cash consumer policy are frozen. Rollout remains separately closed."
            if replace_gate_status == "ready"
            else "Adapter gate remains closed until the replace-gate prerequisite is ready."
        ),
        blocking_reasons=[
            *(
                [
                    _build_gate_blocker(
                        reason_code="replace_gate_not_ready",
                        summary=(
                            "Adapter gate cannot open before the fixed shadow replace-gate boundary itself is stable."
                        ),
                    )
                ]
                if replace_gate_status != "ready"
                else []
            ),
        ],
        evidence={
            **common_context,
            "depends_on": "replace_gate",
            "runtime_contract_case_count": runtime_contract_case_count,
            "replace_gate_contract_case_count": replace_gate_contract_case_count,
            "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
            "allowed_shadow_entry_surfaces": [
                "repo_local_cli_v2_shadow",
                "repo_local_python_shadow_adapter",
            ],
            "runtime_entry_boundary": "v2_internal_non_fixed_runtime_adapter",
            "allowed_runtime_entry_surfaces": [
                "v2_internal_non_fixed_runtime_adapter",
            ],
            "runtime_adapter_contract": "RuntimeAdapterRequest_to_RuntimeAdapterResult",
            "ledger_cash_policy": "adapter_consumer_caveat_frozen",
        },
        readiness_items=(
            _build_gate_check_item(
                item_id="replace_gate_boundary_closed",
                status="ready" if replace_gate_status == "ready" else "blocked",
                summary=(
                    "Adapter gate inherits a ready fixed-slice replace-gate boundary as its completed prerequisite."
                    if replace_gate_status == "ready"
                    else "Adapter gate still lacks a stable replace-gate prerequisite."
                ),
                evidence={
                    "replace_gate_status": replace_gate_status,
                    "replace_gate_contract_case_count": replace_gate_contract_case_count,
                },
            ),
            _build_gate_check_item(
                item_id="fixed_shadow_only_boundary_lifted",
                status="ready",
                summary=(
                    "Adapter-facing runtime maturity is no longer fixed-shadow-only: V2 now has a non-fixed "
                    "`EngineRequest` to `RunResult` adapter contract and a production runtime surface descriptor, "
                    "while production/default surfaces remain outside rollout."
                ),
                evidence={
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
                            "case_count": replace_gate_contract_case_count,
                        },
                        {
                            "surface": "repo_local_cli_v2_shadow",
                            "status": "covered",
                            "contract": "cli_shadow_adapter_contract",
                            "case_count": replace_gate_contract_case_count,
                        },
                        {
                            "surface": "repo_local_python_shadow_adapter",
                            "status": "covered",
                            "contract": "ShadowAdapterRequest_to_ShadowAdapterResult",
                            "case_count": replace_gate_contract_case_count,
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
                            "contract": production_runtime_contract.contract,
                            "maturity": production_runtime_contract.maturity,
                            "callable_entrypoint": production_runtime_contract.callable_entrypoint,
                        },
                        {
                            "surface": "default_entrypoint_surface",
                            "status": "blocked",
                            "required_contract": "default_entrypoint_cutover_decision",
                        },
                    ],
                    "required_next_surface": production_runtime_contract.next_required_decision,
                    "lift_decision_status": "non_fixed_runtime_surface_lifted",
                    "full_suite_selector": "all",
                    "replace_gate_selector": "replace_gate_contract",
                    "runtime_contract_selector": "runtime_contract",
                    "fixed_case_count": int(summary.get("case_count", 0)),
                    "replace_gate_contract_case_count": replace_gate_contract_case_count,
                    "runtime_contract_case_count": runtime_contract_case_count,
                    "baseline_parity_floor_case_count": baseline_parity_floor_case_count,
                    "expected_parity_case_count": expected_parity_case_count,
                    "intentional_divergence_case_count": intentional_divergence_case_count,
                    "non_fixed_input_space": "v2_internal_runtime_adapter_frozen",
                    "production_runtime_surface": production_runtime_contract.production_runtime_surface,
                    "production_runtime_surface_contract": production_runtime_contract.contract,
                    "production_runtime_surface_maturity": production_runtime_contract.maturity,
                    "production_runtime_callable_entrypoint": production_runtime_contract.callable_entrypoint,
                    "production_runtime_implementation_boundary_contract": (
                        production_runtime_implementation_contract.contract
                    ),
                    "production_io_adapter_contract": production_io_adapter_contract.contract,
                    "production_io_adapter_maturity": production_io_adapter_contract.maturity,
                    "production_io_implementation_plan_contract": (
                        production_io_implementation_plan_contract.contract
                    ),
                    "production_io_implementation_plan_maturity": (
                        production_io_implementation_plan_contract.maturity
                    ),
                    "production_io_implementation_plan_status": (
                        production_io_implementation_plan_contract.implementation_status
                    ),
                    "production_io_implementation_execution_approval_contract": (
                        production_io_implementation_execution_approval_contract.contract
                    ),
                    "production_io_implementation_execution_approval_maturity": (
                        production_io_implementation_execution_approval_contract.maturity
                    ),
                    "production_io_implementation_execution_approval_status": (
                        production_io_implementation_execution_approval_contract.approval_status
                    ),
                    "production_calendar_corporate_action_adapter_contract": (
                        production_calendar_corporate_action_contract.contract
                    ),
                    "production_calendar_corporate_action_adapter_maturity": (
                        production_calendar_corporate_action_contract.maturity
                    ),
                    "production_calendar_corporate_action_implementation_plan_contract": (
                        production_calendar_corporate_action_implementation_plan_contract.contract
                    ),
                    "production_calendar_corporate_action_implementation_plan_maturity": (
                        production_calendar_corporate_action_implementation_plan_contract.maturity
                    ),
                    "production_calendar_corporate_action_implementation_plan_status": (
                        production_calendar_corporate_action_implementation_plan_contract.implementation_status
                    ),
                    "production_calendar_corporate_action_implementation_execution_approval_contract": (
                        production_calendar_corporate_action_implementation_execution_approval_contract.contract
                    ),
                    "production_calendar_corporate_action_implementation_execution_approval_maturity": (
                        production_calendar_corporate_action_implementation_execution_approval_contract.maturity
                    ),
                    "production_calendar_corporate_action_implementation_execution_approval_status": (
                        production_calendar_corporate_action_implementation_execution_approval_contract.approval_status
                    ),
                    "production_broker_rule_profile_contract": production_broker_rule_profile_contract.contract,
                    "production_broker_rule_profile_maturity": production_broker_rule_profile_contract.maturity,
                    "production_broker_rule_profile_implementation_plan_contract": (
                        production_broker_rule_profile_implementation_plan_contract.contract
                    ),
                    "production_broker_rule_profile_implementation_plan_maturity": (
                        production_broker_rule_profile_implementation_plan_contract.maturity
                    ),
                    "production_broker_rule_profile_implementation_plan_status": (
                        production_broker_rule_profile_implementation_plan_contract.implementation_status
                    ),
                    "production_rollout_observability_contract": production_rollout_observability_contract.contract,
                    "production_rollout_observability_maturity": production_rollout_observability_contract.maturity,
                    "production_rollout_observability_implementation_plan_contract": (
                        production_rollout_observability_implementation_plan_contract.contract
                    ),
                    "production_rollout_observability_implementation_plan_maturity": (
                        production_rollout_observability_implementation_plan_contract.maturity
                    ),
                    "production_rollout_observability_implementation_plan_status": (
                        production_rollout_observability_implementation_plan_contract.implementation_status
                    ),
                    "production_runtime_consumer_ownership_contract": (
                        production_runtime_consumer_ownership_contract.contract
                    ),
                    "production_runtime_frozen_child_contracts": list(production_runtime_contract.frozen_child_contracts),
                    "production_runtime_required_boundaries": list(production_runtime_contract.required_boundaries),
                    "default_entrypoint_surface": "not_frozen",
                },
            ),
            _build_gate_check_item(
                item_id="non_fixed_runtime_surface_contract_frozen",
                status="ready",
                summary=(
                    "The V2-internal non-fixed runtime surface is frozen around "
                    "`RuntimeAdapterRequest -> RuntimeAdapterResult` and delegates to `run_backtest_v2()`."
                ),
                evidence={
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
                    "production_runtime_surface": production_runtime_contract.production_runtime_surface,
                    "production_runtime_surface_contract": production_runtime_contract.contract,
                    "production_runtime_implementation_boundary_contract": (
                        production_runtime_implementation_contract.contract
                    ),
                    "production_io_adapter_contract": production_io_adapter_contract.contract,
                    "production_io_implementation_plan_contract": (
                        production_io_implementation_plan_contract.contract
                    ),
                    "production_io_implementation_execution_approval_contract": (
                        production_io_implementation_execution_approval_contract.contract
                    ),
                    "production_calendar_corporate_action_adapter_contract": (
                        production_calendar_corporate_action_contract.contract
                    ),
                    "production_calendar_corporate_action_implementation_plan_contract": (
                        production_calendar_corporate_action_implementation_plan_contract.contract
                    ),
                    "production_calendar_corporate_action_implementation_execution_approval_contract": (
                        production_calendar_corporate_action_implementation_execution_approval_contract.contract
                    ),
                    "production_broker_rule_profile_contract": production_broker_rule_profile_contract.contract,
                    "production_broker_rule_profile_implementation_plan_contract": (
                        production_broker_rule_profile_implementation_plan_contract.contract
                    ),
                    "production_rollout_observability_contract": production_rollout_observability_contract.contract,
                    "production_rollout_observability_implementation_plan_contract": (
                        production_rollout_observability_implementation_plan_contract.contract
                    ),
                    "production_runtime_consumer_ownership_contract": (
                        production_runtime_consumer_ownership_contract.contract
                    ),
                    "default_entrypoint_surface": "not_frozen",
                },
            ),
            _build_gate_check_item(
                item_id="suite_wide_ledger_cash_policy_decided",
                status="ready",
                summary=(
                    "Adapter-facing ledger-cash consumption policy is frozen: consumers may use contract-scoped "
                    "cash/portfolio/ledger evidence, but must not treat `ledger.cash` as a global expected-parity "
                    "field."
                ),
                evidence={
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
                    "cash_runtime_contract_case_count": cash_runtime_contract_case_count,
                    "cash_runtime_contract_counts": summary.get("cash_runtime_contract_counts", {}),
                    "portfolio_runtime_contract_case_count": portfolio_runtime_contract_case_count,
                    "portfolio_runtime_contract_counts": summary.get("portfolio_runtime_contract_counts", {}),
                    "ledger_runtime_contract_case_count": ledger_runtime_contract_case_count,
                    "ledger_runtime_contract_counts": summary.get("ledger_runtime_contract_counts", {}),
                    "replace_gate_contract_case_count": replace_gate_contract_case_count,
                    "runtime_contract_case_count": runtime_contract_case_count,
                    "intermediate_ledger_rows_status": "contains_intentional_divergence_and_later_convergence",
                    "global_expected_parity_contract": "not_frozen",
                    "rollout_implication": "production_consumers_must_still_wait_for_rollout_gate",
                },
            ),
            _build_gate_check_item(
                item_id="adapter_input_contract_frozen",
                status="ready",
                summary=(
                    "The V2-internal non-CLI adapter input contract is frozen around `ShadowAdapterRequest`; "
                    "the repo-local CLI argparse boundary remains a compatibility entrypoint."
                ),
                evidence={
                    "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
                    "input_contract_status": "non_cli_request_object_frozen",
                    "invocation_mode": "python_adapter",
                    "request_object": "ShadowAdapterRequest",
                    "request_entrypoint": "engine_v2.adapters.shadow.run_shadow_adapter",
                    "selector_field": "selector",
                    "selector_argument": "--case",
                    "supported_selectors": list(supported_selectors),
                    "selector_contract_scope": "repo_local_case_id_or_selector",
                    "full_suite_selector": "all",
                    "partial_selector_support": "enabled",
                    "engine_mode_field": "engine_mode",
                    "engine_argument": "--engine",
                    "supported_engine_modes": list(engine_modes),
                    "output_root_field": "output_root",
                    "output_directory_argument": "--output-dir",
                    "default_output_root": str(default_output_root),
                    "list_cases_flag": "--list-cases",
                    "non_cli_request_object": "ShadowAdapterRequest",
                },
            ),
            _build_gate_check_item(
                item_id="adapter_output_contract_frozen",
                status="ready",
                summary=(
                    "The V2-internal non-CLI adapter output contract is frozen around `ShadowAdapterResult`, "
                    "while repo-local JSON artifacts remain the persisted diagnostics surface."
                ),
                evidence={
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
                },
            ),
            _build_gate_check_item(
                item_id="adapter_consumer_boundary_frozen",
                status="ready",
                summary=(
                    "The V2-internal consumer boundary now allows both repo-local CLI `v2_shadow` and the "
                    "repo-local Python shadow adapter; broader main-project and default-entrypoint surfaces "
                    "remain explicitly blocked."
                ),
                evidence={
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
                },
            ),
            _build_gate_check_item(
                item_id="adapter_invocation_ownership_frozen",
                status="ready",
                summary=(
                    "The V2-internal non-CLI invocation ownership contract is frozen around `run_shadow_adapter`; "
                    "CLI stdout and exit-code behavior remain owned by `main`."
                ),
                evidence={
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
                },
            ),
        ),
    )

    rollout_gate = _build_gate_entry(
        status="not_ready",
        summary=(
            "Rollout gate remains closed: V2 is still a mature diagnostics line, not a default replacement for "
            "the V1 main chain."
        ),
        blocking_reasons=[
            *(
                [
                    _build_gate_blocker(
                        reason_code="adapter_gate_not_ready",
                        summary="Rollout gate stays closed until adapter gate opens.",
                    )
                ]
                if adapter_gate["status"] != "ready"
                else []
            ),
            _build_gate_blocker(
                reason_code="production_runtime_surfaces_unclosed",
                summary=(
                    "The production runtime surface, implementation boundary, and consumer ownership descriptors "
                    "are frozen, but production IO and calendar/corporate-action approval/execution, "
                    "rule-profile/observability plan execution, and rollout approval remain open."
                ),
            ),
            _build_gate_blocker(
                reason_code="default_entrypoint_not_open",
                summary=(
                    "V2 is still not approved to replace V1 default entry points or the main-project runtime chain."
                ),
            ),
        ],
        evidence={
            **common_context,
            "depends_on": "adapter_gate",
            "adapter_gate_status": adapter_gate["status"],
            "replace_gate_status": replace_gate["status"],
        },
        readiness_items=(
            _build_gate_check_item(
                item_id="adapter_gate_open",
                status="ready" if adapter_gate["status"] == "ready" else "blocked",
                summary=(
                    "Adapter gate is open as a V2-internal adapter-facing contract prerequisite."
                    if adapter_gate["status"] == "ready"
                    else "Rollout gate cannot progress until adapter gate opens."
                ),
                evidence={
                    "adapter_gate_status": adapter_gate["status"],
                },
            ),
            _build_gate_check_item(
                item_id="production_runtime_surface_contract_frozen",
                status="ready",
                summary=(
                    "Production runtime surface now has a machine-readable descriptor, but no callable production "
                    "entrypoint is open."
                ),
                evidence=production_runtime_contract_manifest,
            ),
            _build_gate_check_item(
                item_id="production_runtime_implementation_boundary_frozen",
                status="ready",
                summary=(
                    "Production runtime implementation boundary is frozen as a descriptor only; implementation "
                    "entrypoint remains not implemented."
                ),
                evidence=production_runtime_implementation_manifest,
            ),
            _build_gate_check_item(
                item_id="production_runtime_consumer_ownership_frozen",
                status="ready",
                summary=(
                    "Production runtime consumer ownership is frozen for pre-rollout use; main-project consumers "
                    "remain blocked."
                ),
                evidence=production_runtime_consumer_ownership_manifest,
            ),
            _build_gate_check_item(
                item_id="production_io_adapter_contract_frozen",
                status="ready",
                summary=(
                    "Production IO adapter contract is frozen as a descriptor only; production source binding and "
                    "result persistence remain unimplemented."
                ),
                evidence=production_io_adapter_manifest,
            ),
            _build_gate_check_item(
                item_id="production_io_implementation_plan_contract_frozen",
                status="ready",
                summary=(
                    "Production IO implementation plan contract is frozen as a descriptor only; implementation "
                    "execution remains not executed and callable entrypoint stays closed."
                ),
                evidence=production_io_implementation_plan_manifest,
            ),
            _build_gate_check_item(
                item_id="production_io_implementation_execution_approval_contract_frozen",
                status="ready",
                summary=(
                    "Production IO implementation execution approval contract is frozen as a descriptor only; "
                    "approval remains not approved, execution remains not started, and callable entrypoint stays "
                    "closed."
                ),
                evidence=production_io_implementation_execution_approval_manifest,
            ),
            _build_gate_check_item(
                item_id="production_calendar_corporate_action_adapter_contract_frozen",
                status="ready",
                summary=(
                    "Production calendar/corporate-action adapter contract is frozen as a descriptor only; provider "
                    "binding and adjustment policy remain unimplemented."
                ),
                evidence=production_calendar_corporate_action_manifest,
            ),
            _build_gate_check_item(
                item_id="production_calendar_corporate_action_implementation_plan_contract_frozen",
                status="ready",
                summary=(
                    "Production calendar/corporate-action implementation plan contract is frozen as a descriptor "
                    "only; implementation execution remains not executed and callable entrypoint stays closed."
                ),
                evidence=production_calendar_corporate_action_implementation_plan_manifest,
            ),
            _build_gate_check_item(
                item_id="production_calendar_corporate_action_implementation_execution_approval_contract_frozen",
                status="ready",
                summary=(
                    "Production calendar/corporate-action implementation execution approval contract is frozen as "
                    "a descriptor only; approval remains not approved, execution remains not started, and callable "
                    "entrypoint stays closed."
                ),
                evidence=production_calendar_corporate_action_implementation_execution_approval_manifest,
            ),
            _build_gate_check_item(
                item_id="production_broker_rule_profile_contract_frozen",
                status="ready",
                summary=(
                    "Production broker rule profile contract is frozen as a descriptor only; broker rule provider "
                    "binding and policy validation remain unimplemented."
                ),
                evidence=production_broker_rule_profile_manifest,
            ),
            _build_gate_check_item(
                item_id="production_broker_rule_profile_implementation_plan_contract_frozen",
                status="ready",
                summary=(
                    "Production broker rule profile implementation plan contract is frozen as a descriptor only; "
                    "implementation execution remains not executed and callable entrypoint stays closed."
                ),
                evidence=production_broker_rule_profile_implementation_plan_manifest,
            ),
            _build_gate_check_item(
                item_id="production_rollout_observability_contract_frozen",
                status="ready",
                summary=(
                    "Production rollout observability contract is frozen as a descriptor only; observability "
                    "pipeline, alert thresholds, and rollback evidence store remain unimplemented."
                ),
                evidence=production_rollout_observability_manifest,
            ),
            _build_gate_check_item(
                item_id="production_rollout_observability_implementation_plan_contract_frozen",
                status="ready",
                summary=(
                    "Production rollout observability implementation plan contract is frozen as a descriptor only; "
                    "implementation execution remains not executed and callable entrypoint stays closed."
                ),
                evidence=production_rollout_observability_implementation_plan_manifest,
            ),
            _build_gate_check_item(
                item_id="production_runtime_surfaces_closed",
                status="blocked",
                summary=(
                    "Broader production runtime surfaces remain closed until production IO and "
                    "calendar/corporate-action approval/execution, rule-profile/observability plan execution, "
                    "consumer invocation approval, and rollout approval are complete."
                ),
                evidence={
                    "replace_gate_status": replace_gate["status"],
                    "adapter_gate_status": adapter_gate["status"],
                    "production_runtime_surface": production_runtime_contract.production_runtime_surface,
                    "production_runtime_surface_contract": production_runtime_contract.contract,
                    "production_runtime_surface_maturity": production_runtime_contract.maturity,
                    "production_runtime_callable_entrypoint": production_runtime_contract.callable_entrypoint,
                    "production_runtime_implementation_boundary_contract": (
                        production_runtime_implementation_contract.contract
                    ),
                    "production_io_adapter_contract": production_io_adapter_contract.contract,
                    "production_io_adapter_maturity": production_io_adapter_contract.maturity,
                    "production_io_adapter_entrypoint": production_io_adapter_contract.adapter_entrypoint,
                    "production_io_adapter_open_items": list(production_io_adapter_contract.open_items),
                    "production_io_implementation_plan_contract": (
                        production_io_implementation_plan_contract.contract
                    ),
                    "production_io_implementation_plan_maturity": (
                        production_io_implementation_plan_contract.maturity
                    ),
                    "production_io_implementation_plan_status": (
                        production_io_implementation_plan_contract.implementation_status
                    ),
                    "production_io_implementation_plan_entrypoint": (
                        production_io_implementation_plan_contract.implementation_entrypoint
                    ),
                    "production_io_implementation_plan_validation_gates": list(
                        production_io_implementation_plan_contract.validation_gates
                    ),
                    "production_io_implementation_plan_required_work_items": list(
                        production_io_implementation_plan_contract.required_work_items
                    ),
                    "production_io_implementation_execution_approval_contract": (
                        production_io_implementation_execution_approval_contract.contract
                    ),
                    "production_io_implementation_execution_approval_maturity": (
                        production_io_implementation_execution_approval_contract.maturity
                    ),
                    "production_io_implementation_execution_approval_status": (
                        production_io_implementation_execution_approval_contract.approval_status
                    ),
                    "production_io_implementation_execution_status": (
                        production_io_implementation_execution_approval_contract.execution_status
                    ),
                    "production_io_implementation_execution_approval_validation_gates": list(
                        production_io_implementation_execution_approval_contract.validation_gates
                    ),
                    "production_io_implementation_execution_approval_evidence_requirements": list(
                        production_io_implementation_execution_approval_contract.evidence_requirements
                    ),
                    "production_calendar_corporate_action_adapter_contract": (
                        production_calendar_corporate_action_contract.contract
                    ),
                    "production_calendar_corporate_action_adapter_maturity": (
                        production_calendar_corporate_action_contract.maturity
                    ),
                    "production_calendar_corporate_action_adapter_entrypoint": (
                        production_calendar_corporate_action_contract.adapter_entrypoint
                    ),
                    "production_calendar_corporate_action_adapter_open_items": list(
                        production_calendar_corporate_action_contract.open_items
                    ),
                    "production_calendar_corporate_action_implementation_plan_contract": (
                        production_calendar_corporate_action_implementation_plan_contract.contract
                    ),
                    "production_calendar_corporate_action_implementation_plan_maturity": (
                        production_calendar_corporate_action_implementation_plan_contract.maturity
                    ),
                    "production_calendar_corporate_action_implementation_plan_status": (
                        production_calendar_corporate_action_implementation_plan_contract.implementation_status
                    ),
                    "production_calendar_corporate_action_implementation_plan_entrypoint": (
                        production_calendar_corporate_action_implementation_plan_contract.implementation_entrypoint
                    ),
                    "production_calendar_corporate_action_implementation_plan_validation_gates": list(
                        production_calendar_corporate_action_implementation_plan_contract.validation_gates
                    ),
                    "production_calendar_corporate_action_implementation_plan_required_work_items": list(
                        production_calendar_corporate_action_implementation_plan_contract.required_work_items
                    ),
                    "production_calendar_corporate_action_implementation_execution_approval_contract": (
                        production_calendar_corporate_action_implementation_execution_approval_contract.contract
                    ),
                    "production_calendar_corporate_action_implementation_execution_approval_maturity": (
                        production_calendar_corporate_action_implementation_execution_approval_contract.maturity
                    ),
                    "production_calendar_corporate_action_implementation_execution_approval_status": (
                        production_calendar_corporate_action_implementation_execution_approval_contract.approval_status
                    ),
                    "production_calendar_corporate_action_implementation_execution_status": (
                        production_calendar_corporate_action_implementation_execution_approval_contract.execution_status
                    ),
                    "production_calendar_corporate_action_implementation_execution_approval_validation_gates": list(
                        production_calendar_corporate_action_implementation_execution_approval_contract.validation_gates
                    ),
                    "production_calendar_corporate_action_implementation_execution_approval_evidence_requirements": list(
                        production_calendar_corporate_action_implementation_execution_approval_contract.evidence_requirements
                    ),
                    "production_broker_rule_profile_contract": production_broker_rule_profile_contract.contract,
                    "production_broker_rule_profile_maturity": production_broker_rule_profile_contract.maturity,
                    "production_broker_rule_profile_entrypoint": (
                        production_broker_rule_profile_contract.provider_entrypoint
                    ),
                    "production_broker_rule_profile_open_items": list(
                        production_broker_rule_profile_contract.open_items
                    ),
                    "production_broker_rule_profile_implementation_plan_contract": (
                        production_broker_rule_profile_implementation_plan_contract.contract
                    ),
                    "production_broker_rule_profile_implementation_plan_maturity": (
                        production_broker_rule_profile_implementation_plan_contract.maturity
                    ),
                    "production_broker_rule_profile_implementation_plan_status": (
                        production_broker_rule_profile_implementation_plan_contract.implementation_status
                    ),
                    "production_broker_rule_profile_implementation_plan_entrypoint": (
                        production_broker_rule_profile_implementation_plan_contract.implementation_entrypoint
                    ),
                    "production_broker_rule_profile_implementation_plan_validation_gates": list(
                        production_broker_rule_profile_implementation_plan_contract.validation_gates
                    ),
                    "production_broker_rule_profile_implementation_plan_required_work_items": list(
                        production_broker_rule_profile_implementation_plan_contract.required_work_items
                    ),
                    "production_rollout_observability_contract": production_rollout_observability_contract.contract,
                    "production_rollout_observability_maturity": production_rollout_observability_contract.maturity,
                    "production_rollout_observability_entrypoint": (
                        production_rollout_observability_contract.pipeline_entrypoint
                    ),
                    "production_rollout_observability_open_items": list(
                        production_rollout_observability_contract.open_items
                    ),
                    "production_rollout_observability_implementation_plan_contract": (
                        production_rollout_observability_implementation_plan_contract.contract
                    ),
                    "production_rollout_observability_implementation_plan_maturity": (
                        production_rollout_observability_implementation_plan_contract.maturity
                    ),
                    "production_rollout_observability_implementation_plan_status": (
                        production_rollout_observability_implementation_plan_contract.implementation_status
                    ),
                    "production_rollout_observability_implementation_plan_entrypoint": (
                        production_rollout_observability_implementation_plan_contract.implementation_entrypoint
                    ),
                    "production_rollout_observability_implementation_plan_validation_gates": list(
                        production_rollout_observability_implementation_plan_contract.validation_gates
                    ),
                    "production_rollout_observability_implementation_plan_required_work_items": list(
                        production_rollout_observability_implementation_plan_contract.required_work_items
                    ),
                    "production_runtime_consumer_ownership_contract": (
                        production_runtime_consumer_ownership_contract.contract
                    ),
                    "production_runtime_frozen_child_contracts": list(production_runtime_contract.frozen_child_contracts),
                    "required_boundaries": list(production_runtime_contract.required_boundaries),
                    "remaining_blockers": list(production_runtime_contract.remaining_blockers),
                },
            ),
            _build_gate_check_item(
                item_id="default_entrypoint_cutover_approved",
                status="blocked",
                summary=(
                    "V2 is still not approved to replace the V1 default entrypoint or the main-project runtime "
                    "chain."
                ),
                evidence={
                    "adapter_gate_status": adapter_gate["status"],
                },
            ),
        ),
    )

    return {
        **common_context,
        "evaluation_scope": "full_suite_v2_shadow",
        "stage": (
            "adapter_gate_ready_rollout_gate_closed"
            if replace_gate_status == "ready"
            else "replace_gate_not_ready"
        ),
        "replace_gate": replace_gate,
        "adapter_gate": adapter_gate,
        "rollout_gate": rollout_gate,
    }



__all__ = ["build_shadow_gate_assessment"]
