"""Run-mode router and static portfolio-engine composition root."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import time
from types import MappingProxyType
from typing import Mapping

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError
from core.logging import log_info, log_metric, log_warn
from strategies.protocol import StrategyLike

from backtest.artifacts import ArtifactPolicy
from backtest.context import BacktestContext, create_backtest_context
from backtest.decisions import Decision, DecisionBatch, DecisionIdentity, SignalDecisionArtifacts
from backtest.engines import (
    EngineRequest,
    EngineResult,
    EngineRuntimeConfig,
    EngineServices,
    EngineSpec,
    RunSpec,
    compose_engine,
    engine_registration,
)
from backtest.pipeline_result import SignalPipelineResult, TradeSegmentsBuildResult
from backtest.result import (
    RUN_RESULT_SCHEMA_VERSION,
    RunDiagnostics,
    RunIdentity,
    RunProvenance,
    RunRequestSummary,
    RunResult,
)

from .mode_runners import (
    StageTimer,
    build_assess_stock_scope,
    run_assess,
    run_curve,
    run_fixed_rebalance,
    run_single,
)
from .signal_pipeline import SignalDecisionPipeline, validate_panel_signal_context


_build_assess_stock_scope = build_assess_stock_scope


class BacktestOrchestrator:
    def __init__(
        self,
        *,
        ctx: BacktestContext,
        start_time: str,
        end_time: str,
    ) -> None:
        self.ctx = ctx
        self.start_time = start_time
        self.end_time = end_time
        self.cfg = ctx.cfg
        self.mode = str(getattr(self.cfg.run, "run_mode", "curve") or "curve").strip().lower()
        self.engine_id = str(getattr(self.cfg.portfolio, "engine", "legacy") or "legacy").strip().lower()
        self.logger = ctx.logger
        self.output_root = Path(self.cfg.paths.signal_data).parent
        self.write_outputs = self.ctx.artifact_policy.writes_outputs
        self.timer = StageTimer(enabled=bool(self.cfg.run.profile_timing))
        self._engine_registration = None
        self._validate_route()

    def _validate_route(self) -> None:
        if self.mode not in {"single", "curve", "assess"}:
            raise DataValidationError(f"unsupported run mode: {self.mode!r}")
        dynamic = bool(getattr(self.ctx.strategy_plan, "uses_target_weights", False))
        if self.mode == "single":
            if dynamic or self.engine_id == "target_weight":
                raise DataValidationError("target_weight strategy does not support single mode")
            strategy = self.ctx.strategy
            if self.ctx.spec is None or not callable(
                getattr(strategy, "build_single_signals", None)
            ):
                raise DataValidationError(
                    "single run requires strategy spec and callable build_single_signals"
                )
            return
        registration = engine_registration(self.engine_id)
        self._engine_registration = registration
        dynamic_engine = (
            registration.decision_kind == "target_weight"
            and registration.decision_source == "strategy"
        )
        if dynamic != dynamic_engine:
            raise DataValidationError("strategy decision kind does not match portfolio engine")
        if self.mode not in registration.supported_modes:
            expected = "/".join(sorted(registration.supported_modes, key=str.casefold))
            raise DataValidationError(f"{self.engine_id} only supports {expected} mode")
        if self.mode != "single" and self.ctx.risk_cfg is None:
            raise DataValidationError("portfolio engine requires explicit risk policy")
        if registration.requires_strategy and self.ctx.spec is None:
            raise DataValidationError("signal portfolio engine requires explicit strategy spec")
        if dynamic_engine:
            from backtest.target_weight.decision import validate_target_weight_context

            validate_target_weight_context(self.ctx)
        elif registration.requires_strategy:
            validate_panel_signal_context(self.ctx)

    def run(self) -> RunResult:
        from backtest.artifacts import output_run_lock

        with output_run_lock(
            self.output_root,
            run_id=self.ctx.run_id,
            purpose="backtest_run",
        ):
            return self._run_locked()

    def _run_locked(self) -> RunResult:
        started_at = time.time()
        self._log_run_header()
        self._write_strategy_contract()
        if self.mode == "single":
            result = run_single(self)
        elif self._engine_registration.decision_kind == "target_weight":
            if self._engine_registration.decision_source == "config":
                result = run_fixed_rebalance(self)
            else:
                from .mode_runners import run_dynamic_target_weight

                result = run_dynamic_target_weight(self)
        elif self.mode == "assess":
            result = run_assess(self)
        else:
            result = run_curve(self)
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
            result = replace(
                result,
                timings_sec=MappingProxyType(self.timer.times),
                duration_sec=time.time() - started_at,
            )
        self._print_timing_summary()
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
        self,
        pipeline: SignalPipelineResult,
        *,
        topn_segments: TradeSegmentsBuildResult | None = None,
    ) -> SignalDecisionArtifacts:
        if not self.write_outputs:
            return SignalDecisionArtifacts()

        from .result_projection import project_signal_artifacts

        with self.timer.measure("decision_artifact_projection"):
            projection = project_signal_artifacts(
                cfg=self.cfg,
                ctx=self.ctx,
                pipeline=pipeline,
                write_outputs=self.write_outputs,
                topn_segments=topn_segments,
            )
            stock_results = projection.stock_results
            if bool(self.cfg.run.compute_metrics):
                self._print_backtest_summary_stats(stock_results)
            return projection.artifacts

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

    def _run_signal_pipeline(
        self,
        *,
        no_signal_warning: str,
        topn_empty_warning: str,
        log_empty_info: bool,
    ) -> SignalPipelineResult:
        pipeline = SignalDecisionPipeline(
            ctx=self.ctx,
            start_time=self.start_time,
            end_time=self.end_time,
            timer=self.timer,
        )
        return pipeline.run(
            no_signal_warning=no_signal_warning,
            topn_empty_warning=topn_empty_warning,
            log_empty_info=log_empty_info,
        )

    def _signal_decision(
        self,
        pipeline: SignalPipelineResult,
    ) -> DecisionBatch:
        if not len(pipeline.selection.selected_rows):
            raise DataValidationError("DecisionBatch requires selected signals and trade days")
        source = type(self.ctx.strategy).__name__ if self.ctx.strategy is not None else "strategy"
        return DecisionBatch(
            identity=DecisionIdentity(source=source),
            selection=pipeline.selection,
            quote_store=self._quote_store(pipeline),
            trade_days=pipeline.trade_days,
        )

    def _run_engine(
        self,
        decision: Decision,
        *,
        nested_stage: str | None = None,
    ) -> EngineResult:
        """Run the statically composed engine with shared timing semantics."""
        with self.timer.measure("engine_run"):
            if nested_stage is None:
                return compose_engine(self.engine_id).run(self._engine_request(decision))
            with self.timer.measure(nested_stage):
                return compose_engine(self.engine_id).run(self._engine_request(decision))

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
            services=EngineServices(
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
        if (
            self._engine_registration is not None
            and self._engine_registration.decision_kind == "target_weight"
            and self._engine_registration.decision_source == "config"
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
    *,
    cfg,
    spec,
    execution_policy,
    risk_cfg,
    artifact_policy: ArtifactPolicy | str = ArtifactPolicy.NONE,
    stock_code_list: list[str] | tuple[str, ...] | None = None,
    universe_resolution=None,
    strategy: StrategyLike | None = None,
    strategy_descriptor=None,
    execution_cache=None,
    runtime_resources=None,
    strategy_data_inputs=None,
    logger=None,
    run_id: str | None = None,
    defer_artifact_publish: bool = False,
    board_member_cache=None,
    pit_snapshot=None,
) -> RunResult:
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        artifact_policy=artifact_policy,
        stock_code_list=tuple(stock_code_list) if stock_code_list is not None else None,
        universe_resolution=universe_resolution,
        strategy=strategy,
        strategy_descriptor=strategy_descriptor,
        execution_cache=execution_cache,
        runtime_resources=runtime_resources,
        strategy_data_inputs=strategy_data_inputs,
        logger=logger,
        run_id=run_id,
        defer_artifact_publish=defer_artifact_publish,
        board_member_cache=board_member_cache,
        pit_snapshot=pit_snapshot,
    )
    orchestrator = BacktestOrchestrator(ctx=ctx, start_time=start_time, end_time=end_time)
    return orchestrator.run()


__all__ = ["BacktestOrchestrator", "run_backtest"]
