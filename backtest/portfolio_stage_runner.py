from __future__ import annotations

from pathlib import Path

import pandas as pd

from core.strategy_protocol import TradeFunction
from core.timing import StageTimer

from .allocation.allocator import build_trade_segments
from .broker.runner import run_broker_portfolio
from .context import BacktestContext
from .evaluation.assess import (
    build_actual_trade_segments_from_broker,
    build_actual_trade_segments_summary_from_broker,
)
from .netvalue.merge import merge_net_value_result_from_trading_dfs
from .portfolio_stage import PortfolioStageResult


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

    def run(
        self,
        *,
        top10_df: pd.DataFrame,
        trade_days: pd.DatetimeIndex,
    ) -> PortfolioStageResult:
        use_broker = str(getattr(self.ctx.cfg.portfolio, "engine", "legacy")).lower() == "broker"
        if use_broker:
            with self.timer.measure("broker_portfolio"):
                broker_result = run_broker_portfolio(
                    top10_df,
                    trade_days,
                    store=self.ctx.store,
                    logger=self.ctx.logger,
                    run_id=self.ctx.run_id,
                    log_dir=self.output_root / "logs",
                    ctx=self.ctx,
                )
            trade_segments_df = build_actual_trade_segments_from_broker(
                self.ctx,
                fills_df=broker_result.fills_df,
            )
            trade_segments_summary_df = build_actual_trade_segments_summary_from_broker(
                self.ctx,
                prefix="实际交易段",
                fills_df=broker_result.fills_df,
            )
            self.ctx.store.portfolio.trade_segments_df = trade_segments_df
            self.ctx.store.portfolio.trade_segments_summary_df = trade_segments_summary_df
            return PortfolioStageResult(
                merged_df=broker_result.merged_df,
                trade_segments_df=trade_segments_df,
                trade_segments_summary_df=trade_segments_summary_df,
                portfolio_orders_df=broker_result.orders_df,
                portfolio_fills_df=broker_result.fills_df,
            )

        with self.timer.measure("build_trade_segments"):
            trading_dfs = build_trade_segments(
                clear_outputs=self.ctx.cfg.run.clear_outputs,
                signal_df=top10_df,
                trade_days=trade_days,
                trade_func=self.trade_func,
                store=self.ctx.store,
                execution_policy=self.ctx.execution_policy,
                ctx=self.ctx,
            )
        mode = str(getattr(self.ctx.cfg.run, "run_mode", "curve")).strip().lower()
        if mode == "assess":
            return PortfolioStageResult(trading_dfs=trading_dfs)

        with self.timer.measure("merge_net_value"):
            merge_result = merge_net_value_result_from_trading_dfs(
                trading_dfs,
                store=self.ctx.store,
                trade_days=trade_days,
                execution_policy=self.ctx.execution_policy,
                ctx=self.ctx,
            )
        return PortfolioStageResult(
            merged_df=merge_result.merged_df,
            trading_dfs=trading_dfs,
            return_date_with_returns_dict=merge_result.processed_dfs,
            trade_segments_df=merge_result.trade_segments_df,
            trade_segments_summary_df=merge_result.trade_segments_summary_df,
            risk_control_summary_df=merge_result.risk_control_summary_df,
            risk_control_events_df=merge_result.risk_control_events_df,
            cost_summary_df=merge_result.cost_summary_df,
        )


__all__ = ["PortfolioStageRunner"]
