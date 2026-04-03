from __future__ import annotations

from typing import Any

from backtest.diagnostics import build_backtest_single_run_report
from backtest.results import PortfolioRunResult

from ..runtime import RuntimeContext


def build_single_run_diagnostic_report(
    *,
    ctx: RuntimeContext,
    result: PortfolioRunResult | None,
) -> dict[str, Any] | None:
    if not isinstance(result, PortfolioRunResult):
        return None
    merged_df = result.merged_df_or_none()
    if merged_df is None or merged_df.empty or "sum_net_value" not in merged_df.columns:
        return None
    return build_backtest_single_run_report(
        merged_df=merged_df,
        artifacts=result.artifacts_or_none(),
        start_time=ctx.cfg.backtest.start_time,
        end_time=ctx.cfg.backtest.end_time,
    )


class SingleRunDiagnosticsService:
    """只读取本次回测显式结果，生成单次回测诊断。"""

    def build_report(
        self,
        *,
        ctx: RuntimeContext,
        result: PortfolioRunResult | None,
    ) -> dict[str, Any] | None:
        return build_single_run_diagnostic_report(ctx=ctx, result=result)


__all__ = [
    "SingleRunDiagnosticsService",
    "build_single_run_diagnostic_report",
]
