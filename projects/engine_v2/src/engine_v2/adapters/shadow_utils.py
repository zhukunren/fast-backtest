"""Shared helpers for Engine V2 shadow adapter modules."""
from __future__ import annotations

import json
import math
import sys
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[3]
REPO_ROOT = Path(__file__).resolve().parents[5]


_MISSING = object()


def _resolve_path(root: Mapping[str, Any] | Sequence[Any] | Any, path: str) -> Any:
    current: Any = root
    for segment in path.split("."):
        if not segment:
            return _MISSING
        name = ""
        index_tokens: list[int] = []
        cursor = 0
        while cursor < len(segment):
            char = segment[cursor]
            if char == "[":
                closing = segment.find("]", cursor)
                if closing == -1:
                    return _MISSING
                token = segment[cursor + 1 : closing]
                if not token.isdigit():
                    return _MISSING
                index_tokens.append(int(token))
                cursor = closing + 1
                continue
            name += char
            cursor += 1
        if name:
            if not isinstance(current, Mapping) or name not in current:
                return _MISSING
            current = current[name]
        for index in index_tokens:
            if not isinstance(current, Sequence) or isinstance(current, (str, bytes)):
                return _MISSING
            if index >= len(current):
                return _MISSING
            current = current[index]
    return current


def _evidence_matches(*, actual: Any, expected: Any, comparison: str) -> bool:
    if actual is _MISSING:
        return False
    if comparison == "equals":
        return _values_match(actual, expected)
    if comparison == "at_least":
        try:
            return float(actual) >= float(expected)
        except (TypeError, ValueError):
            return False
    return False


def _values_match(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        if any(math.isnan(float(value)) for value in (left, right)):
            return math.isnan(float(left)) and math.isnan(float(right))
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-9)
    return left == right


def _serialize_v1_curve(equity_curve: pd.DataFrame) -> list[dict[str, Any]]:
    if equity_curve.empty:
        return []
    normalized = equity_curve.copy()
    if "trade_date" in normalized.columns:
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
    elif isinstance(normalized.index, pd.DatetimeIndex):
        normalized = normalized.reset_index(names="trade_date")
    else:
        raise ValueError("V1 equity curve must expose trade_date or DatetimeIndex.")
    records = []
    for row in normalized.to_dict(orient="records"):
        records.append(
            {
                "trade_date": _to_jsonable(row.get("trade_date")),
                "equity": _coerce_numeric(row.get("equity")),
                "position": _coerce_numeric(row.get("position")),
                "daily_return": _coerce_numeric(row.get("daily_return")),
            }
        )
    return records


def _frame_to_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    if frame.empty:
        return []
    return [_to_jsonable(record) for record in frame.to_dict(orient="records")]


def _ensure_repo_root_on_sys_path() -> None:
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))


def _sorted_counter_dict(counter: Mapping[str, int]) -> dict[str, int]:
    return {
        key: int(counter[key])
        for key in sorted(counter, key=str.casefold)
    }


def _relative_manifest_path(path: Path, *, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(_to_jsonable(payload), ensure_ascii=True, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _coerce_numeric(value: Any) -> float | None:
    if value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(numeric) or math.isinf(numeric):
        return None
    return float(numeric)


def _to_jsonable(value: Any) -> Any:
    if value is _MISSING:
        return "<missing>"
    if value is None:
        return None
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (datetime, date, pd.Timestamp)):
        timestamp = pd.Timestamp(value)
        if pd.isna(timestamp):
            return None
        return timestamp.strftime("%Y-%m-%d")
    if is_dataclass(value):
        return _to_jsonable(asdict(value))
    if isinstance(value, pd.DataFrame):
        return [_to_jsonable(item) for item in value.to_dict(orient="records")]
    if isinstance(value, pd.Series):
        return _to_jsonable(value.to_dict())
    if isinstance(value, Mapping):
        return {str(key): _to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_to_jsonable(item) for item in value]
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return float(value)
    return value

__all__ = [
    "PROJECT_ROOT",
    "REPO_ROOT",
    "_MISSING",
    "_coerce_numeric",
    "_ensure_repo_root_on_sys_path",
    "_evidence_matches",
    "_frame_to_records",
    "_relative_manifest_path",
    "_resolve_path",
    "_serialize_v1_curve",
    "_sorted_counter_dict",
    "_to_jsonable",
    "_values_match",
    "_write_json",
]
