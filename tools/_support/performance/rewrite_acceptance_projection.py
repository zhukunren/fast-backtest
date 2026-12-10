"""Stable financial result projection for rewrite acceptance reports."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from pathlib import Path

_NON_FINANCIAL_COLUMNS = frozenset(
    {
        "_t_read_sec",
        "_t_signal_builder_sec",
        "_t_state_machine_sec",
        "_t1_shift_cnt",
        "_t1_shift_fail_cnt",
        "_warmup_shortfall",
    }
)
_UNHANDLED = object()


def _canonical_numpy_value(value: object) -> object:
    try:
        import numpy as np
    except ImportError:
        return _UNHANDLED
    if isinstance(value, np.ndarray):
        return {
            "__ndarray__": True,
            "dtype": str(value.dtype),
            "shape": list(value.shape),
            "values": _canonical_financial_value(value.tolist()),
        }
    if isinstance(value, np.generic):
        return _canonical_financial_value(value.item())
    return _UNHANDLED


def _canonical_pandas_value(value: object) -> object:
    try:
        import pandas as pd
    except ImportError:
        return _UNHANDLED
    if value is pd.NA:
        return {"__missing__": "NA"}
    if value is pd.NaT:
        return {"__timestamp__": "NaT"}
    if isinstance(value, pd.Timestamp):
        return {"__timestamp__": value.isoformat()}
    if not isinstance(value, pd.DataFrame):
        return _UNHANDLED
    columns = [column for column in value.columns if str(column) not in _NON_FINANCIAL_COLUMNS]
    filtered = value.loc[:, columns]
    rows = [
        {str(column): _canonical_financial_value(item) for column, item in zip(filtered.columns, row)}
        for row in filtered.itertuples(index=False, name=None)
    ]
    return {
        "__dataframe__": True,
        "columns": [str(column) for column in filtered.columns],
        "dtypes": [str(dtype) for dtype in filtered.dtypes],
        "index": _canonical_financial_value(value.index.tolist()),
        "rows": rows,
    }


def _canonical_financial_value(value: object) -> object:
    """Convert result objects into a stable, row-order-preserving payload."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if math.isnan(value):
            return {"__float__": "nan"}
        if math.isinf(value):
            return {"__float__": "-inf" if value < 0 else "inf"}
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {
            str(key): _canonical_financial_value(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
        }
    if isinstance(value, (list, tuple)):
        return [_canonical_financial_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return [_canonical_financial_value(item) for item in sorted(value, key=lambda item: repr(item).casefold())]
    normalized = _canonical_numpy_value(value)
    if normalized is not _UNHANDLED:
        return normalized
    normalized = _canonical_pandas_value(value)
    if normalized is not _UNHANDLED:
        return normalized
    if is_dataclass(value):
        return {field.name: _canonical_financial_value(getattr(value, field.name)) for field in fields(value)}
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        try:
            return _canonical_financial_value(to_dict())
        except Exception:
            pass
    return str(value)


def financial_payload_from_result(result: object) -> dict[str, object]:
    """Project the financial parts of a schema-v2 RunResult."""
    payload = getattr(result, "payload", None)
    output: dict[str, object] = {
        "request": _canonical_financial_value(getattr(result, "request", None)),
        "payload_type": type(payload).__name__ if payload is not None else "",
    }
    if payload is None:
        return output
    for name in ("engine_id", "equity_curve", "metrics", "summary_df", "frame"):
        value = getattr(payload, name, None)
        if value is not None:
            output[name] = _canonical_financial_value(value)

    artifacts = getattr(payload, "decision_artifacts", None)
    if artifacts is not None:
        output["decision_artifacts"] = {
            name: _canonical_financial_value(getattr(artifacts, name, None))
            for name in (
                "backtest_summary_df",
                "input_report_df",
                "selected_df",
                "candidate_df",
                "daily_summary_df",
                "topn_segments",
            )
            if getattr(artifacts, name, None) is not None
        }

    execution = getattr(payload, "execution", None)
    if execution is not None:
        execution_fields = (
            "equity_curve",
            "trading_frames",
            "processed_frames",
            "orders_df",
            "fills_df",
            "risk_orders_df",
            "risk_fills_df",
            "rejections_df",
            "daily_state_df",
            "daily_position_snapshots",
            "positions_df",
            "trade_segments_df",
            "trade_segments_summary_df",
            "risk_control_summary_df",
            "risk_control_events_df",
            "cost_summary_df",
        )
        output["execution"] = {
            name: _canonical_financial_value(getattr(execution, name, None))
            for name in execution_fields
            if getattr(execution, name, None) is not None
        }
        actions = getattr(execution, "corporate_actions", ())
        if actions:
            output["execution"]["corporate_actions"] = _canonical_financial_value(actions)
    return output


def financial_digest_from_result(result: object) -> tuple[str, dict[str, object]]:
    """Return an exact digest and the payload used to compute it."""
    payload = financial_payload_from_result(result)
    encoded = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest(), payload


__all__ = ["financial_digest_from_result", "financial_payload_from_result"]
