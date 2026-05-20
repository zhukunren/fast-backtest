"""Callable production-style runtime surfaces for Engine V2 rollout work."""
from __future__ import annotations

from dataclasses import dataclass, field, fields, replace
from typing import Any, Mapping, Sequence

from engine_v2 import EngineRequest
from engine_v2.accounting import AccountingPolicy
from engine_v2.analytics import AnalyticsPolicy
from engine_v2.analytics.broker_report import build_broker_report
from engine_v2.adapters.production.io import ProductionIOBundle
from engine_v2.adapters.production.consumer_cutover import describe_main_project_consumer_cutover
from engine_v2.api.interleaved_runner import run_backtest_v2_interleaved
from engine_v2.api.models import RunResult, RunSpec
from engine_v2.api.runner import run_backtest_v2
from engine_v2.execution import ExecutionPolicy
from engine_v2.portfolio import PortfolioPolicy
from engine_v2.rules.models import BrokerRuleProfile, CompiledRuleRuntimeBundle
from engine_v2.rules.validators import enforce_runtime_surface_approval
from engine_v2.strategy import Strategy

PRODUCTION_RUNNER_MODE_BATCH = "batch"
PRODUCTION_RUNNER_MODE_INTERLEAVED = "interleaved"
PRODUCTION_RUNNER_MODES = (
    PRODUCTION_RUNNER_MODE_BATCH,
    PRODUCTION_RUNNER_MODE_INTERLEAVED,
)
PRODUCTION_RUNNER_MODE_DEFAULT = PRODUCTION_RUNNER_MODE_INTERLEAVED


@dataclass(frozen=True, slots=True)
class ProductionRuntimeApproval:
    """Explicit approval state required before production runtime invocation."""

    implementation_approved: bool = False
    default_entrypoint_cutover_approved: bool = False
    approved_by: str = ""
    notes: str = ""


@dataclass(frozen=True, slots=True)
class ProductionRuntimeRequest:
    """Callable production runtime request composed from concrete rollout pieces."""

    run_spec: RunSpec
    strategy: Strategy
    io_bundle: ProductionIOBundle
    portfolio_policy: PortfolioPolicy
    compiled_rules: CompiledRuleRuntimeBundle
    analytics_policy: AnalyticsPolicy | None
    approval: ProductionRuntimeApproval
    runner_mode: str = PRODUCTION_RUNNER_MODE_DEFAULT
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RolloutObservabilityRecord:
    """Rollout-time observability payload emitted by the production runtime."""

    runtime_status: str
    parity_drift_detected: bool
    ledger_cash_drift_detected: bool
    alert_surfaces: tuple[str, ...]
    audit_artifacts: Mapping[str, Any]
    rollback_ready: bool

    def to_manifest(self) -> dict[str, Any]:
        return {
            "runtime_status": self.runtime_status,
            "parity_drift_detected": self.parity_drift_detected,
            "ledger_cash_drift_detected": self.ledger_cash_drift_detected,
            "alert_surfaces": list(self.alert_surfaces),
            "audit_artifacts": dict(self.audit_artifacts),
            "rollback_ready": self.rollback_ready,
        }


@dataclass(frozen=True, slots=True)
class ProductionRuntimeResult:
    """Production runtime result with rollout observability attached."""

    run_result: RunResult
    engine_request: EngineRequest
    observability: RolloutObservabilityRecord
    runtime_surface: str = "production_runtime_surface"
    default_entrypoint_surface: str = "default_entrypoint_surface_open"


