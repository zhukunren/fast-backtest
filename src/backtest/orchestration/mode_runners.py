"""Execution owners for the supported V1 backtest modes."""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator, Mapping, Protocol

import numpy as np
import pandas as pd

from backtest.context import BacktestContext
from backtest.decisions import Decision, SignalDecisionArtifacts
from backtest.engines import EngineResult
from backtest.pipeline_result import SignalPipelineResult, TradeSegmentsBuildResult
from backtest.result import AssessPayload, CurvePayload, RunResult, compute_curve_metrics
from core.exceptions import DataValidationError
from core.runtime.measurements import profile_unit, stock_coverage


@dataclass(slots=True)
class StageTimer:
    """Run-local stage timing shared by the mode owners and signal pipeline."""

    enabled: bool = False
    times: dict[str, float] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    bytes_by_name: dict[str, int] = field(default_factory=dict)

    @contextmanager
    def measure(self, name: str) -> Iterator[None]:
        if not self.enabled:
            yield
            return
        started_at = time.perf_counter()
        try:
            yield
        finally:
            self.times[name] = self.times.get(name, 0.0) + (time.perf_counter() - started_at)

    def summary(self) -> list[str]:
        formatted = {name: f"{value:.2f}s" for name, value in self.times.items()}
        formatted.update({name: str(value) for name, value in self.counts.items()})
        formatted.update({name: f"{value} B" for name, value in self.bytes_by_name.items()})
        return [f"{name}={formatted[name]}" for name in sorted(formatted, key=str.casefold)]

    def snapshot(self) -> dict[str, float]:
        return {name: float(self.times[name]) for name in sorted(self.times, key=str.casefold)}

    def add_many(self, timings: dict[str, float] | None) -> None:
        if not (self.enabled and isinstance(timings, dict)):
            return
        for name, value in timings.items():
            key = str(name)
            unit = profile_unit(key)
            if unit == "count":
                self.counts[key] = int(value)
            elif unit == "bytes":
                self.bytes_by_name[key] = int(value)
            else:
                self.times[key] = self.times.get(key, 0.0) + float(value)


class ModeRuntime(Protocol):
    """Shared services exposed by the orchestration facade to mode owners."""

    ctx: BacktestContext
    cfg: Any
    start_time: str
    end_time: str
    mode: str
    engine_id: str
    logger: Any
    include_report_details: bool
    timer: Any

    def _base_result(
        self, *, payload: Any, signal_stock_count: int, diagnostics: Mapping[str, object] | None = None
    ) -> RunResult: ...

    def _run_signal_pipeline(
        self, *, no_signal_warning: str, topn_empty_warning: str, log_empty_info: bool
    ) -> SignalPipelineResult: ...

    def _signal_stock_count(self, pipeline: SignalPipelineResult) -> int: ...

    def _project_signal_artifacts(
        self, pipeline: SignalPipelineResult, *, topn_segments: TradeSegmentsBuildResult | None = None
    ) -> SignalDecisionArtifacts: ...

    def _signal_decision(self, pipeline: SignalPipelineResult) -> Decision: ...

    def _quote_store(self, pipeline: SignalPipelineResult) -> Any: ...

    def _evaluate_topn_segments(
        self, pipeline: SignalPipelineResult
    ) -> tuple[pd.DataFrame | None, pd.DataFrame | None]: ...

    def _run_engine(self, decision: Decision, *, nested_stage: str | None = None) -> EngineResult: ...


def build_assess_stock_scope(selection: Any, quote_store: Any) -> tuple[set[str] | None, int]:
    """Return the distinct stocks represented by the selected panel rows."""
    rows = np.asarray(selection.selected_rows, dtype=np.int64)
    if not len(rows):
        return None, 0
    stock_ids = np.unique(quote_store.index.stock_id_by_row[rows])
    codes = {quote_store.stock_codes[int(stock_id)] for stock_id in stock_ids}
    return codes or None, len(codes)


def run_single(runtime: ModeRuntime) -> RunResult:
    """Run the single-stock mode without composing a portfolio engine."""
    from backtest.runners.single import compute_single_stock

    spec = runtime.ctx.spec
    if spec is None:
        raise DataValidationError("single run requires strategy spec")
    strategy_plan = getattr(runtime.ctx, "strategy_plan", None)
    if strategy_plan is None:
        raise DataValidationError("single run requires a compiled StrategyPlan")
    if str(getattr(strategy_plan, "execution_mode", "")).strip().casefold() != "single":
        raise DataValidationError("single run requires a single-mode StrategyPlan")
    payload = compute_single_stock(
        cfg=runtime.cfg,
        spec=spec,
        start_time=runtime.start_time,
        end_time=runtime.end_time,
        strategy=runtime.ctx.strategy,
        strategy_plan=strategy_plan,
        execution_policy=runtime.ctx.execution_policy,
        include_artifact_details=runtime.include_report_details,
    )
    frame = payload.frame
    count = 1 if isinstance(frame, pd.DataFrame) and not frame.empty else 0
    if runtime.timer.enabled:
        code = runtime.cfg.backtest.default_stock_code
        runtime.ctx.profile_stock_coverage.update(stock_coverage((code,), (code,) if count else ()))
    return runtime._base_result(
        payload=payload,
        signal_stock_count=count,
        diagnostics={"evaluation_basis": "uncosted_signal_projection", "execution_constraints_applied": False},
    )


