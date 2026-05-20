"""Shared pipeline helpers for Engine V2 runners."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from engine_v2.domain.events import OrderEvent
from engine_v2.domain.fills import Fill
from engine_v2.domain.intents import IntentLike
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot
from engine_v2.domain.rejections import OrderRejection
from engine_v2.domain.snapshots import DailyLedgerSnapshot
from engine_v2.execution.protocols import ExecutionResult
from engine_v2.portfolio.protocols import PortfolioBuildResult

from .models import EngineRequest, RunResult, RunSpec


@dataclass(frozen=True, slots=True)
class PipelineEvaluation:
    """Execution/accounting output for a concrete order prefix."""

    fills: tuple[Fill, ...] = ()
    events: tuple[OrderEvent, ...] = ()
    rejections: tuple[OrderRejection, ...] = ()
    ledger: tuple[DailyLedgerSnapshot, ...] = ()
    positions_end: tuple[PositionLot, ...] = ()


def build_run_id(request: EngineRequest, *, prefix: str = "engine_v2") -> str:
    return (
        f"{prefix}:{request.run_spec.start_date}:{request.run_spec.end_date}:"
        f"{request.run_spec.frequency.value}:{request.run_spec.execution_timing.value}"
    )


def normalize_portfolio_output(output) -> PortfolioBuildResult:
    if isinstance(output, PortfolioBuildResult):
        return output
    return PortfolioBuildResult(orders=tuple(output))


def normalize_execution_output(output) -> ExecutionResult:
    if isinstance(output, ExecutionResult):
        return output
    return ExecutionResult(fills=tuple(output))


def evaluate_orders(
    request: EngineRequest,
    *,
    orders: Sequence[Order],
    portfolio_rejections: Sequence[OrderRejection] = (),
    market_data=None,
    run_spec: RunSpec | None = None,
) -> PipelineEvaluation:
    """Run execution and accounting for the provided order stream."""

    active_market_data = request.market_data if market_data is None else market_data
    active_run_spec = request.run_spec if run_spec is None else run_spec
    execution_output = request.execution_policy.simulate(
        orders=orders,
        market_data=active_market_data,
        run_spec=active_run_spec,
    )
    execution_result = normalize_execution_output(execution_output)
    rejections = tuple(portfolio_rejections) + tuple(execution_result.rejections)
    ledger, positions_end = request.accounting_policy.build_ledger(
        orders=orders,
        fills=execution_result.fills,
        rejections=rejections,
        market_data=active_market_data,
        run_spec=active_run_spec,
    )
    return PipelineEvaluation(
        fills=tuple(execution_result.fills),
        events=tuple(execution_result.events),
        rejections=rejections,
        ledger=tuple(ledger),
        positions_end=tuple(positions_end),
    )


def build_run_result(
    request: EngineRequest,
    *,
    run_id: str,
    intents: Sequence[IntentLike],
    orders: Sequence[Order],
    evaluation: PipelineEvaluation,
) -> RunResult:
    """Build the public result object and analytics diagnostics."""

    provisional = RunResult(
        run_id=run_id,
        request=request,
        intents=tuple(intents),
        orders=tuple(orders),
        fills=evaluation.fills,
        events=evaluation.events,
        ledger=evaluation.ledger,
        positions_end=evaluation.positions_end,
        rejections=evaluation.rejections,
        diagnostics={},
    )
    diagnostics = (
        dict(request.analytics_policy.build_diagnostics(result=provisional))
        if request.analytics_policy is not None
        else {"status": "ok", "run_id": provisional.run_id, "has_activity": provisional.has_activity()}
    )
    return RunResult(
        run_id=provisional.run_id,
        request=provisional.request,
        intents=provisional.intents,
        orders=provisional.orders,
        fills=provisional.fills,
        events=provisional.events,
        ledger=provisional.ledger,
        positions_end=provisional.positions_end,
        rejections=provisional.rejections,
        diagnostics=diagnostics,
    )


__all__ = [
    "PipelineEvaluation",
    "build_run_id",
    "build_run_result",
    "evaluate_orders",
    "normalize_execution_output",
    "normalize_portfolio_output",
]
