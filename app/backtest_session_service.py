from __future__ import annotations

from dataclasses import dataclass
from contextlib import nullcontext
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Callable, Mapping

from config import AppConfig, apply_config_overrides
from backtest.artifacts import ArtifactPolicy, output_run_lock
from backtest.orchestration import run_backtest
from backtest.result import CurvePayload, RunResult
from core.logging import close_run_logger
from strategies.spec import RiskControlSpec

from .diagnostics_service import BacktestDiagnosticsService
from .backtest_session_failures import record_unhandled_session_failure as _record_unhandled_session_failure_impl
from .run_summary_service import RunSummaryService
from .runtime import RuntimeContext
from .runtime_bootstrap_service import RuntimeBootstrapService
from .runtime_host import RuntimeHost, RuntimeResources
from .runtime_request import ResourceRequest, RuntimeRequest
from .runtime_service import get_runtime_host
from .backtest_session_workflow import SessionWorkflowHooks, run_backtest_session_impl as _run_backtest_session_workflow
from .session_metadata import (
    read_session_meta_status,
    write_completed_metadata_or_fail as write_completed_metadata,
    write_failed_metadata,
    write_running_metadata,
)


@dataclass(frozen=True, slots=True)
class BacktestSessionOutcome:
    ctx: RuntimeContext
    strategy: object | None
    result: RunResult | None


def _outcome(
    ctx: RuntimeContext,
    *,
    strategy: object | None = None,
    result: RunResult | None = None,
) -> BacktestSessionOutcome:
    return BacktestSessionOutcome(ctx=ctx, strategy=strategy, result=result)


def _session_output_lock(ctx: RuntimeContext):
    """Hold the shared output root through the session's final publication."""
    output_root = getattr(ctx, "output_root", None)
    if output_root is None:
        # Lightweight service tests may use a context stub without filesystem
        # paths. Production RuntimeContext instances always carry this root.
        return nullcontext()
    return output_run_lock(
        Path(output_root),
        run_id=str(getattr(ctx, "run_id", "") or ""),
        purpose="backtest_session",
    )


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


def _bind_runtime_universe(
    ctx: RuntimeContext,
    *,
    stock_code_list: Sequence[str] | None,
    fixed_rebalance: bool,
) -> tuple[str, ...] | None:
    from .pit_session import bind_runtime_universe

    return bind_runtime_universe(
        ctx,
        stock_code_list=stock_code_list,
        fixed_rebalance=fixed_rebalance,
    )


def _emit_session_progress(ctx: RuntimeContext, *, stage: str, message: str) -> None:
    """Keep long synchronous CLI runs visibly alive without changing quiet mode."""
    try:
        ctx.logger.info("session_progress run_id=%s stage=%s", ctx.run_id, stage)
    except Exception:
        pass
    if bool(getattr(ctx.cfg.run, "quiet", False)):
        return
    ctx.raw_print(message)


def _record_unhandled_session_failure(
    ctx: RuntimeContext,
    exc: Exception,
    *,
    stage: str,
) -> None:
    _record_unhandled_session_failure_impl(
        ctx,
        exc,
        stage=stage,
        read_status=read_session_meta_status,
        write_failed=write_failed_metadata,
        session_lock=_session_output_lock,
    )


def _disabled_risk_policy() -> RiskControlSpec:
    return RiskControlSpec(
        enable_nv=False,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )


