"""
Portfolio backtest orchestration.
"""
from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from dataclasses import field
from dataclasses import replace
import time
from pathlib import Path
from typing import Iterator

import pandas as pd

from core.logging import log_info, log_metric, log_warn
from core.output_utils import should_write_outputs
from core.portfolio_engine import is_broker_portfolio_engine, is_fixed_rebalance_portfolio_engine
from core.strategy_protocol import StrategyLike, TradeFunction
from core.strategy_runtime import resolve_strategy

from .context import BacktestContext, create_backtest_context
from .results import (
    PortfolioArtifacts,
    PortfolioRunResult,
    PortfolioStageResult,
    SignalPipelineResult,
)
from .trade_calendar import normalize_trade_days_index


@dataclass
class StageTimer:
    enabled: bool = False
    times: dict[str, float] = field(default_factory=dict)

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
        return [f"{name}={self.times[name]:.2f}s" for name in sorted(self.times.keys())]

    def snapshot(self) -> dict[str, float]:
        return {name: float(self.times[name]) for name in sorted(self.times.keys())}

    def add_many(self, timings: dict[str, float] | None) -> None:
        if not (self.enabled and isinstance(timings, dict)):
            return
        for name, value in timings.items():
            self.times[str(name)] = self.times.get(str(name), 0.0) + float(value)


def _extract_signal_codes(items: list[object]) -> list[str]:
    codes: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        code_val = item.get("stock_code") or item.get("代码")
        if code_val is None:
            continue
        code = str(code_val).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        codes.append(code)
    return codes


@dataclass(frozen=True)
class _SignalPipelineDeps:
    run_backtest_all_stocks: Callable[..., object]
    run_signal_pipeline: Callable[..., object]
    build_all_trade_segments: Callable[..., object]


@dataclass(frozen=True)
class _BrokerStageDeps:
    run_broker_portfolio: Callable[..., object]
    build_actual_trade_segments_from_broker: Callable[..., object]
    build_actual_trade_segments_summary_from_broker: Callable[..., object]


@dataclass(frozen=True)
class _VectorizedStageDeps:
    build_trade_segments: Callable[..., object]
    merge_net_value_result_from_trading_dfs: Callable[..., object]


@dataclass(frozen=True)
class _AssessModeDeps:
    attach_topn_trade_segments_summary: Callable[..., object]
    build_assess_summary: Callable[..., object]
    evaluate_topn_signal_trade_segments: Callable[..., object]


@dataclass(frozen=True)
class _OutputDeps:
    write_strategy_spec: Callable[..., object]
    write_portfolio_artifact_outputs: Callable[..., object]
    plot_net_value: Callable[..., object]


@dataclass(frozen=True)
class _StageInputs:
    top10_df: pd.DataFrame | None
    trade_days: pd.DatetimeIndex | None
    candidate_df: pd.DataFrame | None
    price_frames: dict[str, pd.DataFrame] | None

    @classmethod
    def from_pipeline_result(cls, pipeline_result: SignalPipelineResult) -> "_StageInputs":
        return cls(
            top10_df=pipeline_result.topn_df,
            trade_days=pipeline_result.trade_days,
            candidate_df=pipeline_result.candidate_df,
            price_frames=pipeline_result.price_frames,
        )

    def run_stage(self, runner: "PortfolioStageRunner") -> PortfolioStageResult:
        if self.top10_df is None or self.trade_days is None:
            raise ValueError("stage inputs require explicit top10_df and trade_days")
        return runner.run(
            top10_df=self.top10_df,
            trade_days=self.trade_days,
            candidate_df=self.candidate_df,
            price_frames=self.price_frames,
        )


def _load_signal_pipeline_deps() -> _SignalPipelineDeps:
    from .allocation.trade_extraction import build_all_trade_segments
    from .engine_batch import run_backtest_all_stocks
    from .signal.processor import run_signal_pipeline

    return _SignalPipelineDeps(
        run_backtest_all_stocks=run_backtest_all_stocks,
        run_signal_pipeline=run_signal_pipeline,
        build_all_trade_segments=build_all_trade_segments,
    )


