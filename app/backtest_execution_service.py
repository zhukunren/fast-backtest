from __future__ import annotations

from backtest.portfolio_runner import run_portfolio_backtest_result
from backtest.run_result import PortfolioRunResult

from .artifact_export_service import ArtifactExportService
from .runtime import RuntimeContext


class BacktestExecutionService:
    """Execute the portfolio backtest and persist failure metadata on errors."""

    def __init__(self, artifacts: ArtifactExportService | None = None) -> None:
        self.artifacts = artifacts or ArtifactExportService()

    def run(
        self,
        ctx: RuntimeContext,
        strategy,
        *,
        spec,
        execution_policy,
        risk_cfg,
    ) -> PortfolioRunResult:
        try:
            return run_portfolio_backtest_result(
                ctx.cfg.backtest.start_time,
                ctx.cfg.backtest.end_time,
                trade_func=strategy.trade_function,
                logger=ctx.logger,
                run_id=ctx.run_id,
                store=ctx.store,
                cfg=ctx.cfg,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
                strategy=strategy,
            )
        except Exception as exc:
            ctx.logger.exception("run_portfolio_backtest_failed run_id=%s", ctx.run_id)
            ctx.meta = self.artifacts.write_failure_metadata(
                ctx,
                reason=f"run_portfolio_backtest: {exc}",
            )
            ctx.warn_collector.emit_summary(ctx.raw_print)
            raise
