"""Typed result and artifact projections used by the run-mode router."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from backtest.context import BacktestContext
from backtest.decisions import SignalDecisionArtifacts
from backtest.pipeline_result import SignalPipelineResult, TradeSegmentsBuildResult
from backtest.result import (
    LedgerExecutionArtifacts,
    RebalanceExecutionArtifacts,
    VectorizedExecutionArtifacts,
)


@dataclass(frozen=True, slots=True)
class SignalArtifactsProjection:
    """Projected signal artifacts plus rows used for aggregate logging."""

    artifacts: SignalDecisionArtifacts
    stock_results: list[object]


def execution_equity_curve(execution: object) -> pd.DataFrame | None:
    if isinstance(
        execution,
        (VectorizedExecutionArtifacts, LedgerExecutionArtifacts, RebalanceExecutionArtifacts),
    ):
        return execution.equity_curve
    return None


def execution_trade_summary(execution: object) -> pd.DataFrame | None:
    if isinstance(execution, (VectorizedExecutionArtifacts, LedgerExecutionArtifacts)):
        return execution.trade_segments_summary_df
    return None


def _quote_store(pipeline: SignalPipelineResult):
    return pipeline.price_panel.quote_store(pipeline.column_store.columns)


def _project_stock_results(
    *,
    cfg: Any,
    ctx: BacktestContext,
    pipeline: SignalPipelineResult,
) -> list[object]:
    from backtest.metrics.engine_metrics import backtest_results
    from backtest.panel_native import build_basic_stock_summaries, project_selection_from_quotes

    selection = pipeline.selection
    quote_store = _quote_store(pipeline)
    summaries = build_basic_stock_summaries(pipeline.price_panel, selection)
    if not bool(cfg.run.compute_metrics):
        return summaries

    output: list[object] = []
    for summary in summaries:
        code = str(summary["stock_code"])
        stock_slice = quote_store.stock_slice(code)
        rows = np.arange(stock_slice.start, stock_slice.stop, dtype=np.int64)
        price_frame = project_selection_from_quotes(quote_store, selection, rows)
        metrics, _trades, _equity = backtest_results(
            price_frame,
            initial_capital=1,
            stock_code=None,
            execution_policy=ctx.execution_policy,
            return_details=False,
            cfg=cfg,
            trade_state_runtime=ctx.trade_state_runtime,
        )
        metrics.update(summary)
        output.append(metrics)
    return output


def project_signal_artifacts(
    *,
    cfg: Any,
    ctx: BacktestContext,
    pipeline: SignalPipelineResult,
    write_outputs: bool,
    topn_segments: TradeSegmentsBuildResult | None = None,
) -> SignalArtifactsProjection:
    """Project panel-native decisions into the stable artifact contract."""
    if not write_outputs:
        return SignalArtifactsProjection(
            artifacts=SignalDecisionArtifacts(),
            stock_results=[],
        )

    from backtest.panel_native import project_daily_summary, project_selection_frame

    stock_results = _project_stock_results(cfg=cfg, ctx=ctx, pipeline=pipeline)
    candidate_factor = float(getattr(cfg.run, "topn_candidate_factor", 1.0) or 1.0)
    selection = pipeline.selection
    return SignalArtifactsProjection(
        artifacts=SignalDecisionArtifacts(
            backtest_summary_df=pd.DataFrame(stock_results) if stock_results else None,
            selected_df=project_selection_frame(
                pipeline.price_panel,
                pipeline.column_store,
                selection,
                selection.selected_rows,
            ),
            candidate_df=(
                project_selection_frame(
                    pipeline.price_panel,
                    pipeline.column_store,
                    selection,
                    selection.candidate_rows,
                )
                if candidate_factor > 1.0
                else None
            ),
            daily_summary_df=project_daily_summary(
                pipeline.price_panel,
                selection,
            ),
            topn_segments=topn_segments,
        ),
        stock_results=stock_results,
    )


def build_topn_artifact_segments(
    *,
    cfg: Any,
    ctx: BacktestContext,
    pipeline: SignalPipelineResult,
    write_outputs: bool,
    timer: Any,
) -> TradeSegmentsBuildResult | None:
    if not (
        write_outputs
        and bool(cfg.run.build_topn_trade_segments_report)
        and len(pipeline.selection.selected_rows)
    ):
        return None
    from backtest.allocation.trade_extraction import build_all_trade_segments

    with timer.measure("build_topn_trade_segments"):
        return build_all_trade_segments(
            pipeline.selection,
            _quote_store(pipeline),
            execution_policy=ctx.execution_policy,
            ctx=ctx,
            trade_days=pipeline.trade_days,
        )


def maybe_plot_equity_curve(
    *,
    cfg: Any,
    equity_curve: pd.DataFrame | None,
    write_outputs: bool,
    timer: Any,
) -> None:
    if not (
        write_outputs
        and bool(cfg.run.plot_net_value)
        and isinstance(equity_curve, pd.DataFrame)
        and not equity_curve.empty
    ):
        return
    from backtest.netvalue.plot import plot_net_value

    with timer.measure("plot_net_value"):
        plot_net_value(equity_curve)


def log_curve_metrics(*, logger: Any, run_id: str | None, metrics: Any) -> None:
    if logger is None or metrics is None:
        return
    logger.info(
        "run_backtest summary run_id=%s return=%.6f drawdown=%.6f",
        run_id,
        metrics.final_net_value - 1.0,
        metrics.max_drawdown,
    )


__all__ = [
    "SignalArtifactsProjection",
    "build_topn_artifact_segments",
    "execution_equity_curve",
    "execution_trade_summary",
    "log_curve_metrics",
    "maybe_plot_equity_curve",
    "project_signal_artifacts",
]
