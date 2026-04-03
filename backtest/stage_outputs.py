"""
Write structured portfolio stage outputs to configured output folders.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from core.logging import log_info
from core.output_utils import should_write_outputs

from .results import PortfolioStageResult


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _write_csv(df: pd.DataFrame | None, path: Path, *, encoding: str | None = None) -> None:
    _ensure_parent(path)
    frame = df if isinstance(df, pd.DataFrame) else pd.DataFrame()
    kwargs = {"index": False}
    if encoding is not None:
        kwargs["encoding"] = encoding
    frame.to_csv(path, **kwargs)


def _write_named_frames(
    frames: dict[str, pd.DataFrame] | None,
    *,
    output_dir: Path,
    suffix: str = "",
) -> int:
    if not isinstance(frames, dict):
        return 0
    output_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    for name, df in sorted(frames.items(), key=lambda kv: str(kv[0]).casefold()):
        if not isinstance(df, pd.DataFrame):
            continue
        _write_csv(df, output_dir / f"{name}{suffix}.csv")
        written += 1
    return written


def write_portfolio_stage_outputs(*, cfg, stage_result: PortfolioStageResult | None) -> None:
    if not should_write_outputs(cfg):
        return
    if not isinstance(stage_result, PortfolioStageResult):
        return

    trading_written = _write_named_frames(
        stage_result.trading_dfs,
        output_dir=Path(cfg.paths.return_date),
    )
    if trading_written:
        log_info(f"滚动交易列表已保存 rows={trading_written}")

    processed_written = _write_named_frames(
        stage_result.return_date_with_returns_dict,
        output_dir=Path(cfg.paths.return_date_with_returns),
        suffix="_with_returns",
    )
    if processed_written:
        log_info(f"持仓收益明细已保存 rows={processed_written}")

    net_value_dir = Path(cfg.paths.net_value_unique_date)
    if isinstance(stage_result.merged_df, pd.DataFrame):
        _write_csv(stage_result.merged_df, net_value_dir / "merged_net_value_with_sum.csv")

    if isinstance(stage_result.trade_segments_summary_df, pd.DataFrame) and not stage_result.trade_segments_summary_df.empty:
        _write_csv(
            stage_result.trade_segments_summary_df,
            net_value_dir / "trade_segments_summary.csv",
            encoding="utf-8-sig",
        )

    if isinstance(stage_result.risk_control_summary_df, pd.DataFrame) and not stage_result.risk_control_summary_df.empty:
        _write_csv(stage_result.risk_control_summary_df, net_value_dir / "risk_control_summary.csv")

    if isinstance(stage_result.risk_control_events_df, pd.DataFrame) and not stage_result.risk_control_events_df.empty:
        _write_csv(stage_result.risk_control_events_df, net_value_dir / "risk_control_events.csv")

    if str(getattr(cfg.portfolio, "engine", "legacy")).strip().lower() == "broker":
        _write_csv(stage_result.portfolio_orders_df, net_value_dir / "portfolio_orders.csv")
        _write_csv(stage_result.portfolio_fills_df, net_value_dir / "portfolio_fills.csv")


__all__ = ["write_portfolio_stage_outputs"]
