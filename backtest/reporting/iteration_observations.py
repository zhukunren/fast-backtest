"""Post-run holding and cost observations from complete execution tables."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .diagnostic_projection import _build_fill_stats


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
