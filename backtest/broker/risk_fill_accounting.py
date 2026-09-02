"""Daily accounting projection for the broker risk shadow ledger."""
from __future__ import annotations

import math
from typing import Any

import pandas as pd

from core.constants import COL_TRADE_DATE
from ..ledger_contracts import DailySnapshot
from .risk_fill_primitives import RiskDay, RiskLedger, trade_price


def record_daily_accounting(
    ledger: RiskLedger,
    day: RiskDay,
    *,
    emitted_rows: list[dict[str, Any]],
    strategy_rows: list[dict[str, Any]],
) -> None:
    for code, item in day.raw_positions.items():
        price = float(pd.to_numeric(item.get("close", item.get("trade_price", 0.0)), errors="coerce") or 0.0)
        if math.isfinite(price) and price > 0:
            ledger.last_prices[code] = price
    position_value = sum(
        int(qty) * float(ledger.last_prices.get(code, 0.0) or 0.0)
        for code, qty in sorted(ledger.qty.items(), key=lambda item: item[0].casefold())
    )
    equity = float(ledger.cash + position_value)
    charges = {
        "commission": sum(float(row.get("commission", 0.0) or 0.0) for row in emitted_rows),
        "stamp_tax": sum(float(row.get("stamp_tax", 0.0) or 0.0) for row in emitted_rows),
        "slippage_cost": sum(float(row.get("slippage_cost", 0.0) or 0.0) for row in emitted_rows),
        "fee_cost": sum(float(row.get("total_cost", 0.0) or 0.0) for row in emitted_rows),
    }
    strategy_charges = {
        "commission": sum(float(row.get("commission", 0.0) or 0.0) for row in strategy_rows),
        "stamp_tax": sum(float(row.get("stamp_tax", 0.0) or 0.0) for row in strategy_rows),
        "slippage_cost": sum(float(row.get("slippage_cost", 0.0) or 0.0) for row in strategy_rows),
        "fee_cost": sum(float(row.get("total_cost", 0.0) or 0.0) for row in strategy_rows),
    }
    snapshot = DailySnapshot(
        trade_date=day.trade_date,
        cash=float(ledger.cash),
        position_value=float(position_value),
        equity=equity,
        net_value=equity / ledger.initial_capital,
        utilization_rate=float(position_value / equity) if equity else 0.0,
    )
    snapshot_row = snapshot.to_record()
    snapshot_row[COL_TRADE_DATE] = snapshot_row.pop("trade_date")
    snapshot_row.update(
        {
            "risk_fill_count": len(emitted_rows),
            "risk_buy_count": sum(str(row.get("side", "")).strip().lower() == "buy" for row in emitted_rows),
            "risk_sell_count": sum(str(row.get("side", "")).strip().lower() == "sell" for row in emitted_rows),
            "risk_commission": charges["commission"],
            "risk_stamp_tax": charges["stamp_tax"],
            "risk_slippage_cost": charges["slippage_cost"],
            "risk_fee_cost": charges["fee_cost"],
            "risk_total_cost": charges["fee_cost"] + charges["slippage_cost"],
            "strategy_fill_count": len(strategy_rows),
            "strategy_buy_count": sum(str(row.get("side", "")).strip().lower() == "buy" for row in strategy_rows),
            "strategy_sell_count": sum(str(row.get("side", "")).strip().lower() == "sell" for row in strategy_rows),
            "strategy_commission": strategy_charges["commission"],
            "strategy_stamp_tax": strategy_charges["stamp_tax"],
            "strategy_slippage_cost": strategy_charges["slippage_cost"],
            "strategy_fee_cost": strategy_charges["fee_cost"],
            "strategy_total_cost": strategy_charges["fee_cost"] + strategy_charges["slippage_cost"],
        }
    )
    ledger.daily_rows.append(snapshot_row)
    ledger.daily_snapshots.append(
        {
            "trade_date": day.trade_date_text,
            "positions": [
                {
                    "stock_code": code,
                    "qty": int(qty),
                    "close": float(ledger.last_prices.get(code, 0.0) or 0.0),
                    "current_quote_valid": trade_price(day, code) > 0,
                }
                for code, qty in sorted(ledger.qty.items(), key=lambda item: item[0].casefold())
                if int(qty) > 0
            ],
        }
    )


__all__ = ["record_daily_accounting"]
