"""Signal decision pipeline; portfolio engines never call strategy code."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pandas as pd

from core.exceptions import DataValidationError
from core.logging import log_warn
from strategies.protocol import TradeFunction

from backtest.context import BacktestContext
from backtest.pipeline_result import SignalPipelineResult
from backtest.trade_calendar import normalize_trade_days_index

from .timing import StageTimer


@dataclass(frozen=True, slots=True)
class _SignalPipelineDeps:
    run_backtest_all_stocks: Callable[..., object]
    run_signal_pipeline: Callable[..., object]
    build_all_trade_segments: Callable[..., object]


def _validate_panel_only_context(ctx: BacktestContext) -> None:
    descriptor = ctx.strategy_descriptor
    if descriptor is None:
        raise DataValidationError(
            "panel-only signal run requires the loaded strategy descriptor"
        )
    strategy = ctx.strategy
    if strategy is None:
        raise DataValidationError("panel-only signal run requires an explicit strategy")
    if getattr(descriptor, "strategy", None) is not strategy:
        raise DataValidationError(
            "panel-only signal run requires descriptor and context to own the same strategy"
        )
    missing_hooks = [
        name
        for name in ("build_panel_features", "build_panel_signals")
        if not callable(getattr(strategy, name, None))
    ]
    if missing_hooks:
        raise DataValidationError(
            "panel-only signal run requires callable hooks: "
            + ", ".join(missing_hooks)
        )


def _load_signal_pipeline_deps() -> _SignalPipelineDeps:
    from backtest.allocation.trade_extraction import build_all_trade_segments
    from backtest.engine_batch import run_backtest_all_stocks
    from backtest.signal.processor import run_signal_pipeline

    return _SignalPipelineDeps(
        run_backtest_all_stocks=run_backtest_all_stocks,
        run_signal_pipeline=run_signal_pipeline,
        build_all_trade_segments=build_all_trade_segments,
    )


def _extract_signal_codes(items: list[object]) -> list[str]:
    codes: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        value = item.get("stock_code") or item.get("代码")
        code = str(value or "").strip()
        if not code or code in seen:
            continue
        seen.add(code)
        codes.append(code)
    return codes


class SignalDecisionPipeline:
    def __init__(
        self,
        *,
        ctx: BacktestContext,
        start_time: str,
        end_time: str,
        trade_func: TradeFunction | None,
        timer: StageTimer,
    ) -> None:
        if trade_func is None:
            _validate_panel_only_context(ctx)
        self.ctx = ctx
        self.start_time = start_time
        self.end_time = end_time
        self.trade_func = trade_func
        self.timer = timer
        self.logger = ctx.logger

    def _empty_result(
        self,
        *,
        warning: str,
        event: str | None,
        log_empty_info: bool,
        stock_results: list[object],
        backtest_summary_df: pd.DataFrame | None,
        signal_frames: dict[str, pd.DataFrame] | None = None,
        price_frames: dict[str, pd.DataFrame] | None = None,
        signal_input_report_df: pd.DataFrame | None = None,
        candidate_df: pd.DataFrame | None = None,
        daily_summary_df: pd.DataFrame | None = None,
        diagnostics: dict[str, object] | None = None,
    ) -> SignalPipelineResult:
        log_warn(warning, self.logger)
        if log_empty_info and event and self.logger is not None:
            self.logger.info("%s run_id=%s", event, self.ctx.run_id)
        return SignalPipelineResult.without_topn(
            stock_results=stock_results,
            backtest_summary_df=backtest_summary_df,
            signal_input_report_df=signal_input_report_df,
            candidate_df=candidate_df,
            daily_summary_df=daily_summary_df,
            signal_frames=signal_frames,
            price_frames=price_frames,
            diagnostics=diagnostics,
        )

    def run(
        self,
        *,
        compute_metrics: bool,
        build_topn_trade_segments: bool,
        no_signal_warning: str,
        topn_empty_warning: str,
        log_empty_info: bool,
    ) -> SignalPipelineResult:
        deps = _load_signal_pipeline_deps()
        with self.timer.measure("backtest_all_stocks"):
            batch_result = deps.run_backtest_all_stocks(
                self.start_time,
                self.end_time,
                self.trade_func,
                execution_policy=self.ctx.execution_policy,
                compute_metrics_override=compute_metrics,
                ctx=self.ctx,
            )
        stock_results = list(batch_result.summaries)
        self.timer.add_many(getattr(batch_result, "stage_timings_sec", None))
        signal_frames = batch_result.signal_frames
        backtest_summary_df = batch_result.summary_df

        allowed_stock_codes = None
        if self.ctx.fast_pipeline:
            if not signal_frames:
                return self._empty_result(
                    warning=no_signal_warning,
                    event="no_signal",
                    log_empty_info=log_empty_info,
                    stock_results=stock_results,
                    backtest_summary_df=backtest_summary_df,
                    signal_frames=signal_frames,
                    price_frames=batch_result.price_frames,
                )
        else:
            signal_codes = _extract_signal_codes(stock_results)
            if not signal_codes:
                return self._empty_result(
                    warning=no_signal_warning,
                    event="no_signal",
                    log_empty_info=log_empty_info,
                    stock_results=stock_results,
                    backtest_summary_df=backtest_summary_df,
                )
            allowed_stock_codes = set(signal_codes)

        with self.timer.measure("run_signal_pipeline"):
            selection = deps.run_signal_pipeline(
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
        if selection.topn_df is None or selection.topn_df.empty:
            return self._empty_result(
                warning=topn_empty_warning,
                event="top10_empty",
                log_empty_info=log_empty_info,
                stock_results=stock_results,
                backtest_summary_df=backtest_summary_df,
                signal_input_report_df=selection.input_report_df,
                candidate_df=selection.candidate_df,
                daily_summary_df=selection.daily_summary_df,
                signal_frames=signal_frames,
                price_frames=batch_result.price_frames,
                diagnostics=selection.diagnostics,
            )

        trade_days = normalize_trade_days_index(selection.trade_days, name="trade_days")
        segments = None
        if build_topn_trade_segments:
            with self.timer.measure("build_topn_trade_segments"):
                segments = deps.build_all_trade_segments(
                    selection.topn_df,
                    trade_func=self.trade_func,
                    price_frames=batch_result.price_frames,
                    execution_policy=self.ctx.execution_policy,
                    ctx=self.ctx,
                    trade_days=trade_days,
                )
        return SignalPipelineResult.with_topn(
            stock_results=stock_results,
            topn_df=selection.topn_df,
            trade_days=trade_days,
            backtest_summary_df=backtest_summary_df,
            signal_input_report_df=selection.input_report_df,
            candidate_df=selection.candidate_df,
            daily_summary_df=selection.daily_summary_df,
            trade_segments_result=segments,
            signal_frames=signal_frames,
            price_frames=batch_result.price_frames,
            diagnostics=selection.diagnostics,
        )


__all__ = ["SignalDecisionPipeline"]
