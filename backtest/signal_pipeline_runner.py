from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core.logging_utils import log_warn
from core.strategy_protocol import TradeFunction
from core.timing import StageTimer

from .allocation.trade_extraction import build_all_trade_segments
from .context import BacktestContext
from .engine import backtest_all_stocks
from .signal.processor import run_signal_pipeline
from .trade_calendar import normalize_trade_days_index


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


def get_topn_trade_segments_summary_df(store) -> pd.DataFrame | None:
    signals = getattr(store, "signals", None)
    df = getattr(signals, "topn_trade_segments_summary_df", None)
    return df if isinstance(df, pd.DataFrame) else None


def clear_topn_trade_segments_summary(store) -> None:
    signals = getattr(store, "signals", None)
    if signals is None:
        return
    signals.topn_trade_segments_df = pd.DataFrame()
    signals.topn_trade_segments_summary_df = pd.DataFrame()


@dataclass(frozen=True, slots=True)
class SignalPipelineResult:
    stock_results: list[object]
    topn_df: pd.DataFrame | None
    trade_days: pd.DatetimeIndex | None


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
            results = backtest_all_stocks(
                self.start_time,
                self.end_time,
                self.trade_func,
                store=self.ctx.store,
                execution_policy=self.ctx.execution_policy,
                compute_metrics_override=compute_metrics_override,
                ctx=self.ctx,
            )

        allowed_stock_codes = None
        signal_data_dict = getattr(getattr(self.ctx.store, "signals", None), "signal_data_dict", None)
        if self.ctx.fast_pipeline and isinstance(signal_data_dict, dict):
            if not signal_data_dict:
                log_warn(no_signal_warn, self.logger)
                if log_empty_info and self.logger is not None:
                    self.logger.info("no_signal run_id=%s", self.ctx.run_id)
                return SignalPipelineResult(stock_results=results, topn_df=None, trade_days=None)
        else:
            signal_codes = _extract_signal_codes(results)
            if not signal_codes:
                log_warn(no_signal_warn, self.logger)
                if log_empty_info and self.logger is not None:
                    self.logger.info("no_signal run_id=%s", self.ctx.run_id)
                return SignalPipelineResult(stock_results=results, topn_df=None, trade_days=None)
            allowed_stock_codes = set(signal_codes)

        with self.timer.measure("run_signal_pipeline"):
            topn_df, trade_days = run_signal_pipeline(
                return_data=True,
                start_time=self.start_time,
                end_time=self.end_time,
                trade_func=self.trade_func,
                allowed_stock_codes=allowed_stock_codes,
                store=self.ctx.store,
                ctx=self.ctx,
                logger=self.logger,
            )
        if topn_df is None or topn_df.empty:
            log_warn(topn_empty_warn, self.logger)
            if log_empty_info and self.logger is not None:
                self.logger.info("top10_empty run_id=%s", self.ctx.run_id)
            return SignalPipelineResult(stock_results=results, topn_df=None, trade_days=None)

        trade_days_idx = normalize_trade_days_index(trade_days, name="trade_days")
        if build_topn_trade_segments:
            with self.timer.measure("build_topn_trade_segments"):
                build_all_trade_segments(
                    topn_df,
                    trade_func=self.trade_func,
                    store=self.ctx.store,
                    execution_policy=self.ctx.execution_policy,
                    ctx=self.ctx,
                    trade_days=trade_days_idx,
                )
        return SignalPipelineResult(
            stock_results=results,
            topn_df=topn_df,
            trade_days=trade_days_idx,
        )


__all__ = [
    "SignalPipelineResult",
    "SignalPipelineRunner",
    "clear_topn_trade_segments_summary",
    "get_topn_trade_segments_summary_df",
]
