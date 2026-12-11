"""Unified fill-ledger projection across broker and vectorized engines."""

from __future__ import annotations

from typing import Any

import pandas as pd

from backtest.result import (
    AssessPayload,
    CurvePayload,
    LedgerExecutionArtifacts,
    RunResult,
    VectorizedExecutionArtifacts,
)
from core.contracts.artifacts import FILLS_LEDGER_SCHEMA_VERSION, artifact_schema_fields

FILLS_LEDGER_COLUMNS = [
    "trade_date",
    "portfolio",
    "stock_code",
    "side",
    "qty",
    "price",
    "cash_delta",
    "commission",
    "stamp_tax",
    "slippage_cost",
    "total_cost",
    "source",
    "order_id",
    "engine",
    "note",
]


def _slot_label(name: str) -> str:
    return str(name).replace("df_", "").replace("_with_returns", "").replace("_", "-")


def _format_trade_date(value: Any) -> str:
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return str(value or "")
    return pd.Timestamp(parsed).strftime("%Y-%m-%d")


def _clean_float(value: Any, *, digits: int | None = None) -> float | None:
    try:
        num = float(value)
    except Exception:
        return None
    if pd.isna(num):
        return None
    return round(num, digits) if isinstance(digits, int) else num


def _clean_int(value: Any) -> int | None:
    try:
        num = float(value)
    except Exception:
        return None
    if pd.isna(num):
        return None
    return int(round(num))


def _empty_row() -> dict[str, Any]:
    return {column: None for column in FILLS_LEDGER_COLUMNS}


def _append_row(
    rows: list[dict[str, Any]],
    *,
    trade_date: Any,
    portfolio: str,
    stock_code: str,
    side: str,
    qty: Any,
    price: Any,
    cash_delta: Any = None,
    commission: Any = None,
    stamp_tax: Any = None,
    slippage_cost: Any = None,
    total_cost: Any = None,
    source: str = "strategy",
    order_id: str = "",
    engine: str,
    note: str = "",
) -> None:
    row = _empty_row()
    row["trade_date"] = _format_trade_date(trade_date)
    row["portfolio"] = str(portfolio or "")
    row["stock_code"] = str(stock_code or "")
    row["side"] = str(side or "").strip().lower()
    row["qty"] = _clean_int(qty)
    row["price"] = _clean_float(price, digits=6)
    row["cash_delta"] = _clean_float(cash_delta, digits=6)
    row["commission"] = _clean_float(commission, digits=6)
    row["stamp_tax"] = _clean_float(stamp_tax, digits=6)
    row["slippage_cost"] = _clean_float(slippage_cost, digits=6)
    row["total_cost"] = _clean_float(total_cost, digits=6)
    row["source"] = str(source or "strategy").strip().lower()
    row["order_id"] = str(order_id or "")
    row["engine"] = str(engine or "")
    row["note"] = str(note or "")
    rows.append(row)


