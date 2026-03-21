"""
Structured run artifacts passed across runtime, diagnostics, and exporters.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .portfolio_stage import PortfolioStageResult


@dataclass(frozen=True, slots=True)
class PortfolioArtifacts:
    merged_df: pd.DataFrame | None = None
    signal_daily_summary_df: pd.DataFrame | None = None
    topn_trade_segments_df: pd.DataFrame | None = None
    topn_trade_segments_summary_df: pd.DataFrame | None = None
    trading_dfs: dict[str, pd.DataFrame] | None = None
    return_date_with_returns_dict: dict[str, pd.DataFrame] | None = None
    trade_segments_df: pd.DataFrame | None = None
    trade_segments_summary_df: pd.DataFrame | None = None
    risk_control_summary_df: pd.DataFrame | None = None
    risk_control_events_df: pd.DataFrame | None = None
    cost_summary_df: pd.DataFrame | None = None
    portfolio_orders_df: pd.DataFrame | None = None
    portfolio_fills_df: pd.DataFrame | None = None


def _get_df_attr(obj, name: str) -> pd.DataFrame | None:
    value = getattr(obj, name, None)
    return value if isinstance(value, pd.DataFrame) else None


def _get_dict_attr(obj, name: str) -> dict[str, pd.DataFrame] | None:
    value = getattr(obj, name, None)
    return value if isinstance(value, dict) else None


def build_portfolio_artifacts(
    *,
    store=None,
    stage_result: PortfolioStageResult | None = None,
    merged_df: pd.DataFrame | None = None,
) -> PortfolioArtifacts:
    signals = getattr(store, "signals", None)
    portfolio = getattr(store, "portfolio", None)
    stage = stage_result or PortfolioStageResult()
    resolved_merged_df = stage.merged_df if isinstance(stage.merged_df, pd.DataFrame) else None
    if resolved_merged_df is None:
        resolved_merged_df = merged_df if isinstance(merged_df, pd.DataFrame) else _get_df_attr(portfolio, "merged_net_value_df")
    return PortfolioArtifacts(
        merged_df=resolved_merged_df,
        signal_daily_summary_df=_get_df_attr(signals, "signal_daily_summary_df"),
        topn_trade_segments_df=_get_df_attr(signals, "topn_trade_segments_df"),
        topn_trade_segments_summary_df=_get_df_attr(signals, "topn_trade_segments_summary_df"),
        trading_dfs=stage.trading_dfs if isinstance(stage.trading_dfs, dict) else None,
        return_date_with_returns_dict=(
            stage.return_date_with_returns_dict
            if isinstance(stage.return_date_with_returns_dict, dict)
            else _get_dict_attr(portfolio, "return_date_with_returns_dict")
        ),
        trade_segments_df=(
            stage.trade_segments_df
            if isinstance(stage.trade_segments_df, pd.DataFrame)
            else _get_df_attr(portfolio, "trade_segments_df")
        ),
        trade_segments_summary_df=(
            stage.trade_segments_summary_df
            if isinstance(stage.trade_segments_summary_df, pd.DataFrame)
            else _get_df_attr(portfolio, "trade_segments_summary_df")
        ),
        risk_control_summary_df=(
            stage.risk_control_summary_df
            if isinstance(stage.risk_control_summary_df, pd.DataFrame)
            else _get_df_attr(portfolio, "risk_control_summary_df")
        ),
        risk_control_events_df=(
            stage.risk_control_events_df
            if isinstance(stage.risk_control_events_df, pd.DataFrame)
            else _get_df_attr(portfolio, "risk_control_events_df")
        ),
        cost_summary_df=(
            stage.cost_summary_df
            if isinstance(stage.cost_summary_df, pd.DataFrame)
            else _get_df_attr(portfolio, "cost_summary_df")
        ),
        portfolio_orders_df=(
            stage.portfolio_orders_df
            if isinstance(stage.portfolio_orders_df, pd.DataFrame)
            else _get_df_attr(portfolio, "portfolio_orders_df")
        ),
        portfolio_fills_df=(
            stage.portfolio_fills_df
            if isinstance(stage.portfolio_fills_df, pd.DataFrame)
            else _get_df_attr(portfolio, "portfolio_fills_df")
        ),
    )


__all__ = [
    "PortfolioArtifacts",
    "build_portfolio_artifacts",
]
