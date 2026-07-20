"""Result projections shared by the agent strategy backtest entrypoint."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from backtest.result import AssessPayload, CurvePayload, RunResult


def json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if is_dataclass(value):
        return json_safe(asdict(value))
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if hasattr(value, "item") and callable(getattr(value, "item")):
        try:
            return value.item()
        except Exception:
            return str(value)
    return value


def _base_schema_v2_metrics(result: RunResult) -> dict[str, Any]:
    return {
        "mode": str(result.request.mode),
        "signal_stock_count": int(result.request.signal_stock_count),
        "duration_sec": result.duration_sec,
        "stage_timings_sec": dict(result.timings_sec or {}),
    }


def _empty_curve_metrics(base: dict[str, Any]) -> dict[str, Any]:
    return {
        **base,
        "final_net_value": None,
        "cum_return": None,
        "max_drawdown": None,
        "actual_segment_trade_count": 0,
        "actual_segment_avg_trade_return": 0.0,
        "actual_segment_win_rate": 0.0,
    }


def _curve_payload_metrics(base: dict[str, Any], payload: CurvePayload) -> dict[str, Any]:
    metrics = payload.metrics
    if metrics is None:
        return _empty_curve_metrics(base)
    final_net_value = metrics.final_net_value
    return {
        **base,
        "final_net_value": final_net_value,
        "cum_return": float(final_net_value) - 1.0,
        "max_drawdown": metrics.max_drawdown,
        "actual_segment_trade_count": metrics.actual_segment_trade_count,
        "actual_segment_avg_trade_return": metrics.actual_segment_avg_trade_return,
        "actual_segment_win_rate": metrics.actual_segment_win_rate,
    }


def _assess_payload_metrics(base: dict[str, Any], payload: AssessPayload) -> dict[str, Any]:
    from app.run_summary_support import build_assess_summary_metrics

    metrics = build_assess_summary_metrics(payload.summary_df)
    if metrics is None:
        return {
            **_empty_curve_metrics(base),
            "assess_trade_count": 0,
            "assess_avg_trade_return": 0.0,
            "assess_win_rate": 0.0,
            "topn_trade_count": 0,
            "topn_avg_trade_return": 0.0,
            "topn_win_rate": 0.0,
        }
    return {
        **base,
        "final_net_value": None,
        "cum_return": None,
        "max_drawdown": None,
        "actual_segment_trade_count": metrics.trade_count,
        "actual_segment_avg_trade_return": metrics.avg_rate,
        "actual_segment_win_rate": metrics.win_rate,
        "assess_trade_count": metrics.trade_count,
        "assess_avg_trade_return": metrics.avg_rate,
        "assess_win_rate": metrics.win_rate,
        "topn_trade_count": metrics.topn_trade_count,
        "topn_avg_trade_return": metrics.topn_avg,
        "topn_win_rate": metrics.topn_win_rate,
    }


def schema_v2_metrics_from_result(result: Any) -> dict[str, Any] | None:
    from backtest.result import AssessPayload, CurvePayload, RunResult

    if not isinstance(result, RunResult):
        return None
    base = _base_schema_v2_metrics(result)
    if isinstance(result.payload, CurvePayload):
        return _curve_payload_metrics(base, result.payload)
    if isinstance(result.payload, AssessPayload):
        return _assess_payload_metrics(base, result.payload)
    return _empty_curve_metrics(base)


def metrics_from_result(result: Any) -> dict[str, Any]:
    if result is None:
        return {}
    schema_v2_metrics = schema_v2_metrics_from_result(result)
    if schema_v2_metrics is not None:
        return schema_v2_metrics

    final_net_value = getattr(result, "final_net_value", None)
    cum_return = None if final_net_value is None else float(final_net_value) - 1.0
    stage_timings = {}
    if callable(getattr(result, "stage_timings_or_empty", None)):
        stage_timings = result.stage_timings_or_empty()
    return {
        "mode": getattr(result, "mode", ""),
        "final_net_value": final_net_value,
        "cum_return": cum_return,
        "max_drawdown": getattr(result, "max_drawdown", None),
        "signal_stock_count": getattr(result, "signal_stock_count", 0),
        "duration_sec": getattr(result, "duration_sec", None),
        "actual_segment_trade_count": getattr(result, "actual_segment_trade_count", 0),
        "actual_segment_avg_trade_return": getattr(result, "actual_segment_avg_trade_return", 0.0),
        "actual_segment_win_rate": getattr(result, "actual_segment_win_rate", 0.0),
        "stage_timings_sec": stage_timings,
    }


def assess_summary_from_result(result: Any) -> dict[str, Any] | None:
    import pandas as pd

    from backtest.result import AssessPayload, RunResult

    if not isinstance(result, RunResult) or not isinstance(result.payload, AssessPayload):
        return None
    summary_df = result.payload.summary_df
    if not isinstance(summary_df, pd.DataFrame):
        return {"mode": "assess", "columns": [], "records": []}
    safe_df = summary_df.astype(object).where(pd.notna(summary_df), None)
    return {
        "mode": "assess",
        "columns": [str(column) for column in summary_df.columns],
        "records": safe_df.to_dict(orient="records"),
    }


__all__ = [
    "assess_summary_from_result",
    "json_safe",
    "metrics_from_result",
    "schema_v2_metrics_from_result",
]