def run_fixed_rebalance(runtime: ModeRuntime) -> RunResult:
    """Build and execute the target-weight decision for fixed rebalancing."""
    from backtest.runners.fixed_rebalance import build_target_weight_decision
    from backtest.signal.inputs import get_trade_days

    with runtime.timer.measure("decision_build"):
        with runtime.timer.measure("fixed_rebalance_trade_calendar"):
            trade_days = get_trade_days(
                runtime.start_time,
                runtime.end_time,
                exchange=runtime.cfg.tushare.exchange or "",
                cfg=runtime.cfg,
                calendar_cache=runtime.ctx.trade_calendar_cache,
            )
        with runtime.timer.measure("build_target_weight_decision"):
            decision = build_target_weight_decision(
                cfg=runtime.cfg,
                start_time=runtime.start_time,
                end_time=runtime.end_time,
                trade_days=trade_days,
                logger=runtime.logger,
            )

    engine_result = runtime._run_engine(decision, nested_stage="fixed_rebalance")
    if runtime.timer.enabled:
        runtime.ctx.profile_stock_coverage.update(
            stock_coverage(decision.target_weights, decision.quote_store.stock_codes)
        )
    with runtime.timer.measure("result_projection"):
        from .result_projection import execution_equity_curve, log_curve_metrics

        execution = engine_result.execution
        equity_curve = execution_equity_curve(execution)
        metrics = compute_curve_metrics(equity_curve)
        log_curve_metrics(logger=runtime.logger, run_id=runtime.ctx.run_id, metrics=metrics)
        payload = CurvePayload(
            engine_id=runtime.engine_id,
            decision_artifacts=decision.artifacts,
            equity_curve=equity_curve,
            metrics=metrics,
            execution=execution,
        )
    return runtime._base_result(
        payload=payload, signal_stock_count=len(decision.target_weights), diagnostics=engine_result.diagnostics
    )


def run_curve(runtime: ModeRuntime) -> RunResult:
    """Run the panel signal pipeline, portfolio engine, and curve projections."""
    with runtime.timer.measure("decision_build"):
        pipeline = runtime._run_signal_pipeline(
            no_signal_warning="本次回测未产生任何信号，跳过后续流程",
            topn_empty_warning="Top10 信号为空，跳过组合净值计算",
            log_empty_info=True,
        )
        signal_stock_count = runtime._signal_stock_count(pipeline)
        if not len(pipeline.selection.selected_rows):
            artifacts = runtime._project_signal_artifacts(pipeline)
            payload = CurvePayload(
                engine_id=runtime.engine_id,
                decision_artifacts=artifacts,
                equity_curve=None,
                metrics=None,
                execution=None,
            )
            return runtime._base_result(
                payload=payload,
                signal_stock_count=signal_stock_count,
                diagnostics={"signal_pipeline": pipeline.selection.diagnostics},
            )
        decision = runtime._signal_decision(pipeline)

    engine_result = runtime._run_engine(decision)
    with runtime.timer.measure("result_projection"):
        from .result_projection import (
            build_topn_artifact_segments,
            execution_equity_curve,
            execution_trade_summary,
            log_curve_metrics,
        )

        execution = engine_result.execution
        equity_curve = execution_equity_curve(execution)
        metrics = compute_curve_metrics(equity_curve, trade_segments_summary_df=execution_trade_summary(execution))
        log_curve_metrics(logger=runtime.logger, run_id=runtime.ctx.run_id, metrics=metrics)
        topn_segments = build_topn_artifact_segments(
            cfg=runtime.cfg,
            ctx=runtime.ctx,
            pipeline=pipeline,
            include_report_details=runtime.include_report_details,
            timer=runtime.timer,
        )
        artifacts = runtime._project_signal_artifacts(pipeline, topn_segments=topn_segments)
        payload = CurvePayload(
            engine_id=runtime.engine_id,
            decision_artifacts=artifacts,
            equity_curve=equity_curve,
            metrics=metrics,
            execution=execution,
        )
    return runtime._base_result(
        payload=payload,
        signal_stock_count=signal_stock_count,
        diagnostics={**engine_result.diagnostics, "signal_pipeline": pipeline.selection.diagnostics},
    )


