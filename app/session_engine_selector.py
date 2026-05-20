from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from backtest.portfolio_runner import run_portfolio_backtest_result
from backtest.results import PortfolioRunResult

from .runtime import RuntimeContext
from .v2_request_mapper import run_v2_session


class SessionEngine(Protocol):
    name: str

    def run(
        self,
        ctx: RuntimeContext,
        strategy,
        *,
        spec,
        execution_policy,
        risk_cfg,
    ) -> PortfolioRunResult:
        ...


@dataclass(frozen=True, slots=True)
class V1SessionEngine:
    name: str = "v1"

    def run(
        self,
        ctx: RuntimeContext,
        strategy,
        *,
        spec,
        execution_policy,
        risk_cfg,
    ) -> PortfolioRunResult:
        return run_portfolio_backtest_result(
            ctx.cfg.backtest.start_time,
            ctx.cfg.backtest.end_time,
            trade_func=strategy.trade_function,
            logger=ctx.logger,
            run_id=ctx.run_id,
            cfg=ctx.cfg,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
            runtime_cache=getattr(ctx, "runtime_cache", None),
            strategy=strategy,
        )


@dataclass(frozen=True, slots=True)
class V2SessionEngine:
    name: str = "v2"

    def run(
        self,
        ctx: RuntimeContext,
        strategy,
        *,
        spec,
        execution_policy,
        risk_cfg,
    ) -> PortfolioRunResult:
        return run_v2_session(
            ctx,
            strategy,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
        )


def resolve_session_engine(engine_name: str | None) -> SessionEngine:
    normalized = str(engine_name or "v2").strip().lower()
    if normalized == "v2":
        return V2SessionEngine()
    return V1SessionEngine()


__all__ = [
    "SessionEngine",
    "V1SessionEngine",
    "V2SessionEngine",
    "resolve_session_engine",
]