def _load_broker_stage_deps() -> _BrokerStageDeps:
    from .broker.runner import run_broker_portfolio
    from .evaluation.assess import (
        build_actual_trade_segments_from_broker,
        build_actual_trade_segments_summary_from_broker,
    )

    return _BrokerStageDeps(
        run_broker_portfolio=run_broker_portfolio,
        build_actual_trade_segments_from_broker=build_actual_trade_segments_from_broker,
        build_actual_trade_segments_summary_from_broker=build_actual_trade_segments_summary_from_broker,
    )


def _load_vectorized_stage_deps() -> _VectorizedStageDeps:
    from .allocation.allocator import build_trade_segments
    from .netvalue.merge import merge_net_value_result_from_trading_dfs

    return _VectorizedStageDeps(
        build_trade_segments=build_trade_segments,
        merge_net_value_result_from_trading_dfs=merge_net_value_result_from_trading_dfs,
    )


def _load_assess_mode_deps() -> _AssessModeDeps:
    from .evaluation.assess import attach_topn_trade_segments_summary, build_assess_summary
    from .evaluation.topn_signal_segments import evaluate_topn_signal_trade_segments

    return _AssessModeDeps(
        attach_topn_trade_segments_summary=attach_topn_trade_segments_summary,
        build_assess_summary=build_assess_summary,
        evaluate_topn_signal_trade_segments=evaluate_topn_signal_trade_segments,
    )


def _load_output_deps() -> _OutputDeps:
    from core.strategy_spec import write_strategy_spec
    from .reporting.artifact_outputs import write_portfolio_artifact_outputs
    from .netvalue.plot import plot_net_value

    return _OutputDeps(
        write_strategy_spec=write_strategy_spec,
        write_portfolio_artifact_outputs=write_portfolio_artifact_outputs,
        plot_net_value=plot_net_value,
    )


def clear_portfolio_runner_dep_caches() -> None:
    """Compatibility reset hook; portfolio deps are no longer process-cached."""
    return None


def _build_assess_stock_scope(top10_df: pd.DataFrame) -> tuple[set[str] | None, int]:
    if "stock_code" not in top10_df.columns:
        return None, 0
    assess_stock_codes = {
        str(code).strip()
        for code in top10_df["stock_code"].astype(str).tolist()
        if str(code).strip()
    }
    return assess_stock_codes or None, len(assess_stock_codes)


