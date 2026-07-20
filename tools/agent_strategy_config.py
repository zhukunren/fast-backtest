"""Validation helpers for first-class agent backtest configuration."""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from typing import Any, Mapping

_MYSQL_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_]+$")


def coerce_n_jobs(raw: str) -> int:
    text = str(raw or "auto").strip().casefold()
    if text == "auto":
        return max(1, os.cpu_count() or 1)
    value = int(text)
    if value < 1:
        raise ValueError("--n-jobs must be >= 1 or auto")
    return value


def validate_mysql_identifier(raw: str, *, option: str) -> str:
    value = str(raw or "").strip()
    if not value or _MYSQL_IDENTIFIER_RE.fullmatch(value) is None:
        raise ValueError(f"{option} must be a non-empty MySQL identifier using only letters, digits, or underscore")
    return value


def coerce_mysql_daily_fields(raw: str | Sequence[str] | None) -> tuple[str, ...] | None:
    if raw is None:
        return None
    values = raw.split(",") if isinstance(raw, str) else list(raw)
    fields: list[str] = []
    seen: set[str] = set()
    for item in values:
        value = str(item or "").strip()
        if not value:
            continue
        field = validate_mysql_identifier(value, option="--mysql-daily-fields")
        folded = field.casefold()
        if folded in seen:
            continue
        seen.add(folded)
        fields.append(field)
    return tuple(fields)


def build_research_contract(
    *,
    start_time: str,
    end_time: str,
    panel_source: str,
    panel_path: str,
    mysql_stock_db: str | None,
    mysql_daily_fields: str | Sequence[str] | None,
    min_return: float | None,
    max_drawdown: float | None,
    min_win_rate: float | None,
    min_slots: tuple[int, int] | None,
    extra_overrides: Mapping[str, Any] | None,
) -> dict[str, Any]:
    overrides = dict(extra_overrides or {})
    daily_fields = coerce_mysql_daily_fields(mysql_daily_fields)
    return {
        "schema_version": "codex-research-contract.v1",
        "window": {"start_time": str(start_time), "end_time": str(end_time)},
        "objective": {
            "min_return": min_return,
            "max_drawdown": max_drawdown,
            "min_win_rate": min_win_rate,
            "min_slots": (
                None
                if min_slots is None
                else {"portfolio_num_j": int(min_slots[0]), "portfolio_num_i": int(min_slots[1])}
            ),
        },
        "canonical_engine": str(overrides.get("portfolio.engine") or ""),
        "data": {
            "panel_source": str(panel_source),
            "panel_path": str(panel_path or ""),
            "mysql_stock_db": None if mysql_stock_db is None else str(mysql_stock_db),
            "mysql_daily_fields": None if daily_fields is None else list(daily_fields),
        },
        "config_overrides": {
            str(key): overrides[key]
            for key in sorted(overrides, key=lambda item: str(item).casefold())
        },
    }


__all__ = [
    "build_research_contract",
    "coerce_mysql_daily_fields",
    "coerce_n_jobs",
    "validate_mysql_identifier",
]
