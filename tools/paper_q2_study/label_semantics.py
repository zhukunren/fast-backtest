"""Reconstruct all position cycles without changing the frozen financial labels."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def reconstruct_cycles(fills: pd.DataFrame, terminal: dict[str, dict], terminal_date: str) -> list[dict]:
    """Compute cost-projected and market-marked returns from the same cash flows.

    A closed cycle ends only when the security balance reaches zero. Residual
    cost is average acquisition cash including buy fees; market marking uses
    the actual account snapshot and adds no hypothetical liquidation fees.
    """
    if fills.empty:
        if terminal:
            raise ValueError("terminal holdings without any fill")
        return []
    required = {"trade_date", "stock_code", "side", "qty", "cash_delta", "order_id"}
    if not required.issubset(fills.columns):
        raise ValueError("incomplete fill ledger")
    work = fills.copy()
    work["trade_date"] = pd.to_datetime(work.trade_date)
    work["sequence"] = np.arange(len(work))
    work["order_num"] = pd.to_numeric(work.order_id.astype(str).str.extract(r"(\d+)$", expand=False))
    cycles, open_codes = [], set()
    for code, group in work.groupby("stock_code", sort=True):
        group = group.sort_values(["trade_date", "order_num", "sequence"], kind="mergesort")
        qty, basis, invested, proceeds, start = 0.0, 0.0, 0.0, 0.0, None

        def record(closed, end, market_value, mark_date):
            return {
                "stock_code": code,
                "entry_date": start.strftime("%Y-%m-%d"),
                "reported_end_date": pd.Timestamp(end).strftime("%Y-%m-%d"),
                "market_mark_date": mark_date,
                "closed": closed,
                "buy_cash": invested,
                "realized_sale_cash": proceeds,
                "remaining_qty": qty,
                "remaining_cost_cash": basis,
                "terminal_market_value": market_value,
                "cost_projected_return": (proceeds + (0.0 if closed else basis)) / invested - 1,
                "market_marked_return": (proceeds + market_value) / invested - 1,
            }

        for fill in group.itertuples():
            quantity, cash = float(fill.qty), float(fill.cash_delta)
            if not math.isfinite(quantity) or not math.isfinite(cash) or quantity <= 0:
                raise ValueError("invalid fill quantity/cash")
            if fill.side == "buy":
                if cash >= 0:
                    raise ValueError("buy has no cash debit")
                if qty == 0:
                    start, invested, proceeds = fill.trade_date, 0.0, 0.0
                qty += quantity
                basis -= cash
                invested -= cash
            elif fill.side == "sell":
                if qty < quantity or cash <= 0:
                    raise ValueError("oversell or invalid sale cash")
                basis *= (qty - quantity) / qty
                qty -= quantity
                proceeds += cash
                if qty == 0:
                    basis = 0.0
                    cycles.append(record(True, fill.trade_date, 0.0, None))
            else:
                raise ValueError("unrecognized fill side")
        if qty:
            mark = terminal.get(code)
            if mark is None or float(mark["qty"]) != qty:
                raise ValueError("residual quantity differs from terminal account snapshot")
            close = float(mark["close"])
            if not math.isfinite(close) or close <= 0:
                raise ValueError("no valid account terminal mark")
            if pd.Timestamp(terminal_date) < group.trade_date.max():
                raise ValueError("terminal account precedes final fill")
            open_codes.add(code)
            cycles.append(record(False, group.trade_date.iloc[-1], qty * close, terminal_date))
    if open_codes != set(terminal):
        raise ValueError("terminal account has unexplained positions")
    return sorted(cycles, key=lambda x: (x["entry_date"], x["stock_code"], x["reported_end_date"]))


def label_summary(cycles: list[dict], portfolio_return, drawdown, *, mode: str) -> dict:
    if mode not in ("cost_projection", "market_mark", "closed_only"):
        raise ValueError("unknown segment valuation mode")
    selected = [x for x in cycles if x["closed"]] if mode == "closed_only" else cycles
    key = "market_marked_return" if mode == "market_mark" else "cost_projected_return"
    wins = sum(float(x[key]) > 0 for x in selected)
    rate = wins / len(selected) if selected else 0.0
    observed = portfolio_return is not None and drawdown is not None
    observed = bool(observed and math.isfinite(portfolio_return) and math.isfinite(drawdown))
    passed = bool(observed and portfolio_return >= 0 and drawdown <= 0.30 and rate >= 0.50)
    return {
        "mode": mode,
        "segments": len(selected),
        "winning_segments": wins,
        "win_rate": rate,
        "achieved": passed,
        "active_achieved": bool(passed and len(selected) >= 12),
        "return_and_drawdown_unchanged": True,
    }