class SignalPipelineRunner:
    def __init__(
        self,
        *,
        ctx: BacktestContext,
        start_time: str,
        end_time: str,
        trade_func: TradeFunction,
        timer: StageTimer,
    ) -> None:
        self.ctx = ctx
        self.start_time = start_time
        self.end_time = end_time
        self.trade_func = trade_func
        self.timer = timer
        self.logger = ctx.logger

    def _without_topn_result(
        self,
        *,
        stock_results: list[object],
        backtest_summary_df: pd.DataFrame | None,
        signal_frames: dict[str, pd.DataFrame] | None = None,
        price_frames: dict[str, pd.DataFrame] | None = None,
        signal_input_report_df: pd.DataFrame | None = None,
        candidate_df: pd.DataFrame | None = None,
        daily_summary_df: pd.DataFrame | None = None,
    ) -> SignalPipelineResult:
        return SignalPipelineResult.without_topn(
            stock_results=stock_results,
            backtest_summary_df=backtest_summary_df,
            signal_input_report_df=signal_input_report_df,
            candidate_df=candidate_df,
            daily_summary_df=daily_summary_df,
            signal_frames=signal_frames,
            price_frames=price_frames,
        )

    def _return_without_topn_result(
        self,
        *,
        warn_message: str,
        log_event: str | None,
        log_empty_info: bool,
        stock_results: list[object],
        backtest_summary_df: pd.DataFrame | None,
        signal_frames: dict[str, pd.DataFrame] | None = None,
        price_frames: dict[str, pd.DataFrame] | None = None,
        signal_input_report_df: pd.DataFrame | None = None,
        candidate_df: pd.DataFrame | None = None,
        daily_summary_df: pd.DataFrame | None = None,
    ) -> SignalPipelineResult:
        log_warn(warn_message, self.logger)
        if log_empty_info and log_event and self.logger is not None:
            self.logger.info("%s run_id=%s", log_event, self.ctx.run_id)
        return self._without_topn_result(
            stock_results=stock_results,
            backtest_summary_df=backtest_summary_df,
            signal_frames=signal_frames,
            price_frames=price_frames,
            signal_input_report_df=signal_input_report_df,
            candidate_df=candidate_df,
            daily_summary_df=daily_summary_df,
        )

    def run(
        self,
        *,
        compute_metrics_override: bool,
        build_topn_trade_segments: bool,
        no_signal_warn: str,
        topn_empty_warn: str,
        log_empty_info: bool,
    ) -> SignalPipelineResult:
        deps = _load_signal_pipeline_deps()
        with self.timer.measure("backtest_all_stocks"):
            batch_result = deps.run_backtest_all_stocks(
                self.start_time,
                self.end_time,
                self.trade_func,
                execution_policy=self.ctx.execution_policy,
                compute_metrics_override=compute_metrics_override,
                ctx=self.ctx,
            )
        results = list(batch_result.summaries)
        self.timer.add_many(getattr(batch_result, "stage_timings_sec", None))
        signal_frames = batch_result.signal_frames
        backtest_summary_df = batch_result.summary_df

        allowed_stock_codes = None
        if self.ctx.fast_pipeline:
            if not signal_frames:
                return self._return_without_topn_result(
                    warn_message=no_signal_warn,
                    log_event="no_signal",
                    log_empty_info=log_empty_info,
                    stock_results=results,
                    backtest_summary_df=backtest_summary_df,
                    signal_frames=signal_frames,
                    price_frames=batch_result.price_frames,
                )
        else:
            signal_codes = _extract_signal_codes(results)
            if not signal_codes:
                return self._return_without_topn_result(
                    warn_message=no_signal_warn,
                    log_event="no_signal",
                    log_empty_info=log_empty_info,
                    stock_results=results,
                    backtest_summary_df=backtest_summary_df,
                )
            allowed_stock_codes = set(signal_codes)

        with self.timer.measure("run_signal_pipeline"):
            signal_result = deps.run_signal_pipeline(
                return_data=True,
                start_time=self.start_time,
                end_time=self.end_time,
                trade_func=self.trade_func,
                allowed_stock_codes=allowed_stock_codes,
                signal_frames=signal_frames,
                price_frames=batch_result.price_frames,
                ctx=self.ctx,
                logger=self.logger,
            )
        topn_df = signal_result.topn_df
        trade_days = signal_result.trade_days
        if topn_df is None or topn_df.empty:
            return self._return_without_topn_result(
                warn_message=topn_empty_warn,
                log_event="top10_empty",
                log_empty_info=log_empty_info,
                stock_results=results,
                backtest_summary_df=backtest_summary_df,
                signal_input_report_df=signal_result.input_report_df,
                candidate_df=signal_result.candidate_df,
                daily_summary_df=signal_result.daily_summary_df,
                signal_frames=signal_frames,
                price_frames=batch_result.price_frames,
            )

        trade_days_idx = normalize_trade_days_index(trade_days, name="trade_days")
        trade_segments_result = None
        if build_topn_trade_segments:
            with self.timer.measure("build_topn_trade_segments"):
                trade_segments_result = deps.build_all_trade_segments(
                    topn_df,
                    trade_func=self.trade_func,
                    price_frames=batch_result.price_frames,
                    execution_policy=self.ctx.execution_policy,
                    ctx=self.ctx,
                    trade_days=trade_days_idx,
                )
        return SignalPipelineResult.with_topn(
            stock_results=results,
            topn_df=topn_df,
            trade_days=trade_days_idx,
            backtest_summary_df=backtest_summary_df,
            signal_input_report_df=signal_result.input_report_df,
            candidate_df=signal_result.candidate_df,
            daily_summary_df=signal_result.daily_summary_df,
            trade_segments_result=trade_segments_result,
            signal_frames=signal_frames,
            price_frames=batch_result.price_frames,
        )


