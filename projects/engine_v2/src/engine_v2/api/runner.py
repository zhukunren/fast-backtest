"""Draft runner entrypoint for Engine V2."""
from __future__ import annotations

from engine_v2.portfolio.context import PortfolioContext

from .models import EngineRequest, RunResult
from .pipeline import (
    build_run_id,
    build_run_result,
    evaluate_orders,
    normalize_portfolio_output,
)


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
        equity=request.run_spec.initial_cash,
    )
    portfolio_output = request.portfolio_policy.build_orders(intents=intents, context=context)
    portfolio_result = normalize_portfolio_output(portfolio_output)

    evaluation = evaluate_orders(
        request,
        orders=portfolio_result.orders,
        portfolio_rejections=portfolio_result.rejections,
    )
    return build_run_result(
        request,
        run_id=build_run_id(request),
        intents=intents,
        orders=portfolio_result.orders,
        evaluation=evaluation,
    )


__all__ = ["run_backtest_v2"]
