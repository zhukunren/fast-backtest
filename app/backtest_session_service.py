"""Shared CLI/Web session lifecycle, from preparation through final publication."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Mapping

from backtest.artifacts import ArtifactPolicy, output_run_lock
from backtest.engines import engine_registration
from backtest.orchestration import run_backtest
from backtest.result import CurvePayload, RunResult
from config import AppConfig, apply_config_overrides, session_config_scope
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
from .runtime_request import ResourceRequest, RuntimeRequest
from .runtime_service import get_runtime_host
from .session_metadata import read_session_meta_status, write_failed_metadata, write_running_metadata
from .session_metadata import write_completed_metadata_or_fail as write_completed_metadata

if TYPE_CHECKING:
    from core.caching.plan_cache import ExecutionCache


@dataclass(frozen=True, slots=True)
class BacktestSessionOutcome:
    ctx: RuntimeContext
    strategy: object | None
    result: RunResult | None


def _outcome(
    ctx: RuntimeContext, *, strategy: object | None = None, result: RunResult | None = None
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


def _write_session_running_metadata(ctx: RuntimeContext) -> dict[str, Any]:
    return write_running_metadata(ctx, strategy_meta=ctx.strategy_spec, risk_cfg=ctx.risk_cfg)


def _make_running_meta_callback(ctx: RuntimeContext) -> Callable[[], dict[str, Any]]:
    return lambda: _write_session_running_metadata(ctx)


def _bind_strategy_runtime_context(ctx: RuntimeContext, *, spec, risk_cfg) -> Callable[[], dict[str, Any]]:
    ctx.strategy_spec = spec
    ctx.risk_cfg = risk_cfg
    ensure_meta = _make_running_meta_callback(ctx)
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
    ctx: RuntimeContext, *, strategy: object | None, result: RunResult
) -> BacktestSessionOutcome:
    resources = getattr(ctx, "runtime_resources", None)
    if resources is not None:
        resources.begin_completion()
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


@dataclass(frozen=True, slots=True)
class _SessionPreparation:
    ready: bool
    fixed_rebalance: bool
    strategy: object | None
    spec: Any
    risk_cfg: Any


@dataclass(slots=True)
class _FailureStage:
    value: str = "runtime_scope"


def _session_span(event_logger: Any, name: str):
    return event_logger.span(name) if event_logger is not None else nullcontext()


def _check_session_cancelled(ctx: RuntimeContext) -> None:
    resources = getattr(ctx, "runtime_resources", None)
    if resources is not None:
        resources.check_cancelled()


def _run_diagnostic_session(*, cfg, overrides):
    # Diagnostics can launch a nested session while the caller owns the
    # process singleton host.  Give that explicit nested request an
    # isolated host so the resident host's serial lock is never re-entered.
    diagnostic_host = RuntimeHost()
    try:
        return run_backtest_session_with_overrides(
            cfg, overrides, raw_print=lambda *args, **kwargs: None, print_summary=False, runtime_host=diagnostic_host
        )
    finally:
        diagnostic_host.close()


def _build_session_context(
    cfg: AppConfig,
    *,
    raw_print: Callable[..., None],
    bootstrap: RuntimeBootstrapService,
    runtime_request: RuntimeRequest | None,
    runtime_resources: RuntimeResources | None,
    execution_cache: ExecutionCache | None,
) -> RuntimeContext:
    warn_collector = WarningCollector()
    ctx = bootstrap.build_runtime(
        cfg,
        raw_print=raw_print,
        warn_collector=warn_collector,
        run_id=runtime_request.run_id if runtime_request is not None else None,
        output_root=runtime_request.output_root if runtime_request is not None else None,
    )
    if runtime_request is not None:
        ctx.runtime_request = runtime_request
    if runtime_resources is not None:
        ctx.runtime_resources = runtime_resources
    ctx.execution_cache = (
        execution_cache
        if execution_cache is not None
        else (runtime_resources.execution_cache if runtime_resources is not None else None)
    )
    return ctx


def _clear_session_outputs(ctx: Any, *, bootstrap: RuntimeBootstrapService, event_logger: Any) -> None:
    with _session_span(event_logger, "clear_outputs"):
        bootstrap.clear_outputs_if_needed(ctx)


def _prepare_session_strategy(
    ctx: Any,
    cfg: AppConfig,
    *,
    bootstrap: RuntimeBootstrapService,
    event_logger: Any,
    prepared_strategy: object | None,
    prepared_strategy_descriptor: object | None,
    runtime_request: RuntimeRequest | None,
    stage: _FailureStage,
) -> _SessionPreparation:
    stage.value = "engine_registration"
    registration = engine_registration(getattr(getattr(cfg, "portfolio", None), "engine", "legacy"))
    fixed_rebalance = registration.decision_source == "config"
    if fixed_rebalance and bool(
        getattr(getattr(prepared_strategy_descriptor, "plan", None), "uses_target_weights", False)
    ):
        raise ValueError("strategy decision kind does not match portfolio engine")
    if not registration.requires_strategy:
        stage.value = "clear_outputs"
        _clear_session_outputs(ctx, bootstrap=bootstrap, event_logger=event_logger)
        ctx.logger.info("strategy_load_skipped engine=fixed_rebalance")
        return _SessionPreparation(
            ready=True, fixed_rebalance=fixed_rebalance, strategy=None, spec=None, risk_cfg=_disabled_risk_policy()
        )

    if (prepared_strategy is None) != (prepared_strategy_descriptor is None):
        raise ValueError("prepared strategy and descriptor must be provided together")
    if prepared_strategy is not None:
        if getattr(prepared_strategy_descriptor, "strategy", None) is not prepared_strategy:
            raise ValueError("prepared strategy must be owned by prepared strategy descriptor")
        strategy = prepared_strategy
        ctx.strategy_descriptor = prepared_strategy_descriptor
    else:
        stage.value = "load_strategy"
        strategy = bootstrap.load_strategy_or_fail(ctx, reload_module=runtime_request is None)
    if strategy is None:
        if event_logger is not None:
            event_logger.emit("run_failed", stage="load_strategy", status="failed")
        return _SessionPreparation(
            ready=False, fixed_rebalance=fixed_rebalance, strategy=None, spec=None, risk_cfg=None
        )

    stage.value = "clear_outputs"
    _clear_session_outputs(ctx, bootstrap=bootstrap, event_logger=event_logger)
    stage.value = "strategy_contract"
    with _session_span(event_logger, "strategy_contract"):
        spec, risk_cfg = bootstrap.log_strategy_contract(ctx, strategy)
    return _SessionPreparation(
        ready=True, fixed_rebalance=fixed_rebalance, strategy=strategy, spec=spec, risk_cfg=risk_cfg
    )


def _resolve_session_universe(
    ctx: Any,
    *,
    stock_code_list: Sequence[str] | None,
    fixed_rebalance: bool,
    stage: _FailureStage,
    spec: Any,
    risk_cfg: Any,
) -> tuple[Callable[..., Any], Sequence[str] | None]:
    stage.value = "running_metadata"
    ensure_meta = _bind_strategy_runtime_context(ctx, spec=spec, risk_cfg=risk_cfg)
    stage.value = "universe_resolution"
    _emit_session_progress(ctx, stage=stage.value, message="[RUN] 正在解析回测股票池...")
    resolved = _bind_runtime_universe(ctx, stock_code_list=stock_code_list, fixed_rebalance=fixed_rebalance)
    if resolved is not None:
        _emit_session_progress(ctx, stage="universe_resolved", message=f"[RUN] 股票池解析完成: stocks={len(resolved)}")
    return ensure_meta, resolved


def _execute_session_backtest(
    ctx: Any,
    strategy: object | None,
    *,
    spec: Any,
    execution_policy: Any,
    risk_cfg: Any,
    artifact_policy: ArtifactPolicy,
    stock_code_list: Sequence[str] | None,
    stage: _FailureStage,
) -> Any:
    stage.value = "run_backtest"
    _emit_session_progress(ctx, stage=stage.value, message="[RUN] 正在执行回测...")
    with _session_span(getattr(ctx, "event_logger", None), stage.value):
        return _run_backtest_execution(
            ctx,
            strategy,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
            artifact_policy=artifact_policy,
            stock_code_list=stock_code_list,
            pit_snapshot=getattr(ctx, "pit_snapshot", None),
        )


def _collect_session_diagnostics(
    ctx: Any,
    result: Any,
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
    ctx: Any,
    result: Any,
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
    ctx: Any,
    *,
    preparation: _SessionPreparation,
    execution_policy: Any,
    artifact_policy: ArtifactPolicy,
    stock_code_list: Sequence[str] | None,
    diagnostics: BacktestDiagnosticsService,
    summary: RunSummaryService,
    print_summary: bool,
    stage: _FailureStage,
) -> BacktestSessionOutcome:
    _check_session_cancelled(ctx)
    ensure_meta, resolved_stock_code_list = _resolve_session_universe(
        ctx,
        stock_code_list=stock_code_list,
        fixed_rebalance=preparation.fixed_rebalance,
        stage=stage,
        spec=preparation.spec,
        risk_cfg=preparation.risk_cfg,
    )
    _check_session_cancelled(ctx)
    result = _execute_session_backtest(
        ctx,
        preparation.strategy,
        spec=preparation.spec,
        execution_policy=execution_policy,
        risk_cfg=preparation.risk_cfg,
        artifact_policy=artifact_policy,
        stock_code_list=resolved_stock_code_list,
        stage=stage,
    )
    _check_session_cancelled(ctx)
    _collect_session_diagnostics(ctx, result, diagnostics=diagnostics, ensure_meta=ensure_meta, stage=stage)
    _check_session_cancelled(ctx)
    _print_session_summary(
        ctx, result, summary=summary, print_summary=print_summary, ensure_meta=ensure_meta, stage=stage
    )
    stage.value = "complete_metadata"
    return _complete_successful_session(ctx, strategy=preparation.strategy, result=result)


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
    bootstrap = bootstrap or RuntimeBootstrapService()
    summary = summary or RunSummaryService()
    diagnostics = diagnostics or BacktestDiagnosticsService(session_runner=_run_diagnostic_session)
    artifact_policy = ArtifactPolicy.coerce(artifact_policy)
    ctx = _build_session_context(
        cfg,
        raw_print=raw_print,
        bootstrap=bootstrap,
        runtime_request=runtime_request,
        runtime_resources=runtime_resources,
        execution_cache=execution_cache,
    )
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
            ctx.execution_policy = execution_policy
            stage.value = "config_validation"
            if not bootstrap.validate_and_log_config(ctx):
                if event_logger is not None:
                    event_logger.emit("run_failed", stage="config_validation", status="failed")
                return _outcome(ctx)

            stage.value = "run_start_logging"
            bootstrap.log_run_start(ctx)
            preparation = _prepare_session_strategy(
                ctx,
                cfg,
                bootstrap=bootstrap,
                event_logger=event_logger,
                prepared_strategy=prepared_strategy,
                prepared_strategy_descriptor=prepared_strategy_descriptor,
                runtime_request=runtime_request,
                stage=stage,
            )
            if not preparation.ready:
                return _outcome(ctx)
            return _run_session_body(
                ctx,
                preparation=preparation,
                execution_policy=execution_policy,
                artifact_policy=artifact_policy,
                stock_code_list=stock_code_list,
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
        cfg, output_policy=artifact_policy, resource_request=resource_request, descriptor=prepared_strategy_descriptor
    )
    # A request supplied by this API already has the caller's config object;
    # preserving that identity keeps the existing embedding/test seam intact.
    # An externally constructed RuntimeRequest remains authoritative and uses
    # its own frozen config copy.
    session_cfg = cfg if runtime_request is None else (request.config if request.config is not None else cfg)
    session_artifact_policy = request.output_policy if request.output_policy is not None else artifact_policy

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
