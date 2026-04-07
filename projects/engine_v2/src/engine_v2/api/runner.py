"""Draft runner entrypoint for Engine V2."""
from __future__ import annotations

from engine_v2.portfolio.context import PortfolioContext
from engine_v2.portfolio.protocols import PortfolioBuildResult
from engine_v2.execution.protocols import ExecutionResult

from .models import EngineRequest, RunResult


def run_backtest_v2(request: EngineRequest) -> RunResult:
    """Execute the current standalone V2 pipeline."""
    intents = tuple(
        request.strategy.generate_intents(
            run_spec=request.run_spec,
            market_data=request.market_data,
        )
    )
    context = PortfolioContext(
        run_spec=request.run_spec,
        market_data=request.market_data,
        existing_positions=(),
        cash=request.run_spec.initial_cash,
    )
    portfolio_output = request.portfolio_policy.build_orders(intents=intents, context=context)
    portfolio_result = _normalize_portfolio_output(portfolio_output)

    execution_output = request.execution_policy.simulate(
        orders=portfolio_result.orders,
        market_data=request.market_data,
        run_spec=request.run_spec,
    )
    execution_result = _normalize_execution_output(execution_output)
    rejections = portfolio_result.rejections + execution_result.rejections
    ledger, positions_end = request.accounting_policy.build_ledger(
        orders=portfolio_result.orders,
        fills=execution_result.fills,
        rejections=rejections,
        market_data=request.market_data,
        run_spec=request.run_spec,
    )

    provisional = RunResult(
        run_id=_build_run_id(request),
        request=request,
        orders=portfolio_result.orders,
        fills=execution_result.fills,
        events=execution_result.events,
        ledger=tuple(ledger),
        positions_end=tuple(positions_end),
        rejections=rejections,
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
        orders=provisional.orders,
        fills=provisional.fills,
        events=provisional.events,
        ledger=provisional.ledger,
        positions_end=provisional.positions_end,
        rejections=provisional.rejections,
        diagnostics=diagnostics,
    )


def _build_run_id(request: EngineRequest) -> str:
    return (
        f"engine_v2:{request.run_spec.start_date}:{request.run_spec.end_date}:"
        f"{request.run_spec.frequency.value}:{request.run_spec.execution_timing.value}"
    )


def _normalize_portfolio_output(output) -> PortfolioBuildResult:
    if isinstance(output, PortfolioBuildResult):
        return output
    return PortfolioBuildResult(orders=tuple(output))


def _normalize_execution_output(output) -> ExecutionResult:
    if isinstance(output, ExecutionResult):
        return output
    return ExecutionResult(fills=tuple(output))
