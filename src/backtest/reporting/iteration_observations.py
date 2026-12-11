"""Post-run holding and cost observations from complete execution tables."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from backtest.result import (
    AssessPayload,
    CurvePayload,
    LedgerExecutionArtifacts,
    RebalanceExecutionArtifacts,
    SinglePayload,
    VectorizedExecutionArtifacts,
)

from .diagnostic_projection import (
    _build_fill_concentration,
    _build_fill_stats,
    _build_slot_concentration,
    _build_trade_concentration,
    _build_trade_diagnostics,
)


def _trade_spans(trades_df: pd.DataFrame, merged_df: pd.DataFrame | None) -> pd.Series:
    for column in ("hold_days", "持仓日"):
        if column in trades_df:
            return pd.to_numeric(trades_df[column], errors="coerce")
    if (
        {"买入日", "卖出日"}.issubset(trades_df.columns)
        and isinstance(merged_df, pd.DataFrame)
        and "trade_date" in merged_df
    ):
        dates = pd.DatetimeIndex(
            pd.to_datetime(merged_df["trade_date"], errors="coerce").dropna().unique()
        ).sort_values()
        entry = dates.get_indexer(pd.DatetimeIndex(pd.to_datetime(trades_df["买入日"], errors="coerce")))
        exit_ = dates.get_indexer(pd.DatetimeIndex(pd.to_datetime(trades_df["卖出日"], errors="coerce")))
        return pd.Series(exit_ - entry).where((entry >= 0) & (exit_ >= entry))
    return pd.Series(dtype="float64")


def _holding_observations(trades_df: pd.DataFrame | None, merged_df: pd.DataFrame | None) -> dict[str, Any]:
    holding: dict[str, Any] = {}
    if isinstance(trades_df, pd.DataFrame):
        holding["trade_segment_count"] = len(trades_df)
        spans = _trade_spans(trades_df, merged_df)
        spans = spans.loc[np.isfinite(spans) & (spans >= 0)]
        if not spans.empty:
            holding.update(
                span_sample_count=len(spans),
                mean_span_sessions=float(spans.mean()),
                median_span_sessions=float(spans.median()),
                p90_span_sessions=float(spans.quantile(0.9)),
            )
        reason_column = next((name for name in ("sell_reason", "卖出原因") if name in trades_df), None)
        if reason_column is not None and not trades_df.empty:
            reasons = trades_df[reason_column].dropna().astype(str).str.strip()
            reasons = reasons.loc[reasons.ne("")]
            if not reasons.empty:
                holding.update(
                    exit_reason_sample_count=len(reasons),
                    signal_exit_count=int(reasons.eq("signal").sum()),
                    stop_loss_exit_count=int(reasons.eq("stop_loss").sum()),
                    other_exit_count=int((~reasons.isin(["signal", "stop_loss"])).sum()),
                )
    return holding


def _cost_observations(fills_df: pd.DataFrame | None, cost_summary_df: pd.DataFrame | None) -> dict[str, Any]:
    cost: dict[str, Any] = {}
    if isinstance(fills_df, pd.DataFrame) and not fills_df.empty:
        for target, column in (
            ("commission", "commission"),
            ("stamp_tax", "stamp_tax"),
            ("slippage_cost", "slippage_cost"),
            ("fee_cost", "total_cost"),
        ):
            if column in fills_df:
                values = pd.to_numeric(fills_df[column], errors="coerce")
                if bool(values.notna().all()) and bool(np.isfinite(values).all()):
                    cost[target] = float(values.sum())
        if "fee_cost" in cost and "slippage_cost" in cost:
            cost["total_cost"] = cost["fee_cost"] + cost["slippage_cost"]
    if isinstance(cost_summary_df, pd.DataFrame) and not cost_summary_df.empty:
        cost["summary_portfolio_count"] = len(cost_summary_df)
        if "cost_drag_pct" in cost_summary_df:
            values = pd.to_numeric(cost_summary_df["cost_drag_pct"], errors="coerce")
            if bool(values.notna().all()) and bool(np.isfinite(values).all()):
                cost["min_reported_cost_drag_pct"] = float(values.min())
                cost["max_reported_cost_drag_pct"] = float(values.max())
    return cost


def _build_iteration_observations(
    trades_df: pd.DataFrame | None,
    fills_df: pd.DataFrame | None,
    cost_summary_df: pd.DataFrame | None,
    merged_df: pd.DataFrame | None,
) -> dict[str, Any]:
    """Read complete execution tables; never infer totals from truncated report heads."""
    selection: dict[str, Any] = {}
    if isinstance(fills_df, pd.DataFrame):
        selection["fill_count"] = len(fills_df)
        if "stock_code" in fills_df:
            codes = fills_df["stock_code"]
            if bool(codes.notna().all()) and bool(codes.astype(str).str.strip().ne("").all()):
                selection["traded_stock_count"] = _build_fill_stats(fills_df)["traded_stock_count"]
    return {
        "selection": selection,
        "holding": _holding_observations(trades_df, merged_df),
        "cost": _cost_observations(fills_df, cost_summary_df),
    }


def build_result_observations(payload: CurvePayload | AssessPayload | SinglePayload) -> dict[str, Any]:
    """Observe actual result tables independently of report configuration or I/O."""
    execution = payload.execution if isinstance(payload, (CurvePayload, AssessPayload)) else None
    merged_df = payload.equity_curve if isinstance(payload, CurvePayload) else None
    trades_df = None
    fills_df = None
    cost_summary_df = None
    processed_dfs = None
    if isinstance(payload, SinglePayload):
        merged_df, trades_df = payload.frame, payload.trades_df
    if isinstance(execution, (VectorizedExecutionArtifacts, LedgerExecutionArtifacts, RebalanceExecutionArtifacts)):
        if merged_df is None:
            merged_df = execution.equity_curve
    if isinstance(execution, (VectorizedExecutionArtifacts, LedgerExecutionArtifacts)):
        trades_df = execution.trade_segments_df
        cost_summary_df = execution.cost_summary_df
        processed_dfs = execution.processed_frames
    if isinstance(execution, LedgerExecutionArtifacts):
        frames = [frame for frame in (execution.fills_df, execution.risk_fills_df) if not frame.empty]
        fills_df = (
            pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0] if frames else execution.fills_df
        )
    elif isinstance(execution, RebalanceExecutionArtifacts):
        fills_df = execution.fills_df
    observations = _build_iteration_observations(trades_df, fills_df, cost_summary_df, merged_df)
    observations["concentration"] = {
        **_build_slot_concentration(processed_dfs, merged_df=merged_df),
        **_build_trade_concentration(trades_df),
        **_build_fill_concentration(fills_df),
    }
    observations["trade_diagnostics"] = _build_trade_diagnostics(trades_df, fills_df)
    return observations
