"""
Structured portfolio run result and summary helpers.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .artifacts import PortfolioArtifacts
from .metrics import compute_max_drawdown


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
    if (
        data is None
        or data.empty
        or mode == "assess"
        or "sum_net_value" not in data.columns
    ):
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
    "PortfolioRunResult",
    "build_portfolio_run_result",
]