def ordered_ledger_fills(
    execution: LedgerExecutionArtifacts, *, coerce_dates: bool, keep_empty_base: bool
) -> pd.DataFrame:
    """Merge distinct strategy/risk fill sources before consumer-specific formatting."""
    base = execution.fills_df.copy()
    frames = []
    if not base.empty:
        if "source" in base.columns and not execution.risk_fills_df.empty:
            base = base.loc[~base["source"].astype(str).str.strip().str.lower().eq("risk")].copy()
        if keep_empty_base or not base.empty:
            frames.append(base)
    if not execution.risk_fills_df.empty:
        frames.append(execution.risk_fills_df.copy())
    if not frames:
        return pd.DataFrame()
    work = pd.concat(frames, ignore_index=True)
    if coerce_dates or "trade_date" in work.columns:
        work["_seq"] = pd.Series(range(len(work)), index=work.index, dtype="int64")
        if coerce_dates and "trade_date" in work.columns:
            work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
        order_num = (
            work["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
            if "order_id" in work.columns
            else pd.Series(float("nan"), index=work.index)
        )
        work["_order_num"] = pd.to_numeric(order_num, errors="coerce")
        work = work.sort_values(["trade_date", "_order_num", "_seq"], kind="mergesort").reset_index(drop=True)
    return work


def vectorized_fill_records(frames, *, coerce_dates: bool, include_costs: bool):
    """Yield unrounded strategy fills; each consumer retains its own field policy."""
    for slot_name, frame in frames:
        if (
            not isinstance(frame, pd.DataFrame)
            or frame.empty
            or not {"trade_date", "stock_code", "buy_price", "sell_price"}.issubset(frame.columns)
        ):
            continue
        work = frame.copy()
        if coerce_dates:
            work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
            work = work.dropna(subset=["trade_date"])
        work = work.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        shares = pd.to_numeric(work["shares"], errors="coerce").fillna(0.0) if "shares" in work.columns else None
        previous = shares.shift(1).fillna(0.0) if isinstance(shares, pd.Series) else None
        prices = {
            side: pd.to_numeric(work[column], errors="coerce")
            for side, column in (("buy", "buy_price"), ("sell", "sell_price"))
        }
        fees = {
            name: pd.to_numeric(work[name], errors="coerce")
            for name in ("commission", "stamp_tax", "slippage_cost", "total_cost")
            if include_costs and name in work.columns
        }
        for index, record in work.iterrows():
            sides = [side for side in ("buy", "sell") if pd.notna(prices[side].iloc[index])]
            if not sides:
                continue
            note = "；".join(
                part
                for part in (
                    "同日同时买卖，处理后持仓帧成本未拆分" if len(sides) == 2 else "",
                    "处理后持仓帧未提供股数与费用明细" if shares is None else "",
                )
                if part
            )
            for side in sides:
                qty = None
                if isinstance(shares, pd.Series) and isinstance(previous, pd.Series):
                    delta = (
                        float(shares.iloc[index] - previous.iloc[index])
                        if side == "buy"
                        else float(previous.iloc[index] - shares.iloc[index])
                    )
                    qty = max(delta, 0.0)
                costs = {name: values.iloc[index] if len(sides) == 1 else None for name, values in fees.items()}
                yield slot_name, record, side, qty, prices[side].iloc[index], costs, note


def _execution_from_result(result: RunResult):
    payload = result.payload
    return payload.execution if isinstance(payload, (CurvePayload, AssessPayload)) else None


def _rows_from_broker_fills(result: RunResult) -> list[dict[str, Any]]:
    execution = _execution_from_result(result)
    if not isinstance(execution, LedgerExecutionArtifacts):
        return []
    work = ordered_ledger_fills(execution, coerce_dates=True, keep_empty_base=False)
    if work.empty:
        return []

    rows: list[dict[str, Any]] = []
    for _, record in work.iterrows():
        slot_id = str(record.get("slot_id", "") or "").strip()
        source = str(record.get("source", "strategy") or "strategy").strip().lower()
        _append_row(
            rows,
            trade_date=record.get("trade_date"),
            portfolio=_slot_label(slot_id) if slot_id else "portfolio",
            stock_code=str(record.get("stock_code", "") or ""),
            side=str(record.get("side", "") or ""),
            qty=record.get("qty"),
            price=record.get("price"),
            cash_delta=record.get("cash_delta"),
            commission=record.get("commission"),
            stamp_tax=record.get("stamp_tax"),
            slippage_cost=record.get("slippage_cost"),
            total_cost=record.get("total_cost"),
            source=source,
            order_id=str(record.get("order_id", "") or ""),
            engine=result.request.engine_id or "broker",
            note=str(record.get("note", "") or ""),
        )
    return rows


def _rows_from_vectorized_frames(result: RunResult) -> list[dict[str, Any]]:
    execution = _execution_from_result(result)
    if not isinstance(execution, VectorizedExecutionArtifacts):
        return []
    rows = []
    frames = sorted(execution.processed_frames.items(), key=lambda item: str(item[0]).casefold())
    for slot, record, side, qty, price, _costs, _note in vectorized_fill_records(
        frames, coerce_dates=True, include_costs=False
    ):
        _append_row(
            rows,
            trade_date=record.get("trade_date"),
            portfolio=_slot_label(slot),
            stock_code=str(record.get("stock_code", "") or ""),
            side=side,
            qty=qty,
            price=price,
            source="strategy",
            engine="vectorized",
            note="vectorized fill projection",
        )
    return rows


def _ledger_meta(rows: list[dict[str, Any]], *, engine: str) -> dict[str, Any]:
    side_counts: dict[str, int] = {}
    source_counts: dict[str, int] = {}
    for row in rows:
        side = str(row.get("side") or "").strip().lower()
        source = str(row.get("source") or "").strip().lower()
        if side:
            side_counts[side] = side_counts.get(side, 0) + 1
        if source:
            source_counts[source] = source_counts.get(source, 0) + 1
    return {
        "count": int(len(rows)),
        "engine": engine,
        "side_counts": dict(sorted(side_counts.items(), key=lambda item: str(item[0]).casefold())),
        "source_counts": dict(sorted(source_counts.items(), key=lambda item: str(item[0]).casefold())),
    }


def build_fills_ledger_payload(result: RunResult) -> dict[str, Any] | None:
    broker_rows = _rows_from_broker_fills(result)
    if broker_rows:
        rows = broker_rows
        engine = "broker"
    else:
        rows = _rows_from_vectorized_frames(result)
        engine = "vectorized"
    if not rows:
        return None
    rows = sorted(rows, key=lambda row: (str(row.get("trade_date") or ""), str(row.get("portfolio") or "")))
    return {
        **artifact_schema_fields("fills_ledger", FILLS_LEDGER_SCHEMA_VERSION),
        "columns": list(FILLS_LEDGER_COLUMNS),
        "records": rows,
        "meta": _ledger_meta(rows, engine=engine),
    }


__all__ = ["FILLS_LEDGER_COLUMNS", "build_fills_ledger_payload"]
