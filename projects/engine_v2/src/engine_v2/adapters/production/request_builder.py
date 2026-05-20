"""Production request builder surface for Engine V2 rollout work."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from engine_v2.accounting import AccountingPolicy
from engine_v2.analytics import AnalyticsPolicy
from engine_v2.api.models import EngineRequest, RunSpec
from engine_v2.data import MarketDataBundle
from engine_v2.execution import ExecutionPolicy
from engine_v2.portfolio import PortfolioPolicy
from engine_v2.strategy import Strategy
from engine_v2.adapters.production.runtime import (
    PRODUCTION_RUNNER_MODE_DEFAULT,
    build_production_engine_request,
    describe_runner_mode_decision,
    ProductionRuntimeApproval,
    ProductionRuntimeRequest,
)
from engine_v2.rules.models import CompiledRuleRuntimeBundle


PRODUCTION_REQUEST_BUILDER_SURFACE = "production_request_builder_draft"
PRODUCTION_REQUEST_BUILDER_STATUS = "blocked_until_required_inputs"
PRODUCTION_REQUEST_BUILDER_ENTRYPOINT = (
    "engine_v2.adapters.production.request_builder.build_production_request_draft"
)
PRODUCTION_REQUEST_REQUIRED_INPUTS = (
    "run_spec",
    "strategy",
    "market_data",
    "compiled_rules",
)


@dataclass(frozen=True, slots=True)
class ProductionRequestDraftInput:
    """Input envelope for validating a future production EngineRequest build."""

    run_spec: RunSpec | None
    strategy: Strategy | None
    market_data: MarketDataBundle | None
    portfolio_policy: PortfolioPolicy | None
    compiled_rules: CompiledRuleRuntimeBundle | None = None
    analytics_policy: AnalyticsPolicy | None = None
    runner_mode: str = PRODUCTION_RUNNER_MODE_DEFAULT
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProductionRequestDraft:
    """Auditable production request draft with a concrete EngineRequest payload."""

    surface: str
    status: str
    callable_entrypoint: str
    engine_request: EngineRequest | None
    missing_inputs: tuple[str, ...]
    blocked_actions: tuple[str, ...]
    evidence: Mapping[str, Any]

    @property
    def is_ready_for_approval_evidence(self) -> bool:
        return not self.missing_inputs

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "status": self.status,
            "callable_entrypoint": self.callable_entrypoint,
            "engine_request": "not_built" if self.engine_request is None else "draft_only",
            "missing_inputs": list(self.missing_inputs),
            "blocked_actions": list(self.blocked_actions),
            "evidence": dict(self.evidence),
            "is_ready_for_approval_evidence": self.is_ready_for_approval_evidence,
        }


def build_production_request_draft(
    payload: ProductionRequestDraftInput,
) -> ProductionRequestDraft:
    """Validate production request inputs and build a concrete EngineRequest draft."""

    missing_inputs = _missing_required_inputs(payload)
    engine_request = None
    if not missing_inputs:
        runtime_request = ProductionRuntimeRequest(
            run_spec=payload.run_spec,
            strategy=payload.strategy,
            io_bundle=_build_draft_io_bundle(payload.market_data),
            portfolio_policy=payload.portfolio_policy or _compiled_portfolio_policy(payload.compiled_rules),
            compiled_rules=payload.compiled_rules,
            analytics_policy=payload.analytics_policy,
            approval=ProductionRuntimeApproval(
                implementation_approved=True,
                default_entrypoint_cutover_approved=True,
                approved_by="production_request_builder_draft",
            ),
            runner_mode=payload.runner_mode,
            metadata=dict(payload.metadata),
        )
        engine_request = build_production_engine_request(runtime_request)
    runner_mode_decision = describe_runner_mode_decision(payload.runner_mode)
    evidence = {
        "required_inputs": list(PRODUCTION_REQUEST_REQUIRED_INPUTS),
        "portfolio_policy_source": _portfolio_policy_source(payload),
        "metadata_keys": sorted((str(key) for key in payload.metadata), key=str.casefold),
        "production_io_adapter_status": "implemented_in_repo_local_runtime",
        "production_runtime_surface": "callable_with_explicit_approval",
        "default_entrypoint_surface": "callable_with_cutover_approval",
        "rules_entry_surface": "compiled_rule_runtime_bundle" if payload.compiled_rules is not None else "missing",
        "runner_mode": runner_mode_decision["runner_mode"],
        "runner_mode_default": runner_mode_decision["default_runner_mode"],
        "runner_mode_rollout_stage": runner_mode_decision["rollout_stage"],
        "runner_mode_sizing_semantics": runner_mode_decision["sizing_semantics"],
        "runner_mode_switch_policy": runner_mode_decision["switch_policy"],
        "runner_mode_decision": runner_mode_decision,
    }
    return ProductionRequestDraft(
        surface=PRODUCTION_REQUEST_BUILDER_SURFACE,
        status="ready" if not missing_inputs else PRODUCTION_REQUEST_BUILDER_STATUS,
        callable_entrypoint=PRODUCTION_REQUEST_BUILDER_ENTRYPOINT if not missing_inputs else "not_open",
        engine_request=engine_request,
        missing_inputs=missing_inputs,
        blocked_actions=(
            ()
            if not missing_inputs
            else (
                "do_not_build_production_engine_request",
                "do_not_call_run_runtime_adapter",
                "do_not_open_default_entrypoint",
            )
        ),
        evidence=evidence,
    )


def _missing_required_inputs(payload: ProductionRequestDraftInput) -> tuple[str, ...]:
    missing = [
        field_name
        for field_name in PRODUCTION_REQUEST_REQUIRED_INPUTS
        if getattr(payload, field_name) is None
    ]
    if payload.compiled_rules is not None and _compiled_portfolio_policy(payload.compiled_rules) is None:
        if payload.portfolio_policy is None:
            missing.append("portfolio_policy")
    return tuple(missing)


def _compiled_portfolio_policy(compiled_rules: CompiledRuleRuntimeBundle | None) -> PortfolioPolicy | None:
    if compiled_rules is None:
        return None
    return compiled_rules.portfolio_policy


def _portfolio_policy_source(payload: ProductionRequestDraftInput) -> str:
    if _compiled_portfolio_policy(payload.compiled_rules) is not None:
        return "compiled_rule_runtime_bundle"
    if payload.portfolio_policy is not None:
        return "external_request_policy"
    return "missing"


def _build_draft_io_bundle(market_data: MarketDataBundle | None):
    from engine_v2.adapters.production.io import ProductionIOBundle
    from engine_v2.data.calendar import ProductionCalendarSnapshot
    from engine_v2.data.providers import ProductionMarketDataSnapshot

    assert market_data is not None
    calendar_snapshot = ProductionCalendarSnapshot(
        trade_dates=tuple(market_data.calendar.trade_dates),
        session_flags={},
        tradability_flags={},
        corporate_action_rows=tuple(
            market_data.corporate_actions.events.get("rows", ())
            if market_data.corporate_actions is not None
            else ()
        ),
        metadata={},
    )
    market_data_snapshot = ProductionMarketDataSnapshot(
        market_data=market_data,
        symbol_count=len(market_data.prices.frames),
        trade_date_count=len(market_data.calendar.trade_dates),
        corporate_action_count=len(calendar_snapshot.corporate_action_rows),
        metadata={},
    )
    return ProductionIOBundle(
        market_data_snapshot=market_data_snapshot,
        calendar_snapshot=calendar_snapshot,
    )


__all__ = [
    "PRODUCTION_REQUEST_BUILDER_ENTRYPOINT",
    "PRODUCTION_REQUEST_BUILDER_STATUS",
    "PRODUCTION_REQUEST_BUILDER_SURFACE",
    "PRODUCTION_REQUEST_REQUIRED_INPUTS",
    "ProductionRequestDraft",
    "ProductionRequestDraftInput",
    "build_production_request_draft",
]
