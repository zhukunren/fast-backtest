"""In-process runtime adapter API for arbitrary Engine V2 requests."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from engine_v2.api.models import EngineRequest, RunResult
from engine_v2.api.runner import run_backtest_v2


@dataclass(frozen=True, slots=True)
class RuntimeAdapterRequest:
    """Stable non-fixed request object for V2 runtime adapter calls."""

    engine_request: EngineRequest
    surface: str = "v2_internal_non_fixed_runtime_adapter"

    def __post_init__(self) -> None:
        if not isinstance(self.engine_request, EngineRequest):
            raise TypeError("RuntimeAdapterRequest.engine_request must be an EngineRequest.")
        if not self.surface.strip():
            raise ValueError("RuntimeAdapterRequest.surface must be non-empty.")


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
    "RuntimeAdapterRequest",
    "RuntimeAdapterResult",
    "run_runtime_adapter",
]