def _complete_successful_session(
    ctx: RuntimeContext,
    *,
    strategy: object | None,
    result: RunResult,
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
        payload = result.payload if isinstance(result, RunResult) else None
        metrics = payload.metrics if isinstance(payload, CurvePayload) else None
        event_logger.emit(
            "run_complete",
            status="completed",
            duration_sec=round(float(meta["duration_sec"]), 6),
            final_net_value=metrics.final_net_value if metrics is not None else None,
            max_drawdown=metrics.max_drawdown if metrics is not None else None,
        )
    return _outcome(ctx, strategy=strategy, result=result)


def _run_backtest_execution(
    ctx: RuntimeContext,
    strategy,
    *,
    spec,
    execution_policy,
    risk_cfg,
    artifact_policy: ArtifactPolicy,
    stock_code_list: Sequence[str] | None = None,
    pit_snapshot=None,
) -> RunResult:
    failure_stage = "run_backtest"
    try:
        return run_backtest(
            ctx.cfg.backtest.start_time,
            ctx.cfg.backtest.end_time,
            logger=ctx.logger,
            run_id=ctx.run_id,
            cfg=ctx.cfg,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
            artifact_policy=artifact_policy,
            stock_code_list=stock_code_list,
            universe_resolution=getattr(ctx, "universe_resolution", None),
            strategy=strategy,
            strategy_descriptor=ctx.strategy_descriptor,
            execution_cache=getattr(ctx, "execution_cache", None),
            runtime_resources=getattr(ctx, "runtime_resources", None),
            defer_artifact_publish=True,
            pit_snapshot=pit_snapshot,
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


def _run_backtest_session_impl(
    cfg: AppConfig,
    *,
    raw_print: Callable[..., None] = print,
    print_summary: bool,
    stock_code_list: Sequence[str] | None = None,
    bootstrap: RuntimeBootstrapService | None = None,
    summary: RunSummaryService | None = None,
    diagnostics: BacktestDiagnosticsService | None = None,
    prepared_strategy: object | None = None,
    prepared_strategy_descriptor: object | None = None,
    execution_cache=None,
    artifact_policy: ArtifactPolicy | str = ArtifactPolicy.NONE,
    runtime_request: RuntimeRequest | None = None,
    runtime_resources: RuntimeResources | None = None,
) -> BacktestSessionOutcome:
    hooks = SessionWorkflowHooks(
        outcome=_outcome,
        session_output_lock=_session_output_lock,
        run_backtest_session_with_overrides=run_backtest_session_with_overrides,
        bind_strategy_runtime_context=_bind_strategy_runtime_context,
        bind_runtime_universe=_bind_runtime_universe,
        emit_session_progress=_emit_session_progress,
        disabled_risk_policy=_disabled_risk_policy,
        run_backtest_execution=_run_backtest_execution,
        complete_successful_session=_complete_successful_session,
        record_unhandled_session_failure=_record_unhandled_session_failure,
        close_run_logger=close_run_logger,
    )
    return _run_backtest_session_workflow(
        cfg,
        raw_print=raw_print,
        print_summary=print_summary,
        stock_code_list=stock_code_list,
        bootstrap=bootstrap,
        summary=summary,
        diagnostics=diagnostics,
        prepared_strategy=prepared_strategy,
        prepared_strategy_descriptor=prepared_strategy_descriptor,
        execution_cache=execution_cache,
        artifact_policy=artifact_policy,
        runtime_request=runtime_request,
        runtime_resources=runtime_resources,
        hooks=hooks,
    )


def run_backtest_session(
    cfg: AppConfig,
    *,
    raw_print: Callable[..., None] = print,
    print_summary: bool,
    stock_code_list: Sequence[str] | None = None,
    bootstrap: RuntimeBootstrapService | None = None,
    summary: RunSummaryService | None = None,
    diagnostics: BacktestDiagnosticsService | None = None,
    prepared_strategy: object | None = None,
    prepared_strategy_descriptor: object | None = None,
    execution_cache=None,
    artifact_policy: ArtifactPolicy | str = ArtifactPolicy.NONE,
    runtime_host: RuntimeHost | None = None,
    runtime_request: RuntimeRequest | None = None,
    resource_request: ResourceRequest | None = None,
) -> BacktestSessionOutcome:
    if runtime_host is None:
        runtime_host = get_runtime_host()
    if execution_cache is not None:
        raise ValueError("runtime_host owns execution_cache; pass no external cache")

    request = runtime_request or RuntimeRequest.for_session(
        cfg,
        output_policy=artifact_policy,
        resource_request=resource_request,
        descriptor=prepared_strategy_descriptor,
    )
    # A request supplied by this API already has the caller's config object;
    # preserving that identity keeps the existing embedding/test seam intact.
    # An externally constructed RuntimeRequest remains authoritative and uses
    # its own frozen config copy.
    session_cfg = (
        cfg
        if runtime_request is None
        else (request.config if request.config is not None else cfg)
    )
    session_artifact_policy = (
        request.output_policy
        if request.output_policy is not None
        else artifact_policy
    )

    def _host_runner(resources: RuntimeResources) -> BacktestSessionOutcome:
        descriptor = prepared_strategy_descriptor or request.descriptor
        strategy = prepared_strategy
        if strategy is None and descriptor is not None:
            strategy = getattr(descriptor, "strategy", None)
        return _run_backtest_session_impl(
            session_cfg,
            raw_print=raw_print,
            print_summary=print_summary,
            stock_code_list=stock_code_list,
            bootstrap=bootstrap,
            summary=summary,
            diagnostics=diagnostics,
            prepared_strategy=strategy,
            prepared_strategy_descriptor=descriptor if strategy is not None else None,
            execution_cache=resources.execution_cache,
            artifact_policy=session_artifact_policy,
            runtime_request=request,
            runtime_resources=resources,
        )

    return runtime_host.run(request, runner=_host_runner)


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
    prepared_strategy: object | None = None,
    prepared_strategy_descriptor: object | None = None,
    execution_cache=None,
    artifact_policy: ArtifactPolicy | str = ArtifactPolicy.NONE,
    runtime_host: RuntimeHost | None = None,
    runtime_request: RuntimeRequest | None = None,
    resource_request: ResourceRequest | None = None,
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
        prepared_strategy=prepared_strategy,
        prepared_strategy_descriptor=prepared_strategy_descriptor,
        execution_cache=execution_cache,
        artifact_policy=artifact_policy,
        runtime_host=runtime_host,
        runtime_request=runtime_request,
        resource_request=resource_request,
    )

__all__ = [
    "BacktestSessionOutcome",
    "_run_backtest_session_impl",
    "run_backtest_session",
    "run_backtest_session_with_overrides",
]