@dataclass(frozen=True, slots=True)
class ProductionRolloutImplementation:
    """Machine-readable summary of the callable rollout implementation state."""

    rollout_gate: str = "ready"
    production_runtime_status: str = "callable_with_explicit_approval"
    default_entrypoint_status: str = "callable_with_cutover_approval"
    production_io_status: str = "implemented_in_repo_local_runtime"
    calendar_corporate_action_status: str = "implemented_in_repo_local_runtime"
    broker_rule_profile_status: str = "implemented_in_repo_local_runtime"
    observability_status: str = "implemented_in_repo_local_runtime"
    rules_entry_status: str = "compiled_rule_runtime_bundle_supported"
    approval_model: str = "ProductionRuntimeApproval"
    runtime_request_object: str = "ProductionRuntimeRequest"
    runtime_result_object: str = "ProductionRuntimeResult"
    io_bundle_object: str = "ProductionIOBundle"
    runtime_entrypoint: str = "engine_v2.adapters.production.runtime.run_production_runtime"
    default_entrypoint: str = "engine_v2.adapters.production.app.run_default_engine_entrypoint"
    web_entrypoint: str = "engine_v2.adapters.production.web.run_web_runtime"
    ai_entrypoint: str = "engine_v2.adapters.production.ai.run_ai_runtime"
    main_project_consumer_cutover_status: str = "root_default_entrypoint_cutover_applied"
    interleaved_default_switch_status: str = "approved_applied"
    interleaved_default_switch_entrypoint: str = (
        "engine_v2.adapters.production.interleaved_default_switch_approval."
        "describe_interleaved_default_switch_approval_evidence"
    )
    main_project_consumer_cutover_entrypoint: str = (
        "engine_v2.adapters.production.consumer_cutover.describe_main_project_consumer_cutover"
    )
    callable_surfaces: tuple[str, ...] = (
        "production_runtime_surface",
        "default_entrypoint_surface",
        "web_surface",
        "ai_surface",
    )
    remaining_blockers: tuple[str, ...] = ()

    def to_manifest(self) -> dict[str, Any]:
        consumer_cutover = describe_main_project_consumer_cutover()
        from engine_v2.adapters.production.interleaved_default_switch_approval import (
            describe_interleaved_default_switch_approval_evidence,
        )

        interleaved_default_switch = describe_interleaved_default_switch_approval_evidence()
        return {
            "rollout_gate": self.rollout_gate,
            "production_runtime_status": self.production_runtime_status,
            "default_entrypoint_status": self.default_entrypoint_status,
            "production_io_status": self.production_io_status,
            "calendar_corporate_action_status": self.calendar_corporate_action_status,
            "broker_rule_profile_status": self.broker_rule_profile_status,
            "observability_status": self.observability_status,
            "rules_entry_status": self.rules_entry_status,
            "approval_model": self.approval_model,
            "runtime_request_object": self.runtime_request_object,
            "runtime_result_object": self.runtime_result_object,
            "io_bundle_object": self.io_bundle_object,
            "runtime_entrypoint": self.runtime_entrypoint,
            "default_entrypoint": self.default_entrypoint,
            "web_entrypoint": self.web_entrypoint,
            "ai_entrypoint": self.ai_entrypoint,
            "main_project_consumer_cutover_status": self.main_project_consumer_cutover_status,
            "interleaved_default_switch_status": self.interleaved_default_switch_status,
            "interleaved_default_switch_entrypoint": self.interleaved_default_switch_entrypoint,
            "main_project_consumer_cutover_entrypoint": self.main_project_consumer_cutover_entrypoint,
            "main_project_consumer_cutover": consumer_cutover.to_manifest(),
            "interleaved_default_switch_approval_evidence": interleaved_default_switch.to_manifest(),
            "callable_surfaces": list(self.callable_surfaces),
            "remaining_blockers": list(self.remaining_blockers),
        }

def build_production_engine_request(request: ProductionRuntimeRequest) -> EngineRequest:
    resolved_run_spec = _resolve_run_spec(request)
    resolved_execution_policy = _resolve_execution_policy(request)
    resolved_accounting_policy = _resolve_accounting_policy(request)
    resolved_broker_rule_profile = _resolve_broker_rule_profile(request)
    runner_mode_decision = describe_runner_mode_decision(_resolve_runner_mode(request))
    return EngineRequest(
        run_spec=resolved_run_spec,
        strategy=request.strategy,
        market_data=request.io_bundle.market_data_snapshot.market_data,
        portfolio_policy=_resolve_portfolio_policy(request),
        execution_policy=resolved_execution_policy,
        accounting_policy=resolved_accounting_policy,
        analytics_policy=request.analytics_policy,
        metadata={
            **dict(request.metadata),
            "production_runtime_surface": "production_runtime_surface",
            "production_runner_mode": runner_mode_decision["runner_mode"],
            "production_runner_mode_default": runner_mode_decision["default_runner_mode"],
            "production_runner_mode_rollout_stage": runner_mode_decision["rollout_stage"],
            "production_runner_mode_sizing_semantics": runner_mode_decision["sizing_semantics"],
            "production_runner_mode_switch_policy": runner_mode_decision["switch_policy"],
            "production_runner_mode_decision": runner_mode_decision,
            "broker_rule_profile": resolved_broker_rule_profile.to_manifest(),
            "approved_by": request.approval.approved_by,
            **_compiled_rule_metadata(request),
        },
    )


