"""
Portfolio backtest orchestration.
"""
from __future__ import annotations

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


# Keep thin module-level wrappers so callers/tests can patch stable names
# without forcing all mode-specific dependencies into the import path.
def write_strategy_spec(*args, **kwargs):
    from core.strategy_spec import write_strategy_spec as _write_strategy_spec

    return _write_strategy_spec(*args, **kwargs)


def build_trade_segments(*args, **kwargs):
    from .allocation.allocator import build_trade_segments as _build_trade_segments

    return _build_trade_segments(*args, **kwargs)


def build_all_trade_segments(*args, **kwargs):
    from .allocation.trade_extraction import build_all_trade_segments as _build_all_trade_segments

    return _build_all_trade_segments(*args, **kwargs)


def write_portfolio_artifact_outputs(*args, **kwargs):
    from .artifact_outputs import write_portfolio_artifact_outputs as _write_portfolio_artifact_outputs

    return _write_portfolio_artifact_outputs(*args, **kwargs)


def run_broker_portfolio(*args, **kwargs):
    from .broker.runner import run_broker_portfolio as _run_broker_portfolio

    return _run_broker_portfolio(*args, **kwargs)


def attach_topn_trade_segments_summary(*args, **kwargs):
    from .evaluation.assess import attach_topn_trade_segments_summary as _attach_topn_trade_segments_summary

    return _attach_topn_trade_segments_summary(*args, **kwargs)


def build_actual_trade_segments_from_broker(*args, **kwargs):
    from .evaluation.assess import build_actual_trade_segments_from_broker as _build_actual_trade_segments_from_broker

    return _build_actual_trade_segments_from_broker(*args, **kwargs)


def build_actual_trade_segments_summary_from_broker(*args, **kwargs):
    from .evaluation.assess import (
        build_actual_trade_segments_summary_from_broker as _build_actual_trade_segments_summary_from_broker,
    )

    return _build_actual_trade_segments_summary_from_broker(*args, **kwargs)


def build_assess_summary(*args, **kwargs):
    from .evaluation.assess import build_assess_summary as _build_assess_summary

    return _build_assess_summary(*args, **kwargs)


def evaluate_topn_signal_trade_segments(*args, **kwargs):
    from .evaluation.topn_signal_segments import (
        evaluate_topn_signal_trade_segments as _evaluate_topn_signal_trade_segments,
    )

    return _evaluate_topn_signal_trade_segments(*args, **kwargs)


def run_backtest_all_stocks(*args, **kwargs):
    from .engine_batch import run_backtest_all_stocks as _run_backtest_all_stocks

    return _run_backtest_all_stocks(*args, **kwargs)


def merge_net_value_result_from_trading_dfs(*args, **kwargs):
    from .netvalue.merge import merge_net_value_result_from_trading_dfs as _merge_net_value_result_from_trading_dfs

    return _merge_net_value_result_from_trading_dfs(*args, **kwargs)


def plot_net_value(*args, **kwargs):
    from .netvalue.plot import plot_net_value as _plot_net_value

    return _plot_net_value(*args, **kwargs)


def run_single_stock(*args, **kwargs):
    from .single_runner import run_single_stock as _run_single_stock

    return _run_single_stock(*args, **kwargs)