def run_dynamic_target_weight(runtime: ModeRuntime) -> RunResult:
    from backtest.decisions import TargetWeightProgramArtifacts
    from backtest.reporting.panel_debug import project_panel_stock
    from backtest.result import TargetWeightExecutionArtifacts
    from backtest.target_weight.decision import build_target_weight_program

    with runtime.timer.measure("decision_build"):
        program = build_target_weight_program(runtime.ctx, start_time=runtime.start_time, end_time=runtime.end_time)
    engine_result = runtime._run_engine(program, nested_stage="target_weight")
    execution = engine_result.execution
    if not isinstance(execution, TargetWeightExecutionArtifacts):
        raise DataValidationError("target_weight preset returned an incompatible result")
    artifacts = TargetWeightProgramArtifacts(
        targets_df=execution.targets_df,
        portfolio_policy=program.policy.to_dict(),
        plan_hash=program.plan.plan_hash,
        panel_debug_df=project_panel_stock(
            program.price_panel,
            program.column_store,
            getattr(runtime.cfg.run, "panel_debug_stock", ""),
            trade_days=program.trade_days,
        ),
    )
    stock_count = int(execution.fills_df["stock_code"].nunique()) if not execution.fills_df.empty else 0
    if runtime.ctx.execution.report_kind == "ledger_assessment":
        with runtime.timer.measure("result_projection"):
            from .assessment_projection import project_assessment_summary, project_ledger_assessment

            engine_result = project_ledger_assessment(engine_result, logger=runtime.logger)
            summary_df = project_assessment_summary(
                runtime.ctx,
                assessment_source=engine_result.assessment_source,
                engine_id=runtime.engine_id,
                assess_stock_count=stock_count,
                topn_summary_df=None,
            )
            payload = AssessPayload(
                engine_id=runtime.engine_id,
                summary_df=(summary_df if isinstance(summary_df, pd.DataFrame) and not summary_df.empty else None),
                decision_artifacts=artifacts,
                execution=engine_result.execution,
            )
        return runtime._base_result(
            payload=payload, signal_stock_count=stock_count, diagnostics=engine_result.diagnostics
        )
    if runtime.ctx.execution.report_kind != "curve":
        raise DataValidationError("target_weight supports only curve or ledger assessment reports")
    payload = CurvePayload(
        engine_id=runtime.engine_id,
        decision_artifacts=artifacts,
        equity_curve=execution.equity_curve,
        metrics=compute_curve_metrics(execution.equity_curve),
        execution=execution,
    )
    return runtime._base_result(payload=payload, signal_stock_count=stock_count, diagnostics=engine_result.diagnostics)


def run_assess(runtime: ModeRuntime) -> RunResult:
    """Run the panel pipeline and produce the selected assessment summary."""
    with runtime.timer.measure("decision_build"):
        pipeline = runtime._run_signal_pipeline(
            no_signal_warning="assess: 未产生任何信号，无法评估平均每笔收益率",
            topn_empty_warning="assess: TopN 信号为空，无法评估平均每笔收益率",
            log_empty_info=False,
        )
        if not len(pipeline.selection.selected_rows):
            payload = AssessPayload(
                engine_id=runtime.engine_id,
                summary_df=None,
                decision_artifacts=runtime._project_signal_artifacts(pipeline),
                execution=None,
            )
            return runtime._base_result(
                payload=payload, signal_stock_count=0, diagnostics={"signal_pipeline": pipeline.selection.diagnostics}
            )
        decision = runtime._signal_decision(pipeline)

    engine_result = runtime._run_engine(decision)
    with runtime.timer.measure("result_projection"):
        from .assessment_projection import project_assessment_summary

        topn_segments_df, topn_segments_summary_df = runtime._evaluate_topn_segments(pipeline)
        topn_segments = TradeSegmentsBuildResult.from_frames(
            topn_trade_segments_df=topn_segments_df, topn_trade_segments_summary_df=topn_segments_summary_df
        )
        artifacts = runtime._project_signal_artifacts(pipeline, topn_segments=topn_segments)
        _assess_stock_codes, assess_stock_count = build_assess_stock_scope(
            pipeline.selection, runtime._quote_store(pipeline)
        )
        summary_df = project_assessment_summary(
            runtime.ctx,
            assessment_source=engine_result.assessment_source,
            engine_id=engine_result.engine_id,
            assess_stock_count=assess_stock_count,
            topn_summary_df=topn_segments.topn_trade_segments_summary_df,
        )
        payload = AssessPayload(
            engine_id=runtime.engine_id,
            summary_df=(summary_df if isinstance(summary_df, pd.DataFrame) and not summary_df.empty else None),
            decision_artifacts=artifacts,
            execution=engine_result.execution,
        )
    return runtime._base_result(
        payload=payload,
        signal_stock_count=assess_stock_count,
        diagnostics={**engine_result.diagnostics, "signal_pipeline": pipeline.selection.diagnostics},
    )


__all__ = [
    "ModeRuntime",
    "StageTimer",
    "build_assess_stock_scope",
    "run_assess",
    "run_curve",
    "run_fixed_rebalance",
    "run_dynamic_target_weight",
    "run_single",
]