def run_production_runtime(request: ProductionRuntimeRequest) -> ProductionRuntimeResult:
    if not request.approval.implementation_approved:
        raise PermissionError("Production runtime invocation requires implementation approval.")
    if not request.approval.default_entrypoint_cutover_approved:
        raise PermissionError("Production runtime invocation requires default entrypoint cutover approval.")
    enforce_runtime_surface_approval(
        _compiled_rule_spec_view(request),
        surface="production_runtime_surface",
    )

    engine_request = build_production_engine_request(request)
    runner_mode = _resolve_runner_mode(request)
    result = _run_engine_request(engine_request, runner_mode=runner_mode)
    observability = build_rollout_observability(
        run_result=result,
        broker_rule_profile=_resolve_broker_rule_profile(request),
        runner_mode=runner_mode,
    )
    return ProductionRuntimeResult(
        run_result=result,
        engine_request=engine_request,
        observability=observability,
    )


def build_rollout_observability(
    *,
    run_result: RunResult,
    broker_rule_profile: BrokerRuleProfile,
    runner_mode: str = PRODUCTION_RUNNER_MODE_DEFAULT,
) -> RolloutObservabilityRecord:
    runner_mode_decision = describe_runner_mode_decision(runner_mode)
    broker_rows = build_broker_report(
        fills=run_result.fills,
        events=run_result.events,
        rejections=run_result.rejections,
    )
    parity_drift_detected = bool(run_result.diagnostics.get("unexpected_diff_total", 0))
    ledger_cash_drift_detected = any(
        row.get("closeout_cash_gap_before") not in (None, 0, 0.0)
        for row in broker_rows
        if isinstance(row, dict)
    )
    alert_surfaces: list[str] = []
    if parity_drift_detected:
        alert_surfaces.append("unexpected_diff_alert")
    if ledger_cash_drift_detected:
        alert_surfaces.append("rollback_required_alert")
    if run_result.rejections:
        alert_surfaces.append("data_quality_alert")
    return RolloutObservabilityRecord(
        runtime_status=str(run_result.diagnostics.get("status", "ok")),
        parity_drift_detected=parity_drift_detected,
        ledger_cash_drift_detected=ledger_cash_drift_detected,
        alert_surfaces=tuple(alert_surfaces),
        audit_artifacts={
            "run_id": run_result.run_id,
            "runner_mode": runner_mode_decision["runner_mode"],
            "runner_mode_default": runner_mode_decision["default_runner_mode"],
            "runner_mode_rollout_stage": runner_mode_decision["rollout_stage"],
            "runner_mode_sizing_semantics": runner_mode_decision["sizing_semantics"],
            "runner_mode_switch_policy": runner_mode_decision["switch_policy"],
            "runner_mode_decision": runner_mode_decision,
            "broker_rule_profile": broker_rule_profile.to_manifest(),
            "intent_count": len(run_result.intents),
            "intent_side_counts": _count_intent_sides(run_result.intents),
            "order_count": len(run_result.orders),
            "fill_count": len(run_result.fills),
            "rejection_count": len(run_result.rejections),
            "broker_report_row_count": len(broker_rows),
            **_interleaved_prefix_diagnostics(run_result),
        },
        rollback_ready=True,
    )


def _interleaved_prefix_diagnostics(run_result: RunResult) -> dict[str, int]:
    metadata = getattr(run_result.request, "metadata", {}) or {}
    keys = (
        "interleaved_prefix_evaluation_refresh_count",
        "interleaved_prefix_evaluation_reuse_count",
    )
    return {
        key: int(metadata[key])
        for key in keys
        if key in metadata and metadata[key] is not None
    }


def _count_intent_sides(intents: tuple[Any, ...]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for intent in intents:
        side = getattr(intent, "side", None)
        key = str(getattr(side, "value", side) or "unknown")
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: item[0].casefold()))


def describe_production_rollout_implementation() -> ProductionRolloutImplementation:
    return ProductionRolloutImplementation()


