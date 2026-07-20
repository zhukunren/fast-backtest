"""Canonical cross-release snapshots for the V1 D4 acceptance harness."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
import hashlib
import json
import math
from pathlib import Path
import numpy as np
import pandas as pd


PROTOCOL_SCHEMA_VERSION = 1
FLOAT_DECIMAL_PLACES = 10

_FRAME_NAMES = (
    "equity_curve",
    "decision.backtest_summary",
    "decision.input_report",
    "decision.selected",
    "decision.candidate",
    "decision.daily_summary",
    "decision.topn_segments",
    "decision.topn_segments_summary",
    "execution.trading_frames",
    "execution.processed_frames",
    "execution.trade_segments",
    "execution.trade_segments_summary",
    "execution.risk_control_summary",
    "execution.risk_control_events",
    "execution.cost_summary",
    "execution.orders",
    "execution.fills",
    "execution.risk_orders",
    "execution.risk_fills",
    "execution.rejections",
    "execution.daily_state",
    "execution.positions",
)


def _sha256_json(payload: object) -> str:
    encoded = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _canonical_float(value: float) -> object:
    if math.isnan(value):
        return None
    if math.isinf(value):
        return "+inf" if value > 0 else "-inf"
    rounded = round(value, FLOAT_DECIMAL_PLACES)
    if rounded == 0:
        rounded = 0.0
    return f"{rounded:.{FLOAT_DECIMAL_PLACES}f}"


def _canonical_mapping(value: Mapping[object, object]) -> dict[str, object]:
    items = sorted(value.items(), key=lambda pair: str(pair[0]).casefold())
    return {str(key): _canonical_value(item) for key, item in items}


def _canonical_value(value: object) -> object:
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return _canonical_float(float(value))
    if isinstance(value, (pd.Timestamp, np.datetime64)):
        timestamp = pd.Timestamp(value)
        return None if pd.isna(timestamp) else timestamp.isoformat()
    if isinstance(value, (pd.Timedelta, np.timedelta64)):
        return str(pd.Timedelta(value))
    if isinstance(value, Mapping):
        return _canonical_mapping(value)
    if isinstance(value, (list, tuple, set, frozenset, np.ndarray)):
        items = value.tolist() if isinstance(value, np.ndarray) else list(value)
        return [_canonical_value(item) for item in items]
    if is_dataclass(value):
        return _canonical_value(asdict(value))
    try:
        if bool(pd.isna(value)):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)


def frame_snapshot(value: object) -> dict[str, object]:
    if not isinstance(value, pd.DataFrame):
        return {"present": False}
    columns = [str(column) for column in value.columns]
    dtypes = [str(dtype) for dtype in value.dtypes]
    rows = [[_canonical_value(item) for item in row] for row in value.itertuples(index=False, name=None)]
    canonical = {"columns": columns, "dtypes": dtypes, "rows": rows}
    return {
        "present": True,
        "row_count": len(value),
        "columns": columns,
        "dtypes": dtypes,
        "sha256": _sha256_json(canonical),
    }


def frame_mapping_snapshot(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        return {"present": False}
    frames = {
        str(name): frame_snapshot(frame)
        for name, frame in sorted(value.items(), key=lambda pair: str(pair[0]).casefold())
    }
    return {
        "present": True,
        "frame_count": len(frames),
        "frames": frames,
        "sha256": _sha256_json(frames),
    }


def _call_frame_accessor(owner: object, name: str) -> object:
    accessor = getattr(owner, name, None)
    if not callable(accessor):
        return None
    return accessor()


def _optional_frame(value: object) -> object:
    if isinstance(value, pd.DataFrame) and value.empty and len(value.columns) == 0:
        return None
    return value


def _legacy_stage(result: object) -> object:
    artifacts = getattr(result, "artifacts", None)
    stage_getter = getattr(artifacts, "stage_or_empty", None)
    return stage_getter() if callable(stage_getter) else getattr(artifacts, "stage", None)


def _legacy_positions(result: object) -> pd.DataFrame | None:
    stage = _legacy_stage(result)
    diagnostics = getattr(stage, "diagnostics", None)
    rows = diagnostics.get("final_positions") if isinstance(diagnostics, Mapping) else None
    return pd.DataFrame(rows) if isinstance(rows, list) else None


def _legacy_frames(result: object) -> dict[str, object]:
    stage = _legacy_stage(result)
    return {
        "equity_curve": frame_snapshot(_call_frame_accessor(result, "net_value_df_or_none")),
        "decision.backtest_summary": frame_snapshot(
            _call_frame_accessor(result, "backtest_summary_df_or_none")
        ),
        "decision.input_report": frame_snapshot(
            _call_frame_accessor(result, "signal_input_report_df_or_none")
        ),
        "decision.selected": frame_snapshot(_call_frame_accessor(result, "topn_df_or_none")),
        "decision.candidate": frame_snapshot(_call_frame_accessor(result, "candidate_df_or_none")),
        "decision.daily_summary": frame_snapshot(
            _call_frame_accessor(result, "signal_daily_summary_df_or_none")
        ),
        "decision.topn_segments": frame_snapshot(
            _optional_frame(_call_frame_accessor(result, "topn_trade_segments_df_or_none"))
        ),
        "decision.topn_segments_summary": frame_snapshot(
            _optional_frame(_call_frame_accessor(result, "topn_trade_segments_summary_df_or_none"))
        ),
        "execution.trading_frames": frame_mapping_snapshot(
            getattr(stage, "trading_dfs", None)
        ),
        "execution.processed_frames": frame_mapping_snapshot(
            _call_frame_accessor(result, "return_date_with_returns_dict_or_none")
        ),
        "execution.trade_segments": frame_snapshot(
            _call_frame_accessor(result, "trade_segments_df_or_none")
        ),
        "execution.trade_segments_summary": frame_snapshot(
            _call_frame_accessor(result, "trade_segments_summary_df_or_none")
        ),
        "execution.risk_control_summary": frame_snapshot(
            _call_frame_accessor(result, "risk_control_summary_df_or_none")
        ),
        "execution.risk_control_events": frame_snapshot(
            _call_frame_accessor(result, "risk_control_events_df_or_none")
        ),
        "execution.cost_summary": frame_snapshot(_call_frame_accessor(result, "cost_summary_df_or_none")),
        "execution.orders": frame_snapshot(_call_frame_accessor(result, "portfolio_orders_df_or_none")),
        "execution.fills": frame_snapshot(_call_frame_accessor(result, "portfolio_fills_df_or_none")),
        "execution.risk_orders": {"present": False},
        "execution.risk_fills": frame_snapshot(getattr(result, "risk_fills_df", None)),
        "execution.rejections": frame_snapshot(
            _call_frame_accessor(result, "portfolio_rejections_df_or_none")
        ),
        "execution.daily_state": frame_snapshot(
            _call_frame_accessor(result, "portfolio_daily_state_df_or_none")
        ),
        "execution.positions": frame_snapshot(_legacy_positions(result)),
    }


def _topn_segment_frame(decision: object, name: str) -> object:
    topn_segments = getattr(decision, "topn_segments", None)
    return getattr(topn_segments, name, None)


def _current_frames(result: object) -> dict[str, object]:
    payload = getattr(result, "payload")
    decision = getattr(payload, "decision_artifacts", None)
    execution = getattr(payload, "execution", None)
    return {
        "equity_curve": frame_snapshot(getattr(payload, "equity_curve", None)),
        "decision.backtest_summary": frame_snapshot(getattr(decision, "backtest_summary_df", None)),
        "decision.input_report": frame_snapshot(getattr(decision, "input_report_df", None)),
        "decision.selected": frame_snapshot(getattr(decision, "selected_df", None)),
        "decision.candidate": frame_snapshot(getattr(decision, "candidate_df", None)),
        "decision.daily_summary": frame_snapshot(getattr(decision, "daily_summary_df", None)),
        "decision.topn_segments": frame_snapshot(
            _optional_frame(_topn_segment_frame(decision, "topn_trade_segments_df"))
        ),
        "decision.topn_segments_summary": frame_snapshot(
            _optional_frame(_topn_segment_frame(decision, "topn_trade_segments_summary_df"))
        ),
        "execution.trading_frames": frame_mapping_snapshot(getattr(execution, "trading_frames", None)),
        "execution.processed_frames": frame_mapping_snapshot(getattr(execution, "processed_frames", None)),
        "execution.trade_segments": frame_snapshot(getattr(execution, "trade_segments_df", None)),
        "execution.trade_segments_summary": frame_snapshot(
            getattr(execution, "trade_segments_summary_df", None)
        ),
        "execution.risk_control_summary": frame_snapshot(
            getattr(execution, "risk_control_summary_df", None)
        ),
        "execution.risk_control_events": frame_snapshot(
            getattr(execution, "risk_control_events_df", None)
        ),
        "execution.cost_summary": frame_snapshot(getattr(execution, "cost_summary_df", None)),
        "execution.orders": frame_snapshot(getattr(execution, "orders_df", None)),
        "execution.fills": frame_snapshot(getattr(execution, "fills_df", None)),
        "execution.risk_orders": frame_snapshot(getattr(execution, "risk_orders_df", None)),
        "execution.risk_fills": frame_snapshot(getattr(execution, "risk_fills_df", None)),
        "execution.rejections": frame_snapshot(getattr(execution, "rejections_df", None)),
        "execution.daily_state": frame_snapshot(getattr(execution, "daily_state_df", None)),
        "execution.positions": frame_snapshot(getattr(execution, "positions_df", None)),
    }


def _metric_payload(owner: object, names: tuple[str, ...]) -> dict[str, object]:
    return {name: _canonical_value(getattr(owner, name, None)) for name in names}


def release_result_snapshot(result: object, *, engine_id: str) -> dict[str, object]:
    current = hasattr(result, "request") and hasattr(result, "payload")
    metric_names = (
        "final_net_value",
        "max_drawdown",
        "actual_segment_trade_count",
        "actual_segment_avg_trade_return",
        "actual_segment_win_rate",
    )
    if current:
        request = getattr(result, "request")
        payload = getattr(result, "payload")
        metrics = getattr(payload, "metrics", None)
        mode = str(getattr(request, "mode", ""))
        signal_stock_count = int(getattr(request, "signal_stock_count", 0) or 0)
        frames = _current_frames(result)
        schema_version = int(getattr(result, "schema_version", 0) or 0)
    else:
        metrics = result
        mode = str(getattr(result, "mode", ""))
        signal_stock_count = int(getattr(result, "signal_stock_count", 0) or 0)
        frames = _legacy_frames(result)
        schema_version = 1
    return {
        "protocol_schema_version": PROTOCOL_SCHEMA_VERSION,
        "result_schema_version": schema_version,
        "engine_id": str(engine_id),
        "mode": mode,
        "signal_stock_count": signal_stock_count,
        "metrics": _metric_payload(metrics, metric_names),
        "frames": {name: frames.get(name, {"present": False}) for name in _FRAME_NAMES},
    }


def load_deviation_ledger(path: Path) -> tuple[dict[str, object], ...]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1 or not isinstance(payload.get("entries"), list):
        raise ValueError("D4 deviation ledger must use schema_version=1 with an entries list")
    entries = tuple(dict(item) for item in payload["entries"] if isinstance(item, dict))
    if len(entries) != len(payload["entries"]):
        raise ValueError("D4 deviation ledger entries must all be objects")
    return entries


def _matching_deviation(
    entries: tuple[dict[str, object], ...],
    *,
    engine_id: str,
    kind: str,
    name: str,
) -> dict[str, object] | None:
    for entry in entries:
        match = entry.get("match")
        engines = entry.get("engines")
        if not bool(entry.get("closed")) or not isinstance(match, Mapping):
            continue
        if not isinstance(engines, list) or engine_id not in engines:
            continue
        if match.get("kind") == kind and match.get("name") == name:
            return entry
    return None


def _approved_scalar_difference(
    entry: dict[str, object] | None,
    baseline: object,
    candidate: object,
) -> bool:
    if entry is None:
        return False
    match = entry["match"]
    return match.get("baseline") == baseline and match.get("candidate") == candidate


def _approved_missing_frame(
    entry: dict[str, object] | None,
    *,
    baseline: dict[str, object],
    candidate: dict[str, object],
    candidate_frames: Mapping[str, dict[str, object]],
) -> bool:
    if entry is None:
        return False
    match = entry["match"]
    if match.get("baseline") != baseline.get("present"):
        return False
    if match.get("candidate") != candidate.get("present"):
        return False
    if "candidate_rows" in entry and entry["candidate_rows"] != candidate.get("row_count"):
        return False
    equals_name = entry.get("candidate_equals")
    if equals_name is not None:
        peer = candidate_frames.get(str(equals_name), {})
        if candidate.get("sha256") != peer.get("sha256"):
            return False
    return True


def _compare_scalar(
    failures: list[dict[str, object]],
    approved: list[str],
    *,
    engine_id: str,
    name: str,
    baseline: object,
    candidate: object,
    entries: tuple[dict[str, object], ...],
) -> None:
    if baseline == candidate:
        return
    entry = _matching_deviation(entries, engine_id=engine_id, kind="scalar", name=name)
    if _approved_scalar_difference(entry, baseline, candidate):
        approved.append(str(entry.get("id")))
        return
    failures.append({"kind": "scalar_mismatch", "name": name, "baseline": baseline, "candidate": candidate})


def _compare_frame(
    failures: list[dict[str, object]],
    approved: list[str],
    *,
    engine_id: str,
    name: str,
    baseline: dict[str, object],
    candidate: dict[str, object],
    candidate_frames: Mapping[str, dict[str, object]],
    entries: tuple[dict[str, object], ...],
) -> None:
    if baseline == candidate:
        return
    if baseline.get("present") != candidate.get("present"):
        entry = _matching_deviation(entries, engine_id=engine_id, kind="frame_missing", name=name)
        if _approved_missing_frame(
            entry,
            baseline=baseline,
            candidate=candidate,
            candidate_frames=candidate_frames,
        ):
            approved.append(str(entry.get("id")))
            return
    failures.append(
        {
            "kind": "frame_mismatch",
            "name": name,
            "baseline": baseline,
            "candidate": candidate,
        }
    )


def compare_release_snapshots(
    baseline: Mapping[str, object],
    candidate: Mapping[str, object],
    *,
    deviations: tuple[dict[str, object], ...],
) -> dict[str, object]:
    engine_id = str(candidate.get("engine_id") or "")
    wrapper_requirements = (
        ("baseline", "protocol_schema_version", baseline, PROTOCOL_SCHEMA_VERSION),
        ("candidate", "protocol_schema_version", candidate, PROTOCOL_SCHEMA_VERSION),
        ("baseline", "result_schema_version", baseline, 1),
        ("candidate", "result_schema_version", candidate, 2),
    )
    failures: list[dict[str, object]] = [
        {
            "kind": "wrapper_schema_mismatch",
            "release": release,
            "name": name,
            "expected": expected,
            "actual": payload.get(name),
        }
        for release, name, payload, expected in wrapper_requirements
        if payload.get(name) != expected
    ]
    approved: list[str] = []
    _compare_scalar(
        failures,
        approved,
        engine_id=engine_id,
        name="engine_id",
        baseline=baseline.get("engine_id"),
        candidate=candidate.get("engine_id"),
        entries=deviations,
    )
    _compare_scalar(
        failures,
        approved,
        engine_id=engine_id,
        name="mode",
        baseline=baseline.get("mode"),
        candidate=candidate.get("mode"),
        entries=deviations,
    )
    _compare_scalar(
        failures,
        approved,
        engine_id=engine_id,
        name="signal_stock_count",
        baseline=baseline.get("signal_stock_count"),
        candidate=candidate.get("signal_stock_count"),
        entries=deviations,
    )
    baseline_metrics = baseline.get("metrics") if isinstance(baseline.get("metrics"), Mapping) else {}
    candidate_metrics = candidate.get("metrics") if isinstance(candidate.get("metrics"), Mapping) else {}
    for name in sorted(set(baseline_metrics) | set(candidate_metrics), key=str.casefold):
        _compare_scalar(
            failures,
            approved,
            engine_id=engine_id,
            name=f"metrics.{name}",
            baseline=baseline_metrics.get(name),
            candidate=candidate_metrics.get(name),
            entries=deviations,
        )
    baseline_frames = baseline.get("frames") if isinstance(baseline.get("frames"), Mapping) else {}
    candidate_frames = candidate.get("frames") if isinstance(candidate.get("frames"), Mapping) else {}
    for name in _FRAME_NAMES:
        _compare_frame(
            failures,
            approved,
            engine_id=engine_id,
            name=name,
            baseline=dict(baseline_frames.get(name) or {"present": False}),
            candidate=dict(candidate_frames.get(name) or {"present": False}),
            candidate_frames=candidate_frames,
            entries=deviations,
        )
    return {
        "ok": not failures,
        "engine_id": engine_id,
        "approved_deviations": sorted(set(approved), key=str.casefold),
        "failures": failures,
    }


__all__ = [
    "FLOAT_DECIMAL_PLACES", "PROTOCOL_SCHEMA_VERSION", "compare_release_snapshots",
    "frame_mapping_snapshot", "frame_snapshot", "load_deviation_ledger", "release_result_snapshot",
]
