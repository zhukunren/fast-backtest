"""
Structured backtest diagnostics for AI iteration and research analysis.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd

from backtest.decisions import SignalDecisionArtifacts
from backtest.result import ExecutionArtifacts, LedgerExecutionArtifacts, VectorizedExecutionArtifacts
from core.invariants import ensure_trade_date_normalized

from .capacity import build_capacity_diagnostics
from .diagnostic_projection import (
    _build_fill_concentration,
    _build_multi_start_summary,
    _build_slot_concentration,
    _build_trade_concentration,
    _build_trade_diagnostics,
    _head_records,
    _metrics_from_equity,
    _normalize_dates,
    _safe_float,
    _summary_row,
)
from .iteration_observations import _build_iteration_observations


def _build_issues(report: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    issues: list[dict[str, Any]] = []
    feedback: list[str] = []

    trade_diag = report.get("trade_diagnostics") or {}
    trade_count = _safe_float(trade_diag.get("trade_count"), 0.0)
    avg_trade_return = _safe_float(trade_diag.get("avg_trade_return"), 0.0)
    stock_equal_avg = _safe_float(trade_diag.get("stock_equal_avg_trade_return"), 0.0)
    if trade_count < 5:
        issues.append({"issue_type": "too_few_trades", "severity": 0.9, "evidence": {"trade_count": trade_count}})
        feedback.append(f"交易笔数过少: trade_count={trade_count:.0f}，需提高信号覆盖或降低过滤强度。")
    if trade_count > 0 and avg_trade_return <= 0:
        issues.append(
            {
                "issue_type": "non_positive_avg_trade_return",
                "severity": 0.8,
                "evidence": {"avg_trade_return": avg_trade_return},
            }
        )
        feedback.append(f"平均每笔收益非正: avg_trade_return={avg_trade_return:.4f}，需改善入场/出场质量。")
    if trade_count > 0 and stock_equal_avg <= 0:
        issues.append(
            {
                "issue_type": "stock_level_contribution_weak",
                "severity": 0.6,
                "evidence": {"stock_equal_avg_trade_return": stock_equal_avg},
            }
        )
        feedback.append(
            f"按股票等权平均单笔收益非正: stock_equal_avg_trade_return={stock_equal_avg:.4f}，可能依赖少数个股。"
        )

    conc = report.get("concentration") or {}
    top1_slot = _safe_float(conc.get("top1_slot_profit_share"), 0.0)
    trade_hhi = _safe_float(conc.get("trade_return_hhi"), 0.0)
    if top1_slot >= 0.8:
        issues.append(
            {
                "issue_type": "slot_profit_concentration_high",
                "severity": 0.9,
                "evidence": {"top1_slot_profit_share": top1_slot},
            }
        )
        feedback.append(f"收益过度集中于单一槽位: top1_slot_profit_share={top1_slot:.2%}。")
    if trade_hhi >= 0.2:
        issues.append(
            {
                "issue_type": "trade_profit_concentration_high",
                "severity": 0.7,
                "evidence": {"trade_return_hhi": trade_hhi},
            }
        )
        feedback.append(f"交易收益集中度偏高: trade_return_hhi={trade_hhi:.4f}。")

    multi = report.get("multi_start") or {}
    if multi:
        worst_cum_return = _safe_float(multi.get("worst_cum_return"), 0.0)
        robust_score = _safe_float(multi.get("robust_score"), 0.0)
        oos_gap = _safe_float(multi.get("oos_gap"), 0.0)
        if worst_cum_return < 0:
            issues.append(
                {
                    "issue_type": "worst_start_negative",
                    "severity": 0.8,
                    "evidence": {"worst_cum_return": worst_cum_return},
                }
            )
            feedback.append(f"多起始点最差窗口为负收益: worst_cum_return={worst_cum_return:.2%}。")
        if robust_score <= 0:
            issues.append(
                {
                    "issue_type": "multi_start_unstable",
                    "severity": 0.8,
                    "evidence": {"robust_score": robust_score, "oos_gap": oos_gap},
                }
            )
            feedback.append(f"多起始点稳健性较差: robust_score={robust_score:.4f}, oos_gap={oos_gap:.4f}。")

    capacity = report.get("capacity") or {}
    if capacity:
        p95_participation = _safe_float(capacity.get("p95_participation_rate"), 0.0)
        unknown_liquidity = _safe_float(capacity.get("unknown_liquidity_fill_count"), 0.0)
        if p95_participation > 0.05:
            issues.append(
                {
                    "issue_type": "capacity_participation_high",
                    "severity": 0.8,
                    "evidence": {"p95_participation_rate": p95_participation},
                }
            )
            feedback.append(f"成交参与率偏高: p95_participation_rate={p95_participation:.2%}，需做容量/冲击成本复核。")
        if unknown_liquidity > 0:
            issues.append(
                {
                    "issue_type": "capacity_liquidity_unknown",
                    "severity": 0.5,
                    "evidence": {"unknown_liquidity_fill_count": unknown_liquidity},
                }
            )
            feedback.append(f"存在无法匹配成交量的成交记录: unknown_liquidity_fill_count={unknown_liquidity:.0f}。")

    return issues, feedback


def _extract_trade_dates(merged_df: pd.DataFrame | None) -> pd.DatetimeIndex | None:
    if not isinstance(merged_df, pd.DataFrame) or merged_df.empty or "trade_date" not in merged_df.columns:
        return None
    return pd.DatetimeIndex(ensure_trade_date_normalized(merged_df, col="trade_date")["trade_date"])


def _build_report_core(
    *,
    merged_df: pd.DataFrame,
    execution: ExecutionArtifacts | None,
    decision_artifacts: SignalDecisionArtifacts | None,
    start_time: str,
    end_time: str,
) -> dict[str, Any]:
    merged_df = _normalize_dates(merged_df, column="trade_date") if isinstance(merged_df, pd.DataFrame) else merged_df
    trades_df = None
    fills_df = None
    daily_state_df = None
    processed_dfs = None
    trade_summary_df = None
    risk_summary_df = None
    risk_events_df = None
    cost_summary_df = None
    if isinstance(execution, VectorizedExecutionArtifacts):
        trades_df = execution.trade_segments_df
        processed_dfs = execution.processed_frames
        trade_summary_df = execution.trade_segments_summary_df
        risk_summary_df = execution.risk_control_summary_df
        risk_events_df = execution.risk_control_events_df
        cost_summary_df = execution.cost_summary_df
    elif isinstance(execution, LedgerExecutionArtifacts):
        trades_df = execution.trade_segments_df
        processed_dfs = execution.processed_frames
        trade_summary_df = execution.trade_segments_summary_df
        risk_summary_df = execution.risk_control_summary_df
        risk_events_df = execution.risk_control_events_df
        cost_summary_df = execution.cost_summary_df
        daily_state_df = execution.daily_state_df
        fill_frames = [frame for frame in (execution.fills_df, execution.risk_fills_df) if not frame.empty]
        if fill_frames:
            fills_df = pd.concat(fill_frames, ignore_index=True) if len(fill_frames) > 1 else fill_frames[0]
    signal_artifacts = (
        decision_artifacts if isinstance(decision_artifacts, SignalDecisionArtifacts) else SignalDecisionArtifacts()
    )
    topn_summary_df = (
        signal_artifacts.topn_segments.topn_trade_segments_summary_df
        if signal_artifacts.topn_segments is not None
        else None
    )
    return {
        "window": {
            "start_time": str(start_time),
            "end_time": str(end_time),
            "num_days": int(len(merged_df)) if isinstance(merged_df, pd.DataFrame) else 0,
        },
        "metrics": _metrics_from_equity(merged_df),
        "trade_diagnostics": _build_trade_diagnostics(trades_df, fills_df),
        "iteration_observations": _build_iteration_observations(trades_df, fills_df, cost_summary_df, merged_df),
        "concentration": {
            **_build_slot_concentration(processed_dfs, merged_df=merged_df),
            **_build_trade_concentration(trades_df),
            **_build_fill_concentration(fills_df),
        },
        "actual_trade_segments_summary": _summary_row(trade_summary_df),
        "topn_trade_segments_summary": _summary_row(topn_summary_df),
        "signal_daily_summary_head": _head_records(signal_artifacts.daily_summary_df),
        "risk_control_summary_head": _head_records(risk_summary_df),
        "risk_control_events_head": _head_records(risk_events_df),
        "cost_summary_head": _head_records(cost_summary_df),
        "capacity": build_capacity_diagnostics(fills_df=fills_df, processed_dfs=processed_dfs),
        "trade_segments_head": _head_records(trades_df),
        "portfolio_fills_head": _head_records(fills_df),
        "portfolio_daily_state_head": _head_records(daily_state_df),
        "multi_start": None,
    }


def build_backtest_single_run_report(
    *,
    merged_df: pd.DataFrame,
    execution: ExecutionArtifacts | None,
    decision_artifacts: SignalDecisionArtifacts | None,
    start_time: str,
    end_time: str,
) -> dict[str, Any]:
    report = _build_report_core(
        merged_df=merged_df,
        execution=execution,
        decision_artifacts=decision_artifacts,
        start_time=start_time,
        end_time=end_time,
    )
    issues, feedback = _build_issues(report)
    report["issues"] = issues
    report["feedback_lines"] = feedback
    return report


def build_backtest_multi_start_summary(
    *,
    merged_df: pd.DataFrame,
    multi_start_runner: Callable[[str, str], dict[str, float]] | None = None,
    multi_start_enabled: bool = False,
    multi_start_step_days: int = 20,
    multi_start_window_days: int = 250,
    multi_start_max_starts: int = 8,
    robust_lambda: float = 0.5,
    robust_gamma: float = 1.0,
) -> dict[str, Any] | None:
    trade_dates = _extract_trade_dates(
        _normalize_dates(merged_df, column="trade_date") if isinstance(merged_df, pd.DataFrame) else merged_df
    )
    if trade_dates is None:
        return None
    return _build_multi_start_summary(
        trade_dates,
        runner=multi_start_runner,
        enabled=bool(multi_start_enabled),
        step_days=int(max(1, multi_start_step_days)),
        window_days=int(max(2, multi_start_window_days)),
        max_starts=int(max(1, multi_start_max_starts)),
        robust_lambda=float(robust_lambda),
        robust_gamma=float(robust_gamma),
    )


def attach_multi_start_to_diagnostic_report(
    report: dict[str, Any], *, multi_start_summary: dict[str, Any] | None
) -> dict[str, Any]:
    out = dict(report)
    out["multi_start"] = multi_start_summary
    issues, feedback = _build_issues(out)
    out["issues"] = issues
    out["feedback_lines"] = feedback
    return out


def build_backtest_diagnostic_report(
    *,
    merged_df: pd.DataFrame,
    execution: ExecutionArtifacts | None,
    decision_artifacts: SignalDecisionArtifacts | None,
    start_time: str,
    end_time: str,
    multi_start_runner: Callable[[str, str], dict[str, float]] | None = None,
    multi_start_enabled: bool = False,
    multi_start_step_days: int = 20,
    multi_start_window_days: int = 250,
    multi_start_max_starts: int = 8,
    robust_lambda: float = 0.5,
    robust_gamma: float = 1.0,
) -> dict[str, Any]:
    report = build_backtest_single_run_report(
        merged_df=merged_df,
        execution=execution,
        decision_artifacts=decision_artifacts,
        start_time=start_time,
        end_time=end_time,
    )
    multi_start_summary = build_backtest_multi_start_summary(
        merged_df=merged_df,
        multi_start_runner=multi_start_runner,
        multi_start_enabled=multi_start_enabled,
        multi_start_step_days=multi_start_step_days,
        multi_start_window_days=multi_start_window_days,
        multi_start_max_starts=multi_start_max_starts,
        robust_lambda=robust_lambda,
        robust_gamma=robust_gamma,
    )
    if multi_start_summary is None:
        return report
    return attach_multi_start_to_diagnostic_report(report, multi_start_summary=multi_start_summary)


__all__ = [
    "attach_multi_start_to_diagnostic_report",
    "build_backtest_diagnostic_report",
    "build_backtest_multi_start_summary",
    "build_backtest_single_run_report",
]
