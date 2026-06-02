from __future__ import annotations

from dataclasses import dataclass
from contextlib import nullcontext
from collections.abc import Sequence
from typing import Any, Callable, Mapping

from config import AppConfig, apply_config_overrides
from backtest.portfolio_runner import run_portfolio_backtest_result
from core.runtime_flags import runtime_flags_scope
from runtime_lifecycle.reset import reset_runtime_state

from .console import WarningCollector
from .diagnostics_service import BacktestDiagnosticsService
from .run_summary_service import RunSummaryService
from .runtime import RuntimeContext
from .runtime_bootstrap_service import RuntimeBootstrapService
from .session_metadata import (
    write_completed_metadata,
    write_failed_metadata,
    write_running_metadata,
)


@dataclass(frozen=True, slots=True)
class BacktestSessionOutcome:
    ctx: RuntimeContext
    strategy: object | None
    result: object | None


def _outcome(
    ctx: RuntimeContext,
    *,
    strategy: object | None = None,
    result: object | None = None,
) -> BacktestSessionOutcome:
    return BacktestSessionOutcome(ctx=ctx, strategy=strategy, result=result)


def _write_session_running_metadata(ctx: RuntimeContext) -> dict[str, Any]:
    return write_running_metadata(
        ctx,
        strategy_meta=ctx.strategy_spec,
        risk_cfg=ctx.risk_cfg,
    )


def _make_running_meta_callback(ctx: RuntimeContext) -> Callable[[], dict[str, Any]]:
    return lambda: _write_session_running_metadata(ctx)


def _bind_strategy_runtime_context(
    ctx: RuntimeContext,
    *,
    spec,
    risk_cfg,
) -> Callable[[], dict[str, Any]]:
    ctx.strategy_spec = spec
    ctx.risk_cfg = risk_cfg
    ensure_meta = _make_running_meta_callback(ctx)
    ctx.meta = ensure_meta()
    return ensure_meta


def _complete_successful_session(
    ctx: RuntimeContext,
    *,
    strategy: object,
    result: object,
) -> BacktestSessionOutcome:
    meta = write_completed_metadata(
        ctx,
        result=result,
        strategy_meta=ctx.strategy_spec,
        risk_cfg=ctx.risk_cfg,
    )
    ctx.logger.info("run_complete run_id=%s duration=%.2f", ctx.run_id, meta["duration_sec"])
    event_logger = getattr(ctx, "event_logger", None)
    if event_logger is not None:
        event_logger.emit(
            "run_complete",
            status="completed",
            duration_sec=round(float(meta["duration_sec"]), 6),
            final_net_value=getattr(result, "final_net_value", None),
            max_drawdown=getattr(result, "max_drawdown", None),
        )
    return _outcome(ctx, strategy=strategy, result=result)


def _run_backtest_execution(
    ctx: RuntimeContext,
    strategy,
    *,
    spec,
    execution_policy,
    risk_cfg,
    stock_code_list: Sequence[str] | None = None,
) -> object:
    failure_stage = "run_portfolio_backtest_result"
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
            runtime_cache=getattr(ctx, "runtime_cache", None),
            stock_code_list=stock_code_list,
            strategy=strategy,
        )
    except Exception as exc:
        ctx.logger.exception("portfolio_backtest_failed run_id=%s", ctx.run_id)
        ctx.raw_print(f"[ERROR] 回测失败: {exc}")
        ctx.raw_print(f"详情见日志: {ctx.tag_log_path}")
        event_logger = getattr(ctx, "event_logger", None)
        if event_logger is not None:
            event_logger.emit(
                "run_failed",
                stage=failure_stage,
                status="failed",
                error_type=type(exc).__name__,
                error=str(exc),
            )
        ctx.meta = write_failed_metadata(
            ctx,
            reason=f"{failure_stage}: {exc}",
            strategy_meta=ctx.strategy_spec,
            risk_cfg=ctx.risk_cfg,
        )
        ctx.warn_collector.emit_summary(ctx.raw_print)
        raise


def run_backtest_session(
    cfg: AppConfig,
    *,
    raw_print: Callable[..., None] = print,
    print_summary: bool,
    stock_code_list: Sequence[str] | None = None,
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
        event_logger = getattr(ctx, "event_logger", None)
        if event_logger is not None:
            event_logger.emit(
                "run_start",
                status="starting",
                start_time=cfg.backtest.start_time,
                end_time=cfg.backtest.end_time,
                fast_pipeline=bool(getattr(cfg.run, "fast_pipeline", False)),
                run_mode=getattr(cfg.run, "run_mode", None),
                engine="v1",
            )
        reset_runtime_state(clear_strategy_cache=True)
        execution_policy = bootstrap.log_execution_policy(ctx)
        ctx.execution_policy = execution_policy
        if not bootstrap.validate_and_log_config(ctx):
            if event_logger is not None:
                event_logger.emit("run_failed", stage="config_validation", status="failed")
            return _outcome(ctx)

        bootstrap.log_run_start(ctx)
        load_span = event_logger.span("load_strategy") if event_logger is not None else nullcontext()
        with load_span:
            strategy = bootstrap.load_strategy_or_fail(ctx)
        if strategy is None:
            if event_logger is not None:
                event_logger.emit("run_failed", stage="load_strategy", status="failed")
            return _outcome(ctx)
        clear_span = event_logger.span("clear_outputs") if event_logger is not None else nullcontext()
        with clear_span:
            bootstrap.clear_outputs_if_needed(ctx)

        contract_span = event_logger.span("strategy_contract") if event_logger is not None else nullcontext()
        with contract_span:
            spec, risk_cfg = bootstrap.log_strategy_contract(ctx, strategy)
        ensure_meta = _bind_strategy_runtime_context(ctx, spec=spec, risk_cfg=risk_cfg)

        backtest_stage = "run_portfolio_backtest_result"
        backtest_span = event_logger.span(backtest_stage) if event_logger is not None else nullcontext()
        with backtest_span:
            result = _run_backtest_execution(
                ctx,
                strategy,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
                stock_code_list=stock_code_list,
            )
        diagnostics_span = event_logger.span("diagnostics") if event_logger is not None else nullcontext()
        with diagnostics_span:
            diagnostics.collect_and_write(
                ctx,
                result,
                ensure_meta=ensure_meta,
            )
        if print_summary:
            summary_span = event_logger.span("summary") if event_logger is not None else nullcontext()
            with summary_span:
                summary.print_final_summary(
                    ctx,
                    result,
                    ensure_meta=ensure_meta,
                )
        return _complete_successful_session(ctx, strategy=strategy, result=result)


def run_backtest_session_with_overrides(
    base_cfg: AppConfig,
    overrides: Mapping[str, Any] | None = None,
    *,
    raw_print: Callable[..., None] = print,
    print_summary: bool,
    stock_code_list: Sequence[str] | None = None,
    bootstrap: RuntimeBootstrapService | None = None,
    summary: RunSummaryService | None = None,
    diagnostics: BacktestDiagnosticsService | None = None,
) -> BacktestSessionOutcome:
    cfg = apply_config_overrides(base_cfg, overrides or {})
    return run_backtest_session(
        cfg,
        raw_print=raw_print,
        print_summary=print_summary,
        stock_code_list=stock_code_list,
        bootstrap=bootstrap,
        summary=summary,
        diagnostics=diagnostics,
    )

__all__ = [
    "BacktestSessionOutcome",
    "run_backtest_session",
    "run_backtest_session_with_overrides",
]
