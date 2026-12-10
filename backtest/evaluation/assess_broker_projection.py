"""Broker-fill validation and realized trade-segment projection for assess mode.

This owner deliberately stops at realized trade segments.  Weighting and summary
aggregation remain in :mod:`backtest.evaluation.assess`, so broker accounting
cannot silently mix with risk-control summary policy.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, cast

import pandas as pd

from core.exceptions import DataValidationError
from core.frames.invariants import ensure_trade_date_normalized

EMPTY_TRADE_COLUMNS = ("stock_code", "买入日", "卖出日", "盈亏", "window_end_mark")


def _empty_trade_segments() -> pd.DataFrame:
    return pd.DataFrame(columns=list(EMPTY_TRADE_COLUMNS))


def _normalize_terminal_marks(
    terminal_marks: Mapping[str, tuple[object, object]] | None,
) -> dict[str, tuple[pd.Timestamp, float]]:
    """Validate explicit end-of-window marks for still-open broker lots."""
    if terminal_marks is None:
        return {}
    if not isinstance(terminal_marks, Mapping):
        raise DataValidationError("broker assess terminal_marks must be a mapping")

    normalized: dict[str, tuple[pd.Timestamp, float]] = {}
    for raw_code, raw_mark in terminal_marks.items():
        code = str(raw_code or "").strip()
        if not code:
            raise DataValidationError("broker assess terminal mark has a blank stock_code")
        if not isinstance(raw_mark, tuple) or len(raw_mark) != 2:
            raise DataValidationError(f"broker assess terminal mark must be (trade_date, price): {code}")
        raw_date, raw_price = raw_mark
        trade_date = pd.to_datetime(str(raw_date), errors="coerce")
        try:
            price = float(cast(Any, raw_price))
        except (TypeError, ValueError, OverflowError):
            price = math.nan
        if pd.isna(trade_date) or not math.isfinite(price) or price <= 0:
            raise DataValidationError(f"broker assess terminal mark is invalid: {code}")
        normalized[code] = (pd.Timestamp(str(trade_date)).normalize(), price)
    return normalized


def _append_terminal_trade_segment(
    trades: list[dict[str, object]],
    *,
    stock_code: object,
    group: pd.DataFrame,
    open_qty: float,
    cycle_buy_cash: float,
    cycle_sell_cash: float,
    cycle_entry_date: pd.Timestamp | None,
    terminal_marks: Mapping[str, tuple[pd.Timestamp, float]],
    require_terminal_marks: bool,
    qty_eps: float,
) -> None:
    """Project an open lot only when its explicit account valuation is available."""
    if open_qty <= qty_eps:
        return

    stock_key = str(stock_code)
    last_trade_date = pd.Timestamp(group["trade_date"].iloc[-1]).normalize()
    terminal_mark = terminal_marks.get(stock_key)
    if terminal_mark is None and require_terminal_marks:
        raise DataValidationError(f"broker assess requires a terminal mark for open position: {stock_code}")
    if terminal_mark is None:
        return
    terminal_date, terminal_price = terminal_mark
    if terminal_date < last_trade_date:
        raise DataValidationError(f"broker assess terminal mark predates the final fill: {stock_code}")
    terminal_value = open_qty * terminal_price
    if cycle_entry_date is None or cycle_buy_cash <= qty_eps:
        return

    marked_value = cycle_sell_cash + terminal_value
    trades.append(
        {
            "stock_code": stock_key,
            "买入日": cycle_entry_date,
            "卖出日": terminal_date,
            "盈亏": float(marked_value / cycle_buy_cash - 1.0),
            "window_end_mark": True,
        }
    )


def load_assess_broker_fills(
    *, fills_df: pd.DataFrame | None = None, risk_fills_df: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Validate and combine in-memory strategy and risk fills.

    A supplied risk frame is authoritative for risk-sourced rows.  Existing
    ``source=risk`` rows in the strategy frame are removed before concatenation,
    preserving the historical fail-closed and de-duplication behavior.
    """
    if fills_df is None:
        raise DataValidationError("broker assess 需要显式 fills_df。")
    if not isinstance(fills_df, pd.DataFrame):
        raise DataValidationError("broker assess fills_df 必须是 DataFrame。")
    if risk_fills_df is not None and not isinstance(risk_fills_df, pd.DataFrame):
        raise DataValidationError("broker assess risk_fills_df 必须是 DataFrame。")

    # Single copy after all filtering instead of chained copies
    if "source" in fills_df.columns and isinstance(risk_fills_df, pd.DataFrame) and not risk_fills_df.empty:
        source_series = fills_df["source"].astype(str).str.strip().str.lower()
        base_df = fills_df.loc[~source_series.eq("risk")].copy()
    else:
        base_df = fills_df.copy()

    frames = [
        frame
        for frame in (base_df, risk_fills_df if isinstance(risk_fills_df, pd.DataFrame) else None)
        if isinstance(frame, pd.DataFrame)
    ]
    if not frames:
        return pd.DataFrame()
    if len(frames) == 1:
        return frames[0].reset_index(drop=True)
    return pd.concat(frames, ignore_index=True)


