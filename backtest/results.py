"""
Backtest result contracts and summary helpers.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


def compute_max_drawdown(series: pd.Series) -> float:
    if len(series) == 0:
        return 0.0
    roll_max = series.cummax()
    drawdown = (series - roll_max) / roll_max
    return float(abs(drawdown.min()))


@dataclass(frozen=True, slots=True)
class PortfolioStageResult:
    merged_df: pd.DataFrame | None = None
    trading_dfs: dict[str, pd.DataFrame] | None = None
    return_date_with_returns_dict: dict[str, pd.DataFrame] | None = None
    trade_segments_df: pd.DataFrame | None = None
    trade_segments_summary_df: pd.DataFrame | None = None
    risk_control_summary_df: pd.DataFrame | None = None
    risk_control_events_df: pd.DataFrame | None = None
    cost_summary_df: pd.DataFrame | None = None
    portfolio_orders_df: pd.DataFrame | None = None
    portfolio_fills_df: pd.DataFrame | None = None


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
        resolved_merged_df = (
            merged_df
            if isinstance(merged_df, pd.DataFrame)
            else _get_df_attr(portfolio, "merged_net_value_df")
        )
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


@dataclass(frozen=True, slots=True)
class PortfolioRunResult:
    mode: str
    data: pd.DataFrame | None
    artifacts: PortfolioArtifacts | None = None
    signal_stock_count: int = 0
    duration_sec: float | None = None
    final_net_value: float | None = None
    max_drawdown: float | None = None
    actual_segment_trade_count: int = 0
    actual_segment_avg_trade_return: float = 0.0
    actual_segment_win_rate: float = 0.0


def _get_actual_trade_segments_summary_df(store) -> pd.DataFrame | None:
    portfolio = getattr(store, "portfolio", None)
    df = getattr(portfolio, "trade_segments_summary_df", None)
    return df if isinstance(df, pd.DataFrame) else None


def _get_actual_trade_segments_summary_df_from_artifacts(
    artifacts: PortfolioArtifacts | None,
) -> pd.DataFrame | None:
    if not isinstance(artifacts, PortfolioArtifacts):
        return None
    df = artifacts.trade_segments_summary_df
    return df if isinstance(df, pd.DataFrame) else None


def _sum_col_from_df(df: pd.DataFrame | None, name: str) -> float:
    if df is None or df.empty or name not in df.columns:
        return 0.0
    return float(pd.to_numeric(df[name], errors="coerce").fillna(0).sum())


def build_portfolio_run_result(
    *,
    mode: str,
    data: pd.DataFrame | None,
    store=None,
    artifacts: PortfolioArtifacts | None = None,
    signal_stock_count: int = 0,
    duration_sec: float | None = None,
    actual_trade_segments_summary_df: pd.DataFrame | None = None,
) -> PortfolioRunResult:
    if data is None or data.empty or mode == "assess" or "sum_net_value" not in data.columns:
        return PortfolioRunResult(
            mode=mode,
            data=data,
            artifacts=artifacts,
            signal_stock_count=int(signal_stock_count),
            duration_sec=duration_sec,
        )

    final_net_value = float(data["sum_net_value"].iloc[-1])
    max_drawdown = float(compute_max_drawdown(data["sum_net_value"]))
    actual_summary_df = actual_trade_segments_summary_df
    if actual_summary_df is None:
        actual_summary_df = _get_actual_trade_segments_summary_df_from_artifacts(artifacts)
    if actual_summary_df is None:
        actual_summary_df = _get_actual_trade_segments_summary_df(store)
    actual_trade_cnt = int(_sum_col_from_df(actual_summary_df, "实际交易段交易笔数"))
    actual_avg = float(_sum_col_from_df(actual_summary_df, "实际交易段平均每笔收益率"))
    actual_win_rate = float(_sum_col_from_df(actual_summary_df, "实际交易段胜率"))
    return PortfolioRunResult(
        mode=mode,
        data=data,
        artifacts=artifacts,
        signal_stock_count=int(signal_stock_count),
        duration_sec=duration_sec,
        final_net_value=final_net_value,
        max_drawdown=max_drawdown,
        actual_segment_trade_count=actual_trade_cnt,
        actual_segment_avg_trade_return=actual_avg,
        actual_segment_win_rate=actual_win_rate,
    )


__all__ = [
    "PortfolioArtifacts",
    "PortfolioRunResult",
    "PortfolioStageResult",
    "build_portfolio_artifacts",
    "build_portfolio_run_result",
    "compute_max_drawdown",
]
