"""Run-mode router and static portfolio-engine composition root."""

from __future__ import annotations

import time
from dataclasses import replace
from types import MappingProxyType
from typing import Mapping

import numpy as np
import pandas as pd

from backtest.context import BacktestContext, PreparedBacktest, RunControl, create_prepared_context
from backtest.decisions import Decision, DecisionBatch, DecisionIdentity, SignalDecisionArtifacts
from backtest.engines import (
    EngineRequest,
    EngineResult,
    EngineRuntimeConfig,
    EngineServices,
    EngineSpec,
    RunSpec,
    compose_engine,
)
from backtest.pipeline_result import SignalPipelineResult, TradeSegmentsBuildResult
from backtest.result import (
    RUN_RESULT_SCHEMA_VERSION,
    CurvePayload,
    RunDiagnostics,
    RunIdentity,
    RunProvenance,
    RunRequestSummary,
    RunResult,
)
from core.exceptions import DataValidationError
from core.logging import log_info, log_metric, log_warn

from .mode_runners import StageTimer, run_assess, run_curve, run_fixed_rebalance, run_single
from .signal_pipeline import SignalDecisionPipeline, validate_panel_signal_context


class BacktestOrchestrator:
    def __init__(self, *, ctx: BacktestContext, start_time: str, end_time: str, engine_catalog=None) -> None:
        self.ctx = ctx
        self.engine_catalog = engine_catalog
        self.start_time = start_time
        self.end_time = end_time
        self.cfg = ctx.cfg
        self.mode = ctx.execution.run_mode
        self.engine_id = ctx.execution.engine_id or ""
        self.logger = ctx.logger
        self.include_report_details = self.ctx.artifact_policy.writes_outputs
        self.timer = StageTimer(enabled=bool(self.cfg.run.profile_timing))
        self._validate_route()

    def _validate_route(self) -> None:
        execution = self.ctx.execution
        dynamic = bool(getattr(self.ctx.strategy_plan, "uses_target_weights", False))
        if execution.data_scope == "single_stock":
            if dynamic:
                raise DataValidationError("target_weight strategy does not support single mode")
            strategy = self.ctx.strategy
            if self.ctx.spec is None or not callable(getattr(strategy, "build_single_signals", None)):
                raise DataValidationError("single run requires strategy spec and callable build_single_signals")
            return
        dynamic_engine = execution.decision_kind == "target_weight" and execution.decision_source == "strategy"
        if dynamic != dynamic_engine:
            raise DataValidationError("strategy decision kind does not match portfolio engine")
        if self.ctx.risk_cfg is None:
            raise DataValidationError("portfolio engine requires explicit risk policy")
        if execution.decision_source == "strategy" and self.ctx.spec is None:
            raise DataValidationError("signal portfolio engine requires explicit strategy spec")
        if dynamic_engine:
            from backtest.target_weight.decision import validate_target_weight_context

            validate_target_weight_context(self.ctx)
        elif execution.decision_source == "strategy":
            validate_panel_signal_context(self.ctx)

    def run(self) -> RunResult:
        """Compute a result without acquiring output locks or publishing files."""
        self.ctx.check_cancelled()
        started_at = time.time()
        self._log_run_header()
        execution = self.ctx.execution
        if execution.data_scope == "single_stock":
            result = run_single(self)
        elif execution.decision_kind == "target_weight":
            if execution.decision_source == "config":
                result = run_fixed_rebalance(self)
            else:
                from .mode_runners import run_dynamic_target_weight

                result = run_dynamic_target_weight(self)
        elif execution.report_kind in {"signal_assessment", "ledger_assessment"}:
            result = run_assess(self)
        else:
            result = run_curve(self)
        self.ctx.check_cancelled()
        diagnostics = dict(result.diagnostics.values)
        if self.ctx.profile_stock_coverage:
            diagnostics["stock_coverage"] = dict(self.ctx.profile_stock_coverage)
        if self.timer.counts:
            diagnostics["stage_counts"] = dict(self.timer.counts)
        if self.timer.bytes_by_name:
            diagnostics["stage_bytes"] = dict(self.timer.bytes_by_name)
        result = replace(
            result,
            diagnostics=RunDiagnostics(values=MappingProxyType(diagnostics)),
            timings_sec=MappingProxyType(self.timer.snapshot()),
            duration_sec=time.time() - started_at,
        )
        self._print_timing_summary()
        if getattr(getattr(self.cfg, "portfolio", None), "account_corporate_actions", False) and isinstance(
            result.payload, CurvePayload
        ):
            metrics = result.payload.metrics
            if metrics and metrics.actual_segment_avg_trade_return is not None:
                log_metric(
                    "ledger_avg_trade_return",
                    logger=self.logger,
                    value=f"{metrics.actual_segment_avg_trade_return:.2%}",
                )
        return result

    @staticmethod
    def _quote_store(pipeline: SignalPipelineResult):
        return pipeline.price_panel.quote_store(pipeline.column_store.columns)

    @staticmethod
    def _signal_stock_count(pipeline: SignalPipelineResult) -> int:
        rows = np.asarray(pipeline.selection.buy_rows, dtype=np.int64)
        if not len(rows):
            return 0
        stock_ids = pipeline.price_panel.index.stock_id_by_row[rows]
        return int(len(np.unique(stock_ids)))

    def _project_signal_artifacts(
        self, pipeline: SignalPipelineResult, *, topn_segments: TradeSegmentsBuildResult | None = None
    ) -> SignalDecisionArtifacts:
        if not self.include_report_details and not getattr(self.cfg.run, "panel_debug_stock", ""):
            return SignalDecisionArtifacts()

        from .result_projection import project_signal_artifacts

        with self.timer.measure("decision_artifact_projection"):
            projection = project_signal_artifacts(
                cfg=self.cfg,
                ctx=self.ctx,
                pipeline=pipeline,
                include_report_details=self.include_report_details,
                topn_segments=topn_segments,
            )
            stock_results = projection.stock_results
            if bool(self.cfg.run.compute_metrics):
                self._print_backtest_summary_stats(stock_results)
            return projection.artifacts

    def _base_result(
        self, *, payload, signal_stock_count: int, diagnostics: Mapping[str, object] | None = None
    ) -> RunResult:
        strategy = self.ctx.strategy
        strategy_name = type(strategy).__name__ if strategy is not None else None
        return RunResult(
            schema_version=RUN_RESULT_SCHEMA_VERSION,
            identity=RunIdentity(run_id=str(self.ctx.run_id or ""), strategy_name=strategy_name),
            request=RunRequestSummary(
                mode=self.mode,
                engine_id=self.ctx.execution.engine_id,
                start_time=self.start_time,
                end_time=self.end_time,
                signal_stock_count=int(signal_stock_count),
            ),
            payload=payload,
            diagnostics=RunDiagnostics(
                values=MappingProxyType(
                    {**dict(diagnostics or {}), "execution_profile": MappingProxyType(self.ctx.execution.to_dict())}
                )
            ),
            timings_sec=MappingProxyType({}),
            provenance=RunProvenance(),
        )

    def _run_signal_pipeline(
        self, *, no_signal_warning: str, topn_empty_warning: str, log_empty_info: bool
    ) -> SignalPipelineResult:
        pipeline = SignalDecisionPipeline(
            ctx=self.ctx, start_time=self.start_time, end_time=self.end_time, timer=self.timer
        )
        return pipeline.run(
            no_signal_warning=no_signal_warning, topn_empty_warning=topn_empty_warning, log_empty_info=log_empty_info
        )

    def _signal_decision(self, pipeline: SignalPipelineResult) -> DecisionBatch:
        if not len(pipeline.selection.selected_rows):
            raise DataValidationError("DecisionBatch requires selected signals and trade days")
        source = type(self.ctx.strategy).__name__ if self.ctx.strategy is not None else "strategy"
        return DecisionBatch(
            identity=DecisionIdentity(source=source),
            selection=pipeline.selection,
            quote_store=self._quote_store(pipeline),
            trade_days=pipeline.trade_days,
        )

    def _run_engine(self, decision: Decision, *, nested_stage: str | None = None) -> EngineResult:
        """Run the statically composed engine with shared timing semantics."""
        from backtest.engines.contracts import validate_execution_artifacts

        self.ctx.check_cancelled()
        with self.timer.measure("engine_run"):
            request = self._engine_request(decision)
            if nested_stage is None:
                result = compose_engine(self.engine_id, catalog=self.engine_catalog, execution=self.ctx.execution).run(
                    request
                )
            else:
                with self.timer.measure(nested_stage):
                    result = compose_engine(
                        self.engine_id, catalog=self.engine_catalog, execution=self.ctx.execution
                    ).run(request)
            if result.engine_id != self.engine_id:
                raise DataValidationError("engine result belongs to a different prepared execution")
            if result.execution is None:
                raise DataValidationError("an executed engine must provide its execution artifacts")
            validate_execution_artifacts(self.ctx.execution, result.execution)
            return result

    def _engine_request(self, decision) -> EngineRequest:
        if self.ctx.risk_cfg is None:
            raise DataValidationError("engine request requires risk policy")
        runtime_config = EngineRuntimeConfig.from_app_config(
            self.cfg, require_buy_eligibility=self.ctx.prepared.require_buy_eligibility
        )
        if getattr(self.cfg.portfolio, "account_corporate_actions", False):
            from backtest.corporate_actions import CorporateActionSchedule

            snapshot = self.ctx.pit_snapshot
            if snapshot is None:
                raise DataValidationError("corporate action accounting requires PIT data")
            # Both account engines start flat. Only selected and reserve entries can
            # establish a holding. Filtering the event index does not change selection.
            rows = np.union1d(decision.selection.selected_rows, decision.selection.candidate_rows)
            candidate_codes = np.unique(decision.quote_store.stock_code_by_row[rows])
            schedule = CorporateActionSchedule.compile(
                snapshot.load_dataset("corporate_actions"), decision.trade_days, candidate_codes
            )
            runtime_config = replace(runtime_config, corporate_actions=schedule)
        return EngineRequest(
            run_spec=RunSpec(start_time=self.start_time, end_time=self.end_time),
            engine_spec=EngineSpec(
                engine_id=self.engine_id,
                calculation=self.ctx.execution.calculation,
                runtime_config=runtime_config,
                strategy_spec=self.ctx.spec,
                supports_reentry_rebalance=self.ctx.execution.profile.supports_reentry_rebalance,
            ),
            decision=decision,
            execution_policy=self.ctx.execution_policy,
            risk_policy=self.ctx.risk_cfg,
            services=EngineServices(
                net_value_runtime=self.ctx.net_value_runtime,
                logger=self.logger,
                run_id=self.ctx.run_id,
                cancellation_check=self.ctx.check_cancelled,
                stage_measure=self.timer.measure if self.timer.enabled else None,
            ),
        )

    def _evaluate_topn_segments(
        self, pipeline: SignalPipelineResult
    ) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
        from backtest.evaluation.topn_signal_segments import evaluate_topn_signal_trade_segments

        try:
            return evaluate_topn_signal_trade_segments(
                pipeline.selection,
                self._quote_store(pipeline),
                execution_policy=self.ctx.execution_policy,
                cfg=self.cfg,
                logger=self.logger,
                trade_days=pipeline.trade_days,
            )
        except Exception as exc:
            log_warn(f"assess: TopN后交易段评估失败，已跳过附加统计: {exc}", self.logger)
            return pd.DataFrame(), pd.DataFrame()

    def _log_run_header(self) -> None:
        if self.ctx.execution.decision_kind == "target_weight" and self.ctx.execution.decision_source == "config":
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
            basis = (
                {"basis": "raw_price_signal"}
                if getattr(getattr(self.cfg, "portfolio", None), "account_corporate_actions", False)
                else {}
            )
            log_metric("avg_trade_return", logger=self.logger, value=f"{average:.2%}", **basis)
            log_metric("win_rate", logger=self.logger, value=f"{positive_count / trade_count:.2%}", **basis)

    def _print_timing_summary(self) -> None:
        if not (self.timer.enabled and self.timer.times):
            return
        summary = ", ".join(self.timer.summary())
        log_info(f"[PROFILE] stage timings: {summary}", self.logger)


def run_prepared_backtest(
    prepared: PreparedBacktest,
    *,
    execution_cache=None,
    runtime_resources=None,
    control: RunControl | None = None,
    logger=None,
    run_id: str | None = None,
    board_member_cache=None,
    market_inputs=None,
    engine_catalog=None,
    panel_signal_check=None,
) -> RunResult:
    """Compute with fresh run state; output policy only selects in-memory report detail."""
    if not prepared.start_time or not prepared.end_time:
        raise DataValidationError("prepared execution requires a backtest window")
    ctx = create_prepared_context(
        prepared,
        execution_cache=execution_cache,
        runtime_resources=runtime_resources,
        control=control,
        logger=logger,
        run_id=run_id,
        board_member_cache=board_member_cache,
        market_inputs=market_inputs,
        panel_signal_check=panel_signal_check,
    )
    orchestrator = BacktestOrchestrator(
        ctx=ctx, start_time=prepared.start_time, end_time=prepared.end_time, engine_catalog=engine_catalog
    )
    return orchestrator.run()


__all__ = ["BacktestOrchestrator", "run_prepared_backtest"]
