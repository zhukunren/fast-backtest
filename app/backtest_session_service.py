from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Callable

from backtest.portfolio_runner import run_portfolio_backtest_result
from backtest.results import PortfolioRunResult
from config import AppConfig
from core.run_metadata import build_run_metadata, write_run_metadata
from core.runtime_flags import runtime_flags_scope
from core.runtime_reset import reset_runtime_state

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


def _write_running_metadata(ctx: RuntimeContext, *, strategy_meta) -> dict[str, Any]:
    meta = build_run_metadata(
        ctx.cfg,
        run_id=ctx.run_id,
        start_time=ctx.cfg.backtest.start_time,
        end_time=ctx.cfg.backtest.end_time,
        fast_pipeline=ctx.cfg.run.fast_pipeline,
        strategy_module=ctx.cfg.strategy.module,
        strategy_meta=strategy_meta,
        execution_policy=ctx.execution_policy,
        risk_cfg=ctx.risk_cfg,
        extra={"status": "running"},
    )
    write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
    return meta


def _write_failure_metadata(ctx: RuntimeContext, *, reason: str) -> dict[str, Any]:
    meta = ctx.meta or _write_running_metadata(ctx, strategy_meta=None)
    meta["extra"]["status"] = "failed"
    meta["extra"]["reason"] = reason
    meta["duration_sec"] = float(time.time() - ctx.start_ts)
    write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
    return meta


def _write_completed_metadata(ctx: RuntimeContext, *, result: PortfolioRunResult | None) -> None:
    meta = ctx.meta or _write_running_metadata(ctx, strategy_meta=None)
    meta["duration_sec"] = float(time.time() - ctx.start_ts)
    meta["extra"]["status"] = "completed"
    stage_timings = result.stage_timings_or_empty() if isinstance(result, PortfolioRunResult) else {}
    if stage_timings:
        meta["extra"]["stage_timings_sec"] = stage_timings
    write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
    ctx.logger.info("run_complete run_id=%s duration=%.2f", ctx.run_id, meta["duration_sec"])


def _run_backtest_execution(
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
            cfg=ctx.cfg,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
            strategy=strategy,
        )
    except Exception as exc:
        ctx.logger.exception("run_portfolio_backtest_failed run_id=%s", ctx.run_id)
        ctx.meta = _write_failure_metadata(
            ctx,
            reason=f"run_portfolio_backtest_result: {exc}",
        )
        ctx.warn_collector.emit_summary(ctx.raw_print)
        raise


def run_backtest_session(
    cfg: AppConfig,
    *,
    raw_print: Callable[..., None] = print,
    print_summary: bool,
    bootstrap: RuntimeBootstrapService | None = None,
    summary: RunSummaryService | None = None,
    diagnostics: BacktestDiagnosticsService | None = None,
) -> BacktestSessionOutcome:
    bootstrap = bootstrap or RuntimeBootstrapService()
    summary = summary or RunSummaryService()
    diagnostics = diagnostics or BacktestDiagnosticsService()

    warn_collector = WarningCollector()
    ctx = bootstrap.build_runtime(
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
        execution_policy = bootstrap.log_execution_policy(ctx)
        ctx.execution_policy = execution_policy
        if not bootstrap.validate_and_log_config(ctx):
            return BacktestSessionOutcome(ctx=ctx, strategy=None, result=None)

        bootstrap.log_run_start(ctx)
        bootstrap.clear_outputs_if_needed(ctx)

        strategy = bootstrap.load_strategy_or_fail(ctx)
        if strategy is None:
            return BacktestSessionOutcome(ctx=ctx, strategy=None, result=None)

        spec, risk_cfg = bootstrap.log_strategy_contract(ctx, strategy)
        ctx.strategy_spec = spec
        ctx.risk_cfg = risk_cfg
        ctx.meta = _write_running_metadata(ctx, strategy_meta=spec)

        result = _run_backtest_execution(
            ctx,
            strategy,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
        )
        diagnostics.collect_and_write(
            ctx,
            result,
            strategy,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
            ensure_meta=lambda: _write_running_metadata(
                ctx,
                strategy_meta=ctx.strategy_spec,
            ),
        )
        if print_summary:
            summary.print_final_summary(
                ctx,
                result,
                ensure_meta=lambda: _write_running_metadata(ctx, strategy_meta=None),
            )
        _write_completed_metadata(ctx, result=result)
        return BacktestSessionOutcome(ctx=ctx, strategy=strategy, result=result)

__all__ = [
    "BacktestSessionOutcome",
    "run_backtest_session",
]
