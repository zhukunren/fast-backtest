"""Production-style trading-calendar and corporate-action normalization helpers."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2.core.errors import InvalidEngineRequestError


@dataclass(frozen=True, slots=True)
class ProductionCalendarSnapshot:
    """Normalized calendar/corporate-action output for deterministic runtime use."""

    trade_dates: tuple[str, ...]
    session_flags: Mapping[str, Mapping[str, Any]]
    tradability_flags: Mapping[str, Mapping[str, Any]]
    corporate_action_rows: tuple[dict[str, Any], ...]
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_manifest(self) -> dict[str, Any]:
        return {
            "trade_date_count": len(self.trade_dates),
            "corporate_action_count": len(self.corporate_action_rows),
            "metadata_keys": sorted((str(key) for key in self.metadata), key=str.casefold),
        }


def build_production_calendar_snapshot(
    *,
    trade_dates: Sequence[Any],
    session_rows: Sequence[Mapping[str, Any]] = (),
    tradability_rows: Sequence[Mapping[str, Any]] = (),
    corporate_action_rows: Sequence[Mapping[str, Any]] = (),
    metadata: Mapping[str, Any] | None = None,
) -> ProductionCalendarSnapshot:
    if not trade_dates:
        raise InvalidEngineRequestError("Production calendar requires non-empty trade_dates.")

    normalized_trade_dates = tuple(
        sorted(
            {pd.Timestamp(value).strftime("%Y-%m-%d") for value in pd.to_datetime(list(trade_dates), errors="raise")},
            key=str.casefold,
        )
    )
    normalized_sessions = _normalize_calendar_rows(session_rows, key_field="trade_date")
    normalized_tradability = _normalize_calendar_rows(tradability_rows, key_field="trade_date")
    normalized_actions = _normalize_corporate_action_rows(corporate_action_rows)
    return ProductionCalendarSnapshot(
        trade_dates=normalized_trade_dates,
        session_flags=normalized_sessions,
        tradability_flags=normalized_tradability,
        corporate_action_rows=normalized_actions,
        metadata=dict(metadata or {}),
    )


def _normalize_calendar_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    key_field: str,
) -> Mapping[str, Mapping[str, Any]]:
    normalized: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows, start=1):
        if key_field not in row:
            raise InvalidEngineRequestError(f"Calendar row {index} missing {key_field!r}.")
        trade_date = pd.Timestamp(row[key_field]).strftime("%Y-%m-%d")
        payload = {str(key): value for key, value in row.items()}
        payload[key_field] = trade_date
        normalized[trade_date] = payload
    return {
        trade_date: normalized[trade_date]
        for trade_date in sorted(normalized, key=str.casefold)
    }


def _normalize_corporate_action_rows(
    rows: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, Any], ...]:
    normalized: list[dict[str, Any]] = []
    for index, row in enumerate(rows, start=1):
        symbol = str(row.get("symbol", "")).strip()
        action_type = str(row.get("action_type", "")).strip()
        effective_date = row.get("effective_date")
        if not symbol:
            raise InvalidEngineRequestError(f"Corporate action row {index} missing symbol.")
        if not action_type:
            raise InvalidEngineRequestError(f"Corporate action row {index} missing action_type.")
        if effective_date is None or str(effective_date).strip() == "":
            raise InvalidEngineRequestError(f"Corporate action row {index} missing effective_date.")
        payload = {str(key): value for key, value in row.items()}
        payload["symbol"] = symbol
        payload["action_type"] = action_type
        payload["effective_date"] = pd.Timestamp(effective_date).strftime("%Y-%m-%d")
        normalized.append(payload)
    normalized.sort(key=lambda item: (item["effective_date"], item["symbol"], item["action_type"]))
    return tuple(normalized)


__all__ = ["ProductionCalendarSnapshot", "build_production_calendar_snapshot"]
