"""Execution workflow for a resident backtest session."""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
from collections.abc import Sequence
import inspect
from typing import Any, Callable

from backtest.artifacts import ArtifactPolicy
from backtest.engines import engine_registration
from config import AppConfig, session_config_scope
from core.runtime_flags import runtime_flags_scope
from .console import WarningCollector
from .diagnostics_service import BacktestDiagnosticsService
from .run_summary_service import RunSummaryService
from .runtime_host import RuntimeHost, RuntimeResources
from .runtime_request import RuntimeRequest
from .runtime_bootstrap_service import RuntimeBootstrapService


@dataclass(frozen=True, slots=True)
class SessionWorkflowHooks:
    outcome: Callable[..., Any]
    session_output_lock: Callable[..., Any]
    run_backtest_session_with_overrides: Callable[..., Any]
    bind_strategy_runtime_context: Callable[..., Any]
    bind_runtime_universe: Callable[..., Any]
    emit_session_progress: Callable[..., Any]
    disabled_risk_policy: Callable[..., Any]
    run_backtest_execution: Callable[..., Any]
    complete_successful_session: Callable[..., Any]
    record_unhandled_session_failure: Callable[..., Any]
    close_run_logger: Callable[..., Any]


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


def _make_diagnostic_session_runner(hooks: SessionWorkflowHooks) -> Callable[..., Any]:
    def _run_diagnostic_session(*, cfg, overrides):
        # Diagnostics can launch a nested session while the caller owns the
        # process singleton host.  Give that explicit nested request an
        # isolated host so the resident host's serial lock is never re-entered.
        diagnostic_host = RuntimeHost()
        try:
            return hooks.run_backtest_session_with_overrides(
                cfg,
                overrides,
                raw_print=lambda *args, **kwargs: None,
                print_summary=False,
                runtime_host=diagnostic_host,
            )
        finally:
            diagnostic_host.close()

    return _run_diagnostic_session


def _build_session_context(
    cfg: AppConfig,
    *,
    raw_print: Callable[..., None],
    bootstrap: RuntimeBootstrapService,
    runtime_request: RuntimeRequest | None,
    runtime_resources: RuntimeResources | None,
    execution_cache: Any,
) -> Any:
    warn_collector = WarningCollector()
    build_kwargs: dict[str, Any] = {}
    if runtime_request is not None:
        try:
            supported = inspect.signature(bootstrap.build_runtime).parameters
        except (TypeError, ValueError):
            supported = {}
        if "run_id" in supported:
            build_kwargs["run_id"] = runtime_request.run_id
        if "output_root" in supported:
            build_kwargs["output_root"] = runtime_request.output_root
    ctx = bootstrap.build_runtime(
        cfg,
        raw_print=raw_print,
        warn_collector=warn_collector,
        **build_kwargs,
    )
    if runtime_request is not None:
        ctx.runtime_request = runtime_request
    if runtime_resources is not None:
        ctx.runtime_resources = runtime_resources
    ctx.execution_cache = (
        execution_cache
        if execution_cache is not None
        else (
            runtime_resources.execution_cache
            if runtime_resources is not None
            else None
        )
    )
    return ctx


def _load_session_strategy(
    ctx: Any,
    *,
    bootstrap: RuntimeBootstrapService,
    runtime_request: RuntimeRequest | None,
    stage: _FailureStage,
) -> object | None:
    stage.value = "load_strategy"
    load_kwargs: dict[str, Any] = {}
    if runtime_request is not None:
        try:
            supported = inspect.signature(bootstrap.load_strategy_or_fail).parameters
        except (TypeError, ValueError):
            supported = {}
        if "reload_module" in supported:
            load_kwargs["reload_module"] = False
    return bootstrap.load_strategy_or_fail(ctx, **load_kwargs)


def _clear_session_outputs(
    ctx: Any,
    *,
    bootstrap: RuntimeBootstrapService,
    event_logger: Any,
) -> None:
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
    hooks: SessionWorkflowHooks,
) -> _SessionPreparation:
    stage.value = "engine_registration"
    registration = engine_registration(
        getattr(getattr(cfg, "portfolio", None), "engine", "legacy")
    )
    fixed_rebalance = registration.decision_source == "config"
    if (
        fixed_rebalance
        and bool(getattr(getattr(prepared_strategy_descriptor, "plan", None), "uses_target_weights", False))
    ):
        raise ValueError("strategy decision kind does not match portfolio engine")
    if not registration.requires_strategy:
        stage.value = "clear_outputs"
        _clear_session_outputs(ctx, bootstrap=bootstrap, event_logger=event_logger)
        ctx.logger.info("strategy_load_skipped engine=fixed_rebalance")
        return _SessionPreparation(
            ready=True,
            fixed_rebalance=fixed_rebalance,
            strategy=None,
            spec=None,
            risk_cfg=hooks.disabled_risk_policy(),
        )

    if (prepared_strategy is None) != (prepared_strategy_descriptor is None):
        raise ValueError("prepared strategy and descriptor must be provided together")
    if prepared_strategy is not None:
        if getattr(prepared_strategy_descriptor, "strategy", None) is not prepared_strategy:
            raise ValueError("prepared strategy must be owned by prepared strategy descriptor")
        strategy = prepared_strategy
        ctx.strategy_descriptor = prepared_strategy_descriptor
    else:
        strategy = _load_session_strategy(
            ctx,
            bootstrap=bootstrap,
            runtime_request=runtime_request,
            stage=stage,
        )
    if strategy is None:
        if event_logger is not None:
            event_logger.emit("run_failed", stage="load_strategy", status="failed")
        return _SessionPreparation(
            ready=False,
            fixed_rebalance=fixed_rebalance,
            strategy=None,
            spec=None,
            risk_cfg=None,
        )

    stage.value = "clear_outputs"
    _clear_session_outputs(ctx, bootstrap=bootstrap, event_logger=event_logger)
    stage.value = "strategy_contract"
    with _session_span(event_logger, "strategy_contract"):
        spec, risk_cfg = bootstrap.log_strategy_contract(ctx, strategy)
    return _SessionPreparation(
        ready=True,
        fixed_rebalance=fixed_rebalance,
        strategy=strategy,
        spec=spec,
        risk_cfg=risk_cfg,
    )


