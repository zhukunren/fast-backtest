"""Shared CLI/Web session lifecycle, from preparation through final publication."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from backtest.artifacts import output_run_lock
from backtest.context import PreparedBacktest
from backtest.engines import engine_registration
from backtest.orchestration import run_prepared_backtest
from backtest.result import CurvePayload, RunResult
from config import apply_config_overrides, session_config_scope
from core.logging import close_run_logger
from core.runtime_flags import runtime_flags_scope
from strategies.spec import RiskControlSpec

from .backtest_session_failures import record_unhandled_session_failure as _record_unhandled_session_failure_impl
from .console import WarningCollector
from .diagnostics_service import BacktestDiagnosticsService
from .run_summary_service import RunSummaryService
from .runtime import RuntimeContext
from .runtime_bootstrap_service import RuntimeBootstrapService
from .runtime_host import RuntimeHost, RuntimeResources
from .runtime_request import SessionRequest
from .runtime_service import get_runtime_host
from .session_metadata import (
    read_session_meta_status,
    stage_session_result,
    write_failed_metadata,
    write_running_metadata,
)
from .session_metadata import write_completed_metadata_or_fail as write_completed_metadata

if TYPE_CHECKING:
    from strategies.descriptor import LoadedStrategyDescriptor
    from strategies.protocol import StrategyLike


@dataclass(frozen=True, slots=True)
class BacktestSessionOutcome:
    ctx: RuntimeContext
    strategy: StrategyLike | None
    result: RunResult | None


def _outcome(
    ctx: RuntimeContext, *, strategy: StrategyLike | None = None, result: RunResult | None = None
) -> BacktestSessionOutcome:
    return BacktestSessionOutcome(ctx=ctx, strategy=strategy, result=result)


def _session_output_lock(ctx: RuntimeContext):
    """Hold the shared output root through the session's final publication."""
    output_root = getattr(ctx, "output_root", None)
    if output_root is None:
        # Lightweight service tests may use a context stub without filesystem
        # paths. Production RuntimeContext instances always carry this root.
        return nullcontext()
    return output_run_lock(Path(output_root), run_id=str(getattr(ctx, "run_id", "") or ""), purpose="backtest_session")


def _initialize_session_metadata(ctx: RuntimeContext) -> Callable[[], dict[str, Any]]:
    def ensure_meta() -> dict[str, Any]:
        return write_running_metadata(ctx, strategy_meta=ctx.strategy_spec, risk_cfg=ctx.risk_cfg)

    ctx.meta = ensure_meta()
    return ensure_meta


def _bind_runtime_universe(
    ctx: RuntimeContext, *, stock_code_list: Sequence[str] | None, fixed_rebalance: bool
) -> tuple[str, ...] | None:
    from .pit_session import bind_runtime_universe

    return bind_runtime_universe(ctx, stock_code_list=stock_code_list, fixed_rebalance=fixed_rebalance)


def _emit_session_progress(ctx: RuntimeContext, *, stage: str, message: str) -> None:
    """Keep long synchronous CLI runs visibly alive without changing quiet mode."""
    try:
        ctx.logger.info("session_progress run_id=%s stage=%s", ctx.run_id, stage)
    except Exception:
        pass
    if bool(getattr(ctx.cfg.run, "quiet", False)):
        return
    ctx.raw_print(message)


def _record_unhandled_session_failure(ctx: RuntimeContext, exc: Exception, *, stage: str) -> None:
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
    ctx: RuntimeContext, *, strategy: StrategyLike | None, result: RunResult
) -> BacktestSessionOutcome:
    ctx.control.begin_completion()
    meta = write_completed_metadata(ctx, result=result, strategy_meta=ctx.strategy_spec, risk_cfg=ctx.risk_cfg)
    # Completion is committed; notification failures cannot change that outcome.
    try:
        ctx.logger.info("run_complete run_id=%s duration=%.2f", ctx.run_id, meta["duration_sec"])
    except Exception:
        pass
    event_logger = getattr(ctx, "event_logger", None)
    if event_logger is not None:
        payload = result.payload if isinstance(result, RunResult) else None
        metrics = payload.metrics if isinstance(payload, CurvePayload) else None
        try:
            event_logger.emit(
                "run_complete",
                status="completed",
                duration_sec=round(float(meta["duration_sec"]), 6),
                final_net_value=metrics.final_net_value if metrics is not None else None,
                max_drawdown=metrics.max_drawdown if metrics is not None else None,
            )
        except Exception:
            pass
    return _outcome(ctx, strategy=strategy, result=result)


