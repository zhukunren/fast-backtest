"""Read-only Web projections for strategy-driven target-weight portfolios."""
from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import pandas as pd

from backtest.result import CurvePayload, RunResult, TargetWeightExecutionArtifacts
from web.export_common import _clean_float, _clean_int, _normalize_holding_code_text
from web.holdings.common import normalize_trade_date_key


DYNAMIC_PORTFOLIO_SCHEMA_VERSION = 1


def _text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if bool(pd.isna(value)):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _weight(value: Any) -> float:
    number = _clean_float(value)
    return round(float(number) if number is not None else 0.0, 10)


def _money(value: Any) -> float | None:
    return _clean_float(value, digits=2)


def _target_execution(artifacts: RunResult) -> TargetWeightExecutionArtifacts | None:
    payload = artifacts.payload
    execution = payload.execution if isinstance(payload, CurvePayload) else None
    return execution if isinstance(execution, TargetWeightExecutionArtifacts) else None


def _target_records_by_execution_date(
    execution: TargetWeightExecutionArtifacts,
) -> dict[str, dict[str, Any]]:
    targets = execution.targets_df
    if not isinstance(targets, pd.DataFrame) or targets.empty:
        return {}
    if "execution_date" not in targets.columns:
        return {}

    work = targets.copy()
    work["_row_order"] = pd.Series(range(len(work)), index=work.index, dtype="int64")
    work["_execution_date"] = work["execution_date"].map(normalize_trade_date_key)
    work = work.loc[work["_execution_date"].notna()].copy()
    if work.empty:
        return {}
    if "decision_date" in work.columns:
        work["_decision_date"] = work["decision_date"].map(normalize_trade_date_key)
    else:
        work["_decision_date"] = ""
    work = work.sort_values(
        ["_execution_date", "_decision_date", "_row_order"],
        kind="mergesort",
    )

    records: dict[str, dict[str, Any]] = {}
    for execution_date, group in work.groupby("_execution_date", sort=False):
        latest = group.iloc[-1]
        decision_id = _text(latest.get("decision_id"))
        target_id = _text(latest.get("target_id"))
        selected = group
        if decision_id and "decision_id" in group.columns:
            selected = group.loc[group["decision_id"].map(_text).eq(decision_id)]
        elif target_id and "target_id" in group.columns:
            selected = group.loc[group["target_id"].map(_text).eq(target_id)]

        weights: dict[str, float] = {}
        for _, row in selected.iterrows():
            code = _normalize_holding_code_text(row.get("stock_code"))
            if not code:
                continue
            weights[code] = _weight(row.get("target_weight"))
        target_cash = _clean_float(latest.get("target_cash_weight"))
        if target_cash is None:
            target_cash = 1.0 - math.fsum(weights.values())
        records[str(execution_date)] = {
            "decision_id": decision_id,
            "target_id": target_id,
            "decision_date": _text(latest.get("_decision_date")),
            "execution_date": str(execution_date),
            "action": _text(latest.get("action")) or "replace",
            "execution_status": _text(latest.get("execution_status")),
            "weights": weights,
            "target_cash_weight": _weight(target_cash),
        }
    return records


def _actual_positions(snapshot: Mapping[str, Any]) -> tuple[dict[str, dict[str, Any]], float | None, float | None]:
    equity = _money(snapshot.get("equity"))
    cash = _money(snapshot.get("cash"))
    actual: dict[str, dict[str, Any]] = {}
    positions = snapshot.get("positions")
    if not isinstance(positions, (list, tuple)):
        positions = ()
    for item in positions:
        if not isinstance(item, Mapping):
            continue
        code = _normalize_holding_code_text(item.get("stock_code"))
        if not code:
            continue
        qty = _clean_int(item.get("qty")) or 0
        close = _clean_float(item.get("close"))
        value = _money(item.get("holding_value"))
        if value is None and qty > 0 and close is not None:
            value = round(float(qty) * float(close), 2)
        weight = _clean_float(item.get("actual_weight"))
        if weight is None and value is not None and equity is not None and equity > 0:
            weight = float(value) / float(equity)
        actual[code] = {
            "actual_qty": int(qty),
            "actual_value": value,
            "close": _clean_float(close, digits=4),
            "actual_weight": _weight(weight),
        }
    return actual, equity, cash


def _fallback_target(snapshot: Mapping[str, Any]) -> dict[str, Any] | None:
    positions = snapshot.get("positions")
    if not isinstance(positions, (list, tuple)):
        return None
    weights: dict[str, float] = {}
    for item in positions:
        if not isinstance(item, Mapping):
            continue
        code = _normalize_holding_code_text(item.get("stock_code"))
        if not code:
            continue
        weight = _clean_float(item.get("target_weight"))
        if weight is not None and weight > 0:
            weights[code] = _weight(weight)
    if not weights:
        return None
    return {
        "decision_id": "",
        "target_id": "",
        "decision_date": "",
        "execution_date": "",
        "action": "carry_forward",
        "execution_status": "",
        "weights": weights,
        "target_cash_weight": _weight(1.0 - math.fsum(weights.values())),
    }


