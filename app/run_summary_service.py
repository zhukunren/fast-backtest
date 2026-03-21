from __future__ import annotations

import time
from typing import Callable

import pandas as pd

from backtest.run_result import PortfolioRunResult, build_portfolio_run_result

from .runtime import RuntimeContext


class RunSummaryService:
    """Render final console summaries and attach result metadata."""

    def print_final_summary(
        self,
        ctx: RuntimeContext,
        result_or_data: PortfolioRunResult | pd.DataFrame | None,
        *,
        ensure_meta: Callable[[], dict] | None = None,
    ) -> None:
        run_mode = getattr(ctx.cfg.run, "run_mode", "curve")
        if isinstance(result_or_data, PortfolioRunResult):
            result = result_or_data
        else:
            result = build_portfolio_run_result(
                mode=run_mode,
                data=result_or_data,
                store=getattr(ctx, "store", None),
            )

        ctx.warn_collector.emit_summary(ctx.raw_print)
        ctx.raw_print("\n" + "=" * 50)
        ctx.raw_print("全部任务完成")
        ctx.raw_print(f"回测周期: {ctx.cfg.backtest.start_time} ~ {ctx.cfg.backtest.end_time}")
        ctx.raw_print("回测范围: 创业板、科创板")
        ctx.raw_print(f"总耗时: {time.time() - ctx.start_ts:.2f} 秒")

        if run_mode == "assess":
            self.print_assess_summary(ctx, result.data)
            return

        merged_df = result.data
        if merged_df is None or merged_df.empty or result.final_net_value is None or result.max_drawdown is None:
            return

        if result.signal_stock_count > 0:
            ctx.raw_print(f"出现买入信号的股票数量: {result.signal_stock_count}")
        ctx.raw_print(f"累计收益率: {(result.final_net_value - 1) * 100:.2f}%")
        ctx.raw_print(f"最大回撤: {result.max_drawdown * 100:.2f}%")
        if result.actual_segment_trade_count > 0:
            ctx.raw_print(f"实际交易段交易笔数: {result.actual_segment_trade_count}")
            ctx.raw_print(f"实际交易段平均每笔收益率: {result.actual_segment_avg_trade_return * 100:.2f}%")
            ctx.raw_print(f"实际交易段胜率: {result.actual_segment_win_rate * 100:.2f}%")
        diagnostic_path = getattr(ctx, "diagnostic_path", None)
        diagnostic_report = getattr(ctx, "diagnostic_report", None) or {}
        if diagnostic_path is not None:
            ctx.raw_print(f"诊断文件: {diagnostic_path}")
            issue_count = int(len(diagnostic_report.get("issues") or []))
            ctx.raw_print(f"诊断问题数: {issue_count}")
            for line in list(diagnostic_report.get("feedback_lines") or [])[:3]:
                ctx.raw_print(f"诊断提示: {line}")

        meta = ctx.meta or (ensure_meta() if ensure_meta is not None else {})
        meta["result"] = {
            "final_net_value": float(result.final_net_value),
            "cum_return": float(result.final_net_value - 1),
            "max_drawdown": float(result.max_drawdown),
            "signal_stock_count": int(result.signal_stock_count),
            "actual_segment_trade_count": int(result.actual_segment_trade_count),
            "actual_segment_avg_trade_return": float(result.actual_segment_avg_trade_return),
            "actual_segment_win_rate": float(result.actual_segment_win_rate),
        }
        ctx.meta = meta

    def print_assess_summary(self, ctx: RuntimeContext, summary_df: pd.DataFrame | None) -> None:
        if summary_df is None or summary_df.empty:
            return

        def _sum_col(name: str) -> float:
            if name not in summary_df.columns:
                return 0.0
            return float(pd.to_numeric(summary_df[name], errors="coerce").fillna(0).sum())

        def _avg_by_count(avg_col: str, cnt_col: str) -> float | None:
            if avg_col not in summary_df.columns or cnt_col not in summary_df.columns:
                return None
            avg_ser = pd.to_numeric(summary_df[avg_col], errors="coerce").fillna(0.0)
            cnt_ser = pd.to_numeric(summary_df[cnt_col], errors="coerce").fillna(0.0)
            denom = float(cnt_ser.sum())
            if denom <= 0:
                return 0.0
            return float((avg_ser * cnt_ser).sum() / denom)

        stock_count = int(_sum_col("评估股票数")) if "评估股票数" in summary_df.columns else len(summary_df)
        trade_cnt = _sum_col("交易笔数")
        pos_cnt = _sum_col("收益率为正的交易笔数")
        trade_mul = _sum_col("单笔平均收益率*交易笔数")
        unweighted_avg = _avg_by_count("未加权平均每笔收益率", "未加权交易笔数")
        stock_equal_avg = _avg_by_count("按股票等权平均单笔收益率", "评估股票数")

        avg_rate = trade_mul / trade_cnt if trade_cnt else 0.0
        win_rate = pos_cnt / trade_cnt if trade_cnt else 0.0

        ctx.raw_print(f"评估股票数: {stock_count}")
        ctx.raw_print(f"总交易笔数: {int(trade_cnt)}")
        ctx.raw_print(f"平均单笔收益率: {avg_rate * 100:.2f}%")
        if unweighted_avg is not None:
            ctx.raw_print(f"未加权平均单笔收益率: {unweighted_avg * 100:.2f}%")
        if stock_equal_avg is not None:
            ctx.raw_print(f"按股票等权平均单笔收益率: {stock_equal_avg * 100:.2f}%")
        ctx.raw_print(f"胜率: {win_rate * 100:.2f}%")
        topn_trade_cnt = _sum_col("TopN后交易段交易笔数")
        if topn_trade_cnt > 0:
            topn_avg = _sum_col("TopN后交易段平均每笔收益率")
            topn_win_rate = _sum_col("TopN后交易段胜率")
            ctx.raw_print(f"TopN后交易段交易笔数: {int(topn_trade_cnt)}")
            ctx.raw_print(f"TopN后交易段平均每笔收益率: {topn_avg * 100:.2f}%")
            ctx.raw_print(f"TopN后交易段胜率: {topn_win_rate * 100:.2f}%")