@dataclass(frozen=True, slots=True)
class _SessionPreparation:
    ready: bool
    fixed_rebalance: bool


@dataclass(slots=True)
class _FailureStage:
    value: str = "runtime_scope"


def _session_span(event_logger: Any, name: str):
    return event_logger.span(name) if event_logger is not None else nullcontext()


def _check_session_cancelled(ctx: RuntimeContext) -> None:
    ctx.control.check_cancelled()


def _run_diagnostic_session(*, cfg, overrides):
    # Diagnostics can launch a nested session while the caller owns the
    # process singleton host.  Give that explicit nested request an
    # isolated host so the resident host's serial lock is never re-entered.
    diagnostic_host = RuntimeHost()
    try:
        request = SessionRequest.from_config(apply_config_overrides(cfg, overrides))
        return run_backtest_session(
            request, raw_print=lambda *args, **kwargs: None, print_summary=False, runtime_host=diagnostic_host
        )
    finally:
        diagnostic_host.close()


def _build_session_context(
    request: SessionRequest,
    *,
    raw_print: Callable[..., None],
    bootstrap: RuntimeBootstrapService,
    resources: RuntimeResources,
) -> RuntimeContext:
    if resources.request is not request.runtime:
        raise ValueError("session resources must belong to the resolved runtime request")
    warn_collector = WarningCollector()
    ctx = bootstrap.build_runtime(
        request.config,
        raw_print=raw_print,
        warn_collector=warn_collector,
        run_id=request.runtime.run_id,
        output_root=request.runtime.output_root,
    )
    if not isinstance(ctx, RuntimeContext):
        raise TypeError("bootstrap must return a RuntimeContext")
    if ctx.runtime_resources is not None or ctx.prepared is not None:
        raise ValueError("bootstrap must return a fresh preparation context")
    try:
        ctx.bind_resources(resources)
        ctx.preparation.artifact_policy = request.artifact_policy
        ctx.preparation.stock_code_list = request.stock_code_list
    except Exception as exc:
        try:
            close_run_logger(ctx.logger)
        except Exception as cleanup_error:
            exc.add_note(f"unbound session logger cleanup failed: {cleanup_error}")
        raise
    return ctx


def _clear_session_outputs(ctx: RuntimeContext, *, bootstrap: RuntimeBootstrapService, event_logger: Any) -> None:
    with _session_span(event_logger, "clear_outputs"):
        bootstrap.clear_outputs_if_needed(ctx)


def _prepare_session_strategy(
    ctx: RuntimeContext,
    *,
    bootstrap: RuntimeBootstrapService,
    event_logger: Any,
    descriptor: LoadedStrategyDescriptor | None,
    reload_module: bool,
    stage: _FailureStage,
) -> _SessionPreparation:
    stage.value = "engine_registration"
    registration = engine_registration(getattr(getattr(ctx.cfg, "portfolio", None), "engine", "legacy"))
    fixed_rebalance = registration.decision_source == "config"
    if fixed_rebalance and bool(getattr(getattr(descriptor, "plan", None), "uses_target_weights", False)):
        raise ValueError("strategy decision kind does not match portfolio engine")
    if not registration.requires_strategy:
        stage.value = "clear_outputs"
        _clear_session_outputs(ctx, bootstrap=bootstrap, event_logger=event_logger)
        ctx.logger.info("strategy_load_skipped engine=fixed_rebalance")
        ctx.preparation.strategy = None
        ctx.preparation.spec = None
        ctx.preparation.risk_cfg = _disabled_risk_policy()
        return _SessionPreparation(ready=True, fixed_rebalance=fixed_rebalance)

    if descriptor is not None:
        strategy = descriptor.strategy
        ctx.preparation.strategy_descriptor = descriptor
    else:
        stage.value = "load_strategy"
        strategy = bootstrap.load_strategy_or_fail(ctx, reload_module=reload_module)
    if strategy is None:
        if event_logger is not None:
            event_logger.emit("run_failed", stage="load_strategy", status="failed")
        return _SessionPreparation(ready=False, fixed_rebalance=fixed_rebalance)

    stage.value = "clear_outputs"
    _clear_session_outputs(ctx, bootstrap=bootstrap, event_logger=event_logger)
    stage.value = "strategy_contract"
    with _session_span(event_logger, "strategy_contract"):
        spec, risk_cfg = bootstrap.log_strategy_contract(ctx, strategy)
    ctx.preparation.strategy = strategy
    ctx.preparation.spec = spec
    ctx.preparation.risk_cfg = risk_cfg
    return _SessionPreparation(ready=True, fixed_rebalance=fixed_rebalance)


