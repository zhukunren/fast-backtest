"""
Write structured backtest artifacts to configured output folders.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from core.output_utils import should_write_outputs

from .results import PortfolioArtifacts, SignalArtifacts, TradeSegmentsBuildResult
from .stage_outputs import write_portfolio_stage_outputs


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _write_csv(df: pd.DataFrame, path: Path, *, encoding: str | None = None) -> None:
    _ensure_parent(path)
    kwargs = {"index": False}
    if encoding is not None:
        kwargs["encoding"] = encoding
    df.to_csv(path, **kwargs)


def _write_if_frame(df: pd.DataFrame | None, path: Path, *, encoding: str | None = None) -> bool:
    if not isinstance(df, pd.DataFrame):
        return False
    _write_csv(df, path, encoding=encoding)
    return True


def _candidate_outputs_enabled(cfg) -> bool:
    raw = getattr(getattr(cfg, "run", None), "topn_candidate_factor", 1.0)
    return float(raw or 1.0) > 1.0


def _resolved_topn_frame(signals: SignalArtifacts) -> pd.DataFrame | None:
    if isinstance(signals.topn_df, pd.DataFrame):
        return signals.topn_df
    if isinstance(signals.candidate_df, pd.DataFrame):
        return signals.candidate_df.head(0).copy()
    return None


def _write_signal_artifacts(*, cfg, signals: SignalArtifacts | None) -> None:
    if not isinstance(signals, SignalArtifacts):
        return

    signal_dir = Path(cfg.paths.signal_data)
    output_root = signal_dir.parent
    encoding = "utf-8-sig"

    _write_if_frame(signals.backtest_summary_df, output_root / "backtest_summary.csv")
    _write_if_frame(signals.input_report_df, signal_dir / "signal_input_report.csv", encoding=encoding)
    _write_if_frame(signals.daily_summary_df, signal_dir / "signal_daily_summary.csv", encoding=encoding)
    _write_if_frame(_resolved_topn_frame(signals), signal_dir / "merged_signals.csv", encoding=encoding)
    if _candidate_outputs_enabled(cfg):
        _write_if_frame(signals.candidate_df, signal_dir / "merged_signals_candidates.csv", encoding=encoding)


def _write_topn_segment_artifacts(*, cfg, topn_segments: TradeSegmentsBuildResult | None) -> None:
    if not isinstance(topn_segments, TradeSegmentsBuildResult):
        return

    signal_dir = Path(cfg.paths.signal_data)
    encoding = "utf-8-sig"

    _write_if_frame(topn_segments.all_trade_dates_df, signal_dir / "all_trade_dates.csv", encoding=encoding)
    _write_if_frame(topn_segments.report_df, signal_dir / "all_trade_dates_report.csv", encoding=encoding)
    _write_if_frame(topn_segments.topn_trade_segments_df, signal_dir / "topn_trade_segments.csv", encoding=encoding)
    _write_if_frame(
        topn_segments.topn_trade_segments_summary_df,
        signal_dir / "topn_trade_segments_summary.csv",
        encoding=encoding,
    )


def write_portfolio_artifact_outputs(*, cfg, artifacts: PortfolioArtifacts | None) -> None:
    if not should_write_outputs(cfg):
        return
    if not isinstance(artifacts, PortfolioArtifacts):
        return

    _write_signal_artifacts(cfg=cfg, signals=artifacts.signals)
    _write_topn_segment_artifacts(cfg=cfg, topn_segments=artifacts.topn_segments)
    write_portfolio_stage_outputs(cfg=cfg, stage_result=artifacts.stage)


__all__ = ["write_portfolio_artifact_outputs"]
