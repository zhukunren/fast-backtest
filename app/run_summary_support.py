from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from backtest.results import PortfolioRunResult


@dataclass(frozen=True, slots=True)
class AssessSummaryMetrics:
    stock_count: int
    trade_count: int
    avg_rate: float
    win_rate: float
    unweighted_avg: float | None
    stock_equal_avg: float | None
    topn_trade_count: int
    topn_avg: float
    topn_win_rate: float


def _sum_numeric_column(summary_df: pd.DataFrame, name: str) -> float:
    if name not in summary_df.columns:
        return 0.0
    return float(pd.to_numeric(summary_df[name], errors="coerce").fillna(0).sum())


def _weighted_average(summary_df: pd.DataFrame, avg_col: str, count_col: str) -> float | None:
    if avg_col not in summary_df.columns or count_col not in summary_df.columns:
        return None
    avg_series = pd.to_numeric(summary_df[avg_col], errors="coerce").fillna(0.0)
    count_series = pd.to_numeric(summary_df[count_col], errors="coerce").fillna(0.0)
    denom = float(count_series.sum())
    if denom <= 0:
        return 0.0
    return float((avg_series * count_series).sum() / denom)


def build_assess_summary_metrics(summary_df: pd.DataFrame | None) -> AssessSummaryMetrics | None:
    if summary_df is None or summary_df.empty:
        return None

    stock_count = int(_sum_numeric_column(summary_df, "评估股票数")) if "评估股票数" in summary_df.columns else len(summary_df)
    trade_count = _sum_numeric_column(summary_df, "交易笔数")
    positive_trade_count = _sum_numeric_column(summary_df, "收益率为正的交易笔数")
    trade_mul = _sum_numeric_column(summary_df, "单笔平均收益率*交易笔数")
    topn_trade_count = _sum_numeric_column(summary_df, "TopN后交易段交易笔数")

    avg_rate = trade_mul / trade_count if trade_count else 0.0
    win_rate = positive_trade_count / trade_count if trade_count else 0.0

    return AssessSummaryMetrics(
        stock_count=stock_count,
        trade_count=int(trade_count),
        avg_rate=avg_rate,
        win_rate=win_rate,
        unweighted_avg=_weighted_average(summary_df, "未加权平均每笔收益率", "未加权交易笔数"),
        stock_equal_avg=_weighted_average(summary_df, "按股票等权平均单笔收益率", "评估股票数"),
        topn_trade_count=int(topn_trade_count),
        topn_avg=_sum_numeric_column(summary_df, "TopN后交易段平均每笔收益率"),
        topn_win_rate=_sum_numeric_column(summary_df, "TopN后交易段胜率"),
    )


def build_assess_summary_lines(summary_df: pd.DataFrame | None) -> list[str]:
    metrics = build_assess_summary_metrics(summary_df)
    if metrics is None:
        return []

    lines = [
        f"评估股票数: {metrics.stock_count}",
        f"总交易笔数: {metrics.trade_count}",
        f"平均单笔收益率: {metrics.avg_rate * 100:.2f}%",
    ]
    if metrics.unweighted_avg is not None:
        lines.append(f"未加权平均单笔收益率: {metrics.unweighted_avg * 100:.2f}%")
    if metrics.stock_equal_avg is not None:
        lines.append(f"按股票等权平均单笔收益率: {metrics.stock_equal_avg * 100:.2f}%")
    lines.append(f"胜率: {metrics.win_rate * 100:.2f}%")
    if metrics.topn_trade_count > 0:
        lines.extend(
            [
                f"TopN后交易段交易笔数: {metrics.topn_trade_count}",
                f"TopN后交易段平均每笔收益率: {metrics.topn_avg * 100:.2f}%",
                f"TopN后交易段胜率: {metrics.topn_win_rate * 100:.2f}%",
            ]
        )
    return lines


def build_curve_summary_lines(
    *,
    result: PortfolioRunResult,
    diagnostic_path,
    diagnostic_report: dict[str, Any] | None,
) -> list[str]:
    merged_df = result.merged_df_or_none()
    if merged_df is None or merged_df.empty or result.final_net_value is None or result.max_drawdown is None:
        return []

    lines: list[str] = []
    if result.signal_stock_count > 0:
        lines.append(f"出现买入信号的股票数量: {result.signal_stock_count}")
    lines.extend(
        [
            f"累计收益率: {(result.final_net_value - 1) * 100:.2f}%",
            f"最大回撤: {result.max_drawdown * 100:.2f}%",
        ]
    )
    if result.actual_segment_trade_count > 0:
        lines.extend(
            [
                f"实际交易段交易笔数: {result.actual_segment_trade_count}",
                f"实际交易段平均每笔收益率: {result.actual_segment_avg_trade_return * 100:.2f}%",
                f"实际交易段胜率: {result.actual_segment_win_rate * 100:.2f}%",
            ]
        )

    report = diagnostic_report or {}
    if diagnostic_path is not None:
        lines.append(f"诊断文件: {diagnostic_path}")
        issue_count = int(len(report.get("issues") or []))
        lines.append(f"诊断问题数: {issue_count}")
        for line in list(report.get("feedback_lines") or [])[:3]:
            lines.append(f"诊断提示: {line}")
    return lines


def build_result_meta_payload(result: PortfolioRunResult) -> dict[str, Any] | None:
    if result.final_net_value is None or result.max_drawdown is None:
        return None
    return {
        "final_net_value": float(result.final_net_value),
        "cum_return": float(result.final_net_value - 1),
        "max_drawdown": float(result.max_drawdown),
        "signal_stock_count": int(result.signal_stock_count),
        "actual_segment_trade_count": int(result.actual_segment_trade_count),
        "actual_segment_avg_trade_return": float(result.actual_segment_avg_trade_return),
        "actual_segment_win_rate": float(result.actual_segment_win_rate),
    }


__all__ = [
    "AssessSummaryMetrics",
    "build_assess_summary_lines",
    "build_assess_summary_metrics",
    "build_curve_summary_lines",
    "build_result_meta_payload",
]