def _resolve_session_universe(
    ctx: RuntimeContext, *, fixed_rebalance: bool, stage: _FailureStage
) -> Callable[[], dict[str, Any]]:
    stage.value = "running_metadata"
    ensure_meta = _initialize_session_metadata(ctx)
    stage.value = "universe_resolution"
    _emit_session_progress(ctx, stage=stage.value, message="[RUN] 正在解析回测股票池...")
    resolved = _bind_runtime_universe(
        ctx, stock_code_list=ctx.preparation.stock_code_list, fixed_rebalance=fixed_rebalance
    )
    ctx.preparation.stock_code_list = resolved
    if resolved is not None:
        _emit_session_progress(ctx, stage="universe_resolved", message=f"[RUN] 股票池解析完成: stocks={len(resolved)}")
    return ensure_meta


def _execute_session_backtest(ctx: RuntimeContext, prepared: PreparedBacktest, *, stage: _FailureStage) -> RunResult:
    stage.value = "run_backtest"
    _emit_session_progress(ctx, stage=stage.value, message="[RUN] 正在执行回测...")
    with _session_span(getattr(ctx, "event_logger", None), stage.value):
        return run_prepared_backtest(
            prepared,
            execution_cache=ctx.execution_cache,
            runtime_resources=ctx.runtime_resources,
            control=ctx.control,
            logger=ctx.logger,
            run_id=ctx.run_id,
        )


def _collect_session_diagnostics(
    ctx: RuntimeContext,
    result: RunResult,
    *,
    diagnostics: BacktestDiagnosticsService,
    ensure_meta: Callable[..., Any],
    stage: _FailureStage,
) -> None:
    stage.value = "diagnostics"
    _emit_session_progress(ctx, stage=stage.value, message="[RUN] 回测计算完成，正在整理结果...")
    with _session_span(getattr(ctx, "event_logger", None), stage.value):
        diagnostics.collect_and_write(ctx, result, ensure_meta=ensure_meta)


def _print_session_summary(
    ctx: RuntimeContext,
    result: RunResult,
    *,
    summary: RunSummaryService,
    print_summary: bool,
    ensure_meta: Callable[..., Any],
    stage: _FailureStage,
) -> None:
    if not print_summary:
        return
    stage.value = "summary"
    with _session_span(getattr(ctx, "event_logger", None), stage.value):
        summary.print_final_summary(ctx, result, ensure_meta=ensure_meta)


def _run_session_body(
    ctx: RuntimeContext,
    *,
    preparation: _SessionPreparation,
    diagnostics: BacktestDiagnosticsService,
    summary: RunSummaryService,
    print_summary: bool,
    stage: _FailureStage,
) -> BacktestSessionOutcome:
    _check_session_cancelled(ctx)
    ensure_meta = _resolve_session_universe(ctx, fixed_rebalance=preparation.fixed_rebalance, stage=stage)
    _check_session_cancelled(ctx)
    stage.value = "prepare_backtest"
    with _session_span(getattr(ctx, "event_logger", None), stage.value):
        prepared = ctx.finish_preparation()
    _check_session_cancelled(ctx)
    result = _execute_session_backtest(ctx, prepared, stage=stage)
    _check_session_cancelled(ctx)
    stage.value = "artifact_projection"
    with _session_span(getattr(ctx, "event_logger", None), stage.value):
        result = stage_session_result(ctx, result)
    _check_session_cancelled(ctx)
    _collect_session_diagnostics(ctx, result, diagnostics=diagnostics, ensure_meta=ensure_meta, stage=stage)
    _check_session_cancelled(ctx)
    _print_session_summary(
        ctx, result, summary=summary, print_summary=print_summary, ensure_meta=ensure_meta, stage=stage
    )
    stage.value = "complete_metadata"
    return _complete_successful_session(ctx, strategy=prepared.strategy, result=result)


