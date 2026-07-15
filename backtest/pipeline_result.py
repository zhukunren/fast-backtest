"""Internal signal-pipeline result contracts."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True, slots=True)
class BatchBacktestResult:
    summaries: list[object]
    summary_df: pd.DataFrame | None = None
    signal_frames: dict[str, pd.DataFrame] | None = None
    price_frames: dict[str, pd.DataFrame] | None = None
    skipped: list[dict[str, object]] | None = None
    stage_timings_sec: dict[str, float] | None = None


@dataclass(frozen=True, slots=True)
class SignalSelectionResult:
    topn_df: pd.DataFrame | None
    trade_days: list[pd.Timestamp] | None
    input_report_df: pd.DataFrame | None = None
    candidate_df: pd.DataFrame | None = None
    daily_summary_df: pd.DataFrame | None = None
    diagnostics: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class AllocationBuildResult:
    trading_dfs: dict[str, pd.DataFrame]
    diagnostics: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class TradeSegmentsBuildResult:
    all_trade_dates_df: pd.DataFrame
    report_df: pd.DataFrame
    topn_trade_segments_df: pd.DataFrame
    topn_trade_segments_summary_df: pd.DataFrame

    @classmethod
    def empty(cls) -> TradeSegmentsBuildResult:
        return cls(
            all_trade_dates_df=pd.DataFrame(),
            report_df=pd.DataFrame(),
            topn_trade_segments_df=pd.DataFrame(),
            topn_trade_segments_summary_df=pd.DataFrame(),
        )

    @classmethod
    def from_frames(
        cls,
        *,
        all_trade_dates_df: pd.DataFrame | None = None,
        report_df: pd.DataFrame | None = None,
        topn_trade_segments_df: pd.DataFrame | None = None,
        topn_trade_segments_summary_df: pd.DataFrame | None = None,
    ) -> TradeSegmentsBuildResult:
        return cls(
            all_trade_dates_df=all_trade_dates_df if isinstance(all_trade_dates_df, pd.DataFrame) else pd.DataFrame(),
            report_df=report_df if isinstance(report_df, pd.DataFrame) else pd.DataFrame(),
            topn_trade_segments_df=(
                topn_trade_segments_df if isinstance(topn_trade_segments_df, pd.DataFrame) else pd.DataFrame()
            ),
            topn_trade_segments_summary_df=(
                topn_trade_segments_summary_df
                if isinstance(topn_trade_segments_summary_df, pd.DataFrame)
                else pd.DataFrame()
            ),
        )


@dataclass(frozen=True, slots=True)
class SignalPipelineResult:
    stock_results: list[object]
    topn_df: pd.DataFrame | None
    trade_days: pd.DatetimeIndex | None
    backtest_summary_df: pd.DataFrame | None = None
    signal_input_report_df: pd.DataFrame | None = None
    candidate_df: pd.DataFrame | None = None
    daily_summary_df: pd.DataFrame | None = None
    trade_segments_result: TradeSegmentsBuildResult | None = None
    signal_frames: dict[str, pd.DataFrame] | None = None
    price_frames: dict[str, pd.DataFrame] | None = None
    diagnostics: dict[str, object] | None = None

    @classmethod
    def without_topn(
        cls,
        *,
        stock_results: list[object],
        backtest_summary_df: pd.DataFrame | None = None,
        signal_input_report_df: pd.DataFrame | None = None,
        candidate_df: pd.DataFrame | None = None,
        daily_summary_df: pd.DataFrame | None = None,
        signal_frames: dict[str, pd.DataFrame] | None = None,
        price_frames: dict[str, pd.DataFrame] | None = None,
        diagnostics: dict[str, object] | None = None,
    ) -> SignalPipelineResult:
        return cls(
            stock_results=list(stock_results),
            topn_df=None,
            trade_days=None,
            backtest_summary_df=backtest_summary_df if isinstance(backtest_summary_df, pd.DataFrame) else None,
            signal_input_report_df=(
                signal_input_report_df if isinstance(signal_input_report_df, pd.DataFrame) else None
            ),
            candidate_df=candidate_df if isinstance(candidate_df, pd.DataFrame) else None,
            daily_summary_df=daily_summary_df if isinstance(daily_summary_df, pd.DataFrame) else None,
            signal_frames=signal_frames if isinstance(signal_frames, dict) else None,
            price_frames=price_frames if isinstance(price_frames, dict) else None,
            diagnostics=dict(diagnostics) if isinstance(diagnostics, dict) else None,
        )

    @classmethod
    def with_topn(
        cls,
        *,
        stock_results: list[object],
        topn_df: pd.DataFrame,
        trade_days: pd.DatetimeIndex,
        backtest_summary_df: pd.DataFrame | None = None,
        signal_input_report_df: pd.DataFrame | None = None,
        candidate_df: pd.DataFrame | None = None,
        daily_summary_df: pd.DataFrame | None = None,
        trade_segments_result: TradeSegmentsBuildResult | None = None,
        signal_frames: dict[str, pd.DataFrame] | None = None,
        price_frames: dict[str, pd.DataFrame] | None = None,
        diagnostics: dict[str, object] | None = None,
    ) -> SignalPipelineResult:
        return cls(
            stock_results=list(stock_results),
            topn_df=topn_df,
            trade_days=pd.DatetimeIndex(trade_days),
            backtest_summary_df=backtest_summary_df if isinstance(backtest_summary_df, pd.DataFrame) else None,
            signal_input_report_df=(
                signal_input_report_df if isinstance(signal_input_report_df, pd.DataFrame) else None
            ),
            candidate_df=candidate_df if isinstance(candidate_df, pd.DataFrame) else None,
            daily_summary_df=daily_summary_df if isinstance(daily_summary_df, pd.DataFrame) else None,
            trade_segments_result=(
                trade_segments_result
                if isinstance(trade_segments_result, TradeSegmentsBuildResult)
                else None
            ),
            signal_frames=signal_frames if isinstance(signal_frames, dict) else None,
            price_frames=price_frames if isinstance(price_frames, dict) else None,
            diagnostics=dict(diagnostics) if isinstance(diagnostics, dict) else None,
        )


__all__ = [
    "AllocationBuildResult",
    "BatchBacktestResult",
    "SignalPipelineResult",
    "SignalSelectionResult",
    "TradeSegmentsBuildResult",
]