def build_assess_trades_from_broker_fills(
    fills_df: pd.DataFrame,
    *,
    risk_fills_df: pd.DataFrame | None = None,
    logger: Any = None,
    terminal_marks: Mapping[str, tuple[object, object]] | None = None,
    require_terminal_marks: bool = False,
    corporate_actions=(),
) -> pd.DataFrame:
    """Reconstruct realized round trips from ordered broker fills.

    Partial sells consume the oldest open quantity. Open lots are included only
    with explicit terminal marks and labelled as valuations, never sell fills.
    """
    normalized_fills = load_assess_broker_fills(fills_df=fills_df, risk_fills_df=risk_fills_df)
    normalized_terminal_marks = _normalize_terminal_marks(terminal_marks)
    if normalized_fills.empty:
        return _empty_trade_segments()

    required_cols = {"trade_date", "stock_code", "side", "qty", "price"}
    if not required_cols.issubset(normalized_fills.columns):
        missing = sorted(required_cols.difference(set(normalized_fills.columns)), key=str.casefold)
        raise DataValidationError(f"broker assess 缺少 fills 列: {missing}")

    norm = ensure_trade_date_normalized(normalized_fills.copy(), col="trade_date")
    norm["stock_code"] = norm["stock_code"].astype(str).str.strip()
    norm["side"] = norm["side"].astype(str).str.strip().str.lower()
    norm["qty"] = pd.to_numeric(norm["qty"], errors="coerce").fillna(0.0)
    norm["price"] = pd.to_numeric(norm["price"], errors="coerce").fillna(0.0)
    if "total_cost" in norm.columns:
        total_cost = pd.to_numeric(norm["total_cost"], errors="coerce")
    else:
        commission = (
            pd.to_numeric(norm["commission"], errors="coerce").fillna(0.0)
            if "commission" in norm.columns
            else pd.Series(0.0, index=norm.index, dtype="float64")
        )
        stamp_tax = (
            pd.to_numeric(norm["stamp_tax"], errors="coerce").fillna(0.0)
            if "stamp_tax" in norm.columns
            else pd.Series(0.0, index=norm.index, dtype="float64")
        )
        total_cost = commission + stamp_tax
    total_cost = total_cost.fillna(0.0)
    cash_delta = (
        pd.to_numeric(norm["cash_delta"], errors="coerce")
        if "cash_delta" in norm.columns
        else pd.Series(float("nan"), index=norm.index, dtype="float64")
    )
    fallback_cash = pd.Series(0.0, index=norm.index, dtype="float64")
    buy_mask = norm["side"].eq("buy")
    sell_mask = norm["side"].eq("sell")
    notional = norm["qty"] * norm["price"]
    fallback_cash.loc[buy_mask] = -(notional.loc[buy_mask] + total_cost.loc[buy_mask])
    fallback_cash.loc[sell_mask] = notional.loc[sell_mask] - total_cost.loc[sell_mask]
    norm["fill_cash_flow"] = cash_delta.where(cash_delta.notna(), fallback_cash)
    norm = norm.loc[
        norm["stock_code"].ne("") & norm["side"].isin(["buy", "sell"]) & (norm["qty"] > 0) & (norm["price"] > 0)
    ].copy()
    if norm.empty:
        return _empty_trade_segments()

    norm = norm.reset_index(drop=True)
    norm["_seq"] = pd.Series(range(len(norm)), index=norm.index, dtype="int64")
    if "order_id" in norm.columns:
        order_num = norm["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
        norm["_order_num"] = pd.to_numeric(order_num, errors="coerce")
    else:
        norm["_order_num"] = pd.Series(float("nan"), index=norm.index, dtype="float64")

    if corporate_actions:
        events = [
            {
                "trade_date": pd.Timestamp(row["trade_date"]),
                "stock_code": row["stock_code"],
                "side": "entitlement",
                "qty": row["bonus_qty"],
                "price": 0.0,
                "fill_cash_flow": row["dividend_income"],
                "_order_num": -1,
                "_seq": seq,
            }
            for seq, row in enumerate(corporate_actions)
            if row["phase"] == "ex"
        ]
        if events:
            norm = pd.concat([norm, pd.DataFrame(events)], ignore_index=True)
    trades: list[dict[str, object]] = []
    qty_eps = 1e-8
    groups = sorted(norm.groupby("stock_code", sort=False), key=lambda kv: str(kv[0]).casefold())
    for stock_code, group in groups:
        grp = group.sort_values(["trade_date", "_order_num", "_seq"], kind="mergesort").reset_index(drop=True)
        open_qty = 0.0
        open_cost_cash = 0.0
        cycle_buy_cash = 0.0
        cycle_sell_cash = 0.0
        cycle_entry_date: pd.Timestamp | None = None

        for row in grp.itertuples(index=False):
            side = str(getattr(row, "side")).strip().lower()
            qty = float(getattr(row, "qty"))
            price = float(getattr(row, "price"))
            trade_date = pd.Timestamp(getattr(row, "trade_date")).normalize()
            cash_flow = float(getattr(row, "fill_cash_flow"))
            if side == "entitlement":
                open_qty += qty
                cycle_sell_cash += cash_flow
                continue
            if qty <= qty_eps or price <= qty_eps:
                continue

            if side == "buy":
                buy_cash = -cash_flow
                if buy_cash <= qty_eps:
                    continue
                if open_qty <= qty_eps:
                    cycle_entry_date = trade_date
                    cycle_buy_cash = 0.0
                    cycle_sell_cash = 0.0
                open_qty += qty
                open_cost_cash += buy_cash
                cycle_buy_cash += buy_cash
                continue

            if side != "sell" or open_qty <= qty_eps:
                continue
            sell_qty = qty if qty <= open_qty else open_qty
            if sell_qty <= qty_eps:
                continue
            sell_cash = cash_flow
            if sell_cash <= qty_eps:
                continue
            avg_cost_cash = (open_cost_cash / open_qty) if open_qty > qty_eps else 0.0
            close_buy_cash = avg_cost_cash * sell_qty
            close_sell_cash = sell_cash * (sell_qty / qty)

            open_qty -= sell_qty
            open_cost_cash -= close_buy_cash
            cycle_sell_cash += close_sell_cash
            if open_cost_cash < qty_eps:
                open_cost_cash = 0.0
            if open_qty <= qty_eps:
                open_qty = 0.0
                if cycle_entry_date is not None and cycle_buy_cash > qty_eps:
                    trades.append(
                        {
                            "stock_code": str(stock_code),
                            "买入日": cycle_entry_date,
                            "卖出日": trade_date,
                            "盈亏": float(cycle_sell_cash / cycle_buy_cash - 1.0),
                            "window_end_mark": False,
                        }
                    )
                cycle_entry_date = None
                cycle_buy_cash = 0.0
                cycle_sell_cash = 0.0

        _append_terminal_trade_segment(
            trades,
            stock_code=stock_code,
            group=grp,
            open_qty=open_qty,
            cycle_buy_cash=cycle_buy_cash,
            cycle_sell_cash=cycle_sell_cash,
            cycle_entry_date=cycle_entry_date,
            terminal_marks=normalized_terminal_marks,
            require_terminal_marks=require_terminal_marks,
            qty_eps=qty_eps,
        )

    if not trades:
        return _empty_trade_segments()
    out = pd.DataFrame(trades)
    out = ensure_trade_date_normalized(out, col="买入日")
    out = ensure_trade_date_normalized(out, col="卖出日")
    out["盈亏"] = pd.to_numeric(out["盈亏"], errors="coerce").fillna(0.0)
    return out.sort_values(["买入日", "stock_code", "卖出日"], kind="mergesort").reset_index(drop=True)


def build_actual_trade_segments_from_broker(
    *,
    fills_df: pd.DataFrame | None = None,
    risk_fills_df: pd.DataFrame | None = None,
    logger: Any = None,
    terminal_marks: Mapping[str, tuple[object, object]] | None = None,
    require_terminal_marks: bool = False,
    corporate_actions=(),
) -> pd.DataFrame:
    if fills_df is None:
        raise DataValidationError("broker trade segments require fills_df")
    return build_assess_trades_from_broker_fills(
        fills_df,
        risk_fills_df=risk_fills_df,
        logger=logger,
        terminal_marks=terminal_marks,
        require_terminal_marks=require_terminal_marks,
        corporate_actions=corporate_actions,
    )


__all__ = [
    "EMPTY_TRADE_COLUMNS",
    "build_assess_trades_from_broker_fills",
    "build_actual_trade_segments_from_broker",
    "load_assess_broker_fills",
]
