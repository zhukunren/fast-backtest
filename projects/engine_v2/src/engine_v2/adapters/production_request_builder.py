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


PRODUCTION_REQUEST_BUILDER_SURFACE = "production_request_builder_draft"
PRODUCTION_REQUEST_BUILDER_STATUS = "blocked_until_production_io_approval"
PRODUCTION_REQUEST_BUILDER_ENTRYPOINT = (
    "engine_v2.adapters.production_request_builder.build_production_request_draft"
)
PRODUCTION_REQUEST_REQUIRED_INPUTS = (
    "run_spec",
    "strategy",
    "market_data",
    "portfolio_policy",
    "execution_policy",
    "accounting_policy",
)


@dataclass(frozen=True, slots=True)
class ProductionRequestDraftInput:
    """Input envelope for validating a future production EngineRequest build."""

    run_spec: RunSpec | None
    strategy: Strategy | None
    market_data: MarketDataBundle | None
    portfolio_policy: PortfolioPolicy | None
    execution_policy: ExecutionPolicy | None
    accounting_policy: AccountingPolicy | None
    analytics_policy: AnalyticsPolicy | None = None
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

    missing_inputs = tuple(
        field_name
        for field_name in PRODUCTION_REQUEST_REQUIRED_INPUTS
        if getattr(payload, field_name) is None
    )
    engine_request = None
    if not missing_inputs:
        engine_request = EngineRequest(
            run_spec=payload.run_spec,
            strategy=payload.strategy,
            market_data=payload.market_data,
            portfolio_policy=payload.portfolio_policy,
            execution_policy=payload.execution_policy,
            accounting_policy=payload.accounting_policy,
            analytics_policy=payload.analytics_policy,
            metadata=dict(payload.metadata),
        )
    evidence = {
        "required_inputs": list(PRODUCTION_REQUEST_REQUIRED_INPUTS),
        "metadata_keys": sorted((str(key) for key in payload.metadata), key=str.casefold),
        "production_io_adapter_status": "implemented_in_repo_local_runtime",
        "production_runtime_surface": "callable_with_explicit_approval",
        "default_entrypoint_surface": "callable_with_cutover_approval",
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


__all__ = [
    "PRODUCTION_REQUEST_BUILDER_ENTRYPOINT",
    "PRODUCTION_REQUEST_BUILDER_STATUS",
    "PRODUCTION_REQUEST_BUILDER_SURFACE",
    "PRODUCTION_REQUEST_REQUIRED_INPUTS",
    "ProductionRequestDraft",
    "ProductionRequestDraftInput",
    "build_production_request_draft",
]
