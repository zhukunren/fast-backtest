"""Daily accounting projection for the slot-broker risk shadow ledger."""
from __future__ import annotations

from typing import Any, cast
import math

import pandas as pd

from core.constants import COL_TRADE_DATE
from backtest.ledger_contracts import DailySnapshot

from .slot_broker_risk_primitives import RiskDayContext, SlotShadowState


def record_daily_accounting(
    day: RiskDayContext,
    state: SlotShadowState,
    *,
    emitted_rows: list[dict[str, object]],
    strategy_rows: list[dict[str, object]],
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
        float(cast(Any, state.daily_rows[-1]["equity"]))
        if state.daily_rows
        else float(state.initial_capital)
    )
    commission = sum(float(cast(Any, row.get("commission", 0.0)) or 0.0) for row in emitted_rows)
    stamp_tax = sum(float(cast(Any, row.get("stamp_tax", 0.0)) or 0.0) for row in emitted_rows)
    slippage_cost = sum(float(cast(Any, row.get("slippage_cost", 0.0)) or 0.0) for row in emitted_rows)
    fee_cost = sum(float(cast(Any, row.get("total_cost", 0.0)) or 0.0) for row in emitted_rows)
    risk_buy_count = sum(str(row.get("side", "")).strip().lower() == "buy" for row in emitted_rows)
    risk_sell_count = sum(str(row.get("side", "")).strip().lower() == "sell" for row in emitted_rows)
    strategy_commission = sum(float(cast(Any, row.get("commission", 0.0)) or 0.0) for row in strategy_rows)
    strategy_stamp_tax = sum(float(cast(Any, row.get("stamp_tax", 0.0)) or 0.0) for row in strategy_rows)
    strategy_slippage_cost = sum(float(cast(Any, row.get("slippage_cost", 0.0)) or 0.0) for row in strategy_rows)
    strategy_fee_cost = sum(float(cast(Any, row.get("total_cost", 0.0)) or 0.0) for row in strategy_rows)
    strategy_buy_count = sum(str(row.get("side", "")).strip().lower() == "buy" for row in strategy_rows)
    strategy_sell_count = sum(str(row.get("side", "")).strip().lower() == "sell" for row in strategy_rows)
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
            "risk_fill_count": len(emitted_rows),
            "risk_buy_count": int(risk_buy_count),
            "risk_sell_count": int(risk_sell_count),
            "risk_commission": float(commission),
            "risk_stamp_tax": float(stamp_tax),
            "risk_slippage_cost": float(slippage_cost),
            "risk_fee_cost": float(fee_cost),
            "risk_total_cost": float(fee_cost + slippage_cost),
            "strategy_commission": float(strategy_commission),
            "strategy_stamp_tax": float(strategy_stamp_tax),
            "strategy_slippage_cost": float(strategy_slippage_cost),
            "strategy_fee_cost": float(strategy_fee_cost),
            "strategy_total_cost": float(strategy_fee_cost + strategy_slippage_cost),
            "strategy_buy_count": int(strategy_buy_count),
            "strategy_sell_count": int(strategy_sell_count),
        }
    )
    state.daily_rows.append(snapshot_row)


__all__ = ["record_daily_accounting"]
