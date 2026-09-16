"""Discriminated, schema-v2 result contracts for V1 backtests."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, TypeAlias

import pandas as pd

from backtest.decisions import (
    SignalDecisionArtifacts,
    TargetWeightDecisionArtifacts,
    TargetWeightProgramArtifacts,
)

RUN_RESULT_SCHEMA_VERSION = 2

_REJECTION_DEDUPE_COLUMNS = (
    "order_id",
    "slot_id",
    "trade_date",
    "stock_code",
    "side",
    "qty",
    "requested_qty",
    "filled_qty",
    "status",
    "reason",
    "constraint_reason",
    "source",
)


@dataclass(frozen=True, slots=True)
class CurveMetrics:
    final_net_value: float
    max_drawdown: float
    actual_segment_trade_count: int = 0
    actual_segment_avg_trade_return: float = 0.0
    actual_segment_win_rate: float = 0.0


@dataclass(frozen=True, slots=True)
class VectorizedExecutionArtifacts:
    equity_curve: pd.DataFrame | None
    trading_frames: Mapping[str, pd.DataFrame]
    processed_frames: Mapping[str, pd.DataFrame]
    trade_segments_df: pd.DataFrame | None = None
    trade_segments_summary_df: pd.DataFrame | None = None
    risk_control_summary_df: pd.DataFrame | None = None
    risk_control_events_df: pd.DataFrame | None = None
    cost_summary_df: pd.DataFrame | None = None
    diagnostics: Mapping[str, object] | None = None


@dataclass(frozen=True, slots=True)
class LedgerExecutionArtifacts:
    equity_curve: pd.DataFrame | None
    orders_df: pd.DataFrame
    fills_df: pd.DataFrame
    risk_orders_df: pd.DataFrame
    risk_fills_df: pd.DataFrame
    rejections_df: pd.DataFrame
    daily_state_df: pd.DataFrame | None
    daily_position_snapshots: tuple[Mapping[str, object], ...] = ()
    trading_frames: Mapping[str, pd.DataFrame] | None = None
    processed_frames: Mapping[str, pd.DataFrame] | None = None
    trade_segments_df: pd.DataFrame | None = None
    trade_segments_summary_df: pd.DataFrame | None = None
    risk_control_summary_df: pd.DataFrame | None = None
    risk_control_events_df: pd.DataFrame | None = None
    cost_summary_df: pd.DataFrame | None = None
    diagnostics: Mapping[str, object] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class TargetWeightExecutionArtifacts(LedgerExecutionArtifacts):
    """Dynamic targets and intents accompany the actual execution ledger."""

    targets_df: pd.DataFrame
    intents_df: pd.DataFrame
    positions_df: pd.DataFrame


@dataclass(frozen=True, slots=True)
class RebalanceExecutionArtifacts:
    equity_curve: pd.DataFrame
    orders_df: pd.DataFrame
    fills_df: pd.DataFrame
    daily_state_df: pd.DataFrame
    positions_df: pd.DataFrame
    diagnostics: Mapping[str, object] | None = None


ExecutionArtifacts: TypeAlias = (
    VectorizedExecutionArtifacts | LedgerExecutionArtifacts | RebalanceExecutionArtifacts
    | TargetWeightExecutionArtifacts
)
DecisionArtifacts: TypeAlias = (
    SignalDecisionArtifacts | TargetWeightDecisionArtifacts | TargetWeightProgramArtifacts | None
)


@dataclass(frozen=True, slots=True)
class RunIdentity:
    run_id: str
    strategy_name: str | None = None
    strategy_source_hash: str | None = None


@dataclass(frozen=True, slots=True)
class RunRequestSummary:
    mode: str
    engine_id: str | None
    start_time: str
    end_time: str
    signal_stock_count: int = 0


@dataclass(frozen=True, slots=True)
class RunDiagnostics:
    values: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class RunProvenance:
    config_hash: str | None = None
    data_hash: str | None = None
    code_hash: str | None = None


@dataclass(frozen=True, slots=True)
class CurvePayload:
    engine_id: str
    decision_artifacts: DecisionArtifacts
    equity_curve: pd.DataFrame | None
    metrics: CurveMetrics | None
    execution: ExecutionArtifacts | None


@dataclass(frozen=True, slots=True)
class AssessPayload:
    engine_id: str
    summary_df: pd.DataFrame | None
    decision_artifacts: SignalDecisionArtifacts | TargetWeightProgramArtifacts
    execution: ExecutionArtifacts | None


@dataclass(frozen=True, slots=True)
class SinglePayload:
    frame: pd.DataFrame | None


RunPayload: TypeAlias = CurvePayload | AssessPayload | SinglePayload


@dataclass(frozen=True, slots=True)
class RunResult:
    schema_version: int
    identity: RunIdentity
    request: RunRequestSummary
    payload: RunPayload
    diagnostics: RunDiagnostics
    timings_sec: Mapping[str, float]
    provenance: RunProvenance
    duration_sec: float | None = None


def _sum_metric(df: pd.DataFrame | None, name: str) -> float:
    if df is None or df.empty or name not in df.columns:
        return 0.0
    return float(pd.to_numeric(df[name], errors="coerce").fillna(0.0).sum())


def compute_max_drawdown(series: pd.Series) -> float:
    if series.empty:
        return 0.0
    numeric = pd.to_numeric(series, errors="raise")
    # Net value is measured from initial capital 1.0, which remains the
    # starting peak when first-day fees push the first recorded point lower.
    roll_max = numeric.cummax().clip(lower=1.0)
    drawdown = (numeric - roll_max) / roll_max
    return float(abs(drawdown.min()))


def compute_curve_metrics(
    equity_curve: pd.DataFrame | None,
    *,
    trade_segments_summary_df: pd.DataFrame | None = None,
) -> CurveMetrics | None:
    if equity_curve is None or equity_curve.empty or "sum_net_value" not in equity_curve.columns:
        return None
    series = pd.to_numeric(equity_curve["sum_net_value"], errors="raise")
    return CurveMetrics(
        final_net_value=float(series.iloc[-1]),
        max_drawdown=compute_max_drawdown(series),
        actual_segment_trade_count=int(_sum_metric(trade_segments_summary_df, "实际交易段交易笔数")),
        actual_segment_avg_trade_return=_sum_metric(
            trade_segments_summary_df,
            "实际交易段平均每笔收益率",
        ),
        actual_segment_win_rate=_sum_metric(trade_segments_summary_df, "实际交易段胜率"),
    )


def _nonfilled_orders(orders_df: pd.DataFrame | None) -> pd.DataFrame:
    if (
        not isinstance(orders_df, pd.DataFrame)
        or orders_df.empty
        or "status" not in orders_df.columns
    ):
        return pd.DataFrame()
    status = orders_df["status"].astype(str).str.strip().str.casefold()
    return orders_df.loc[status.ne("filled")].copy()


def merge_ledger_rejections(
    orders_df: pd.DataFrame | None,
    shadow_rejections_df: pd.DataFrame | None,
) -> pd.DataFrame:
    """Combine source-order and shadow-ledger rejections deterministically."""

    ordinary = _nonfilled_orders(orders_df)
    shadow = (
        shadow_rejections_df.copy()
        if isinstance(shadow_rejections_df, pd.DataFrame)
        and not shadow_rejections_df.empty
        else pd.DataFrame()
    )
    if not shadow.empty and "status" in shadow.columns:
        status = shadow["status"].astype(str).str.strip().str.casefold()
        shadow = shadow.loc[status.eq("rejected")].copy()
    frames = [frame for frame in (ordinary, shadow) if not frame.empty]
    if not frames:
        return pd.DataFrame()

    merged = pd.concat(frames, ignore_index=True, sort=False)
    dedupe_columns = [
        column for column in _REJECTION_DEDUPE_COLUMNS if column in merged.columns
    ]
    if dedupe_columns:
        merged = merged.drop_duplicates(subset=dedupe_columns, keep="first")
    else:
        merged = merged.drop_duplicates(keep="first")

    merged["_rejection_seq"] = pd.Series(
        range(len(merged)),
        index=merged.index,
        dtype="int64",
    )
    sort_columns = ["_rejection_seq"]
    if "trade_date" in merged.columns:
        merged["trade_date"] = pd.to_datetime(
            merged["trade_date"], errors="coerce"
        ).dt.normalize()
        sort_columns.insert(0, "trade_date")
    if "order_id" in merged.columns:
        order_number = merged["order_id"].astype(str).str.extract(
            r"(\d+)$", expand=False
        )
        merged["_rejection_order_number"] = pd.to_numeric(
            order_number, errors="coerce"
        )
        sort_columns.insert(-1, "_rejection_order_number")
    merged = merged.sort_values(
        sort_columns,
        kind="mergesort",
        na_position="last",
    )
    return merged.drop(
        columns=["_rejection_seq", "_rejection_order_number"],
        errors="ignore",
    ).reset_index(drop=True)


__all__ = [
    "AssessPayload",
    "CurveMetrics",
    "CurvePayload",
    "DecisionArtifacts",
    "ExecutionArtifacts",
    "LedgerExecutionArtifacts",
    "RUN_RESULT_SCHEMA_VERSION",
    "RebalanceExecutionArtifacts",
    "RunDiagnostics",
    "RunIdentity",
    "RunPayload",
    "RunProvenance",
    "RunRequestSummary",
    "RunResult",
    "SinglePayload",
    "TargetWeightExecutionArtifacts",
    "VectorizedExecutionArtifacts",
    "compute_curve_metrics",
    "compute_max_drawdown",
    "merge_ledger_rejections",
]