def describe_runner_mode_decision(runner_mode: str = PRODUCTION_RUNNER_MODE_DEFAULT) -> dict[str, str | bool]:
    normalized = _normalize_runner_mode(runner_mode)
    if normalized == PRODUCTION_RUNNER_MODE_BATCH:
        return {
            "runner_mode": PRODUCTION_RUNNER_MODE_BATCH,
            "default_runner_mode": PRODUCTION_RUNNER_MODE_DEFAULT,
            "is_default": False,
            "rollout_stage": "explicit_rollback_diagnostic",
            "sizing_semantics": "single_pass_full_window_portfolio_build",
            "switch_policy": "available_via_RUN_V2_RUNNER_MODE_batch_or_config_for_rollback",
        }
    if normalized == PRODUCTION_RUNNER_MODE_INTERLEAVED:
        return {
            "runner_mode": PRODUCTION_RUNNER_MODE_INTERLEAVED,
            "default_runner_mode": PRODUCTION_RUNNER_MODE_DEFAULT,
            "is_default": True,
            "rollout_stage": "default",
            "sizing_semantics": "daily_ledger_state_sizing",
            "switch_policy": "approved_default_with_batch_rollback",
        }
    raise AssertionError(f"Unexpected normalized runner_mode={normalized!r}.")


def _resolve_execution_policy(request: ProductionRuntimeRequest) -> ExecutionPolicy:
    return request.compiled_rules.execution_policy


def _resolve_accounting_policy(request: ProductionRuntimeRequest) -> AccountingPolicy:
    return request.compiled_rules.accounting_policy


def _resolve_broker_rule_profile(request: ProductionRuntimeRequest) -> BrokerRuleProfile:
    return request.compiled_rules.broker_rule_profile


def _resolve_runner_mode(request: ProductionRuntimeRequest) -> str:
    return _normalize_runner_mode(request.runner_mode)


def _normalize_runner_mode(value: str) -> str:
    runner_mode = str(value).strip().lower()
    if runner_mode not in PRODUCTION_RUNNER_MODES:
        allowed = ", ".join(PRODUCTION_RUNNER_MODES)
        raise ValueError(f"ProductionRuntimeRequest.runner_mode must be one of: {allowed}.")
    return runner_mode


def _run_engine_request(engine_request: EngineRequest, *, runner_mode: str) -> RunResult:
    if runner_mode == PRODUCTION_RUNNER_MODE_BATCH:
        return run_backtest_v2(engine_request)
    if runner_mode == PRODUCTION_RUNNER_MODE_INTERLEAVED:
        return run_backtest_v2_interleaved(engine_request)
    raise AssertionError(f"Unexpected normalized runner_mode={runner_mode!r}.")


def _resolve_portfolio_policy(request: ProductionRuntimeRequest) -> PortfolioPolicy:
    return request.compiled_rules.portfolio_policy or request.portfolio_policy


def _resolve_run_spec(request: ProductionRuntimeRequest) -> RunSpec:
    overrides = dict(request.compiled_rules.run_spec_overrides)
    valid_names = {field.name for field in fields(RunSpec)}
    filtered = {key: value for key, value in overrides.items() if key in valid_names}
    if not filtered:
        return request.run_spec
    return replace(request.run_spec, **filtered)


def _compiled_rule_metadata(request: ProductionRuntimeRequest) -> dict[str, Any]:
    template_metadata = request.compiled_rules.template_metadata
    return {
        "rules_entry_surface": "compiled_rule_runtime_bundle",
        "compiled_rule_template_id": getattr(template_metadata, "template_id", None),
        "compiled_rule_template_version": getattr(template_metadata, "template_version", None),
    }


def _compiled_rule_spec_view(request: ProductionRuntimeRequest):
    from engine_v2.rules.models import RuleProfileSpec

    return RuleProfileSpec(
        metadata=request.compiled_rules.template_metadata,
        market={},
        portfolio={},
        execution={},
        tradability={},
        fees_taxes={},
        settlement={},
        margin={},
        short_borrow={},
        order_controls={},
        liquidity={},
        observability=request.compiled_rules.observability_config,
        compatibility={},
    )

__all__ = [
    "BrokerRuleProfile",
    "PRODUCTION_RUNNER_MODE_BATCH",
    "PRODUCTION_RUNNER_MODE_DEFAULT",
    "PRODUCTION_RUNNER_MODE_INTERLEAVED",
    "PRODUCTION_RUNNER_MODES",
    "ProductionRuntimeApproval",
    "ProductionRolloutImplementation",
    "ProductionRuntimeRequest",
    "ProductionRuntimeResult",
    "RolloutObservabilityRecord",
    "build_production_engine_request",
    "build_rollout_observability",
    "describe_production_rollout_implementation",
    "describe_runner_mode_decision",
    "run_production_runtime",
]