class _BrokerStageAdapter:
    def __init__(
        self,
        *,
        ctx: BacktestContext,
        output_root: Path,
        timer: StageTimer,
    ) -> None:
        self.ctx = ctx
        self.output_root = Path(output_root)
        self.timer = timer

    def run(
        self,
        *,
        top10_df: pd.DataFrame,
        trade_days: pd.DatetimeIndex,
        candidate_df: pd.DataFrame | None,
        price_frames: dict[str, pd.DataFrame] | None,
    ) -> PortfolioStageResult:
        deps = _load_broker_stage_deps()
        with self.timer.measure("broker_portfolio"):
            broker_result = deps.run_broker_portfolio(
                top10_df,
                trade_days,
                candidate_df=candidate_df,
                price_frames=price_frames,
                logger=self.ctx.logger,
                run_id=self.ctx.run_id,
                log_dir=self.output_root / "logs",
                ctx=self.ctx,
            )
        trade_segments_df = deps.build_actual_trade_segments_from_broker(
            fills_df=broker_result.fills_df,
            logger=self.ctx.logger,
        )
        trade_segments_summary_df = deps.build_actual_trade_segments_summary_from_broker(
            prefix="实际交易段",
            fills_df=broker_result.fills_df,
            logger=self.ctx.logger,
        )
        return PortfolioStageResult.from_broker_result(
            broker_result=broker_result,
            trade_segments_df=trade_segments_df,
            trade_segments_summary_df=trade_segments_summary_df,
        )


class _VectorizedStageAdapter:
    def __init__(
        self,
        *,
        ctx: BacktestContext,
        trade_func: TradeFunction,
        timer: StageTimer,
    ) -> None:
        self.ctx = ctx
        self.trade_func = trade_func
        self.timer = timer

    def run(
        self,
        *,
        top10_df: pd.DataFrame,
        trade_days: pd.DatetimeIndex,
        candidate_df: pd.DataFrame | None,
        price_frames: dict[str, pd.DataFrame] | None,
    ) -> PortfolioStageResult:
        deps = _load_vectorized_stage_deps()
        with self.timer.measure("build_trade_segments"):
            allocation_result = deps.build_trade_segments(
                signal_df=top10_df,
                candidate_df=candidate_df,
                price_frames=price_frames,
                trade_days=trade_days,
                trade_func=self.trade_func,
                execution_policy=self.ctx.execution_policy,
                ctx=self.ctx,
            )
        trading_dfs = allocation_result.trading_dfs
        allocation_diagnostics = getattr(allocation_result, "diagnostics", None)
        mode = str(getattr(self.ctx.cfg.run, "run_mode", "curve")).strip().lower()
        if mode == "assess":
            return PortfolioStageResult.from_allocation_result(
                trading_dfs=trading_dfs,
                diagnostics=allocation_diagnostics if isinstance(allocation_diagnostics, dict) else None,
            )

        with self.timer.measure("merge_net_value"):
            merge_result = deps.merge_net_value_result_from_trading_dfs(
                trading_dfs,
                trade_days=trade_days,
                execution_policy=self.ctx.execution_policy,
                ctx=self.ctx,
            )
        return PortfolioStageResult.from_merge_result(
            trading_dfs=trading_dfs,
            merge_result=merge_result,
            diagnostics=allocation_diagnostics if isinstance(allocation_diagnostics, dict) else None,
        )


class PortfolioStageRunner:
    def __init__(
        self,
        *,
        ctx: BacktestContext,
        trade_func: TradeFunction,
        output_root: Path,
        timer: StageTimer,
    ) -> None:
        self.ctx = ctx
        self.trade_func = trade_func
        self.output_root = Path(output_root)
        self.timer = timer
        self._broker_adapter = _BrokerStageAdapter(
            ctx=ctx,
            output_root=self.output_root,
            timer=timer,
        )
        self._vectorized_adapter = _VectorizedStageAdapter(
            ctx=ctx,
            trade_func=trade_func,
            timer=timer,
        )

    def run(
        self,
        *,
        top10_df: pd.DataFrame,
        trade_days: pd.DatetimeIndex,
        candidate_df: pd.DataFrame | None,
        price_frames: dict[str, pd.DataFrame] | None,
    ) -> PortfolioStageResult:
        use_broker = is_broker_portfolio_engine(getattr(self.ctx.cfg.portfolio, "engine", "legacy"))
        if use_broker:
            return self._broker_adapter.run(
                top10_df=top10_df,
                trade_days=trade_days,
                candidate_df=candidate_df,
                price_frames=price_frames,
            )
        return self._vectorized_adapter.run(
            top10_df=top10_df,
            trade_days=trade_days,
            candidate_df=candidate_df,
            price_frames=price_frames,
        )


