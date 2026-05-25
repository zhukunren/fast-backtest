from __future__ import annotations

import time
from typing import Any, Callable, Mapping

import pandas as pd

from backtest.results import PortfolioRunResult

from .run_summary_support import (
    build_assess_summary_lines,
    build_curve_summary_lines,
    build_market_state_summary_line,
    build_result_meta_payload,
    build_universe_summary_line,
)
from .runtime import RuntimeContext


class RunSummaryService:
    """Render final console summaries and attach result metadata."""

    def print_final_summary(
        self,
        ctx: RuntimeContext,
        result: object | None,
        *,
        ensure_meta: Callable[[], dict] | None = None,
    ) -> None:
        if result is None:
            raise TypeError("print_final_summary 需要 PortfolioRunResult 或 EngineV2SessionResult。")
        if isinstance(result, PortfolioRunResult):
            self.print_portfolio_run_summary(ctx, result, ensure_meta=ensure_meta)
            return
        if hasattr(result, "run_result"):
            self.print_engine_v2_summary(ctx, result, ensure_meta=ensure_meta)
            return
        raise TypeError("print_final_summary 需要 PortfolioRunResult 或 EngineV2SessionResult。")

    def print_portfolio_run_summary(
        self,
        ctx: RuntimeContext,
        result: PortfolioRunResult | None,
        *,
        ensure_meta: Callable[[], dict] | None = None,
    ) -> None:
        if not isinstance(result, PortfolioRunResult):
            raise TypeError("print_final_summary 需要显式 PortfolioRunResult。")
        run_mode = result.mode

        ctx.warn_collector.emit_summary(ctx.raw_print)
        ctx.raw_print("\n" + "=" * 50)
        ctx.raw_print("全部任务完成")
        ctx.raw_print(f"回测周期: {ctx.cfg.backtest.start_time} ~ {ctx.cfg.backtest.end_time}")
        ctx.raw_print(build_universe_summary_line(ctx.cfg))
        ctx.raw_print(f"总耗时: {time.time() - ctx.start_ts:.2f} 秒")

        if run_mode == "assess":
            self.print_assess_summary(ctx, result.backtest_summary_df_or_none())
            return

        if not result.has_curve_summary_metrics():
            return

        market_state_line = build_market_state_summary_line(result, cfg=ctx.cfg)
        if market_state_line:
            ctx.raw_print(market_state_line)

        diagnostic_path = getattr(ctx, "diagnostic_path", None)
        diagnostic_report = getattr(ctx, "diagnostic_report", None) or {}
        for line in build_curve_summary_lines(
            result=result,
            diagnostic_path=diagnostic_path,
            diagnostic_report=diagnostic_report,
        ):
            ctx.raw_print(line)

        meta = ctx.meta or (ensure_meta() if ensure_meta is not None else {})
        result_payload = build_result_meta_payload(result)
        if result_payload is not None:
            meta["result"] = result_payload
            ctx.meta = meta

    def print_assess_summary(self, ctx: RuntimeContext, summary_df: pd.DataFrame | None) -> None:
        for line in build_assess_summary_lines(summary_df):
            ctx.raw_print(line)

    def print_engine_v2_summary(
        self,
        ctx: RuntimeContext,
        result: object | None,
        *,
        ensure_meta: Callable[[], dict] | None = None,
    ) -> None:
        if result is None:
            raise TypeError("print_final_summary 需要 PortfolioRunResult 或 EngineV2SessionResult。")
        run_result = getattr(result, "run_result", None)
        if run_result is None:
            raise TypeError("print_final_summary received unsupported result object.")

        diagnostics = getattr(run_result, "diagnostics", {}) or {}
        assess = diagnostics.get("assess") if isinstance(diagnostics, Mapping) else None
        assess = assess if isinstance(assess, Mapping) else {}
        final_net_value = getattr(result, "final_net_value", None)
        max_drawdown = getattr(result, "max_drawdown", None)

        ctx.warn_collector.emit_summary(ctx.raw_print)
        ctx.raw_print("\n" + "=" * 50)
        ctx.raw_print("全部任务完成")
        ctx.raw_print("引擎: V2")
        ctx.raw_print(f"回测周期: {ctx.cfg.backtest.start_time} ~ {ctx.cfg.backtest.end_time}")
        ctx.raw_print(build_universe_summary_line(ctx.cfg))
        ctx.raw_print(f"总耗时: {time.time() - ctx.start_ts:.2f} 秒")
        ctx.raw_print(f"V2 run_id: {getattr(run_result, 'run_id', '')}")
        if final_net_value is not None:
            ctx.raw_print(f"累计收益率: {(float(final_net_value) - 1.0) * 100:.2f}%")
        if max_drawdown is not None:
            ctx.raw_print(f"最大回撤: {float(max_drawdown) * 100:.2f}%")
        if "end_equity" in assess:
            ctx.raw_print(f"期末权益: {float(assess['end_equity']):.2f}")
        ctx.raw_print(f"信号意图数: {len(tuple(getattr(run_result, 'intents', ()) or ()))}")
        ctx.raw_print(f"订单数: {len(tuple(getattr(run_result, 'orders', ()) or ()))}")
        ctx.raw_print(f"成交数: {len(tuple(getattr(run_result, 'fills', ()) or ()))}")
        ctx.raw_print(f"拒单数: {len(tuple(getattr(run_result, 'rejections', ()) or ()))}")

        meta = ctx.meta or (ensure_meta() if ensure_meta is not None else {})
        result_payload = _build_engine_v2_result_meta_payload(result)
        if result_payload is not None:
            meta["result"] = result_payload
            ctx.meta = meta


def _build_engine_v2_result_meta_payload(result: object) -> dict[str, Any] | None:
    run_result = getattr(result, "run_result", None)
    if run_result is None:
        return None
    final_net_value = getattr(result, "final_net_value", None)
    max_drawdown = getattr(result, "max_drawdown", None)
    payload: dict[str, Any] = {
        "engine": "v2",
        "run_id": str(getattr(run_result, "run_id", "") or ""),
        "intent_count": len(tuple(getattr(run_result, "intents", ()) or ())),
        "order_count": len(tuple(getattr(run_result, "orders", ()) or ())),
        "fill_count": len(tuple(getattr(run_result, "fills", ()) or ())),
        "rejection_count": len(tuple(getattr(run_result, "rejections", ()) or ())),
    }
    if final_net_value is not None:
        payload["final_net_value"] = float(final_net_value)
        payload["cum_return"] = float(final_net_value) - 1.0
    if max_drawdown is not None:
        payload["max_drawdown"] = float(max_drawdown)
    duration_sec = getattr(result, "duration_sec", None)
    if duration_sec is not None:
        payload["duration_sec"] = float(duration_sec)
    return payload
