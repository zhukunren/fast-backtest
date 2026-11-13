"""Daily accounting projection for the slot-broker risk shadow ledger."""

from __future__ import annotations

import math
from typing import Any, cast

import pandas as pd

from backtest.ledger_contracts import DailySnapshot
from core.constants import COL_TRADE_DATE

from .costs import fill_totals
from .slot_broker_risk_primitives import RiskDayContext, SlotShadowState

_MONEY_TOTALS = ("commission", "stamp_tax", "slippage_cost", "fee_cost", "total_cost")


def record_daily_accounting(
    day: RiskDayContext,
    state: SlotShadowState,
    *,
    emitted_rows: list[dict[str, object]],
    strategy_rows: list[dict[str, object]],
    cash_transfer: float | None = None,
    cash_rebalanced: bool = False,
) -> None:
    for stock_code, item in day.raw_positions.items():
        close_value = pd.to_numeric(item.get("mark_price", item.get("close", 0.0)), errors="coerce")
        close = float(close_value) if pd.notna(close_value) else 0.0
        if math.isfinite(close) and close > 0:
            state.last_prices[stock_code] = close
    position_value = sum(
        int(qty) * float(state.last_prices.get(stock_code, 0.0) or 0.0)
        for stock_code, qty in sorted(state.quantities.items(), key=lambda item: item[0].casefold())
    )
    equity = float(state.cash + position_value)
    previous_equity = (
        float(cast(Any, state.daily_rows[-1]["equity"])) if state.daily_rows else float(state.initial_capital)
    )
    previous_equity += cash_transfer or 0.0
    charges = fill_totals(emitted_rows)
    strategy_charges = fill_totals(strategy_rows)
    snapshot = DailySnapshot(
        trade_date=day.trade_date,
        cash=float(state.cash),
        position_value=float(position_value),
        equity=equity,
        net_value=equity / state.initial_capital,
        utilization_rate=float(position_value / equity) if equity else 0.0,
    )
    snapshot_row = snapshot.to_record()
    snapshot_row[COL_TRADE_DATE] = snapshot_row.pop("trade_date")
    snapshot_row.update(
        {
            "slot_id": day.slot_id,
            "shares": int(sum(state.quantities.values())),
            "position_value_abs": float(position_value),
            "daily_return": equity / previous_equity - 1.0 if previous_equity else 0.0,
            **{f"risk_{name}": float(value) if name in _MONEY_TOTALS else value for name, value in charges.items()},
            **{
                f"strategy_{name}": float(strategy_charges[name]) if name in _MONEY_TOTALS else strategy_charges[name]
                for name in (*_MONEY_TOTALS, "buy_count", "sell_count")
            },
        }
    )
    state.daily_rows.append(snapshot_row)
    if cash_transfer is not None:
        snapshot_row["cash_transfer"] = cash_transfer
        snapshot_row["cash_rebalanced"] = cash_rebalanced


__all__ = ["record_daily_accounting"]