class PortfolioBacktestRunner:
    def __init__(
        self,
        *,
        ctx: BacktestContext,
        start_time: str,
        end_time: str,
        trade_func: TradeFunction,
    ) -> None:
        self.ctx = ctx
        self.start_time = start_time
        self.end_time = end_time
        self.trade_func = trade_func
        self.logger = ctx.logger
        self.run_id = ctx.run_id

        self.cfg = ctx.cfg
        self.fast_pipeline = ctx.fast_pipeline
        self.spec = ctx.spec
        self.execution_policy = ctx.execution_policy
        self.output_root = Path(self.cfg.paths.signal_data).parent
        self.write_outputs = should_write_outputs(self.cfg)
        self.compute_metrics = bool(self.cfg.run.compute_metrics)
        self.plot_net_value_enabled = bool(self.cfg.run.plot_net_value)
        self.timer = StageTimer(enabled=bool(self.cfg.run.profile_timing))
        self.signal_pipeline = SignalPipelineRunner(
            ctx=ctx,
            start_time=start_time,
            end_time=end_time,
            trade_func=trade_func,
            timer=self.timer,
        )
        self.portfolio_stage = PortfolioStageRunner(
            ctx=ctx,
            trade_func=trade_func,
            output_root=self.output_root,
            timer=self.timer,
        )

    def run(self) -> PortfolioRunResult:
        started_at = time.time()
        self._log_run_header()
        self._write_strategy_spec()
        result = self._run_mode_result(started_at=started_at)
        return self._finalize_result(result)

    def _run_mode_result(self, *, started_at: float) -> PortfolioRunResult:
        if is_fixed_rebalance_portfolio_engine(getattr(self.cfg.portfolio, "engine", "legacy")):
            return self._run_fixed_rebalance_mode(start_ts=started_at)
        mode = getattr(self.cfg.run, "run_mode", "curve")
        if mode == "single":
            return self._run_single_mode_result(start_ts=started_at)
        if mode == "assess":
            return self._run_assess_mode_result(start_ts=started_at)
        return self._run_curve_mode(start_ts=started_at)

    def _finalize_result(self, result: PortfolioRunResult) -> PortfolioRunResult:
        if self.write_outputs:
            _load_output_deps().write_portfolio_artifact_outputs(cfg=self.cfg, artifacts=result.artifacts)
        result = replace(result, stage_timings_sec=self.timer.snapshot())
        self._print_timing_summary()
        return result

    def _run_single_mode_result(self, *, start_ts: float) -> PortfolioRunResult:
        from .single_runner import run_single_stock

        data = run_single_stock(
            cfg=self.cfg,
            spec=self.spec,
            start_time=self.start_time,
            end_time=self.end_time,
            trade_func=self.trade_func,
            strategy=self.ctx.strategy,
            execution_policy=self.execution_policy,
            logger=self.logger,
        )
        return PortfolioRunResult.from_data(
            mode="single",
            data=data,
            artifacts=PortfolioArtifacts.from_single_run(
                merged_df=data if isinstance(data, pd.DataFrame) else None,
            ),
            signal_stock_count=1 if isinstance(data, pd.DataFrame) and not data.empty else 0,
            duration_sec=time.time() - start_ts,
        )

    def _run_fixed_rebalance_mode(self, *, start_ts: float) -> PortfolioRunResult:
        from .fixed_rebalance_runner import build_fixed_rebalance_stage_result

        with self.timer.measure("fixed_rebalance"):
            stage_result = build_fixed_rebalance_stage_result(
                cfg=self.cfg,
                start_time=self.start_time,
                end_time=self.end_time,
                logger=self.logger,
            )
        merged_df = stage_result.merged_df
        artifacts = self._build_artifacts(stage_result=stage_result)
        self._maybe_plot_curve_result(merged_df)
        diagnostics = stage_result.diagnostics if isinstance(stage_result.diagnostics, dict) else {}
        result = self._build_mode_result(
            mode="fixed_rebalance",
            data=merged_df,
            artifacts=artifacts,
            signal_stock_count=int(diagnostics.get("target_count", 0) or 0),
            start_ts=start_ts,
        )
        self._log_curve_result_summary(result)
        return result

    def _build_artifacts(
        self,
        *,
        pipeline_result: SignalPipelineResult | None = None,
        stage_result: PortfolioStageResult | None = None,
        topn_trade_segments_df: pd.DataFrame | None = None,
        topn_trade_segments_summary_df: pd.DataFrame | None = None,
    ) -> PortfolioArtifacts:
        return PortfolioArtifacts.from_pipeline_and_stage(
            pipeline_result=pipeline_result,
            stage_result=stage_result,
            topn_trade_segments_df=topn_trade_segments_df,
            topn_trade_segments_summary_df=topn_trade_segments_summary_df,
        )

    def _build_mode_result(
        self,
        *,
        mode: str,
        data: pd.DataFrame | None,
        artifacts: PortfolioArtifacts | None,
        start_ts: float,
        signal_stock_count: int = 0,
        actual_trade_segments_summary_df: pd.DataFrame | None = None,
    ) -> PortfolioRunResult:
        return PortfolioRunResult.from_data(
            mode=mode,
            data=data,
            artifacts=artifacts,
            signal_stock_count=signal_stock_count,
            duration_sec=time.time() - start_ts,
            actual_trade_segments_summary_df=actual_trade_segments_summary_df,
        )

    def _build_pipeline_only_mode_result(
        self,
        *,
        mode: str,
        pipeline_result: SignalPipelineResult,
        start_ts: float,
        signal_stock_count: int = 0,
    ) -> PortfolioRunResult:
        return self._build_mode_result(
            mode=mode,
            data=None,
            artifacts=self._build_artifacts(pipeline_result=pipeline_result),
            signal_stock_count=signal_stock_count,
            start_ts=start_ts,
        )

    def _maybe_plot_curve_result(self, merged_df: pd.DataFrame | None) -> None:
        if not (self.plot_net_value_enabled and merged_df is not None and not merged_df.empty):
            return
        with self.timer.measure("plot_net_value"):
            _load_output_deps().plot_net_value(merged_df)

    def _evaluate_assess_topn_trade_segments(
        self,
        *,
        topn_df: pd.DataFrame,
        price_frames: dict[str, pd.DataFrame] | None,
        trade_days: pd.DatetimeIndex | None,
    ) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
        assess_deps = _load_assess_mode_deps()
        try:
            return assess_deps.evaluate_topn_signal_trade_segments(
                topn_df,
                price_frames=price_frames,
                execution_policy=self.execution_policy,
                cfg=self.cfg,
                logger=self.logger,
                trade_days=trade_days,
            )
        except Exception as exc:
            log_warn(f"assess: TopN后交易段评估失败，已跳过附加统计: {exc}", self.logger)
            return pd.DataFrame(), pd.DataFrame()

    def _log_curve_result_summary(self, result: PortfolioRunResult) -> None:
        if self.logger is None or result.final_net_value is None or result.max_drawdown is None:
            return
        self.logger.info(
            "run_portfolio_backtest_result summary run_id=%s return=%.6f drawdown=%.6f duration=%.2f",
            self.run_id,
            result.final_net_value - 1.0,
            result.max_drawdown,
            float(result.duration_sec or 0.0),
        )

    def _run_curve_mode(self, *, start_ts: float | None = None) -> PortfolioRunResult:
        start_ts = time.time() if start_ts is None else start_ts
        pipeline_result = self.signal_pipeline.run(
            compute_metrics_override=self.compute_metrics,
            build_topn_trade_segments=bool(self.cfg.run.build_topn_trade_segments_report),
            no_signal_warn="本次回测未产生任何信号，跳过后续流程",
            topn_empty_warn="Top10 信号为空，跳过组合净值计算",
            log_empty_info=True,
        )
        results = pipeline_result.stock_results
        stage_inputs = _StageInputs.from_pipeline_result(pipeline_result)

        if self.compute_metrics:
            self._print_backtest_summary_stats(results)
        if stage_inputs.top10_df is None:
            return self._build_pipeline_only_mode_result(
                mode="curve",
                pipeline_result=pipeline_result,
                signal_stock_count=len(results),
                start_ts=start_ts,
            )

        stage_result = stage_inputs.run_stage(self.portfolio_stage)
        merged_df = stage_result.merged_df
        artifacts = self._build_artifacts(
            pipeline_result=pipeline_result,
            stage_result=stage_result,
        )
        self._maybe_plot_curve_result(merged_df)
        result = self._build_mode_result(
            mode="curve",
            data=merged_df,
            artifacts=artifacts,
            signal_stock_count=len(results),
            start_ts=start_ts,
            actual_trade_segments_summary_df=artifacts.trade_segments_summary_df_or_none(),
        )
        self._log_curve_result_summary(result)
        return result

    def _run_assess_mode_result(self, *, start_ts: float | None = None) -> PortfolioRunResult:
        start_ts = time.time() if start_ts is None else start_ts
        pipeline_result = self.signal_pipeline.run(
            compute_metrics_override=False,
            build_topn_trade_segments=False,
            no_signal_warn="assess: 未产生任何信号，无法评估平均每笔收益率",
            topn_empty_warn="assess: TopN 信号为空，无法评估平均每笔收益率",
            log_empty_info=False,
        )
        stage_inputs = _StageInputs.from_pipeline_result(pipeline_result)
        if stage_inputs.top10_df is None:
            return self._build_pipeline_only_mode_result(
                mode="assess",
                pipeline_result=pipeline_result,
                start_ts=start_ts,
            )

        assess_deps = _load_assess_mode_deps()
        topn_trade_segments_df, topn_trade_segments_summary_df = self._evaluate_assess_topn_trade_segments(
            topn_df=stage_inputs.top10_df,
            price_frames=stage_inputs.price_frames,
            trade_days=stage_inputs.trade_days,
        )

        assess_stock_codes, assess_stock_count = _build_assess_stock_scope(stage_inputs.top10_df)

        stage_result = stage_inputs.run_stage(self.portfolio_stage)
        artifacts = self._build_artifacts(
            pipeline_result=pipeline_result,
            stage_result=stage_result,
            topn_trade_segments_df=topn_trade_segments_df,
            topn_trade_segments_summary_df=topn_trade_segments_summary_df,
        )
        summary_df = assess_deps.build_assess_summary(
            self.ctx,
            stock_results=None,
            trading_dfs=stage_result.trading_dfs,
            merged_df=stage_result.merged_df,
            assess_stock_count=assess_stock_count,
            assess_stock_codes=assess_stock_codes,
            broker_fills_df=stage_result.portfolio_fills_df,
        )
        summary_df = assess_deps.attach_topn_trade_segments_summary(
            summary_df,
            artifacts.topn_trade_segments_summary_df_or_none(),
        )

        if summary_df is None or summary_df.empty:
            return self._build_mode_result(mode="assess", data=None, artifacts=artifacts, start_ts=start_ts)
        return self._build_mode_result(
            mode="assess",
            data=summary_df,
            artifacts=artifacts,
            start_ts=start_ts,
        )

    def _log_run_header(self) -> None:
        if is_fixed_rebalance_portfolio_engine(getattr(self.cfg.portfolio, "engine", "legacy")):
            fixed_cfg = getattr(self.cfg, "fixed_rebalance", None)
            log_info(
                "[STRATEGY] fixed_rebalance "
                f"symbol_type={getattr(fixed_cfg, 'symbol_type', 'stock')} "
                f"frequency={getattr(fixed_cfg, 'rebalance_frequency', 'month_start')}",
                self.logger,
            )
            if self.logger is not None:
                self.logger.info(
                    "run_portfolio_backtest_result start run_id=%s start=%s end=%s engine=fixed_rebalance",
                    self.run_id,
                    self.start_time,
                    self.end_time,
                )
            return
        log_info(
            f"[STRATEGY] TopN={int(self.spec.top_n)} "
            f"sort_spec={list(self.spec.sort_spec)} "
            f"portfolio={int(self.spec.portfolio_num_j)}x{int(self.spec.portfolio_num_i)}",
            self.logger,
        )
        if self.logger is None:
            return
        self.logger.info(
            "run_portfolio_backtest_result start run_id=%s start=%s end=%s fast=%s",
            self.run_id,
            self.start_time,
            self.end_time,
            self.fast_pipeline,
        )
        p = self.execution_policy
        self.logger.info(
            "execution_policy buy_timing=%s sell_timing=%s shift_t1_sell=%s allow_intraday=%s",
            p.buy_timing,
            p.sell_timing,
            p.shift_t1_sell,
            p.allow_intraday,
        )

    def _write_strategy_spec(self) -> None:
        if not self.write_outputs:
            return
        Path(self.cfg.paths.signal_data).mkdir(parents=True, exist_ok=True)
        _load_output_deps().write_strategy_spec(
            Path(self.cfg.paths.signal_data) / "strategy_spec.json",
            self.spec,
            risk_cfg=self.ctx.risk_cfg,
        )

    def _print_backtest_summary_stats(self, items: list[object]) -> None:
        if not items:
            return
        rows = [r for r in items if isinstance(r, dict)]
        if not rows:
            return
        df_summary = pd.DataFrame(rows)
        if df_summary.empty:
            return

        log_metric("signal_stock_count", logger=self.logger, count=len(df_summary))

        def _sum_col(name: str) -> float:
            if name not in df_summary.columns:
                return 0.0
            return float(pd.to_numeric(df_summary[name], errors="coerce").fillna(0).sum())

        trade_cnt = _sum_col("交易笔数")
        pos_cnt = _sum_col("收益率为正的交易笔数")
        neg_cnt = _sum_col("收益率为负的交易笔数")
        zero_cnt = _sum_col("收益率为0的交易笔数")
        trade_mul = _sum_col("单笔平均收益率*交易笔数")

        if trade_cnt:
            avg_rate = trade_mul / trade_cnt
            log_metric("trade_count", logger=self.logger, count=int(trade_cnt))
            log_metric("avg_trade_return", logger=self.logger, value=f"{avg_rate:.2%}")
        else:
            log_metric("trade_count", logger=self.logger, count=0)
            log_metric("avg_trade_return", logger=self.logger, value="N/A")

        if pos_cnt or neg_cnt or zero_cnt:
            log_metric("trade_positive", logger=self.logger, count=int(pos_cnt))
            log_metric("trade_negative", logger=self.logger, count=int(neg_cnt))
            log_metric("trade_zero", logger=self.logger, count=int(zero_cnt))
            if trade_cnt:
                win_rate = pos_cnt / trade_cnt
                log_metric("win_rate", logger=self.logger, value=f"{win_rate * 100:.2f}%")
            else:
                log_metric("win_rate", logger=self.logger, value="N/A")

    def _print_timing_summary(self) -> None:
        if not (self.timer.enabled and self.timer.times):
            return
        summary = ", ".join(self.timer.summary())
        log_info(f"[PROFILE] stage timings: {summary}", self.logger)
        if self.logger is not None:
            self.logger.info("profile_timing run_id=%s %s", self.run_id, summary)


def run_portfolio_backtest_result(
    start_time: str,
    end_time: str,
    trade_func: TradeFunction,
    *,
    cfg=None,
    spec=None,
    execution_policy=None,
    risk_cfg=None,
    runtime_cache=None,
    price_cache=None,
    stock_code_list: list[str] | tuple[str, ...] | None = None,
    universe_resolution=None,
    strategy: StrategyLike | None = None,
    logger=None,
    run_id: str | None = None,
) -> PortfolioRunResult:
    if cfg is None or spec is None or execution_policy is None or risk_cfg is None:
        raise ValueError("run_portfolio_backtest_result 需要显式传入 cfg/spec/execution_policy/risk_cfg。")
    strategy = resolve_strategy(
        strategy=strategy,
        trade_func=trade_func,
    )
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
        logger=logger,
        run_id=run_id,
    )
    runner = PortfolioBacktestRunner(
        ctx=ctx,
        start_time=start_time,
        end_time=end_time,
        trade_func=trade_func,
    )
    return runner.run()


try:
    from runtime_lifecycle.process_reset import register_reset_callback

    register_reset_callback(
        "backtest.portfolio_runner.dep_caches",
        clear_portfolio_runner_dep_caches,
        default=True,
    )
except Exception:
    pass

