"""
Write structured portfolio stage outputs to configured output folders.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from core.logging import log_info
from core.output_utils import should_write_outputs
from core.portfolio_engine import is_ledger_portfolio_engine

from ..results import PortfolioStageResult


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


def _merge_broker_fills_for_output(df: pd.DataFrame | None) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame):
        return pd.DataFrame()
    base_df = df.copy()
    risk_fills_df = df.attrs.get("risk_fills_df") if hasattr(df, "attrs") else None
    if "source" in base_df.columns and isinstance(risk_fills_df, pd.DataFrame) and not risk_fills_df.empty:
        source_series = base_df["source"].astype(str).str.strip().str.lower()
        base_df = base_df.loc[~source_series.eq("risk")].copy()
    frames = [base_df]
    if isinstance(risk_fills_df, pd.DataFrame) and not risk_fills_df.empty:
        frames.append(risk_fills_df.copy())
    if len(frames) == 1:
        merged = frames[0]
    else:
        merged = pd.concat(frames, ignore_index=True)
    if merged.empty:
        return merged
    merged["_seq"] = pd.Series(range(len(merged)), index=merged.index, dtype="int64")
    if "order_id" in merged.columns:
        order_num = merged["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
        merged["_order_num"] = pd.to_numeric(order_num, errors="coerce")
        merged = merged.sort_values(["trade_date", "_order_num", "_seq"], kind="mergesort")
    elif "trade_date" in merged.columns:
        merged = merged.sort_values(["trade_date", "_seq"], kind="mergesort")
    return merged.drop(columns=["_seq", "_order_num"], errors="ignore").reset_index(drop=True)


def _merge_broker_orders_for_output(df: pd.DataFrame | None) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame):
        return pd.DataFrame()
    base_df = df.copy()
    risk_orders_df = df.attrs.get("risk_orders_df") if hasattr(df, "attrs") else None
    if "source" in base_df.columns and isinstance(risk_orders_df, pd.DataFrame) and not risk_orders_df.empty:
        source_series = base_df["source"].astype(str).str.strip().str.lower()
        base_df = base_df.loc[~source_series.eq("risk")].copy()
    frames = [base_df]
    if isinstance(risk_orders_df, pd.DataFrame) and not risk_orders_df.empty:
        frames.append(risk_orders_df.copy())
    if len(frames) == 1:
        merged = frames[0]
    else:
        merged = pd.concat(frames, ignore_index=True)
    if merged.empty:
        return merged
    merged["_seq"] = pd.Series(range(len(merged)), index=merged.index, dtype="int64")
    if "order_id" in merged.columns:
        order_num = merged["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
        merged["_order_num"] = pd.to_numeric(order_num, errors="coerce")
        merged = merged.sort_values(["trade_date", "_order_num", "_seq"], kind="mergesort")
    elif "trade_date" in merged.columns:
        merged = merged.sort_values(["trade_date", "_seq"], kind="mergesort")
    return merged.drop(columns=["_seq", "_order_num"], errors="ignore").reset_index(drop=True)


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

    if isinstance(stage_result.portfolio_daily_state_df, pd.DataFrame):
        _write_csv(stage_result.portfolio_daily_state_df, net_value_dir / "portfolio_daily_state.csv")

    if is_ledger_portfolio_engine(getattr(cfg.portfolio, "engine", "legacy")):
        _write_csv(_merge_broker_orders_for_output(stage_result.portfolio_orders_df), net_value_dir / "portfolio_orders.csv")
        _write_csv(_merge_broker_fills_for_output(stage_result.portfolio_fills_df), net_value_dir / "portfolio_fills.csv")


__all__ = ["write_portfolio_stage_outputs"]