def _rejections_by_date(
    execution: TargetWeightExecutionArtifacts,
) -> dict[str, list[dict[str, Any]]]:
    orders = execution.orders_df
    if not isinstance(orders, pd.DataFrame) or orders.empty or "trade_date" not in orders.columns:
        return {}
    records: dict[str, list[dict[str, Any]]] = {}
    for _, row in orders.iterrows():
        date_key = normalize_trade_date_key(row.get("trade_date"))
        status = _text(row.get("status")).casefold()
        reason = _text(row.get("reason"))
        if not date_key or status in {"", "filled"} or not reason:
            continue
        records.setdefault(date_key, []).append(
            {
                "stock_code": _normalize_holding_code_text(row.get("stock_code")),
                "side": _text(row.get("side")).casefold(),
                "status": status,
                "reason": reason,
                "target_id": _text(row.get("target_id")),
                "intent_id": _text(row.get("intent_id")),
                "remaining_qty": _clean_int(row.get("intent_remaining_qty")),
            }
        )
    for date_key, rows in records.items():
        rows.sort(
            key=lambda row: (
                str(row["stock_code"]).casefold(),
                str(row["side"]).casefold(),
                str(row["status"]).casefold(),
                str(row["reason"]).casefold(),
            )
        )
    return records


def build_dynamic_portfolio_projection(artifacts: RunResult) -> dict[str, Any] | None:
    """Project frozen targets and end-of-day actuals without changing either source."""
    execution = _target_execution(artifacts)
    if execution is None:
        return None

    targets_by_date = _target_records_by_execution_date(execution)
    snapshots_by_date: dict[str, Mapping[str, Any]] = {}
    for snapshot in execution.daily_position_snapshots:
        if not isinstance(snapshot, Mapping):
            continue
        date_key = normalize_trade_date_key(snapshot.get("trade_date"))
        if date_key:
            snapshots_by_date[date_key] = snapshot
    if not snapshots_by_date:
        return None

    rejection_rows = _rejections_by_date(execution)
    target_dates = sorted(targets_by_date)
    target_index = 0
    active_target: dict[str, Any] | None = None
    projection: dict[str, Any] = {}

    for date_key in sorted(snapshots_by_date):
        while target_index < len(target_dates) and target_dates[target_index] <= date_key:
            next_target = targets_by_date[target_dates[target_index]]
            if (
                not _text(next_target.get("target_id"))
                and _text(next_target.get("action")) == "hold"
                and active_target is not None
            ):
                next_target = {
                    **next_target,
                    "target_id": _text(active_target.get("target_id")),
                }
            active_target = next_target
            target_index += 1
        snapshot = snapshots_by_date[date_key]
        if active_target is None:
            active_target = _fallback_target(snapshot)
        target = active_target or {
            "decision_id": "",
            "target_id": "",
            "decision_date": "",
            "execution_date": "",
            "action": "unavailable",
            "execution_status": "",
            "weights": {},
            "target_cash_weight": 1.0,
        }

        actual, equity, cash_value = _actual_positions(snapshot)
        if cash_value is None and equity is not None:
            marked_value = math.fsum(
                float(item["actual_value"] or 0.0) for item in actual.values()
            )
            cash_value = round(float(equity) - marked_value, 2)
        actual_cash_weight = (
            _weight(float(cash_value) / float(equity))
            if cash_value is not None and equity is not None and equity > 0
            else 1.0
        )
        target_weights = dict(target["weights"])
        rows: list[dict[str, Any]] = []
        for code in sorted(set(target_weights) | set(actual), key=str.casefold):
            target_weight = _weight(target_weights.get(code, 0.0))
            actual_row = actual.get(code, {})
            actual_weight = _weight(actual_row.get("actual_weight", 0.0))
            rows.append(
                {
                    "stock_code": code,
                    "target_weight": target_weight,
                    "actual_weight": actual_weight,
                    "weight_deviation": _weight(actual_weight - target_weight),
                    "actual_qty": int(actual_row.get("actual_qty", 0) or 0),
                    "actual_value": actual_row.get("actual_value"),
                    "close": actual_row.get("close"),
                }
            )

        target_id = _text(target.get("target_id"))
        rejections = [
            row
            for row in rejection_rows.get(date_key, [])
            if not target_id or row.get("target_id") in {"", target_id}
        ]
        under_target = math.fsum(
            max(row["target_weight"] - row["actual_weight"], 0.0) for row in rows
        )
        over_target = math.fsum(
            max(row["actual_weight"] - row["target_weight"], 0.0) for row in rows
        )
        projection[date_key] = {
            "decision_id": _text(target.get("decision_id")),
            "target_id": target_id,
            "decision_date": _text(target.get("decision_date")),
            "execution_date": _text(target.get("execution_date")),
            "action": _text(target.get("action")),
            "execution_status": _text(target.get("execution_status")),
            "rows": rows,
            "cash": {
                "target_weight": _weight(target.get("target_cash_weight")),
                "actual_weight": actual_cash_weight,
                "weight_deviation": _weight(
                    actual_cash_weight - _weight(target.get("target_cash_weight"))
                ),
                "actual_value": cash_value,
            },
            "deviation": {
                "absolute_weight": _weight(under_target + over_target),
                "under_target_weight": _weight(under_target),
                "over_target_weight": _weight(over_target),
                "reasons": rejections,
            },
        }

    return {
        "schema_version": DYNAMIC_PORTFOLIO_SCHEMA_VERSION,
        "mode": "target_weight",
        "snapshots_by_date": projection,
    }


__all__ = ["DYNAMIC_PORTFOLIO_SCHEMA_VERSION", "build_dynamic_portfolio_projection"]