def _resolve_session_universe(
    ctx: Any,
    *,
    stock_code_list: Sequence[str] | None,
    fixed_rebalance: bool,
    stage: _FailureStage,
    hooks: SessionWorkflowHooks,
    spec: Any,
    risk_cfg: Any,
) -> tuple[Callable[..., Any], Sequence[str] | None]:
    stage.value = "running_metadata"
    ensure_meta = hooks.bind_strategy_runtime_context(
        ctx,
        spec=spec,
        risk_cfg=risk_cfg,
    )
    stage.value = "universe_resolution"
    hooks.emit_session_progress(
        ctx,
        stage=stage.value,
        message="[RUN] 正在解析回测股票池...",
    )
    resolved = hooks.bind_runtime_universe(
        ctx,
        stock_code_list=stock_code_list,
        fixed_rebalance=fixed_rebalance,
    )
    if resolved is not None:
        hooks.emit_session_progress(
            ctx,
            stage="universe_resolved",
            message=f"[RUN] 股票池解析完成: stocks={len(resolved)}",
        )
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
    hooks: SessionWorkflowHooks,
) -> Any:
    stage.value = "run_backtest"
    hooks.emit_session_progress(
        ctx,
        stage=stage.value,
        message="[RUN] 正在执行回测...",
    )
    with _session_span(getattr(ctx, "event_logger", None), stage.value):
        return hooks.run_backtest_execution(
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
    hooks: SessionWorkflowHooks,
) -> None:
    stage.value = "diagnostics"
    hooks.emit_session_progress(
        ctx,
        stage=stage.value,
        message="[RUN] 回测计算完成，正在整理结果...",
    )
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
    hooks: SessionWorkflowHooks,
) -> Any:
    ensure_meta, resolved_stock_code_list = _resolve_session_universe(
        ctx,
        stock_code_list=stock_code_list,
        fixed_rebalance=preparation.fixed_rebalance,
        stage=stage,
        hooks=hooks,
        spec=preparation.spec,
        risk_cfg=preparation.risk_cfg,
    )
    result = _execute_session_backtest(
        ctx,
        preparation.strategy,
        spec=preparation.spec,
        execution_policy=execution_policy,
        risk_cfg=preparation.risk_cfg,
        artifact_policy=artifact_policy,
        stock_code_list=resolved_stock_code_list,
        stage=stage,
        hooks=hooks,
    )
    _collect_session_diagnostics(
        ctx,
        result,
        diagnostics=diagnostics,
        ensure_meta=ensure_meta,
        stage=stage,
        hooks=hooks,
    )
    _print_session_summary(
        ctx,
        result,
        summary=summary,
        print_summary=print_summary,
        ensure_meta=ensure_meta,
        stage=stage,
    )
    stage.value = "complete_metadata"
    return hooks.complete_successful_session(
        ctx,
        strategy=preparation.strategy,
        result=result,
    )


def run_backtest_session_impl(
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
    hooks: SessionWorkflowHooks,
) -> Any:
    bootstrap = bootstrap or RuntimeBootstrapService()
    summary = summary or RunSummaryService()
    diagnostics = diagnostics or BacktestDiagnosticsService(
        session_runner=_make_diagnostic_session_runner(hooks)
    )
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
            hooks.session_output_lock(ctx),
            session_config_scope(cfg),
            runtime_flags_scope(
                quiet=bool(cfg.run.quiet),
                tag_log_path=ctx.tag_log_path,
                sync_env=False,
            ),
        ):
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
                return hooks.outcome(ctx)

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
                hooks=hooks,
            )
            if not preparation.ready:
                return hooks.outcome(ctx)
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
                hooks=hooks,
            )
    except Exception as exc:
        hooks.record_unhandled_session_failure(ctx, exc, stage=stage.value)
        raise
    finally:
        try:
            hooks.close_run_logger(ctx.logger)
        except Exception:
            pass
