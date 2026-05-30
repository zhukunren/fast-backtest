"""
Backtest result contracts and summary helpers.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:
    from .broker.result import BrokerPortfolioResult
    from .netvalue.result import NetValueMergeResult


def compute_max_drawdown(series: pd.Series) -> float:
    if len(series) == 0:
        return 0.0
    roll_max = series.cummax()
    drawdown = (series - roll_max) / roll_max
    return float(abs(drawdown.min()))


def _nonempty_df_or_none(df: pd.DataFrame | None) -> pd.DataFrame | None:
    return df if isinstance(df, pd.DataFrame) and not df.empty else None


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
        )


@dataclass(frozen=True, slots=True)
class SignalArtifacts:
    backtest_summary_df: pd.DataFrame | None = None
    input_report_df: pd.DataFrame | None = None
    topn_df: pd.DataFrame | None = None
    candidate_df: pd.DataFrame | None = None
    daily_summary_df: pd.DataFrame | None = None

    @classmethod
    def empty(cls) -> SignalArtifacts:
        return cls()

    @classmethod
    def from_pipeline_result(
        cls,
        pipeline_result: SignalPipelineResult | None,
    ) -> SignalArtifacts | None:
        if not isinstance(pipeline_result, SignalPipelineResult):
            return None
        return cls(
            backtest_summary_df=(
                pipeline_result.backtest_summary_df
                if isinstance(pipeline_result.backtest_summary_df, pd.DataFrame)
                else None
            ),
            input_report_df=(
                pipeline_result.signal_input_report_df
                if isinstance(pipeline_result.signal_input_report_df, pd.DataFrame)
                else None
            ),
            topn_df=pipeline_result.topn_df if isinstance(pipeline_result.topn_df, pd.DataFrame) else None,
            candidate_df=(
                pipeline_result.candidate_df if isinstance(pipeline_result.candidate_df, pd.DataFrame) else None
            ),
            daily_summary_df=(
                pipeline_result.daily_summary_df
                if isinstance(pipeline_result.daily_summary_df, pd.DataFrame)
                else None
            ),
        )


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
    portfolio_intents_df: pd.DataFrame | None = None
    portfolio_orders_df: pd.DataFrame | None = None
    portfolio_fills_df: pd.DataFrame | None = None
    portfolio_rejections_df: pd.DataFrame | None = None
    portfolio_daily_state_df: pd.DataFrame | None = None
    diagnostics: dict[str, object] | None = None

    @classmethod
    def empty(cls) -> PortfolioStageResult:
        return cls()

    @classmethod
    def from_broker_result(
        cls,
        *,
        broker_result: BrokerPortfolioResult,
        trade_segments_df: pd.DataFrame | None = None,
        trade_segments_summary_df: pd.DataFrame | None = None,
        diagnostics: dict[str, object] | None = None,
    ) -> PortfolioStageResult:
        return cls(
            merged_df=broker_result.merged_df,
            trade_segments_df=trade_segments_df if isinstance(trade_segments_df, pd.DataFrame) else None,
            trade_segments_summary_df=(
                trade_segments_summary_df
                if isinstance(trade_segments_summary_df, pd.DataFrame)
                else None
            ),
            portfolio_intents_df=None,
            portfolio_orders_df=broker_result.orders_df,
            portfolio_fills_df=broker_result.fills_df,
            portfolio_rejections_df=None,
            diagnostics=diagnostics,
        )

    @classmethod
    def from_allocation_result(
        cls,
        *,
        trading_dfs: dict[str, pd.DataFrame],
        diagnostics: dict[str, object] | None = None,
    ) -> PortfolioStageResult:
        return cls(trading_dfs=trading_dfs, diagnostics=diagnostics)

    @classmethod
    def from_merge_result(
        cls,
        *,
        trading_dfs: dict[str, pd.DataFrame],
        merge_result: NetValueMergeResult,
        diagnostics: dict[str, object] | None = None,
    ) -> PortfolioStageResult:
        return cls(
            merged_df=merge_result.merged_df,
            trading_dfs=trading_dfs,
            return_date_with_returns_dict=merge_result.processed_dfs,
            trade_segments_df=merge_result.trade_segments_df,
            trade_segments_summary_df=merge_result.trade_segments_summary_df,
            risk_control_summary_df=merge_result.risk_control_summary_df,
            risk_control_events_df=merge_result.risk_control_events_df,
            cost_summary_df=merge_result.cost_summary_df,
            portfolio_orders_df=merge_result.portfolio_orders_df,
            portfolio_fills_df=merge_result.portfolio_fills_df,
            portfolio_rejections_df=None,
            diagnostics=diagnostics,
        )


def _resolve_topn_segments_result(
    *,
    pipeline_result: SignalPipelineResult | None,
    topn_trade_segments_df: pd.DataFrame | None = None,
    topn_trade_segments_summary_df: pd.DataFrame | None = None,
) -> TradeSegmentsBuildResult | None:
    base_result = (
        pipeline_result.trade_segments_result
        if isinstance(pipeline_result, SignalPipelineResult)
        and isinstance(pipeline_result.trade_segments_result, TradeSegmentsBuildResult)
        else None
    )
    if not isinstance(topn_trade_segments_df, pd.DataFrame) and not isinstance(topn_trade_segments_summary_df, pd.DataFrame):
        return base_result
    return TradeSegmentsBuildResult.from_frames(
        all_trade_dates_df=base_result.all_trade_dates_df if isinstance(base_result, TradeSegmentsBuildResult) else None,
        report_df=base_result.report_df if isinstance(base_result, TradeSegmentsBuildResult) else None,
        topn_trade_segments_df=(
            topn_trade_segments_df
            if isinstance(topn_trade_segments_df, pd.DataFrame)
            else (base_result.topn_trade_segments_df if isinstance(base_result, TradeSegmentsBuildResult) else None)
        ),
        topn_trade_segments_summary_df=(
            topn_trade_segments_summary_df
            if isinstance(topn_trade_segments_summary_df, pd.DataFrame)
            else (
                base_result.topn_trade_segments_summary_df
                if isinstance(base_result, TradeSegmentsBuildResult)
                else None
            )
        ),
    )


@dataclass(frozen=True, slots=True)
class PortfolioArtifacts:
    merged_df: pd.DataFrame | None = None
    signals: SignalArtifacts | None = None
    topn_segments: TradeSegmentsBuildResult | None = None
    stage: PortfolioStageResult | None = None

    @classmethod
    def empty(cls) -> PortfolioArtifacts:
        return cls()

    @classmethod
    def from_single_run(
        cls,
        *,
        merged_df: pd.DataFrame | None,
    ) -> PortfolioArtifacts:
        return cls(
            merged_df=merged_df if isinstance(merged_df, pd.DataFrame) else None,
        )

    @classmethod
    def from_pipeline_and_stage(
        cls,
        *,
        pipeline_result: SignalPipelineResult | None = None,
        stage_result: PortfolioStageResult | None = None,
        topn_trade_segments_df: pd.DataFrame | None = None,
        topn_trade_segments_summary_df: pd.DataFrame | None = None,
    ) -> PortfolioArtifacts:
        stage = stage_result if isinstance(stage_result, PortfolioStageResult) else None
        resolved_topn_segments = _resolve_topn_segments_result(
            pipeline_result=pipeline_result,
            topn_trade_segments_df=topn_trade_segments_df,
            topn_trade_segments_summary_df=topn_trade_segments_summary_df,
        )
        return cls(
            merged_df=stage.merged_df if isinstance(stage, PortfolioStageResult) and isinstance(stage.merged_df, pd.DataFrame) else None,
            signals=SignalArtifacts.from_pipeline_result(pipeline_result),
            topn_segments=resolved_topn_segments,
            stage=stage,
        )

    def signals_or_empty(self) -> SignalArtifacts:
        return self.signals if isinstance(self.signals, SignalArtifacts) else SignalArtifacts.empty()

    def topn_segments_or_empty(self) -> TradeSegmentsBuildResult:
        return self.topn_segments if isinstance(self.topn_segments, TradeSegmentsBuildResult) else TradeSegmentsBuildResult.empty()

    def stage_or_empty(self) -> PortfolioStageResult:
        return self.stage if isinstance(self.stage, PortfolioStageResult) else PortfolioStageResult.empty()

    def backtest_summary_df_or_none(self) -> pd.DataFrame | None:
        df = self.signals_or_empty().backtest_summary_df
        return df if isinstance(df, pd.DataFrame) else None

    def signal_input_report_df_or_none(self) -> pd.DataFrame | None:
        df = self.signals_or_empty().input_report_df
        return df if isinstance(df, pd.DataFrame) else None

    def topn_df_or_none(self) -> pd.DataFrame | None:
        df = self.signals_or_empty().topn_df
        return df if isinstance(df, pd.DataFrame) else None

    def net_value_df_or_none(self) -> pd.DataFrame | None:
        df = _nonempty_df_or_none(self.merged_df)
        if df is None or "sum_net_value" not in df.columns:
            return None
        return df

    def merged_signals_df_or_none(self) -> pd.DataFrame | None:
        return self.topn_df_or_none()

    def candidate_df_or_none(self) -> pd.DataFrame | None:
        df = self.signals_or_empty().candidate_df
        return df if isinstance(df, pd.DataFrame) else None

    def signal_daily_summary_df_or_none(self) -> pd.DataFrame | None:
        df = self.signals_or_empty().daily_summary_df
        return df if isinstance(df, pd.DataFrame) else None

    def topn_trade_segments_df_or_none(self) -> pd.DataFrame | None:
        df = self.topn_segments_or_empty().topn_trade_segments_df
        return df if isinstance(df, pd.DataFrame) else None

    def topn_trade_segments_summary_df_or_none(self) -> pd.DataFrame | None:
        df = self.topn_segments_or_empty().topn_trade_segments_summary_df
        return df if isinstance(df, pd.DataFrame) else None

    def trade_segments_df_or_none(self) -> pd.DataFrame | None:
        df = self.stage_or_empty().trade_segments_df
        return df if isinstance(df, pd.DataFrame) else None

    def trade_segments_summary_df_or_none(self) -> pd.DataFrame | None:
        df = self.stage_or_empty().trade_segments_summary_df
        return df if isinstance(df, pd.DataFrame) else None

    def return_date_with_returns_dict_or_none(self) -> dict[str, pd.DataFrame] | None:
        out = self.stage_or_empty().return_date_with_returns_dict
        return out if isinstance(out, dict) else None

    def risk_control_summary_df_or_none(self) -> pd.DataFrame | None:
        df = self.stage_or_empty().risk_control_summary_df
        return df if isinstance(df, pd.DataFrame) else None

    def risk_control_events_df_or_none(self) -> pd.DataFrame | None:
        df = self.stage_or_empty().risk_control_events_df
        return df if isinstance(df, pd.DataFrame) else None

    def cost_summary_df_or_none(self) -> pd.DataFrame | None:
        df = self.stage_or_empty().cost_summary_df
        return df if isinstance(df, pd.DataFrame) else None

    def portfolio_orders_df_or_none(self) -> pd.DataFrame | None:
        df = self.stage_or_empty().portfolio_orders_df
        return df if isinstance(df, pd.DataFrame) else None

    def portfolio_fills_df_or_none(self) -> pd.DataFrame | None:
        df = self.stage_or_empty().portfolio_fills_df
        return df if isinstance(df, pd.DataFrame) else None

    def portfolio_intents_df_or_none(self) -> pd.DataFrame | None:
        df = self.stage_or_empty().portfolio_intents_df
        return df if isinstance(df, pd.DataFrame) else None

    def portfolio_rejections_df_or_none(self) -> pd.DataFrame | None:
        df = self.stage_or_empty().portfolio_rejections_df
        return df if isinstance(df, pd.DataFrame) else None

    def portfolio_daily_state_df_or_none(self) -> pd.DataFrame | None:
        df = self.stage_or_empty().portfolio_daily_state_df
        return df if isinstance(df, pd.DataFrame) else None

    def sorted_return_date_with_returns_items(self) -> list[tuple[str, pd.DataFrame]]:
        frames = self.return_date_with_returns_dict_or_none()
        if not isinstance(frames, dict) or not frames:
            return []
        ordered: list[tuple[str, pd.DataFrame]] = []
        for name, df in sorted(frames.items(), key=lambda item: str(item[0]).casefold()):
            if isinstance(df, pd.DataFrame) and not df.empty:
                ordered.append((str(name), df))
        return ordered


@dataclass(frozen=True, slots=True)
class PortfolioRunResult:
    mode: str
    data: pd.DataFrame | None
    artifacts: PortfolioArtifacts | None = None
    signal_stock_count: int = 0
    duration_sec: float | None = None
    stage_timings_sec: dict[str, float] | None = None
    final_net_value: float | None = None
    max_drawdown: float | None = None
    actual_segment_trade_count: int = 0
    actual_segment_avg_trade_return: float = 0.0
    actual_segment_win_rate: float = 0.0

    @classmethod
    def from_data(
        cls,
        *,
        mode: str,
        data: pd.DataFrame | None,
        artifacts: PortfolioArtifacts | None = None,
        signal_stock_count: int = 0,
        duration_sec: float | None = None,
        actual_trade_segments_summary_df: pd.DataFrame | None = None,
    ) -> PortfolioRunResult:
        if data is None or data.empty or mode == "assess" or "sum_net_value" not in data.columns:
            return cls(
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
        actual_trade_cnt = int(_sum_col_from_df(actual_summary_df, "实际交易段交易笔数"))
        actual_avg = float(_sum_col_from_df(actual_summary_df, "实际交易段平均每笔收益率"))
        actual_win_rate = float(_sum_col_from_df(actual_summary_df, "实际交易段胜率"))
        return cls(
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

    def require_artifacts(self) -> PortfolioArtifacts:
        if not isinstance(self.artifacts, PortfolioArtifacts):
            raise ValueError("PortfolioRunResult 需要显式 PortfolioArtifacts。")
        return self.artifacts

    def artifacts_or_none(self) -> PortfolioArtifacts | None:
        return self.artifacts if isinstance(self.artifacts, PortfolioArtifacts) else None

    def summary_df_or_none(self) -> pd.DataFrame | None:
        if isinstance(self.data, pd.DataFrame) and self.mode == "assess" and not self.data.empty:
            return self.data
        artifacts = self.artifacts_or_none()
        if artifacts is None:
            return None
        return artifacts.backtest_summary_df_or_none()

    def merged_df_or_none(self) -> pd.DataFrame | None:
        if self.mode == "assess":
            return None
        if isinstance(self.data, pd.DataFrame) and not self.data.empty:
            return self.data
        return None

    def net_value_df_or_none(self) -> pd.DataFrame | None:
        merged_df = self.merged_df_or_none()
        if merged_df is None or "sum_net_value" not in merged_df.columns:
            return None
        return merged_df

    def require_net_value_df(self) -> pd.DataFrame:
        merged_df = self.merged_df_or_none()
        if merged_df is None:
            raise ValueError("回测结果为空")
        if "sum_net_value" not in merged_df.columns:
            raise ValueError("回测结果缺少sum_net_value列")
        return merged_df

    def has_curve_summary_metrics(self) -> bool:
        return (
            self.net_value_df_or_none() is not None
            and self.final_net_value is not None
            and self.max_drawdown is not None
        )

    def _artifact_df_or_none(self, accessor_name: str) -> pd.DataFrame | None:
        artifacts = self.artifacts_or_none()
        if artifacts is None:
            return None
        accessor = getattr(artifacts, accessor_name)
        return accessor()

    def backtest_summary_df_or_none(self) -> pd.DataFrame | None:
        return self.summary_df_or_none()

    def signal_input_report_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("signal_input_report_df_or_none")

    def topn_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("topn_df_or_none")

    def candidate_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("candidate_df_or_none")

    def trade_segments_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("trade_segments_df_or_none")

    def trade_segments_summary_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("trade_segments_summary_df_or_none")

    def signal_daily_summary_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("signal_daily_summary_df_or_none")

    def topn_trade_segments_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("topn_trade_segments_df_or_none")

    def topn_trade_segments_summary_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("topn_trade_segments_summary_df_or_none")

    def risk_control_summary_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("risk_control_summary_df_or_none")

    def risk_control_events_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("risk_control_events_df_or_none")

    def cost_summary_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("cost_summary_df_or_none")

    def portfolio_orders_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("portfolio_orders_df_or_none")

    def portfolio_fills_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("portfolio_fills_df_or_none")

    def portfolio_intents_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("portfolio_intents_df_or_none")

    def portfolio_rejections_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("portfolio_rejections_df_or_none")

    def portfolio_daily_state_df_or_none(self) -> pd.DataFrame | None:
        return self._artifact_df_or_none("portfolio_daily_state_df_or_none")

    def return_date_with_returns_dict_or_none(self) -> dict[str, pd.DataFrame] | None:
        artifacts = self.artifacts_or_none()
        if artifacts is None:
            return None
        return artifacts.return_date_with_returns_dict_or_none()

    def sorted_return_date_with_returns_items(self) -> list[tuple[str, pd.DataFrame]]:
        artifacts = self.artifacts_or_none()
        if artifacts is None:
            return []
        return artifacts.sorted_return_date_with_returns_items()

    def stage_timings_or_empty(self) -> dict[str, float]:
        if not isinstance(self.stage_timings_sec, dict):
            return {}
        return {str(name): float(value) for name, value in sorted(self.stage_timings_sec.items())}


def _get_actual_trade_segments_summary_df_from_artifacts(
    artifacts: PortfolioArtifacts | None,
) -> pd.DataFrame | None:
    if not isinstance(artifacts, PortfolioArtifacts):
        return None
    return artifacts.trade_segments_summary_df_or_none()


def _sum_col_from_df(df: pd.DataFrame | None, name: str) -> float:
    if df is None or df.empty or name not in df.columns:
        return 0.0
    return float(pd.to_numeric(df[name], errors="coerce").fillna(0).sum())


__all__ = [
    "AllocationBuildResult",
    "BatchBacktestResult",
    "PortfolioArtifacts",
    "PortfolioRunResult",
    "PortfolioStageResult",
    "SignalArtifacts",
    "SignalPipelineResult",
    "SignalSelectionResult",
    "TradeSegmentsBuildResult",
    "compute_max_drawdown",
]
