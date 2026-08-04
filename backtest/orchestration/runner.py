"""Run-mode router and static portfolio-engine composition root."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import time
from types import MappingProxyType
from typing import Mapping

import pandas as pd

from core.exceptions import DataValidationError
from core.logging import log_info, log_metric, log_warn
from core.output_utils import should_write_outputs
from strategies.protocol import StrategyLike, TradeFunction

from backtest.context import BacktestContext, create_backtest_context
from backtest.decisions import DecisionIdentity, MarketDataView, SignalDecision, SignalDecisionArtifacts
from backtest.engines import (
    EngineRequest,
    EngineRuntimeConfig,
    EngineServices,
    EngineSpec,
    LedgerAssessmentSource,
    RunSpec,
    SegmentAssessmentSource,
    compose_engine,
    engine_registration,
)
from backtest.pipeline_result import SignalPipelineResult, TradeSegmentsBuildResult
from backtest.result import (
    RUN_RESULT_SCHEMA_VERSION,
    AssessPayload,
    CurvePayload,
    LedgerExecutionArtifacts,
    RebalanceExecutionArtifacts,
    RunDiagnostics,
    RunIdentity,
    RunProvenance,
    RunRequestSummary,
    RunResult,
    SinglePayload,
    VectorizedExecutionArtifacts,
    compute_curve_metrics,
)

from .signal_pipeline import SignalDecisionPipeline, _validate_panel_only_context
from .timing import StageTimer


def _signal_artifacts(
    pipeline: SignalPipelineResult,
    *,
    topn_segments: TradeSegmentsBuildResult | None = None,
) -> SignalDecisionArtifacts:
    return SignalDecisionArtifacts(
        backtest_summary_df=pipeline.backtest_summary_df,
        input_report_df=pipeline.signal_input_report_df,
        selected_df=pipeline.topn_df,
        candidate_df=pipeline.candidate_df,
        daily_summary_df=pipeline.daily_summary_df,
        topn_segments=topn_segments if topn_segments is not None else pipeline.trade_segments_result,
    )


def _execution_equity_curve(execution) -> pd.DataFrame | None:
    if isinstance(
        execution,
        (VectorizedExecutionArtifacts, LedgerExecutionArtifacts, RebalanceExecutionArtifacts),
    ):
        return execution.equity_curve
    return None


def _execution_trade_summary(execution) -> pd.DataFrame | None:
    if isinstance(execution, (VectorizedExecutionArtifacts, LedgerExecutionArtifacts)):
        return execution.trade_segments_summary_df
    return None


def _build_assess_stock_scope(topn_df: pd.DataFrame) -> tuple[set[str] | None, int]:
    if "stock_code" not in topn_df.columns:
        return None, 0
    codes: set[str] = set()
    for raw_code in topn_df["stock_code"].tolist():
        if pd.isna(raw_code):
            continue
        code = str(raw_code).strip()
        if not code or code.casefold() in {"nan", "none", "null"}:
            continue
        codes.add(code)
    return codes or None, len(codes)


class BacktestOrchestrator:
    def __init__(
        self,
        *,
        ctx: BacktestContext,
        start_time: str,
        end_time: str,
        trade_func: TradeFunction | None,
    ) -> None:
        self.ctx = ctx
        self.start_time = start_time
        self.end_time = end_time
        self.trade_func = trade_func
        self.cfg = ctx.cfg
        self.mode = str(getattr(self.cfg.run, "run_mode", "curve") or "curve").strip().lower()
        self.engine_id = str(getattr(self.cfg.portfolio, "engine", "legacy") or "legacy").strip().lower()
        self.logger = ctx.logger
        self.output_root = Path(self.cfg.paths.signal_data).parent
        self.write_outputs = should_write_outputs(self.cfg)
        self.timer = StageTimer(enabled=bool(self.cfg.run.profile_timing))
        self._engine_registration = None
        self._validate_route()

    def _validate_route(self) -> None:
        if self.mode not in {"single", "curve", "assess"}:
            raise DataValidationError(f"unsupported run mode: {self.mode!r}")
        if self.mode == "single":
            return
        registration = engine_registration(self.engine_id)
        self._engine_registration = registration
        if self.mode not in registration.supported_modes:
            expected = "/".join(sorted(registration.supported_modes, key=str.casefold))
            raise DataValidationError(f"{self.engine_id} only supports {expected} mode")
        if self.mode != "single" and self.ctx.risk_cfg is None:
            raise DataValidationError("portfolio engine requires explicit risk policy")
        if registration.requires_strategy and self.ctx.spec is None:
            raise DataValidationError("signal portfolio engine requires explicit strategy spec")
        if registration.requires_strategy and self.trade_func is None:
            if self.mode != "curve" or registration.decision_kind != "signal":
                raise DataValidationError("signal run requires explicit trade function")
            _validate_panel_only_context(self.ctx)

    def run(self) -> RunResult:
        started_at = time.time()
        self._log_run_header()
        self._write_strategy_contract()
        if self.mode == "single":
            result = self._run_single()
        elif self._engine_registration.decision_kind == "target_weight":
            result = self._run_fixed_rebalance()
        elif self.mode == "assess":
            result = self._run_assess()
        else:
            result = self._run_curve()
        # The live read-only view keeps the writer and caller on the same RunResult instance.
        result = replace(
            result,
            timings_sec=MappingProxyType(self.timer.times),
            duration_sec=time.time() - started_at,
        )
        if self.write_outputs:
            from backtest.artifacts import write_run_result_artifacts
            with self.timer.measure("artifact_projection"):
                write_run_result_artifacts(
                    cfg=self.cfg,
                    result=result,
                    defer_publish=self.ctx.defer_artifact_publish,
                )
        self._print_timing_summary()
        return result

    def _base_result(
        self,
        *,
        payload,
        signal_stock_count: int,
        diagnostics: Mapping[str, object] | None = None,
    ) -> RunResult:
        strategy = self.ctx.strategy
        strategy_name = type(strategy).__name__ if strategy is not None else None
        return RunResult(
            schema_version=RUN_RESULT_SCHEMA_VERSION,
            identity=RunIdentity(
                run_id=str(self.ctx.run_id or ""),
                strategy_name=strategy_name,
            ),
            request=RunRequestSummary(
                mode=self.mode,
                engine_id=None if self.mode == "single" else self.engine_id,
                start_time=self.start_time,
                end_time=self.end_time,
                signal_stock_count=int(signal_stock_count),
            ),
            payload=payload,
            diagnostics=RunDiagnostics(values=MappingProxyType(dict(diagnostics or {}))),
            timings_sec=MappingProxyType({}),
            provenance=RunProvenance(),
        )

    def _run_single(self) -> RunResult:
        from backtest.single_runner import run_single_stock

        if self.ctx.spec is None or self.trade_func is None:
            raise DataValidationError("single run requires strategy spec and trade function")
        frame = run_single_stock(
            cfg=self.cfg,
            spec=self.ctx.spec,
            start_time=self.start_time,
            end_time=self.end_time,
            trade_func=self.trade_func,
            strategy=self.ctx.strategy,
            execution_policy=self.ctx.execution_policy,
            logger=self.logger,
        )
        count = 1 if isinstance(frame, pd.DataFrame) and not frame.empty else 0
        return self._base_result(payload=SinglePayload(frame=frame), signal_stock_count=count)

    def _run_fixed_rebalance(self) -> RunResult:
        from backtest.fixed_rebalance_runner import build_target_weight_decision

        with self.timer.measure("decision_build"):
            with self.timer.measure("build_target_weight_decision"):
                decision = build_target_weight_decision(
                    cfg=self.cfg,
                    start_time=self.start_time,
                    end_time=self.end_time,
                    logger=self.logger,
                )
        with self.timer.measure("engine_run"):
            with self.timer.measure("fixed_rebalance"):
                engine_result = compose_engine(self.engine_id).run(self._engine_request(decision))
        with self.timer.measure("result_projection"):
            execution = engine_result.execution
            equity_curve = _execution_equity_curve(execution)
            metrics = compute_curve_metrics(equity_curve)
            self._maybe_plot(equity_curve)
            self._log_curve_metrics(metrics)
            payload = CurvePayload(
                engine_id=self.engine_id,
                decision_artifacts=decision.artifacts,
                equity_curve=equity_curve,
                metrics=metrics,
                execution=execution,
            )
        return self._base_result(
            payload=payload,
            signal_stock_count=len(decision.target_weights),
            diagnostics=engine_result.diagnostics,
        )

    def _run_curve(self) -> RunResult:
        with self.timer.measure("decision_build"):
            pipeline = self._run_signal_pipeline(
                compute_metrics=bool(self.cfg.run.compute_metrics),
                build_topn_segments=bool(self.cfg.run.build_topn_trade_segments_report),
                no_signal_warning="本次回测未产生任何信号，跳过后续流程",
                topn_empty_warning="Top10 信号为空，跳过组合净值计算",
                log_empty_info=True,
            )
            if self.cfg.run.compute_metrics:
                self._print_backtest_summary_stats(pipeline.stock_results)
            artifacts = _signal_artifacts(pipeline)
            if pipeline.topn_df is None or pipeline.trade_days is None:
                payload = CurvePayload(
                    engine_id=self.engine_id,
                    decision_artifacts=artifacts,
                    equity_curve=None,
                    metrics=None,
                    execution=None,
                )
                return self._base_result(payload=payload, signal_stock_count=len(pipeline.stock_results))
            decision = self._signal_decision(pipeline, artifacts)

        with self.timer.measure("engine_run"):
            engine_result = compose_engine(self.engine_id).run(self._engine_request(decision))
        with self.timer.measure("result_projection"):
            execution = engine_result.execution
            equity_curve = _execution_equity_curve(execution)
            metrics = compute_curve_metrics(
                equity_curve,
                trade_segments_summary_df=_execution_trade_summary(execution),
            )
            self._maybe_plot(equity_curve)
            self._log_curve_metrics(metrics)
            payload = CurvePayload(
                engine_id=self.engine_id,
                decision_artifacts=artifacts,
                equity_curve=equity_curve,
                metrics=metrics,
                execution=execution,
            )
        return self._base_result(
            payload=payload,
            signal_stock_count=len(pipeline.stock_results),
            diagnostics=engine_result.diagnostics,
        )

    def _run_assess(self) -> RunResult:
        pipeline = self._run_signal_pipeline(
            compute_metrics=False,
            build_topn_segments=False,
            no_signal_warning="assess: 未产生任何信号，无法评估平均每笔收益率",
            topn_empty_warning="assess: TopN 信号为空，无法评估平均每笔收益率",
            log_empty_info=False,
        )
        artifacts = _signal_artifacts(pipeline)
        if pipeline.topn_df is None or pipeline.trade_days is None:
            payload = AssessPayload(
                engine_id=self.engine_id,
                summary_df=None,
                decision_artifacts=artifacts,
                execution=None,
            )
            return self._base_result(payload=payload, signal_stock_count=0)

        topn_segments_df, topn_segments_summary_df = self._evaluate_topn_segments(pipeline)
        topn_segments = TradeSegmentsBuildResult.from_frames(
            all_trade_dates_df=(
                pipeline.trade_segments_result.all_trade_dates_df
                if pipeline.trade_segments_result is not None
                else None
            ),
            report_df=(
                pipeline.trade_segments_result.report_df
                if pipeline.trade_segments_result is not None
                else None
            ),
            topn_trade_segments_df=topn_segments_df,
            topn_trade_segments_summary_df=topn_segments_summary_df,
        )
        artifacts = _signal_artifacts(pipeline, topn_segments=topn_segments)
        decision = self._signal_decision(pipeline, artifacts)
        engine_result = compose_engine(self.engine_id).run(self._engine_request(decision))
        assess_stock_codes, assess_stock_count = _build_assess_stock_scope(pipeline.topn_df)

        from backtest.evaluation.assess import (
            attach_topn_trade_segments_summary,
            build_assess_summary_from_broker,
            build_assess_summary_from_segments,
        )

        assessment_source = engine_result.assessment_source
        if isinstance(assessment_source, SegmentAssessmentSource):
            summary_df = build_assess_summary_from_segments(
                self.ctx,
                dict(assessment_source.trading_frames),
                assess_stock_count=assess_stock_count,
                accounting_mode=assessment_source.accounting_mode,
            )
        elif isinstance(assessment_source, LedgerAssessmentSource):
            summary_df = build_assess_summary_from_broker(
                self.ctx,
                merged_df=assessment_source.equity_curve,
                assess_stock_count=assess_stock_count,
                fills_df=assessment_source.fills_df,
                risk_fills_df=assessment_source.risk_fills_df,
            )
        else:
            raise DataValidationError(
                f"engine {engine_result.engine_id!r} did not provide an assessment source"
            )
        summary_df = attach_topn_trade_segments_summary(
            summary_df,
            topn_segments.topn_trade_segments_summary_df,
        )
        payload = AssessPayload(
            engine_id=self.engine_id,
            summary_df=summary_df if isinstance(summary_df, pd.DataFrame) and not summary_df.empty else None,
            decision_artifacts=artifacts,
            execution=engine_result.execution,
        )
        return self._base_result(
            payload=payload,
            signal_stock_count=assess_stock_count,
            diagnostics=engine_result.diagnostics,
        )

    def _run_signal_pipeline(
        self,
        *,
        compute_metrics: bool,
        build_topn_segments: bool,
        no_signal_warning: str,
        topn_empty_warning: str,
        log_empty_info: bool,
    ) -> SignalPipelineResult:
        pipeline = SignalDecisionPipeline(
            ctx=self.ctx,
            start_time=self.start_time,
            end_time=self.end_time,
            trade_func=self.trade_func,
            timer=self.timer,
        )
        return pipeline.run(
            compute_metrics=compute_metrics,
            build_topn_trade_segments=build_topn_segments,
            no_signal_warning=no_signal_warning,
            topn_empty_warning=topn_empty_warning,
            log_empty_info=log_empty_info,
        )

    def _signal_decision(
        self,
        pipeline: SignalPipelineResult,
        artifacts: SignalDecisionArtifacts,
    ) -> SignalDecision:
        if pipeline.topn_df is None or pipeline.trade_days is None:
            raise DataValidationError("SignalDecision requires selected signals and trade days")
        market_data = MarketDataView.from_frames(
            trade_days=pipeline.trade_days,
            price_frames=pipeline.price_frames,
        )
        source = type(self.ctx.strategy).__name__ if self.ctx.strategy is not None else "strategy"
        return SignalDecision(
            identity=DecisionIdentity(source=source),
            selected_df=pipeline.topn_df,
            candidate_df=pipeline.candidate_df,
            market_data=market_data,
            artifacts=artifacts,
            stock_results=tuple(pipeline.stock_results),
        )

    def _engine_request(self, decision) -> EngineRequest:
        if self.ctx.risk_cfg is None:
            raise DataValidationError("engine request requires risk policy")
        return EngineRequest(
            run_spec=RunSpec(
                mode=self.mode,
                start_time=self.start_time,
                end_time=self.end_time,
            ),
            engine_spec=EngineSpec(
                engine_id=self.engine_id,
                runtime_config=EngineRuntimeConfig.from_app_config(self.cfg),
                strategy_spec=self.ctx.spec,
            ),
            decision=decision,
            execution_policy=self.ctx.execution_policy,
            risk_policy=self.ctx.risk_cfg,
            market_data=decision.market_data,
            services=EngineServices(
                runtime_cache=self.ctx.runtime_cache,
                net_value_runtime=self.ctx.net_value_runtime,
                logger=self.logger,
                run_id=self.ctx.run_id,
                output_root=self.output_root,
            ),
        )

    def _evaluate_topn_segments(
        self,
        pipeline: SignalPipelineResult,
    ) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
        from backtest.evaluation.topn_signal_segments import evaluate_topn_signal_trade_segments

        try:
            return evaluate_topn_signal_trade_segments(
                pipeline.topn_df,
                price_frames=pipeline.price_frames,
                execution_policy=self.ctx.execution_policy,
                cfg=self.cfg,
                logger=self.logger,
                trade_days=pipeline.trade_days,
            )
        except Exception as exc:
            log_warn(f"assess: TopN后交易段评估失败，已跳过附加统计: {exc}", self.logger)
            return pd.DataFrame(), pd.DataFrame()

    def _maybe_plot(self, equity_curve: pd.DataFrame | None) -> None:
        if not (
            bool(self.cfg.run.plot_net_value)
            and isinstance(equity_curve, pd.DataFrame)
            and not equity_curve.empty
        ):
            return
        from backtest.netvalue.plot import plot_net_value

        with self.timer.measure("plot_net_value"):
            plot_net_value(equity_curve)

    def _log_curve_metrics(self, metrics) -> None:
        if self.logger is None or metrics is None:
            return
        self.logger.info(
            "run_backtest summary run_id=%s return=%.6f drawdown=%.6f",
            self.ctx.run_id,
            metrics.final_net_value - 1.0,
            metrics.max_drawdown,
        )

    def _log_run_header(self) -> None:
        if (
            self._engine_registration is not None
            and self._engine_registration.decision_kind == "target_weight"
        ):
            fixed_cfg = self.cfg.fixed_rebalance
            log_info(
                "[STRATEGY] fixed_rebalance "
                f"symbol_type={fixed_cfg.symbol_type} frequency={fixed_cfg.rebalance_frequency}",
                self.logger,
            )
            return
        if self.ctx.spec is None:
            return
        log_info(
            f"[STRATEGY] TopN={int(self.ctx.spec.top_n)} "
            f"sort_spec={list(self.ctx.spec.sort_spec)} "
            f"portfolio={int(self.ctx.spec.portfolio_num_j)}x{int(self.ctx.spec.portfolio_num_i)}",
            self.logger,
        )

    def _write_strategy_contract(self) -> None:
        if not self.write_outputs or self.ctx.spec is None:
            return
        descriptor = self.ctx.strategy_descriptor
        if descriptor is None:
            raise DataValidationError(
                "strategy output requires the loaded strategy descriptor"
            )
        from strategies.spec import write_complete_strategy_spec

        Path(self.cfg.paths.signal_data).mkdir(parents=True, exist_ok=True)
        write_complete_strategy_spec(
            Path(self.cfg.paths.signal_data) / "strategy_spec.json",
            descriptor.contract,
        )

    def _print_backtest_summary_stats(self, items: list[object]) -> None:
        rows = [item for item in items if isinstance(item, dict)]
        if not rows:
            return
        frame = pd.DataFrame(rows)

        def _sum(name: str) -> float:
            if name not in frame.columns:
                return 0.0
            return float(pd.to_numeric(frame[name], errors="coerce").fillna(0.0).sum())

        trade_count = _sum("交易笔数")
        positive_count = _sum("收益率为正的交易笔数")
        log_metric("signal_stock_count", logger=self.logger, count=len(frame))
        log_metric("trade_count", logger=self.logger, count=int(trade_count))
        if trade_count:
            average = _sum("单笔平均收益率*交易笔数") / trade_count
            log_metric("avg_trade_return", logger=self.logger, value=f"{average:.2%}")
            log_metric("win_rate", logger=self.logger, value=f"{positive_count / trade_count:.2%}")

    def _print_timing_summary(self) -> None:
        if not (self.timer.enabled and self.timer.times):
            return
        summary = ", ".join(self.timer.summary())
        log_info(f"[PROFILE] stage timings: {summary}", self.logger)


def run_backtest(
    start_time: str,
    end_time: str,
    trade_func: TradeFunction | None,
    *,
    cfg,
    spec,
    execution_policy,
    risk_cfg,
    runtime_cache=None,
    price_cache=None,
    stock_code_list: list[str] | tuple[str, ...] | None = None,
    universe_resolution=None,
    strategy: StrategyLike | None = None,
    strategy_descriptor=None,
    strategy_data_inputs=None,
    logger=None,
    run_id: str | None = None,
    defer_artifact_publish: bool = False,
) -> RunResult:
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        runtime_cache=runtime_cache,
        price_cache=price_cache,
        stock_code_list=tuple(stock_code_list) if stock_code_list is not None else None,
        universe_resolution=universe_resolution,
        strategy=strategy,
        strategy_descriptor=strategy_descriptor,
        strategy_data_inputs=strategy_data_inputs,
        logger=logger,
        run_id=run_id,
        defer_artifact_publish=defer_artifact_publish,
    )
    orchestrator = BacktestOrchestrator(ctx=ctx, start_time=start_time, end_time=end_time, trade_func=trade_func)
    return orchestrator.run()


__all__ = ["BacktestOrchestrator", "run_backtest"]
