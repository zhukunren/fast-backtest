"""
Write structured backtest artifacts to configured output folders.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from core.artifact_schema import MARKET_STATE_SCHEMA_VERSION, artifact_schema_fields
from core.logging import log_info
from core.output_utils import should_write_outputs

from .benchmark import build_benchmark_curves_from_net_value_payload
from .market_state import compute_market_state_from_net_value_payload, summarize_market_state_payload
from ..results import PortfolioArtifacts, SignalArtifacts, TradeSegmentsBuildResult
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


def _build_market_state_net_value_payload(artifacts: PortfolioArtifacts) -> dict[str, Any] | None:
    df = artifacts.net_value_df_or_none()
    if not isinstance(df, pd.DataFrame) or "trade_date" not in df.columns or "sum_net_value" not in df.columns:
        return None

    work = df.loc[:, ["trade_date", "sum_net_value"]].copy()
    work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
    work["sum_net_value"] = pd.to_numeric(work["sum_net_value"], errors="coerce")
    work = (
        work.dropna(subset=["trade_date", "sum_net_value"])
        .sort_values("trade_date", kind="mergesort")
        .drop_duplicates(subset=["trade_date"], keep="last")
        .reset_index(drop=True)
    )
    if work.empty:
        return None
    return {
        "dates": work["trade_date"].dt.strftime("%Y-%m-%d").tolist(),
        "net_value": [round(float(value), 6) for value in work["sum_net_value"].tolist()],
    }


def _write_market_state_artifact(*, cfg, artifacts: PortfolioArtifacts) -> None:
    payload_input = _build_market_state_net_value_payload(artifacts)
    if isinstance(payload_input, dict):
        benchmark_payload = build_benchmark_curves_from_net_value_payload(payload_input, cfg=cfg)
        if benchmark_payload:
            payload_input = {**payload_input, **benchmark_payload}
    payload = (
        compute_market_state_from_net_value_payload(payload_input)
        if isinstance(payload_input, dict)
        else None
    )
    log_info(summarize_market_state_payload(payload))
    if not isinstance(payload, dict):
        return
    payload = {
        **artifact_schema_fields("market_state", MARKET_STATE_SCHEMA_VERSION),
        **payload,
    }
    output_root = Path(cfg.paths.signal_data).parent
    path = output_root / "market_state.json"
    _ensure_parent(path)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_portfolio_artifact_outputs(*, cfg, artifacts: PortfolioArtifacts | None) -> None:
    if not should_write_outputs(cfg):
        return
    if not isinstance(artifacts, PortfolioArtifacts):
        return

    _write_signal_artifacts(cfg=cfg, signals=artifacts.signals)
    _write_topn_segment_artifacts(cfg=cfg, topn_segments=artifacts.topn_segments)
    write_portfolio_stage_outputs(cfg=cfg, stage_result=artifacts.stage)
    _write_market_state_artifact(cfg=cfg, artifacts=artifacts)


__all__ = ["write_portfolio_artifact_outputs"]