def _run_backtest_session_impl(
    request: SessionRequest,
    *,
    resources: RuntimeResources,
    raw_print: Callable[..., None] = print,
    print_summary: bool,
    bootstrap: RuntimeBootstrapService | None = None,
    summary: RunSummaryService | None = None,
    diagnostics: BacktestDiagnosticsService | None = None,
) -> BacktestSessionOutcome:
    cfg = request.config
    artifact_policy = request.artifact_policy
    bootstrap = bootstrap or RuntimeBootstrapService()
    summary = summary or RunSummaryService()
    diagnostics = diagnostics or BacktestDiagnosticsService(session_runner=_run_diagnostic_session)
    ctx = _build_session_context(request, raw_print=raw_print, bootstrap=bootstrap, resources=resources)
    stage = _FailureStage()
    try:
        with (
            _session_output_lock(ctx),
            session_config_scope(cfg),
            runtime_flags_scope(quiet=bool(cfg.run.quiet), tag_log_path=ctx.tag_log_path, sync_env=False),
        ):
            _check_session_cancelled(ctx)
            stage.value = "run_start"
            event_logger = getattr(ctx, "event_logger", None)
            if event_logger is not None:
                event_logger.emit(
                    "run_start",
                    status="starting",
                    start_time=cfg.backtest.start_time,
                    end_time=cfg.backtest.end_time,
                    artifact_policy=artifact_policy.value,
                    run_mode=getattr(cfg.run, "run_mode", None),
                    engine="v1",
                )
            stage.value = "execution_policy"
            execution_policy = bootstrap.log_execution_policy(ctx)
            ctx.preparation.execution_policy = execution_policy
            stage.value = "config_validation"
            if not bootstrap.validate_and_log_config(ctx):
                if event_logger is not None:
                    event_logger.emit("run_failed", stage="config_validation", status="failed")
                return _outcome(ctx)

            stage.value = "run_start_logging"
            bootstrap.log_run_start(ctx)
            preparation = _prepare_session_strategy(
                ctx,
                bootstrap=bootstrap,
                event_logger=event_logger,
                descriptor=request.descriptor,
                reload_module=False,
                stage=stage,
            )
            if not preparation.ready:
                return _outcome(ctx)
            return _run_session_body(
                ctx,
                preparation=preparation,
                diagnostics=diagnostics,
                summary=summary,
                print_summary=print_summary,
                stage=stage,
            )
    except Exception as exc:
        try:
            _record_unhandled_session_failure(ctx, exc, stage=stage.value)
        except Exception as report_error:
            exc.add_note(f"session failure reporter failed: {report_error}")
        raise
    finally:
        try:
            close_run_logger(ctx.logger)
        except Exception:
            pass


def run_backtest_session(
    request: SessionRequest,
    *,
    raw_print: Callable[..., None] = print,
    print_summary: bool,
    bootstrap: RuntimeBootstrapService | None = None,
    summary: RunSummaryService | None = None,
    diagnostics: BacktestDiagnosticsService | None = None,
    runtime_host: RuntimeHost | None = None,
) -> BacktestSessionOutcome:
    if not isinstance(request, SessionRequest):
        raise TypeError("run_backtest_session requires a SessionRequest")
    if runtime_host is None:
        runtime_host = get_runtime_host()

    def _host_runner(resources: RuntimeResources) -> BacktestSessionOutcome:
        return _run_backtest_session_impl(
            request,
            resources=resources,
            raw_print=raw_print,
            print_summary=print_summary,
            bootstrap=bootstrap,
            summary=summary,
            diagnostics=diagnostics,
        )

    return runtime_host.run(request.runtime, runner=_host_runner)


__all__ = ["BacktestSessionOutcome", "_run_backtest_session_impl", "run_backtest_session"]
