"""Schema and payload validation for Web cache generations."""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from backtest.artifacts import ArtifactGenerationError, GenerationSnapshot
from core.contracts.artifacts import ARTIFACT_SCHEMA_VERSION

_BENCHMARK_TEXT_FIELDS = ("benchmark_name", "benchmark_code", "benchmark_label", "benchmark_source_code")
_BENCHMARK_CURVE_FIELDS = ("benchmark_net_value", "excess_net_value")

_TRADE_FIELDS = {
    "records": list,
    "execution_records": list,
    "order_records": list,
    "diagnostics": Mapping,
    "execution_meta": Mapping,
    "order_meta": Mapping,
    "fills_ledger": Mapping,
    "latest_signals": Mapping,
}


def read_payload(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ArtifactGenerationError(f"cannot read Web cache artifact JSON: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ArtifactGenerationError(f"Web cache artifact root must be an object: {path}")
    return payload


def meta_status(payload: Mapping[str, Any] | None) -> str:
    if not isinstance(payload, Mapping):
        return ""
    extra = payload.get("extra")
    extra_status = extra.get("status") if isinstance(extra, Mapping) else None
    return str(extra_status or "").strip() or str(payload.get("status") or "").strip()


def meta_error(payload: Mapping[str, Any] | None) -> str:
    if not isinstance(payload, Mapping):
        return ""
    for source in (payload, payload.get("extra")):
        if isinstance(source, Mapping):
            for key in ("error", "reason", "message"):
                value = str(source.get(key) or "").strip()
                if value:
                    return value
    return ""


def _require_list(payload: Mapping[str, Any], key: str, *, filename: str) -> list[Any]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise ArtifactGenerationError(f"Web cache {filename} requires list field: {key}")
    return value


def _require_object(payload: Mapping[str, Any], key: str, *, filename: str) -> Mapping[str, Any]:
    value = payload.get(key)
    if not isinstance(value, Mapping):
        raise ArtifactGenerationError(f"Web cache {filename} requires object field: {key}")
    return value


def _normalize_cache_date(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except ValueError:
        return None


def _validate_numeric_series(
    values: list[Any], *, filename: str, key: str, expected_length: int, strictly_positive: bool = False
) -> list[float]:
    if len(values) != expected_length:
        raise ArtifactGenerationError(f"Web cache {filename} field length mismatch: {key}")
    normalized: list[float] = []
    for value in values:
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ArtifactGenerationError(
                f"Web cache {filename} field contains a non-numeric value: {key}={value!r}"
            ) from exc
        if not math.isfinite(number):
            raise ArtifactGenerationError(f"Web cache {filename} field contains a non-finite value: {key}={value!r}")
        if strictly_positive and number <= 0:
            raise ArtifactGenerationError(f"Web cache {filename} field must be positive: {key}={value!r}")
        normalized.append(number)
    return normalized


def _normalize_net_value_payload_or_raise(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize one net-value artifact for all Web consumers."""
    filename = "net_value.json"
    dates = _require_list(payload, "dates", filename=filename)
    values = _require_list(payload, "net_value", filename=filename)
    if not dates or len(dates) != len(values):
        raise ArtifactGenerationError("Web cache net_value dates and values must be non-empty and aligned")
    normalized_dates = [_normalize_cache_date(value) for value in dates]
    if any(value is None for value in normalized_dates):
        raise ArtifactGenerationError("Web cache net_value contains an invalid date")
    if any(
        not isinstance(raw, str) or raw != normalized for raw, normalized in zip(dates, normalized_dates, strict=True)
    ):
        raise ArtifactGenerationError("Web cache net_value dates must use canonical YYYY-MM-DD format")
    canonical_dates = [value for value in normalized_dates if value is not None]
    if canonical_dates != sorted(set(canonical_dates)):
        raise ArtifactGenerationError("Web cache net_value dates must be unique and strictly increasing")
    normalized_values = _validate_numeric_series(
        values, filename=filename, key="net_value", expected_length=len(dates), strictly_positive=True
    )
    normalized: dict[str, Any] = dict(payload)
    normalized["dates"] = canonical_dates
    normalized["net_value"] = normalized_values
    for key in ("drawdown", "utilization", *_BENCHMARK_CURVE_FIELDS):
        if key in payload:
            normalized[key] = _validate_numeric_series(
                _require_list(payload, key, filename=filename), filename=filename, key=key, expected_length=len(dates)
            )
    portfolios = payload.get("portfolios")
    if portfolios is not None:
        if not isinstance(portfolios, Mapping):
            raise ArtifactGenerationError("Web cache net_value portfolios must be an object")
        normalized_portfolios: dict[str, list[float]] = {}
        for key, raw_series in portfolios.items():
            if not isinstance(raw_series, list):
                raise ArtifactGenerationError(f"Web cache net_value portfolio must be a list: {key}")
            normalized_portfolios[str(key)] = _validate_numeric_series(
                raw_series,
                filename=filename,
                key=f"portfolios.{key}",
                expected_length=len(dates),
                strictly_positive=True,
            )
        normalized["portfolios"] = normalized_portfolios
    return normalized


def normalize_net_value_payload(payload: Any) -> dict[str, Any] | None:
    """Return a reader-safe net-value payload, or ``None`` when invalid.

    The generation publisher uses the raising validator below; readers use
    this boundary so both paths enforce exactly the same schema and numeric
    normalization rules.
    """
    if not isinstance(payload, Mapping):
        return None
    try:
        return _normalize_net_value_payload_or_raise(payload)
    except ArtifactGenerationError:
        return None


def _validate_net_value_payload(payload: Mapping[str, Any]) -> None:
    _normalize_net_value_payload_or_raise(payload)


def _normalize_benchmark_fields(payload: Mapping[str, Any], *, date_count: int) -> dict[str, Any]:
    filename = "benchmark.json"
    fields: dict[str, Any] = {}
    for key in _BENCHMARK_TEXT_FIELDS:
        value = payload.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ArtifactGenerationError(f"Web cache {filename} requires text field: {key}")
        fields[key] = value
    for key in _BENCHMARK_CURVE_FIELDS:
        fields[key] = _validate_numeric_series(
            _require_list(payload, key, filename=filename), filename=filename, key=key, expected_length=date_count
        )
    return fields


def normalize_benchmark_fields(payload: Mapping[str, Any] | None, *, dates: list[str]) -> dict[str, Any]:
    if payload is None or payload.get("dates") != dates:
        return {}
    try:
        return _normalize_benchmark_fields(payload, date_count=len(dates))
    except ArtifactGenerationError:
        return {}


def _require_finite_number(value: Any, *, filename: str, field: str) -> None:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ArtifactGenerationError(f"Web cache {filename} requires numeric field: {field}") from exc
    if not math.isfinite(number):
        raise ArtifactGenerationError(f"Web cache {filename} field must be finite: {field}")


def _validate_dynamic_target_weight_payload(payload: Mapping[str, Any], *, dates: list[Any]) -> None:
    filename = "daily_holdings.json"
    dynamic = payload.get("dynamic_portfolio")
    if not isinstance(dynamic, Mapping):
        raise ArtifactGenerationError("Web cache daily_holdings.json dynamic_portfolio must be an object")
    if dynamic.get("schema_version") != 1:
        raise ArtifactGenerationError("Web cache daily_holdings.json dynamic_portfolio schema_version is unsupported")
    if dynamic.get("mode") != "target_weight":
        raise ArtifactGenerationError("Web cache daily_holdings.json dynamic_portfolio mode is invalid")
    snapshots = dynamic.get("snapshots_by_date")
    if not isinstance(snapshots, Mapping):
        raise ArtifactGenerationError(
            "Web cache daily_holdings.json dynamic_portfolio snapshots_by_date must be an object"
        )
    date_keys = {str(value) for value in dates}
    for raw_date, snapshot in snapshots.items():
        date_key = str(raw_date)
        if _normalize_cache_date(date_key) != date_key or date_key not in date_keys:
            raise ArtifactGenerationError("Web cache daily_holdings.json dynamic target snapshot date is invalid")
        if not isinstance(snapshot, Mapping):
            raise ArtifactGenerationError("Web cache daily_holdings.json dynamic target snapshot must be an object")
        rows = snapshot.get("rows")
        cash = snapshot.get("cash")
        deviation = snapshot.get("deviation")
        if not isinstance(rows, list) or not isinstance(cash, Mapping) or not isinstance(deviation, Mapping):
            raise ArtifactGenerationError("Web cache daily_holdings.json dynamic target snapshot is incomplete")
        for index, row in enumerate(rows):
            if not isinstance(row, Mapping) or not str(row.get("stock_code") or "").strip():
                raise ArtifactGenerationError("Web cache daily_holdings.json dynamic target row has no stock_code")
            for field in ("target_weight", "actual_weight", "weight_deviation"):
                _require_finite_number(
                    row.get(field), filename=filename, field=f"dynamic_portfolio.rows[{index}].{field}"
                )
        for field in ("target_weight", "actual_weight", "weight_deviation"):
            _require_finite_number(cash.get(field), filename=filename, field=f"dynamic_portfolio.cash.{field}")
        for field in ("absolute_weight", "under_target_weight", "over_target_weight"):
            _require_finite_number(
                deviation.get(field), filename=filename, field=f"dynamic_portfolio.deviation.{field}"
            )
        if not isinstance(deviation.get("reasons"), list):
            raise ArtifactGenerationError("Web cache daily_holdings.json dynamic target reasons must be a list")


def _validate_trade_payload(payload: Mapping[str, Any]) -> None:
    if not any(key in payload for key in _TRADE_FIELDS):
        raise ArtifactGenerationError("Web cache trades requires at least one supported data field")
    for key, field_type in _TRADE_FIELDS.items():
        if key in payload and not isinstance(payload.get(key), field_type):
            expected = "a list" if field_type is list else "an object"
            raise ArtifactGenerationError(f"Web cache trades.json field must be {expected}: {key}")
    latest_signals = payload.get("latest_signals")
    if not isinstance(latest_signals, Mapping):
        return
    if not isinstance(latest_signals.get("missing_code"), bool):
        raise ArtifactGenerationError("Web cache trades.json latest_signals requires boolean missing_code")
    for side in ("buy", "sell"):
        signal = latest_signals.get(side)
        if (
            not isinstance(signal, Mapping)
            or not isinstance(signal.get("date"), str)
            or not isinstance(signal.get("items"), list)
        ):
            raise ArtifactGenerationError(f"Web cache trades.json latest_signals has invalid {side} summary")
        if any(not isinstance(item, Mapping) or not str(item.get("code") or "").strip() for item in signal["items"]):
            raise ArtifactGenerationError(f"Web cache trades.json latest_signals has an invalid {side} item")


def _validate_payload_contract(payload: Mapping[str, Any], spec: Any) -> None:
    filename = str(spec.filename)
    if filename == "meta.json":
        status = meta_status(payload)
        if status not in {"completed", "no_signal", "failed", "config_failed", "error"}:
            raise ArtifactGenerationError(f"Web cache meta has invalid status: {status!r}")
        return
    if filename == "net_value.json":
        _validate_net_value_payload(payload)
        return
    if filename == "benchmark.json":
        dates = _require_list(payload, "dates", filename=filename)
        if not dates:
            raise ArtifactGenerationError(f"Web cache {filename} requires non-empty dates")
        _normalize_benchmark_fields(payload, date_count=len(dates))
        return
    if filename == "daily_holdings.json":
        dates = _require_list(payload, "dates", filename=filename)
        for key in ("holdings_by_date", "summary_by_date"):
            _require_object(payload, key, filename=filename)
        if "dynamic_portfolio" in payload:
            if payload.get("portfolio_mode") != "target_weight":
                raise ArtifactGenerationError("Web cache daily_holdings.json dynamic portfolio_mode is invalid")
            _validate_dynamic_target_weight_payload(payload, dates=dates)
        return
    if filename in {"positions.json", "position_changes.json"}:
        _require_list(payload, "records", filename=filename)
        return
    if filename == "trades.json":
        _validate_trade_payload(payload)
        return
    if filename == "market_state.json":
        _require_object(payload, "states", filename=filename)
        _require_list(payload, "observations", filename=filename)


def validate_payload(path: Path, spec: Any) -> dict[str, Any]:
    payload = read_payload(path)
    if payload.get("artifact_type") != spec.artifact_type:
        raise ArtifactGenerationError(
            f"Web cache artifact_type mismatch for {spec.filename}: {payload.get('artifact_type')!r}"
        )
    if payload.get("schema_version") != ARTIFACT_SCHEMA_VERSION:
        raise ArtifactGenerationError(
            f"Web cache schema version mismatch for {spec.filename}: {payload.get('schema_version')!r}"
        )
    _validate_payload_contract(payload, spec)
    return payload


def manifest_entries(snapshot: GenerationSnapshot) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    for raw in snapshot.manifest.get("artifacts", []):
        if not isinstance(raw, dict):
            raise ArtifactGenerationError("Web cache manifest contains a non-object artifact entry")
        relative_path = str(raw.get("relative_path") or "")
        if relative_path in entries:
            raise ArtifactGenerationError(f"Web cache manifest contains duplicate path: {relative_path}")
        entries[relative_path] = raw
    return entries


__all__ = [
    "manifest_entries",
    "meta_error",
    "meta_status",
    "normalize_net_value_payload",
    "read_payload",
    "validate_payload",
]
