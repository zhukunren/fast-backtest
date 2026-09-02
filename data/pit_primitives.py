"""Primitive schema and frame validation for point-in-time datasets."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import pandas as pd

from core.invariants import assert_price_frame_preserved
from core.research_identity import stable_hash


PIT_CONTRACT_SCHEMA_VERSION = 1
PIT_DATE_COLUMNS = ("effective_from", "effective_to", "available_at")
_STOCK_CODE_KEYS = frozenset({"stock_code", "ts_code", "symbol", "ticker"})


class PITContractError(ValueError):
    """Raised when a point-in-time dataset cannot be used safely."""


def _string_tuple(value: Any, *, field_name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        values = value.split(",")
    elif isinstance(value, Iterable):
        values = list(value)
    else:
        raise PITContractError(f"{field_name} must be a sequence or comma-separated string")
    output: list[str] = []
    seen: set[str] = set()
    for item in values:
        name = str(item or "").strip()
        if not name:
            continue
        folded = name.casefold()
        if folded in seen:
            raise PITContractError(f"{field_name} contains duplicate column: {name}")
        seen.add(folded)
        output.append(name)
    return tuple(output)


@dataclass(frozen=True, slots=True)
class PITDatasetSpec:
    """Schema and bitemporal date semantics for one PIT dataset."""

    name: str
    key_columns: tuple[str, ...] = ("stock_code",)
    value_columns: tuple[str, ...] = ()
    effective_from_column: str = "effective_from"
    effective_to_column: str = "effective_to"
    available_at_column: str = "available_at"
    required: bool = True
    allow_open_ended: bool = True

    @classmethod
    def from_value(cls, value: Mapping[str, Any] | PITDatasetSpec) -> PITDatasetSpec:
        if isinstance(value, cls):
            return value
        if not isinstance(value, Mapping):
            raise PITContractError("PIT dataset spec must be a mapping")
        name = str(value.get("name") or value.get("dataset") or "").strip()
        if not name:
            raise PITContractError("PIT dataset spec name is required")
        key_columns = _string_tuple(value.get("key_columns", ("stock_code",)), field_name="key_columns")
        if not key_columns:
            raise PITContractError("PIT dataset spec key_columns must not be empty")
        value_columns = _string_tuple(
            value.get("value_columns", value.get("fields", ())),
            field_name="value_columns",
        )
        dates = {
            "effective_from_column": str(value.get("effective_from_column", "effective_from") or "").strip(),
            "effective_to_column": str(value.get("effective_to_column", "effective_to") or "").strip(),
            "available_at_column": str(value.get("available_at_column", "available_at") or "").strip(),
        }
        if any(not column for column in dates.values()):
            raise PITContractError("PIT effective_from/effective_to/available_at column names are required")
        all_columns = [*key_columns, *value_columns, *dates.values()]
        if len({column.casefold() for column in all_columns}) != len(all_columns):
            raise PITContractError("PIT dataset spec columns overlap")
        required = value.get("required", True)
        allow_open_ended = value.get("allow_open_ended", True)
        if not isinstance(required, bool) or not isinstance(allow_open_ended, bool):
            raise PITContractError("PIT dataset spec required/allow_open_ended must be bool")
        return cls(
            name=name,
            key_columns=key_columns,
            value_columns=value_columns,
            required=required,
            allow_open_ended=allow_open_ended,
            **dates,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": PIT_CONTRACT_SCHEMA_VERSION,
            "name": self.name,
            "key_columns": list(self.key_columns),
            "value_columns": list(self.value_columns),
            "effective_from_column": self.effective_from_column,
            "effective_to_column": self.effective_to_column,
            "available_at_column": self.available_at_column,
            "required": self.required,
            "allow_open_ended": self.allow_open_ended,
        }


def parse_pit_dates(
    values: pd.Series,
    *,
    source: str,
    column: str,
    allow_missing: bool,
) -> pd.Series:
    raw = values.copy()
    missing = raw.isna() | raw.astype(str).str.strip().str.casefold().isin(
        {"", "nat", "none", "null", "nan"}
    )
    parsed = pd.to_datetime(raw, errors="coerce", utc=True).dt.tz_convert(None).dt.normalize()
    invalid = parsed.isna() & ~missing
    if invalid.any():
        sample = raw.loc[invalid].head(5).tolist()
        raise PITContractError(f"{source}.{column} contains invalid dates: {sample}")
    if not allow_missing and missing.any():
        raise PITContractError(f"{source}.{column} contains missing dates")
    return parsed


def normalize_pit_keys(values: pd.Series, *, column: str, source: str) -> pd.Series:
    if values.isna().any():
        raise PITContractError(f"{source}.{column} contains null PIT keys")
    normalized = values.astype("string").str.strip()
    if column.casefold() in _STOCK_CODE_KEYS:
        normalized = normalized.str.upper()
    if normalized.eq("").any() or normalized.isna().any():
        raise PITContractError(f"{source}.{column} contains empty PIT keys")
    return normalized.astype(object)


def json_safe(value: Any) -> Any:
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {
            str(key): json_safe(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
        }
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        missing = False
    if not hasattr(missing, "__len__") and bool(missing):
        return None
    return value


def validate_pit_frame(
    frame: pd.DataFrame,
    spec: PITDatasetSpec | Mapping[str, Any],
    *,
    source: str = "pit",
) -> pd.DataFrame:
    """Validate and canonically sort one versioned PIT frame."""
    parsed = PITDatasetSpec.from_value(spec)
    if not isinstance(frame, pd.DataFrame):
        raise PITContractError(f"{source} must be a pandas.DataFrame")
    required_columns = {
        *parsed.key_columns,
        *parsed.value_columns,
        parsed.effective_from_column,
        parsed.effective_to_column,
        parsed.available_at_column,
    }
    missing = sorted(required_columns - set(frame.columns), key=str.casefold)
    if missing:
        raise PITContractError(f"{source} is missing PIT columns: {missing}")
    if frame.empty:
        if parsed.required:
            raise PITContractError(f"required PIT dataset is empty: {parsed.name}")
        return frame.copy()

    out = frame.copy()
    for column in parsed.key_columns:
        out[column] = normalize_pit_keys(out[column], column=column, source=source)
    out[parsed.effective_from_column] = parse_pit_dates(
        out[parsed.effective_from_column],
        source=source,
        column=parsed.effective_from_column,
        allow_missing=False,
    )
    out[parsed.available_at_column] = parse_pit_dates(
        out[parsed.available_at_column],
        source=source,
        column=parsed.available_at_column,
        allow_missing=False,
    )
    out[parsed.effective_to_column] = parse_pit_dates(
        out[parsed.effective_to_column],
        source=source,
        column=parsed.effective_to_column,
        allow_missing=parsed.allow_open_ended,
    )

    end = out[parsed.effective_to_column]
    reversed_rows = end.notna() & end.lt(out[parsed.effective_from_column])
    if reversed_rows.any():
        sample = out.loc[reversed_rows, list(parsed.key_columns)].head(5).to_dict(orient="records")
        raise PITContractError(f"{source} contains invalid effective interval: {sample}")
    duplicate_columns = [
        *parsed.key_columns,
        parsed.effective_from_column,
        parsed.effective_to_column,
        parsed.available_at_column,
    ]
    if out.duplicated(subset=duplicate_columns, keep=False).any():
        sample = out.loc[out.duplicated(subset=duplicate_columns, keep=False), duplicate_columns]
        raise PITContractError(f"{source} contains duplicate PIT keys: {sample.head(5).to_dict(orient='records')}")
    if "trade_date" in out.columns:
        trade_dates = parse_pit_dates(
            out["trade_date"],
            source=source,
            column="trade_date",
            allow_missing=False,
        )
        future = out[parsed.available_at_column].gt(trade_dates)
        if future.any():
            raise PITContractError(f"{source}.available_at must be <= trade_date; rows={int(future.sum())}")
    sort_columns = [
        *parsed.key_columns,
        parsed.effective_from_column,
        parsed.available_at_column,
        parsed.effective_to_column,
    ]
    return out.sort_values(sort_columns, kind="mergesort").reset_index(drop=True)


def frame_identity(frame: pd.DataFrame, spec: PITDatasetSpec) -> dict[str, Any]:
    return {
        "name": spec.name,
        "rows": int(len(frame)),
        "identity_hash": stable_hash(
            {"spec": spec.to_dict(), "rows": [json_safe(row) for row in frame.to_dict(orient="records")]}
        ),
    }


def assert_panel_preserved(expected, actual: pd.DataFrame, *, source: str) -> None:
    assert_price_frame_preserved(expected, actual, source=source, error_cls=PITContractError)


__all__ = [
    "PIT_CONTRACT_SCHEMA_VERSION",
    "PIT_DATE_COLUMNS",
    "PITContractError",
    "PITDatasetSpec",
    "assert_panel_preserved",
    "frame_identity",
    "json_safe",
    "normalize_pit_keys",
    "parse_pit_dates",
    "validate_pit_frame",
]
