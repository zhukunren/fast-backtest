"""Draft production request builder surface for pre-rollout Engine V2 gates."""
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
    """Auditable pre-rollout draft; it never opens a callable production request."""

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
    """Validate production request inputs without building or running production EngineRequest."""

    missing_inputs = tuple(
        field_name
        for field_name in PRODUCTION_REQUEST_REQUIRED_INPUTS
        if getattr(payload, field_name) is None
    )
    evidence = {
        "required_inputs": list(PRODUCTION_REQUEST_REQUIRED_INPUTS),
        "metadata_keys": sorted((str(key) for key in payload.metadata), key=str.casefold),
        "production_io_adapter_status": "not_implemented",
        "production_runtime_surface": "not_open",
        "default_entrypoint_surface": "not_open",
    }
    return ProductionRequestDraft(
        surface=PRODUCTION_REQUEST_BUILDER_SURFACE,
        status=PRODUCTION_REQUEST_BUILDER_STATUS,
        callable_entrypoint="not_open",
        engine_request=None,
        missing_inputs=missing_inputs,
        blocked_actions=(
            "do_not_build_production_engine_request",
            "do_not_call_run_runtime_adapter",
            "do_not_open_default_entrypoint",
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