def run_signal_pipeline(*args, **kwargs):
    from .signal.processor import run_signal_pipeline as _run_signal_pipeline

    return _run_signal_pipeline(*args, **kwargs)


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

    def run(
        self,
        *,
        compute_metrics_override: bool,
        build_topn_trade_segments: bool,
        no_signal_warn: str,
        topn_empty_warn: str,
        log_empty_info: bool,
    ) -> SignalPipelineResult:
        with self.timer.measure("backtest_all_stocks"):
            batch_result = run_backtest_all_stocks(
                self.start_time,
                self.end_time,
                self.trade_func,
                execution_policy=self.ctx.execution_policy,
                compute_metrics_override=compute_metrics_override,
                ctx=self.ctx,
            )
        results = list(batch_result.summaries)
        signal_frames = batch_result.signal_frames
        backtest_summary_df = batch_result.summary_df

        allowed_stock_codes = None
        if self.ctx.fast_pipeline:
            if not signal_frames:
                log_warn(no_signal_warn, self.logger)
                if log_empty_info and self.logger is not None:
                    self.logger.info("no_signal run_id=%s", self.ctx.run_id)
                return SignalPipelineResult.without_topn(
                    stock_results=results,
                    backtest_summary_df=backtest_summary_df,
                    signal_frames=signal_frames,
                    price_frames=batch_result.price_frames,
                )
        else:
            signal_codes = _extract_signal_codes(results)
            if not signal_codes:
                log_warn(no_signal_warn, self.logger)
                if log_empty_info and self.logger is not None:
                    self.logger.info("no_signal run_id=%s", self.ctx.run_id)
                return SignalPipelineResult.without_topn(
                    stock_results=results,
                    backtest_summary_df=backtest_summary_df,
                )
            allowed_stock_codes = set(signal_codes)

        with self.timer.measure("run_signal_pipeline"):
            signal_result = run_signal_pipeline(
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
            log_warn(topn_empty_warn, self.logger)
            if log_empty_info and self.logger is not None:
                self.logger.info("top10_empty run_id=%s", self.ctx.run_id)
            return SignalPipelineResult.without_topn(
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
                trade_segments_result = build_all_trade_segments(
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
        with self.timer.measure("broker_portfolio"):
            broker_result = run_broker_portfolio(
                top10_df,
                trade_days,
                candidate_df=candidate_df,
                price_frames=price_frames,
                logger=self.ctx.logger,
                run_id=self.ctx.run_id,
                log_dir=self.output_root / "logs",
                ctx=self.ctx,
            )
        trade_segments_df = build_actual_trade_segments_from_broker(
            fills_df=broker_result.fills_df,
            logger=self.ctx.logger,
        )
        trade_segments_summary_df = build_actual_trade_segments_summary_from_broker(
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
        with self.timer.measure("build_trade_segments"):
            allocation_result = build_trade_segments(
                signal_df=top10_df,
                candidate_df=candidate_df,
                price_frames=price_frames,
                trade_days=trade_days,
                trade_func=self.trade_func,
                execution_policy=self.ctx.execution_policy,
                ctx=self.ctx,
            )
        trading_dfs = allocation_result.trading_dfs
        mode = str(getattr(self.ctx.cfg.run, "run_mode", "curve")).strip().lower()
        if mode == "assess":
            return PortfolioStageResult.from_allocation_result(trading_dfs=trading_dfs)

        with self.timer.measure("merge_net_value"):
            merge_result = merge_net_value_result_from_trading_dfs(
                trading_dfs,
                trade_days=trade_days,
                execution_policy=self.ctx.execution_policy,
                ctx=self.ctx,
            )
        return PortfolioStageResult.from_merge_result(
            trading_dfs=trading_dfs,
            merge_result=merge_result,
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
        use_broker = str(getattr(self.ctx.cfg.portfolio, "engine", "legacy")).lower() == "broker"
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
        mode = getattr(self.cfg.run, "run_mode", "curve")
        if mode == "single":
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
            result = PortfolioRunResult.from_data(
                mode="single",
                data=data,
                artifacts=PortfolioArtifacts.from_single_run(
                    merged_df=data if isinstance(data, pd.DataFrame) else None,
                ),
                signal_stock_count=1 if isinstance(data, pd.DataFrame) and not data.empty else 0,
                duration_sec=time.time() - started_at,
            )
        elif mode == "assess":
            result = self._run_assess_mode_result(start_ts=started_at)
        else:
            result = self._run_curve_mode(start_ts=started_at)
        if should_write_outputs(self.cfg):
            write_portfolio_artifact_outputs(cfg=self.cfg, artifacts=result.artifacts)
        result = replace(result, stage_timings_sec=self.timer.snapshot())
        self._print_timing_summary()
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

    def _run_curve_mode(self, *, start_ts: float | None = None) -> PortfolioRunResult:
        start_ts = time.time() if start_ts is None else start_ts
        pipeline_result = self.signal_pipeline.run(
            compute_metrics_override=bool(self.cfg.run.compute_metrics),
            build_topn_trade_segments=bool(self.cfg.run.build_topn_trade_segments_report),
            no_signal_warn="本次回测未产生任何信号，跳过后续流程",
            topn_empty_warn="Top10 信号为空，跳过组合净值计算",
            log_empty_info=True,
        )
        results = pipeline_result.stock_results
        top10_df = pipeline_result.topn_df
        trade_days = pipeline_result.trade_days
        candidate_df = pipeline_result.candidate_df
        price_frames = pipeline_result.price_frames

        if bool(self.cfg.run.compute_metrics):
            self._print_backtest_summary_stats(results)
        if top10_df is None:
            artifacts = self._build_artifacts(pipeline_result=pipeline_result)
            return PortfolioRunResult.from_data(
                mode="curve",
                data=None,
                artifacts=artifacts,
                signal_stock_count=len(results),
                duration_sec=time.time() - start_ts,
            )

        stage_result = self.portfolio_stage.run(
            top10_df=top10_df,
            trade_days=trade_days,
            candidate_df=candidate_df,
            price_frames=price_frames,
        )
        merged_df = stage_result.merged_df
        artifacts = self._build_artifacts(
            pipeline_result=pipeline_result,
            stage_result=stage_result,
        )
        if bool(self.cfg.run.plot_net_value) and merged_df is not None and not merged_df.empty:
            with self.timer.measure("plot_net_value"):
                plot_net_value(merged_df)
        result = PortfolioRunResult.from_data(
            mode="curve",
            data=merged_df,
            artifacts=artifacts,
            signal_stock_count=len(results),
            duration_sec=time.time() - start_ts,
            actual_trade_segments_summary_df=artifacts.trade_segments_summary_df_or_none(),
        )
        if self.logger is not None and result.final_net_value is not None and result.max_drawdown is not None:
            self.logger.info(
                "run_portfolio_backtest_result summary run_id=%s return=%.6f drawdown=%.6f duration=%.2f",
                self.run_id,
                result.final_net_value - 1.0,
                result.max_drawdown,
                float(result.duration_sec or 0.0),
            )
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
        top10_df = pipeline_result.topn_df
        trade_days = pipeline_result.trade_days
        candidate_df = pipeline_result.candidate_df
        price_frames = pipeline_result.price_frames
        if top10_df is None:
            return PortfolioRunResult(
                mode="assess",
                data=None,
                artifacts=self._build_artifacts(pipeline_result=pipeline_result),
                duration_sec=time.time() - start_ts,
            )

        topn_trade_segments_df = None
        topn_trade_segments_summary_df = None
        try:
            topn_trade_segments_df, topn_trade_segments_summary_df = evaluate_topn_signal_trade_segments(
                top10_df,
                price_frames=price_frames,
                execution_policy=self.execution_policy,
                cfg=self.cfg,
                logger=self.logger,
                trade_days=trade_days,
            )
        except Exception as exc:
            topn_trade_segments_df = pd.DataFrame()
            topn_trade_segments_summary_df = pd.DataFrame()
            log_warn(f"assess: TopN后交易段评估失败，已跳过附加统计: {exc}", self.logger)

        assess_stock_codes = None
        if "stock_code" in top10_df.columns:
            assess_stock_codes = {
                str(code).strip()
                for code in top10_df["stock_code"].astype(str).tolist()
                if str(code).strip()
            }
        assess_stock_count = len(assess_stock_codes or set())

        stage_result = self.portfolio_stage.run(
            top10_df=top10_df,
            trade_days=trade_days,
            candidate_df=candidate_df,
            price_frames=price_frames,
        )
        artifacts = self._build_artifacts(
            pipeline_result=pipeline_result,
            stage_result=stage_result,
            topn_trade_segments_df=topn_trade_segments_df,
            topn_trade_segments_summary_df=topn_trade_segments_summary_df,
        )
        summary_df = build_assess_summary(
            self.ctx,
            stock_results=None,
            trading_dfs=stage_result.trading_dfs,
            merged_df=stage_result.merged_df,
            assess_stock_count=assess_stock_count,
            assess_stock_codes=assess_stock_codes,
            broker_fills_df=stage_result.portfolio_fills_df,
        )
        summary_df = attach_topn_trade_segments_summary(
            summary_df,
            artifacts.topn_trade_segments_summary_df_or_none(),
        )

        if summary_df is None or summary_df.empty:
            return PortfolioRunResult(
                mode="assess",
                data=None,
                artifacts=artifacts,
                duration_sec=time.time() - start_ts,
            )
        return PortfolioRunResult(
            mode="assess",
            data=summary_df,
            artifacts=artifacts,
            duration_sec=time.time() - start_ts,
        )

    def _log_run_header(self) -> None:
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
        if not should_write_outputs(self.cfg):
            return
        Path(self.cfg.paths.signal_data).mkdir(parents=True, exist_ok=True)
        write_strategy_spec(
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
    price_cache=None,
    stock_code_list: list[str] | tuple[str, ...] | None = None,
    strategy: StrategyLike | None = None,
    logger=None,
    run_id: str | None = None,
) -> PortfolioRunResult:
    if cfg is None or spec is None or execution_policy is None or risk_cfg is None:
        raise ValueError("run_portfolio_backtest_result 需要显式传入 cfg/spec/execution_policy/risk_cfg。")
    strategy = resolve_strategy(
        strategy=strategy,
        trade_func=trade_func,
        cfg=cfg,
    )
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        price_cache=price_cache,
        stock_code_list=tuple(stock_code_list) if stock_code_list is not None else None,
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

