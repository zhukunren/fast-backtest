from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from backtest.run_result import PortfolioRunResult
from config import AppConfig
from core.runtime_flags import runtime_flags_scope
from core.runtime_reset import reset_runtime_state

from .artifact_export_service import ArtifactExportService
from .backtest_execution_service import BacktestExecutionService
from .console import WarningCollector
from .diagnostics_service import BacktestDiagnosticsService
from .run_summary_service import RunSummaryService
from .runtime import RuntimeContext
from .runtime_bootstrap_service import RuntimeBootstrapService


@dataclass(frozen=True, slots=True)
class BacktestSessionOutcome:
    ctx: RuntimeContext
    strategy: object | None
    result: PortfolioRunResult | None


class BacktestSessionService:
    """Shared execution session for CLI and programmatic callers."""

    def __init__(self) -> None:
        self.bootstrap = RuntimeBootstrapService()
        self.artifacts = ArtifactExportService()
        self.executor = BacktestExecutionService(self.artifacts)
        self.summary = RunSummaryService()
        self.diagnostics = BacktestDiagnosticsService()

    def run(
        self,
        cfg: AppConfig,
        *,
        raw_print: Callable[..., None] = print,
        print_summary: bool,
    ) -> BacktestSessionOutcome:
        warn_collector = WarningCollector()
        ctx = self.bootstrap.build_runtime(
            cfg,
            raw_print=raw_print,
            warn_collector=warn_collector,
        )
        strategy = None
        result = None
        with runtime_flags_scope(
            quiet=bool(cfg.run.quiet),
            tag_log_path=ctx.tag_log_path,
        ):
            reset_runtime_state(clear_strategy_cache=True)
            execution_policy = self.bootstrap.log_execution_policy(ctx)
            ctx.execution_policy = execution_policy
            if not self.bootstrap.validate_and_log_config(ctx):
                return BacktestSessionOutcome(ctx=ctx, strategy=None, result=None)

            self.bootstrap.log_run_start(ctx)
            self.bootstrap.clear_outputs_if_needed(ctx)

            strategy = self.bootstrap.load_strategy_or_fail(ctx)
            if strategy is None:
                return BacktestSessionOutcome(ctx=ctx, strategy=None, result=None)

            spec, risk_cfg = self.bootstrap.log_strategy_contract(ctx, strategy)
            ctx.strategy_spec = spec
            ctx.risk_cfg = risk_cfg
            ctx.meta = self.artifacts.write_running_metadata(ctx, strategy_meta=spec)

            result = self.executor.run(
                ctx,
                strategy,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
            )
            self.diagnostics.collect_and_write(
                ctx,
                result,
                strategy,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
                ensure_meta=lambda: self.artifacts.write_running_metadata(
                    ctx,
                    strategy_meta=ctx.strategy_spec,
                ),
            )
            if print_summary:
                self.summary.print_final_summary(
                    ctx,
                    result,
                    ensure_meta=lambda: self.artifacts.write_running_metadata(ctx, strategy_meta=None),
                )
            self.artifacts.write_completed_metadata(ctx, result=result)
            return BacktestSessionOutcome(ctx=ctx, strategy=strategy, result=result)
