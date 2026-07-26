"""Strategy-fill replay helpers for broker shadow ledgers."""
from __future__ import annotations

import math
from typing import Any

import pandas as pd

from core.exceptions import DataValidationError

from ..costs import cost_from_config, is_cost_enabled


def _float_value(value: Any) -> float:
    converted = pd.to_numeric(value, errors="coerce")
    return float(converted) if pd.notna(converted) else 0.0


def _applied_fill_row(
    fill: dict[str, Any],
    *,
    side: str,
    applied_qty: int,
    cash_before: float,
    cash_delta: float,
    shares_before: int,
    commission: float | None = None,
    stamp_tax: float | None = None,
    fee_cost: float | None = None,
) -> dict[str, Any]:
    original_qty = max(int(fill.get("qty", 0) or 0), 1)
    applied_ratio = float(applied_qty) / float(original_qty)
    row = {
        key: value
        for key, value in fill.items()
        if key not in {"_seq", "_order_num"}
    }
    row.update(
        {
            "side": side,
            "qty": int(applied_qty),
            "source": str(fill.get("source", "strategy") or "strategy"),
            "commission": (
                _float_value(fill.get("commission")) * applied_ratio
                if commission is None
                else commission
            ),
            "stamp_tax": (
                _float_value(fill.get("stamp_tax")) * applied_ratio
                if stamp_tax is None
                else stamp_tax
            ),
            "slippage_cost": _float_value(fill.get("slippage_cost")) * applied_ratio,
            "total_cost": (
                _float_value(fill.get("total_cost")) * applied_ratio
                if fee_cost is None
                else fee_cost
            ),
            "cash_delta": float(cash_delta),
            "cash_before": float(cash_before),
            "cash_after": float(cash_before + cash_delta),
            "shares_before": int(shares_before),
            "shares_after": (
                int(shares_before + applied_qty)
                if side == "buy"
                else int(max(shares_before - applied_qty, 0))
            ),
        }
    )
    return row


def apply_shadow_strategy_fills(
    ledger: Any,
    fills: list[dict[str, Any]],
    *,
    cost_cfg: Any,
) -> list[dict[str, Any]]:
    """Replay raw strategy fills and return the quantities actually applied."""
    applied_rows: list[dict[str, Any]] = []
    for fill in fills:
        code = str(fill.get("stock_code", "")).strip()
        qty = int(fill.get("qty", 0) or 0)
        if not code or qty <= 0:
            continue
        side = str(fill.get("side", "")).strip().lower()
        try:
            cash_delta = float(fill.get("cash_delta", 0.0))
        except (TypeError, ValueError):
            raise DataValidationError("broker 风控影子账本的策略成交 cash_delta 必须为有限数值。")
        if not math.isfinite(cash_delta):
            raise DataValidationError("broker 风控影子账本的策略成交 cash_delta 必须为有限数值。")
        current_qty = int(ledger.qty.get(code, 0) or 0)
        if side == "buy":
            cash_before = float(ledger.cash)
            ledger.qty[code] = current_qty + qty
            ledger.cash += cash_delta
            applied_rows.append(
                _applied_fill_row(
                    fill,
                    side=side,
                    applied_qty=qty,
                    cash_before=cash_before,
                    cash_delta=cash_delta,
                    shares_before=current_qty,
                )
            )
            continue
        if side != "sell":
            continue
        sell_qty = min(current_qty, qty)
        if sell_qty <= 0:
            continue
        remaining_qty = current_qty - sell_qty
        if remaining_qty > 0:
            ledger.qty[code] = remaining_qty
        else:
            ledger.qty.pop(code, None)
        cash_before = float(ledger.cash)
        if sell_qty == qty:
            ledger.cash += cash_delta
            applied_rows.append(
                _applied_fill_row(
                    fill,
                    side=side,
                    applied_qty=sell_qty,
                    cash_before=cash_before,
                    cash_delta=cash_delta,
                    shares_before=current_qty,
                )
            )
            continue
        exec_price = _float_value(fill.get("price"))
        if exec_price <= 0:
            raise DataValidationError("broker 风控影子账本无法按部分卖出数量重算策略成交成本：price 非法。")
        notional = float(sell_qty) * exec_price
        breakdown = cost_from_config(
            cost_cfg if is_cost_enabled(cost_cfg) else None,
            side="sell",
            notional=notional,
            slippage_cost=0.0,
        )
        applied_cash_delta = notional - float(breakdown.total)
        ledger.cash += applied_cash_delta
        applied_rows.append(
            _applied_fill_row(
                fill,
                side=side,
                applied_qty=sell_qty,
                cash_before=cash_before,
                cash_delta=applied_cash_delta,
                shares_before=current_qty,
                commission=float(breakdown.commission),
                stamp_tax=float(breakdown.stamp_tax),
                fee_cost=float(breakdown.total),
            )
        )
    return applied_rows


def build_shadow_strategy_fills_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Publish applied strategy fills in deterministic ledger order."""
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    frame["_publish_seq"] = pd.Series(range(len(frame)), index=frame.index, dtype="int64")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    order_number = (
        frame["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
        if "order_id" in frame.columns
        else pd.Series(index=frame.index, dtype="object")
    )
    frame["_publish_order"] = pd.to_numeric(order_number, errors="coerce")
    frame = frame.sort_values(
        ["trade_date", "_publish_order", "_publish_seq"],
        kind="mergesort",
    )
    return frame.drop(
        columns=["_slot_event_seq", "_publish_order", "_publish_seq"],
        errors="ignore",
    ).reset_index(drop=True)


def starting_risk_order_index(fills_df: pd.DataFrame) -> int:
    """Reserve risk order numbers after every strategy fill number."""
    if fills_df.empty:
        return 1
    values = fills_df["_order_num"] if "_order_num" in fills_df.columns else pd.Series(dtype="float64")
    order_numbers = pd.to_numeric(values, errors="coerce")
    max_order = int(order_numbers.max()) if order_numbers.notna().any() else 0
    return max(max_order, len(fills_df)) + 1


__all__ = [
    "apply_shadow_strategy_fills",
    "build_shadow_strategy_fills_frame",
    "starting_risk_order_index",
]
