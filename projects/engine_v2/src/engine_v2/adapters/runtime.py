"""In-process runtime adapter API for arbitrary Engine V2 requests."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from engine_v2.api.models import EngineRequest, RunResult
from engine_v2.api.runner import run_backtest_v2


RUNTIME_ADAPTER_SURFACE = "v2_internal_non_fixed_runtime_adapter"
RUNTIME_ADAPTER_CONTRACT = "RuntimeAdapterRequest_to_RuntimeAdapterResult"
RUNTIME_ADAPTER_ENTRYPOINT = "engine_v2.adapters.runtime.run_runtime_adapter"
RUNTIME_UNDERLYING_RUNNER = "run_backtest_v2"
RUNTIME_RESULT_COUNT_FIELDS = (
    "order_count",
    "fill_count",
    "event_count",
    "ledger_row_count",
    "position_count",
    "rejection_count",
)
BLOCKED_RUNTIME_SURFACES = (
    "production_runtime_surface",
    "default_entrypoint_surface",
    "main_project_runtime_chain",
    "main_project_cli_entrypoint",
    "web_surface",
    "ai_surface",
)


@dataclass(frozen=True, slots=True)
class RuntimeSurfaceContract:
    """Machine-readable boundary for the V2-internal runtime adapter surface."""

    surface: str = RUNTIME_ADAPTER_SURFACE
    contract: str = RUNTIME_ADAPTER_CONTRACT
    maturity: str = "internal_runtime_surface_contract_frozen"
    request_object: str = "RuntimeAdapterRequest"
    request_payload: str = "EngineRequest"
    result_object: str = "RuntimeAdapterResult"
    run_result_surface: str = "RuntimeAdapterResult.run_result"
    entrypoint: str = RUNTIME_ADAPTER_ENTRYPOINT
    underlying_runner: str = RUNTIME_UNDERLYING_RUNNER
    diagnostics_surface: str = "RuntimeAdapterResult.diagnostics"
    result_count_fields: tuple[str, ...] = RUNTIME_RESULT_COUNT_FIELDS
    allowed_callers: tuple[str, ...] = (
        "projects_engine_v2_internal_adapters",
        "repo_local_tests",
    )
    blocked_surfaces: tuple[str, ...] = BLOCKED_RUNTIME_SURFACES
    rollout_gate: str = "not_ready"
    production_runtime_surface: str = "not_open"
    default_entrypoint_surface: str = "not_open"
    consumer_policy: str = "v2_internal_only_until_rollout_gate_opens"

    def to_manifest(self) -> dict[str, Any]:
        return {
            "surface": self.surface,
            "contract": self.contract,
            "maturity": self.maturity,
            "request_object": self.request_object,
            "request_payload": self.request_payload,
            "result_object": self.result_object,
            "run_result_surface": self.run_result_surface,
            "entrypoint": self.entrypoint,
            "underlying_runner": self.underlying_runner,
            "diagnostics_surface": self.diagnostics_surface,
            "result_count_fields": list(self.result_count_fields),
            "allowed_callers": list(self.allowed_callers),
            "blocked_surfaces": list(self.blocked_surfaces),
            "rollout_gate": self.rollout_gate,
            "production_runtime_surface": self.production_runtime_surface,
            "default_entrypoint_surface": self.default_entrypoint_surface,
            "consumer_policy": self.consumer_policy,
        }


@dataclass(frozen=True, slots=True)
class RuntimeAdapterRequest:
    """Stable non-fixed request object for V2 runtime adapter calls."""

    engine_request: EngineRequest
    surface: str = RUNTIME_ADAPTER_SURFACE

    def __post_init__(self) -> None:
        if not isinstance(self.engine_request, EngineRequest):
            raise TypeError("RuntimeAdapterRequest.engine_request must be an EngineRequest.")
        normalized_surface = self.surface.strip()
        if not normalized_surface:
            raise ValueError("RuntimeAdapterRequest.surface must be non-empty.")
        if normalized_surface in BLOCKED_RUNTIME_SURFACES:
            raise ValueError(
                f"RuntimeAdapterRequest.surface={normalized_surface!r} is blocked until rollout gate opens."
            )


@dataclass(frozen=True, slots=True)
class RuntimeAdapterResult:
    """Stable non-fixed result object for V2 runtime adapter calls."""

    surface: str
    run_id: str
    run_result: RunResult
    diagnostics: Mapping[str, Any]
    order_count: int
    fill_count: int
    event_count: int
    ledger_row_count: int
    position_count: int
    rejection_count: int
    has_activity: bool


def describe_runtime_surface_contract() -> RuntimeSurfaceContract:
    return RuntimeSurfaceContract()


def run_runtime_adapter(request: RuntimeAdapterRequest) -> RuntimeAdapterResult:
    if not isinstance(request, RuntimeAdapterRequest):
        raise TypeError("run_runtime_adapter() expects a RuntimeAdapterRequest.")

    result = run_backtest_v2(request.engine_request)
    return RuntimeAdapterResult(
        surface=request.surface,
        run_id=result.run_id,
        run_result=result,
        diagnostics=result.diagnostics,
        order_count=len(result.orders),
        fill_count=len(result.fills),
        event_count=len(result.events),
        ledger_row_count=len(result.ledger),
        position_count=len(result.positions_end),
        rejection_count=len(result.rejections),
        has_activity=result.has_activity(),
    )


__all__ = [
    "BLOCKED_RUNTIME_SURFACES",
    "RUNTIME_ADAPTER_CONTRACT",
    "RUNTIME_ADAPTER_ENTRYPOINT",
    "RUNTIME_ADAPTER_SURFACE",
    "RUNTIME_RESULT_COUNT_FIELDS",
    "RuntimeSurfaceContract",
    "RuntimeAdapterRequest",
    "RuntimeAdapterResult",
    "describe_runtime_surface_contract",
    "run_runtime_adapter",
]
