"""
Export backtest artifacts to web-readable JSON files.

Usage after a backtest run:
    from web.exporter import export_run
    export_run(run_id, run_result=result)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from backtest.benchmark import build_benchmark_curves_from_net_value_payload
from backtest.fills_ledger import build_fills_ledger_payload
from backtest.market_state import compute_market_state_from_net_value_payload, summarize_market_state_payload
from backtest.results import PortfolioArtifacts, PortfolioRunResult
from core.artifact_schema import (
    DAILY_HOLDINGS_SCHEMA_VERSION,
    MARKET_STATE_SCHEMA_VERSION,
    NET_VALUE_SCHEMA_VERSION,
    TRADES_SCHEMA_VERSION,
    artifact_schema_fields,
)


EXECUTION_COLUMNS = [
    "日期",
    "组合",
    "股票代码",
    "方向",
    "股数",
    "成交价",
    "手续费",
    "印花税",
    "滑点",
    "手续费+印花税",
    "资金变动",
    "来源",
    "原仓位",
    "目标仓位",
    "风控原因",
    "净值风控",
    "回撤风控",
    "备注",
]

ORDER_COLUMNS = [
    "日期",
    "组合",
    "订单号",
    "股票代码",
    "方向",
    "委托股数",
    "成交股数",
    "价格",
    "状态",
    "原因",
    "来源",
    "价格类型",
    "备注",
]


def _web_data_dir(run_id: str) -> Path:
    return Path(__file__).resolve().parent / "data" / run_id


def _safe_float(v: Any) -> float:
    try:
        f = float(v)
        if pd.isna(f):
            return 0.0
        return f
    except Exception:
        return 0.0


def _df_to_json_safe(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Convert DataFrame to JSON-safe list of dicts."""
    records = []
    for _, row in df.iterrows():
        rec = {}
        for col in df.columns:
            val = row[col]
            if pd.isna(val):
                rec[col] = None
            elif isinstance(val, (pd.Timestamp,)):
                rec[col] = val.strftime("%Y-%m-%d")
            elif hasattr(val, "item"):
                rec[col] = val.item()
            else:
                rec[col] = val
        records.append(rec)
    return records


def require_explicit_artifacts(
    *,
    artifacts: PortfolioArtifacts | None = None,
    run_result: PortfolioRunResult | None = None,
) -> PortfolioArtifacts:
    error_msg = "需要显式 PortfolioArtifacts：请传入 artifacts，或传入带 artifacts 的 run_result。"
    if isinstance(artifacts, PortfolioArtifacts):
        return artifacts
    if isinstance(run_result, PortfolioRunResult):
        try:
            return run_result.require_artifacts()
        except ValueError as exc:
            raise ValueError(error_msg) from exc
    raise ValueError(error_msg)


def _resolved_trades_df(artifacts: PortfolioArtifacts) -> pd.DataFrame | None:
    df = artifacts.trade_segments_df_or_none()
    if isinstance(df, pd.DataFrame) and not df.empty:
        return df
    return artifacts.trade_segments_summary_df_or_none()


def _sorted_return_frames(artifacts: PortfolioArtifacts) -> list[tuple[str, pd.DataFrame]]:
    return artifacts.sorted_return_date_with_returns_items()


def _slot_label(name: str) -> str:
    return str(name).replace("df_", "").replace("_with_returns", "").replace("_", "-")


def _format_trade_date(value: Any) -> str:
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return str(value or "")
    return parsed.strftime("%Y-%m-%d")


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
    rounded = round(num)
    if abs(num - rounded) <= 1e-9:
        return int(rounded)
    return int(num)


def _normalize_holding_code_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.casefold() in {"none", "null", "nan"}:
        return ""
    return text


def _normalize_initial_asset_hint(value: Any) -> float | None:
    amount = _clean_float(value)
    if amount is None or float(amount) <= 0.0:
        return None
    return float(amount)


def _resolve_slot_initial_asset_hint(initial_asset_hint: Any, slot_count: int) -> float | None:
    total_asset = _normalize_initial_asset_hint(initial_asset_hint)
    if total_asset is None or int(slot_count) <= 0:
        return None
    return float(total_asset) / float(slot_count)


def _empty_execution_row() -> dict[str, Any]:
    return {column: None for column in EXECUTION_COLUMNS}


def _empty_order_row() -> dict[str, Any]:
    return {column: None for column in ORDER_COLUMNS}


def _append_execution_row(
    rows: list[dict[str, Any]],
    *,
    trade_date: Any,
    portfolio: str,
    stock_code: str = "",
    direction: str,
    shares: Any = None,
    price: Any = None,
    commission: Any = None,
    stamp_tax: Any = None,
    slippage_cost: Any = None,
    total_cost: Any = None,
    cash_delta: Any = None,
    source: str,
    before_ratio: Any = None,
    after_ratio: Any = None,
    risk_reason: str = "",
    risk_state: str = "",
    dd_state: str = "",
    note: str = "",
) -> None:
    row = _empty_execution_row()
    row["日期"] = _format_trade_date(trade_date)
    row["组合"] = str(portfolio or "")
    row["股票代码"] = str(stock_code or "")
    row["方向"] = str(direction or "")
    row["股数"] = _clean_int(shares)
    row["成交价"] = _clean_float(price, digits=4)
    row["手续费"] = _clean_float(commission, digits=6)
    row["印花税"] = _clean_float(stamp_tax, digits=6)
    row["滑点"] = _clean_float(slippage_cost, digits=6)
    row["手续费+印花税"] = _clean_float(total_cost, digits=6)
    row["资金变动"] = _clean_float(cash_delta, digits=6)
    row["来源"] = str(source or "")
    row["原仓位"] = _clean_float(before_ratio, digits=4)
    row["目标仓位"] = _clean_float(after_ratio, digits=4)
    row["风控原因"] = str(risk_reason or "")
    row["净值风控"] = str(risk_state or "")
    row["回撤风控"] = str(dd_state or "")
    row["备注"] = str(note or "")
    rows.append(row)


def _order_status_label(value: Any) -> str:
    raw = str(value or "").strip().lower()
    mapping = {
        "filled": "已成交",
        "rejected": "已拒绝",
        "skipped": "已跳过",
        "cancelled": "已取消",
        "canceled": "已取消",
    }
    return mapping.get(raw, str(value or ""))


def _append_order_row(
    rows: list[dict[str, Any]],
    *,
    trade_date: Any,
    portfolio: str,
    order_id: str,
    stock_code: str = "",
    direction: str,
    qty: Any = None,
    filled_qty: Any = None,
    price: Any = None,
    status: str = "",
    reason: str = "",
    source: str = "",
    exec_price_type: str = "",
    note: str = "",
) -> None:
    row = _empty_order_row()
    row["日期"] = _format_trade_date(trade_date)
    row["组合"] = str(portfolio or "")
    row["订单号"] = str(order_id or "")
    row["股票代码"] = str(stock_code or "")
    row["方向"] = str(direction or "")
    row["委托股数"] = _clean_int(qty)
    row["成交股数"] = _clean_int(filled_qty)
    row["价格"] = _clean_float(price, digits=4)
    row["状态"] = str(status or "")
    row["原因"] = str(reason or "")
    row["来源"] = str(source or "")
    row["价格类型"] = str(exec_price_type or "")
    row["备注"] = str(note or "")
    rows.append(row)


def _build_execution_rows_from_broker_fills(artifacts: PortfolioArtifacts) -> list[dict[str, Any]]:
    df = artifacts.portfolio_fills_df_or_none()
    if not isinstance(df, pd.DataFrame):
        return []

    rows: list[dict[str, Any]] = []
    frames: list[pd.DataFrame] = []
    if not df.empty:
        base_df = df.copy()
        risk_fills_df = df.attrs.get("risk_fills_df") if hasattr(df, "attrs") else None
        if "source" in base_df.columns and isinstance(risk_fills_df, pd.DataFrame) and not risk_fills_df.empty:
            source_series = base_df["source"].astype(str).str.strip().str.lower()
            base_df = base_df.loc[~source_series.eq("risk")].copy()
        frames.append(base_df)
    risk_fills_df = df.attrs.get("risk_fills_df") if hasattr(df, "attrs") else None
    if isinstance(risk_fills_df, pd.DataFrame) and not risk_fills_df.empty:
        frames.append(risk_fills_df.copy())
    if not frames:
        return []

    work = pd.concat(frames, ignore_index=True)
    if "trade_date" in work.columns:
        work["_seq"] = pd.Series(range(len(work)), index=work.index, dtype="int64")
        if "order_id" in work.columns:
            order_num = work["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
            work["_order_num"] = pd.to_numeric(order_num, errors="coerce")
        else:
            work["_order_num"] = pd.Series(float("nan"), index=work.index, dtype="float64")
        work = work.sort_values(["trade_date", "_order_num", "_seq"], kind="mergesort").reset_index(drop=True)
    for _, record in work.iterrows():
        side = str(record.get("side", "")).strip().lower()
        direction = "买入" if side == "buy" else ("卖出" if side == "sell" else str(record.get("side", "") or ""))
        source_raw = str(record.get("source", "") or "").strip().lower()
        source = "风控" if source_raw == "risk" else "策略"
        _append_execution_row(
            rows,
            trade_date=record.get("trade_date"),
            portfolio=_slot_label(str(record.get("slot_id", "") or "")) if str(record.get("slot_id", "") or "").strip() else "组合",
            stock_code=str(record.get("stock_code", "") or ""),
            direction=direction,
            shares=record.get("qty"),
            price=record.get("price"),
            commission=record.get("commission"),
            stamp_tax=record.get("stamp_tax"),
            slippage_cost=record.get("slippage_cost"),
            total_cost=record.get("total_cost"),
            cash_delta=record.get("cash_delta"),
            source=source,
            before_ratio=record.get("before_ratio"),
            after_ratio=record.get("after_ratio"),
            risk_reason=str(record.get("risk_reason", "") or ""),
            risk_state=str(record.get("risk_state", "") or ""),
            dd_state=str(record.get("dd_state", "") or ""),
            note=str(record.get("note", "") or ""),
        )
    return rows


def _build_order_rows_from_portfolio_orders(artifacts: PortfolioArtifacts) -> tuple[list[dict[str, Any]], dict[str, int] | None]:
    df = artifacts.portfolio_orders_df_or_none()
    if not isinstance(df, pd.DataFrame):
        return [], None

    frames: list[pd.DataFrame] = []
    base_df = df.copy()
    risk_orders_df = df.attrs.get("risk_orders_df") if hasattr(df, "attrs") else None
    if "source" in base_df.columns and isinstance(risk_orders_df, pd.DataFrame) and not risk_orders_df.empty:
        source_series = base_df["source"].astype(str).str.strip().str.lower()
        base_df = base_df.loc[~source_series.eq("risk")].copy()
    frames.append(base_df)
    if isinstance(risk_orders_df, pd.DataFrame) and not risk_orders_df.empty:
        frames.append(risk_orders_df.copy())
    if not any(isinstance(frame, pd.DataFrame) and not frame.empty for frame in frames):
        return [], None
    work = pd.concat(frames, ignore_index=True)
    work["_seq"] = pd.Series(range(len(work)), index=work.index, dtype="int64")
    if "trade_date" in work.columns:
        work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
    if "order_id" in work.columns:
        order_num = work["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
        work["_order_num"] = pd.to_numeric(order_num, errors="coerce")
    else:
        work["_order_num"] = pd.Series(float("nan"), index=work.index, dtype="float64")
    work = work.sort_values(["trade_date", "_order_num", "_seq"], kind="mergesort").reset_index(drop=True)

    rows: list[dict[str, Any]] = []
    status_counts = {
        "filled_count": 0,
        "rejected_count": 0,
        "skipped_count": 0,
        "cancelled_count": 0,
        "risk_count": 0,
    }
    for _, record in work.iterrows():
        side = str(record.get("side", "")).strip().lower()
        direction = "买入" if side == "buy" else ("卖出" if side == "sell" else str(record.get("side", "") or ""))
        source_raw = str(record.get("source", "") or "").strip().lower()
        source = "风控" if source_raw == "risk" else "策略"
        if source_raw == "risk":
            status_counts["risk_count"] += 1
        status_raw = str(record.get("status", "") or "").strip().lower()
        status = _order_status_label(status_raw)
        if status_raw == "filled":
            status_counts["filled_count"] += 1
        elif status_raw == "rejected":
            status_counts["rejected_count"] += 1
        elif status_raw == "skipped":
            status_counts["skipped_count"] += 1
        elif status_raw in {"cancelled", "canceled"}:
            status_counts["cancelled_count"] += 1
        _append_order_row(
            rows,
            trade_date=record.get("trade_date"),
            portfolio=_slot_label(str(record.get("slot_id", "") or "")) if str(record.get("slot_id", "") or "").strip() else "组合",
            order_id=str(record.get("order_id", "") or ""),
            stock_code=str(record.get("stock_code", "") or ""),
            direction=direction,
            qty=record.get("qty"),
            filled_qty=record.get("filled_qty", record.get("qty") if status_raw == "filled" else 0),
            price=record.get("price"),
            status=status,
            reason=str(record.get("reason", "") or ""),
            source=source,
            exec_price_type=str(record.get("exec_price_type", "") or ""),
            note=str(record.get("note", "") or ""),
        )
        rows[-1]["_order_num"] = record.get("_order_num")
        rows[-1]["_seq"] = record.get("_seq")
        rows[-1]["_status_raw"] = status_raw
        rows[-1]["_source_raw"] = source_raw
        rows[-1]["_side_raw"] = side

    def _order_row_sort_key(row: dict[str, Any]) -> tuple[object, float, int]:
        order_num = pd.to_numeric(row.get("_order_num"), errors="coerce")
        seq = pd.to_numeric(row.get("_seq"), errors="coerce")
        return (
            signal_sort_key(row.get("日期")),
            float(order_num) if pd.notna(order_num) else -1.0,
            int(seq) if pd.notna(seq) else -1,
        )

    rows = sorted(rows, key=_order_row_sort_key, reverse=True)
    for row in rows:
        row.pop("_order_num", None)
        row.pop("_seq", None)
    meta = {"count": len(rows)}
    meta.update(status_counts)
    return rows, meta


def _build_execution_rows_from_legacy_frames(artifacts: PortfolioArtifacts) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for slot_name, df in _sorted_return_frames(artifacts):
        if not isinstance(df, pd.DataFrame) or df.empty:
            continue
        required = {"trade_date", "stock_code", "buy_price", "sell_price"}
        if not required.issubset(df.columns):
            continue

        work = df.copy()
        work = work.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        shares = (
            pd.to_numeric(work["shares"], errors="coerce").fillna(0.0)
            if "shares" in work.columns
            else None
        )
        prev_shares = shares.shift(1).fillna(0.0) if isinstance(shares, pd.Series) else None
        buy_price = pd.to_numeric(work["buy_price"], errors="coerce")
        sell_price = pd.to_numeric(work["sell_price"], errors="coerce")
        commission = pd.to_numeric(work["commission"], errors="coerce") if "commission" in work.columns else pd.Series(0.0, index=work.index)
        stamp_tax = pd.to_numeric(work["stamp_tax"], errors="coerce") if "stamp_tax" in work.columns else pd.Series(0.0, index=work.index)
        slippage = pd.to_numeric(work["slippage_cost"], errors="coerce") if "slippage_cost" in work.columns else pd.Series(0.0, index=work.index)
        total_cost = pd.to_numeric(work["total_cost"], errors="coerce") if "total_cost" in work.columns else pd.Series(0.0, index=work.index)
        portfolio_label = _slot_label(slot_name)

        for idx, record in work.iterrows():
            has_buy = pd.notna(buy_price.iloc[idx])
            has_sell = pd.notna(sell_price.iloc[idx])
            if not has_buy and not has_sell:
                continue

            buy_qty = (
                max(float(shares.iloc[idx] - prev_shares.iloc[idx]), 0.0)
                if has_buy and isinstance(shares, pd.Series) and isinstance(prev_shares, pd.Series)
                else None
            )
            sell_qty = (
                max(float(prev_shares.iloc[idx] - shares.iloc[idx]), 0.0)
                if has_sell and isinstance(shares, pd.Series) and isinstance(prev_shares, pd.Series)
                else None
            )
            shared_cost_note = "；同日同时买卖，legacy 路径成本未拆分" if has_buy and has_sell else ""
            missing_detail_note = "" if "shares" in work.columns else "legacy 路径未提供股数与费用明细"
            combined_note = "；".join(part for part in (shared_cost_note.lstrip("；"), missing_detail_note) if part)

            if has_buy:
                _append_execution_row(
                    rows,
                    trade_date=record.get("trade_date"),
                    portfolio=portfolio_label,
                    stock_code=str(record.get("stock_code", "") or ""),
                    direction="买入",
                    shares=buy_qty,
                    price=buy_price.iloc[idx],
                    commission=None if has_sell or "commission" not in work.columns else commission.iloc[idx],
                    stamp_tax=None if has_sell or "stamp_tax" not in work.columns else stamp_tax.iloc[idx],
                    slippage_cost=None if has_sell or "slippage_cost" not in work.columns else slippage.iloc[idx],
                    total_cost=None if has_sell or "total_cost" not in work.columns else total_cost.iloc[idx],
                    source="策略",
                    note=combined_note,
                )
            if has_sell:
                _append_execution_row(
                    rows,
                    trade_date=record.get("trade_date"),
                    portfolio=portfolio_label,
                    stock_code=str(record.get("stock_code", "") or ""),
                    direction="卖出",
                    shares=sell_qty,
                    price=sell_price.iloc[idx],
                    commission=None if has_buy or "commission" not in work.columns else commission.iloc[idx],
                    stamp_tax=None if has_buy or "stamp_tax" not in work.columns else stamp_tax.iloc[idx],
                    slippage_cost=None if has_buy or "slippage_cost" not in work.columns else slippage.iloc[idx],
                    total_cost=None if has_buy or "total_cost" not in work.columns else total_cost.iloc[idx],
                    source="策略",
                    note=combined_note,
                )
    return rows


def _build_risk_adjustment_rows(artifacts: PortfolioArtifacts) -> list[dict[str, Any]]:
    fills_df = artifacts.portfolio_fills_df_or_none()
    if isinstance(fills_df, pd.DataFrame):
        risk_fills_df = fills_df.attrs.get("risk_fills_df") if hasattr(fills_df, "attrs") else None
        if isinstance(risk_fills_df, pd.DataFrame) and not risk_fills_df.empty:
            return []
        if "source" in fills_df.columns:
            source_series = fills_df["source"].astype(str).str.strip().str.lower()
            if source_series.eq("risk").any():
                return []
    df = artifacts.net_value_df_or_none()
    if not isinstance(df, pd.DataFrame) or df.empty:
        return []
    if "trade_date" not in df.columns or "final_position_ratio" not in df.columns:
        return []

    work = df.copy()
    work = work.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    ratios = pd.to_numeric(work["final_position_ratio"], errors="coerce")
    if ratios.notna().sum() <= 1:
        return []

    rows: list[dict[str, Any]] = []
    for idx in range(1, len(work)):
        before_ratio = ratios.iloc[idx - 1]
        after_ratio = ratios.iloc[idx]
        if pd.isna(before_ratio) or pd.isna(after_ratio):
            continue
        if abs(float(after_ratio) - float(before_ratio)) <= 1e-9:
            continue

        if float(after_ratio) < float(before_ratio):
            direction = "减仓"
        elif abs(float(after_ratio) - 1.0) <= 1e-9:
            direction = "恢复"
        else:
            direction = "加仓"
        note_parts = [f"组合仓位 {float(before_ratio):.4f} -> {float(after_ratio):.4f}"]
        risk_state = str(work.iloc[idx].get("risk_state", "") or "").strip()
        dd_state = str(work.iloc[idx].get("dd_state", "") or "").strip()
        if float(after_ratio) > float(before_ratio):
            risk_reason = "风控恢复"
        elif risk_state and risk_state != "NORMAL" and dd_state and dd_state != "NORMAL":
            risk_reason = "净值/回撤风控触发"
        elif dd_state and dd_state != "NORMAL":
            risk_reason = "回撤风控触发"
        elif risk_state and risk_state != "NORMAL":
            risk_reason = "净值风控触发"
        else:
            risk_reason = "风控调仓"
        if risk_state:
            note_parts.append(f"净值风控 {risk_state}")
        if dd_state:
            note_parts.append(f"回撤风控 {dd_state}")

        _append_execution_row(
            rows,
            trade_date=work.iloc[idx].get("trade_date"),
            portfolio="组合",
            direction=direction,
            source="风控",
            before_ratio=before_ratio,
            after_ratio=after_ratio,
            risk_reason=risk_reason,
            risk_state=risk_state,
            dd_state=dd_state,
            note="；".join(note_parts),
        )
    return rows


def _build_execution_payload(artifacts: PortfolioArtifacts) -> tuple[list[dict[str, Any]], dict[str, int] | None]:
    broker_rows = _build_execution_rows_from_broker_fills(artifacts)
    fill_rows = broker_rows if broker_rows else _build_execution_rows_from_legacy_frames(artifacts)
    risk_rows = _build_risk_adjustment_rows(artifacts)
    all_rows = sorted(fill_rows + risk_rows, key=lambda row: signal_sort_key(row.get("日期")), reverse=True)
    if not all_rows:
        return [], None
    fill_count = sum(1 for row in fill_rows if str(row.get("来源", "")).strip() != "风控")
    risk_count = sum(1 for row in fill_rows if str(row.get("来源", "")).strip() == "风控") + len(risk_rows)
    meta = {
        "count": len(all_rows),
        "fill_count": fill_count,
        "risk_count": risk_count,
    }
    return all_rows, meta


def signal_sort_key(value: Any) -> str:
    text = _format_trade_date(value)
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits[:8] if len(digits) >= 8 else text


def build_net_value_payload(artifacts: PortfolioArtifacts) -> dict[str, Any] | None:
    df = artifacts.net_value_df_or_none()
    if not isinstance(df, pd.DataFrame) or "trade_date" not in df.columns:
        return None

    df = df.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
    df = (
        df.dropna(subset=["trade_date"])
        .sort_values("trade_date", kind="mergesort")
        .drop_duplicates(subset=["trade_date"], keep="last")
        .reset_index(drop=True)
    )
    if df.empty:
        return None
    df["trade_date"] = df["trade_date"].dt.strftime("%Y-%m-%d")
    data: dict[str, Any] = {
        **artifact_schema_fields("net_value", NET_VALUE_SCHEMA_VERSION),
        "dates": df["trade_date"].tolist(),
    }

    if "sum_net_value" in df.columns:
        nv = pd.to_numeric(df["sum_net_value"], errors="coerce").fillna(1.0)
        data["net_value"] = [round(_safe_float(v), 6) for v in nv]
        peak = nv.cummax()
        dd = (nv - peak) / peak
        data["drawdown"] = [round(_safe_float(v), 6) for v in dd]

    if "utilization_rate" in df.columns:
        util = pd.to_numeric(df["utilization_rate"], errors="coerce").fillna(0.0)
        data["utilization"] = [round(_safe_float(v), 4) for v in util]

    nv_cols = [
        c for c in df.columns
        if c.endswith("_net_value") and c not in ("sum_net_value", "avg_net_value")
    ]
    if nv_cols:
        data["portfolios"] = {}
        for col in nv_cols:
            name = col.replace("_with_returns_net_value", "")
            vals = pd.to_numeric(df[col], errors="coerce").fillna(1.0)
            data["portfolios"][name] = [round(_safe_float(v), 6) for v in vals]
    return data


def build_market_state_payload(artifacts: PortfolioArtifacts, *, name: str = "", cfg=None) -> dict[str, Any] | None:
    nv_data = build_net_value_payload(artifacts)
    if not isinstance(nv_data, dict):
        return None
    benchmark_payload = (
        build_benchmark_curves_from_net_value_payload(nv_data, cfg=cfg)
        if cfg is not None
        else build_benchmark_curves_from_net_value_payload(nv_data)
    )
    if benchmark_payload:
        nv_data = {**nv_data, **benchmark_payload}
    payload = compute_market_state_from_net_value_payload(nv_data, name=name)
    if isinstance(payload, dict):
        payload = {
            **artifact_schema_fields("market_state", MARKET_STATE_SCHEMA_VERSION),
            **payload,
        }
    return payload


def build_trades_payload(artifacts: PortfolioArtifacts) -> dict[str, Any] | None:
    payload: dict[str, Any] = {
        **artifact_schema_fields("trades", TRADES_SCHEMA_VERSION),
    }
    stage_diagnostics = getattr(artifacts.stage_or_empty(), "diagnostics", None)
    if isinstance(stage_diagnostics, dict) and stage_diagnostics:
        payload["diagnostics"] = stage_diagnostics

    df = _resolved_trades_df(artifacts)
    if isinstance(df, pd.DataFrame) and not df.empty:
        payload["columns"] = list(df.columns)
        payload["records"] = _df_to_json_safe(df)

    execution_rows, execution_meta = _build_execution_payload(artifacts)
    if execution_rows:
        payload["execution_columns"] = EXECUTION_COLUMNS
        payload["execution_records"] = execution_rows
    if execution_meta:
        payload["execution_meta"] = execution_meta

    order_rows, order_meta = _build_order_rows_from_portfolio_orders(artifacts)
    if order_rows:
        payload["order_columns"] = ORDER_COLUMNS
        payload["order_records"] = order_rows
    if order_meta:
        payload["order_meta"] = order_meta

    fills_ledger = build_fills_ledger_payload(artifacts)
    if isinstance(fills_ledger, dict):
        payload["fills_ledger"] = fills_ledger

    return payload if len(payload) > 2 else None


def build_positions_payload(artifacts: PortfolioArtifacts) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for name, df in _sorted_return_frames(artifacts):
        keep_cols = []
        for col in (
            "trade_date", "stock_code", "direction", "open", "close",
            "net_value", "position", "buy_trade", "sell_trade",
            "return_pct", "utilization_rate", "effective_position_ratio",
        ):
            if col in df.columns:
                keep_cols.append(col)
        if not keep_cols:
            continue
        sub = df[keep_cols].copy()
        if "trade_date" in sub.columns:
            sub["trade_date"] = pd.to_datetime(sub["trade_date"]).dt.strftime("%Y-%m-%d")
        result.append({"name": name, "records": _df_to_json_safe(sub)})
    return result


def _normalize_holding_value(
    *,
    position_value_abs: Any,
    equity: Any,
    effective_ratio: Any,
    shares: Any,
    close: Any,
) -> float | None:
    effective_num = _clean_float(effective_ratio)
    equity_num = _clean_float(equity)
    if effective_num is not None and equity_num is not None:
        return round(equity_num * effective_num, 2)

    position_value_num = _clean_float(position_value_abs)
    if position_value_num is not None:
        return round(position_value_num, 2)

    shares_num = _clean_int(shares)
    close_num = _clean_float(close)
    if shares_num is not None and close_num is not None:
        return round(float(shares_num) * float(close_num), 2)
    return None


def _append_daily_holding_row(
    *,
    rows: list[dict[str, Any]],
    slot: str,
    code: Any,
    name: Any = None,
    direction: Any = None,
    close: Any = None,
    shares: Any = None,
    original_shares: Any = None,
    shares_scaled: Any = False,
    holding_value: Any = None,
    cost_price: Any = None,
    cost_value: Any = None,
    unrealized_pnl: Any = None,
    unrealized_pnl_pct: Any = None,
    net_value: Any = None,
    utilization_rate: Any = None,
    effective_position_ratio: Any = None,
) -> None:
    code_text = str(code or "").strip()
    if not code_text:
        return
    holding_value_clean = _clean_float(holding_value, digits=2)
    shares_clean = _clean_int(shares)
    original_shares_clean = _clean_int(original_shares)
    close_num = _clean_float(close)
    close_clean = _clean_float(close, digits=2)
    if (
        (shares_clean is None or int(shares_clean) <= 0)
        and holding_value_clean is not None
        and float(holding_value_clean) > 0.0
        and close_num is not None
        and abs(float(close_num)) > 1e-12
    ):
        scaled_shares = round(float(holding_value_clean) / float(close_num))
        if scaled_shares > 0:
            shares_clean = int(scaled_shares)
    if holding_value_clean is not None and abs(float(holding_value_clean)) <= 1e-12:
        if shares_clean is None or int(shares_clean) <= 0:
            return
    rows.append(
        {
            "slot": str(slot or ""),
            "code": code_text,
            "name": str(name or "").strip(),
            "dir": str(direction or "").strip(),
            "close": close_clean,
            "shares": shares_clean,
            "original_shares": original_shares_clean,
            "shares_scaled": bool(shares_scaled),
            "holding_value": holding_value_clean,
            "cost_price": _clean_float(cost_price, digits=4),
            "cost_value": _clean_float(cost_value, digits=2),
            "unrealized_pnl": _clean_float(unrealized_pnl, digits=2),
            "unrealized_pnl_pct": _clean_float(unrealized_pnl_pct, digits=6),
            "nv": _clean_float(net_value, digits=4),
            "utilization_rate": _clean_float(utilization_rate, digits=4),
            "effective_position_ratio": _clean_float(effective_position_ratio, digits=4),
        }
    )


def _normalize_trade_date_key(value: Any) -> str | None:
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return pd.Timestamp(parsed).normalize().strftime("%Y-%m-%d")


def _resolve_holding_dates(
    *,
    artifacts: PortfolioArtifacts,
    holdings_by_date: dict[str, list[dict[str, Any]]],
    summary_by_date: dict[str, dict[str, Any]],
) -> list[str]:
    dates: list[str] = []
    seen: set[str] = set()
    merged_df = artifacts.net_value_df_or_none()
    if isinstance(merged_df, pd.DataFrame) and "trade_date" in merged_df.columns:
        for value in pd.to_datetime(merged_df["trade_date"], errors="coerce"):
            if pd.isna(value):
                continue
            date_key = pd.Timestamp(value).normalize().strftime("%Y-%m-%d")
            if date_key in seen:
                continue
            seen.add(date_key)
            dates.append(date_key)
    for date_key in sorted(set(summary_by_date) | set(holdings_by_date)):
        if date_key in seen:
            continue
        seen.add(date_key)
        dates.append(date_key)
    return dates


def _build_daily_summary_row(
    *,
    net_value: Any = None,
    asset: Any = None,
    cash: Any = None,
    position_value: Any = None,
    cum_pnl: Any = None,
    daily_pnl: Any = None,
    realized_pnl: Any = None,
    unrealized_pnl: Any = None,
    daily_return: Any = None,
    holding_count: Any = None,
) -> dict[str, Any]:
    return {
        "net_value": _clean_float(net_value, digits=4),
        "asset": _clean_float(asset, digits=2),
        "cash": _clean_float(cash, digits=2),
        "position_value": _clean_float(position_value, digits=2),
        "cum_pnl": _clean_float(cum_pnl, digits=2),
        "daily_pnl": _clean_float(daily_pnl, digits=2),
        "realized_pnl": _clean_float(realized_pnl, digits=2),
        "unrealized_pnl": _clean_float(unrealized_pnl, digits=2),
        "daily_return": _clean_float(daily_return, digits=6),
        "holding_count": _clean_int(holding_count),
    }


def _sum_holding_value(rows: list[dict[str, Any]]) -> float | None:
    total = 0.0
    found = False
    for row in rows:
        value = _clean_float(row.get("holding_value"))
        if value is None:
            continue
        total += float(value)
        found = True
    if not found:
        return None
    return round(total, 2)


def _sum_row_metric(rows: list[dict[str, Any]], field: str) -> float | None:
    total = 0.0
    found = False
    for row in rows:
        value = _clean_float(row.get(field))
        if value is None:
            continue
        total += float(value)
        found = True
    if not found:
        return None
    return round(total, 2)


def _average_holding_net_value(rows: list[dict[str, Any]]) -> float | None:
    values: list[float] = []
    for row in rows:
        value = _clean_float(row.get("nv"))
        if value is None:
            continue
        values.append(float(value))
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def _normalized_portfolio_fills_df(artifacts: PortfolioArtifacts) -> pd.DataFrame:
    df = artifacts.portfolio_fills_df_or_none()
    if not isinstance(df, pd.DataFrame):
        return pd.DataFrame()

    frames: list[pd.DataFrame] = []
    risk_fills_df = df.attrs.get("risk_fills_df") if hasattr(df, "attrs") else None
    if not df.empty:
        base_df = df.copy()
        if "source" in base_df.columns and isinstance(risk_fills_df, pd.DataFrame) and not risk_fills_df.empty:
            source_series = base_df["source"].astype(str).str.strip().str.lower()
            base_df = base_df.loc[~source_series.eq("risk")].copy()
        frames.append(base_df)
    if isinstance(risk_fills_df, pd.DataFrame) and not risk_fills_df.empty:
        frames.append(risk_fills_df.copy())
    if not frames:
        return pd.DataFrame()

    work = pd.concat(frames, ignore_index=True)
    if "trade_date" not in work.columns:
        return pd.DataFrame()
    work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce").dt.normalize()
    work = work.dropna(subset=["trade_date"])
    if work.empty:
        return pd.DataFrame()
    work["stock_code"] = work.get("stock_code", "").map(_normalize_holding_code_text)
    work = work.loc[work["stock_code"].ne("")].copy()
    if work.empty:
        return pd.DataFrame()
    work["side"] = work.get("side", "").astype(str).str.strip().str.lower()
    work["qty"] = pd.to_numeric(work.get("qty"), errors="coerce").fillna(0).astype(int)
    work["cash_delta"] = pd.to_numeric(work.get("cash_delta"), errors="coerce")
    work["price"] = pd.to_numeric(work.get("price"), errors="coerce")
    work["total_cost"] = pd.to_numeric(work.get("total_cost"), errors="coerce")
    work["_seq"] = pd.Series(range(len(work)), index=work.index, dtype="int64")
    if "order_id" in work.columns:
        order_num = work["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
        work["_order_num"] = pd.to_numeric(order_num, errors="coerce")
    else:
        work["_order_num"] = pd.Series(float("nan"), index=work.index, dtype="float64")
    work = work.sort_values(["trade_date", "_order_num", "_seq"], kind="mergesort").reset_index(drop=True)
    return work


def _holding_state_key(slot: str, code: str) -> tuple[str, str]:
    return str(slot or ""), str(code or "")


def _lookup_unique_state_by_code(
    state_map: dict[tuple[str, str], dict[str, Any]],
    code: Any,
) -> dict[str, Any]:
    code_text = _normalize_holding_code_text(code)
    if not code_text or not isinstance(state_map, dict) or not state_map:
        return {}
    matches = [value for (slot_name, stock_code), value in state_map.items() if stock_code == code_text]
    if len(matches) != 1:
        return {}
    return matches[0] if isinstance(matches[0], dict) else {}


def _build_fill_accounting_snapshots(
    artifacts: PortfolioArtifacts,
    *,
    ordered_dates: list[str],
) -> tuple[dict[str, dict[tuple[str, str], dict[str, Any]]], dict[str, float]]:
    work = _normalized_portfolio_fills_df(artifacts)
    if work.empty or not ordered_dates:
        return {}, {}

    fills_by_date: dict[str, list[dict[str, Any]]] = {}
    for _, row in work.iterrows():
        date_key = _normalize_trade_date_key(row.get("trade_date"))
        if not date_key:
            continue
        slot_raw = str(row.get("slot_id", "") or "").strip()
        slot_label = _slot_label(slot_raw) if slot_raw else "组合"
        fills_by_date.setdefault(date_key, []).append(
            {
                "slot": slot_label,
                "stock_code": str(row.get("stock_code", "") or "").strip(),
                "side": str(row.get("side", "") or "").strip().lower(),
                "qty": int(row.get("qty", 0) or 0),
                "cash_delta": _clean_float(row.get("cash_delta")),
                "price": _clean_float(row.get("price")),
                "total_cost": _clean_float(row.get("total_cost")),
            }
        )

    states_by_date: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
    realized_cum_by_date: dict[str, float] = {}
    current_positions: dict[tuple[str, str], dict[str, Any]] = {}
    realized_cum = 0.0

    for date_key in ordered_dates:
        for fill in fills_by_date.get(date_key, []):
            key = _holding_state_key(fill["slot"], fill["stock_code"])
            side = str(fill.get("side", "") or "").strip().lower()
            qty = int(fill.get("qty", 0) or 0)
            if qty <= 0 or not key[1]:
                continue
            cash_delta = _clean_float(fill.get("cash_delta"))
            price = _clean_float(fill.get("price"))
            total_cost = _clean_float(fill.get("total_cost")) or 0.0
            state = current_positions.get(key, {"qty": 0, "cost_basis": 0.0})
            current_qty = int(state.get("qty", 0) or 0)
            current_basis = float(state.get("cost_basis", 0.0) or 0.0)

            if side == "buy":
                basis_increase = (
                    -float(cash_delta)
                    if cash_delta is not None and cash_delta < 0
                    else float(qty) * float(price or 0.0) + float(total_cost)
                )
                new_qty = current_qty + qty
                new_basis = current_basis + float(basis_increase)
                current_positions[key] = {"qty": new_qty, "cost_basis": new_basis}
                continue

            if side != "sell" or current_qty <= 0:
                continue
            sell_qty = min(current_qty, qty)
            if sell_qty <= 0:
                continue
            scale = float(sell_qty) / float(qty) if qty > 0 else 0.0
            avg_cost = current_basis / float(current_qty) if current_qty > 0 else 0.0
            allocated_cost = avg_cost * float(sell_qty)
            proceeds = (
                float(cash_delta) * scale
                if cash_delta is not None
                else (float(sell_qty) * float(price or 0.0) - float(total_cost) * scale)
            )
            realized_cum += proceeds - allocated_cost
            remain_qty = current_qty - sell_qty
            remain_basis = max(current_basis - allocated_cost, 0.0)
            if remain_qty > 0:
                current_positions[key] = {"qty": remain_qty, "cost_basis": remain_basis}
            else:
                current_positions.pop(key, None)

        snapshot: dict[tuple[str, str], dict[str, Any]] = {}
        for key, state in current_positions.items():
            qty = int(state.get("qty", 0) or 0)
            cost_basis = float(state.get("cost_basis", 0.0) or 0.0)
            if qty <= 0:
                continue
            snapshot[key] = {
                "qty": qty,
                "cost_basis": cost_basis,
                "avg_cost": cost_basis / float(qty) if qty > 0 else None,
            }
        states_by_date[date_key] = snapshot
        realized_cum_by_date[date_key] = round(realized_cum, 2)

    return states_by_date, realized_cum_by_date


def _build_slot_like_cost_snapshots(
    artifacts: PortfolioArtifacts,
) -> dict[str, dict[tuple[str, str], dict[str, Any]]]:
    out: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
    for slot_name, df in _sorted_return_frames(artifacts):
        if not isinstance(df, pd.DataFrame) or df.empty or "trade_date" not in df.columns or "stock_code" not in df.columns:
            continue
        slot_label = _slot_label(slot_name)
        work = df.copy()
        work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
        work = work.dropna(subset=["trade_date"]).sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        if work.empty:
            continue
        current_code = ""
        current_cost: float | None = None
        for _, row in work.iterrows():
            code = _normalize_holding_code_text(row.get("stock_code"))
            date_key = _normalize_trade_date_key(row.get("trade_date"))
            if not date_key or not code:
                current_code = ""
                current_cost = None
                continue
            buy_price = _clean_float(row.get("buy_price"))
            if code != current_code:
                current_code = code
                current_cost = buy_price
            elif buy_price is not None:
                current_cost = buy_price
            raw_shares = _clean_int(row.get("shares"))
            out.setdefault(date_key, {})[_holding_state_key(slot_label, code)] = {
                "qty": raw_shares,
                "avg_cost": current_cost,
            }
    return out


def _enrich_holdings_rows_with_accounting(
    artifacts: PortfolioArtifacts,
    *,
    holdings_by_date: dict[str, list[dict[str, Any]]],
    ordered_dates: list[str],
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, float]]:
    fill_states_by_date, realized_cum_by_date = _build_fill_accounting_snapshots(
        artifacts,
        ordered_dates=ordered_dates,
    )
    fallback_states_by_date = _build_slot_like_cost_snapshots(artifacts) if not fill_states_by_date else {}

    enriched: dict[str, list[dict[str, Any]]] = {}
    for date_key in ordered_dates:
        rows = holdings_by_date.get(date_key, [])
        if not rows:
            continue
        day_rows: list[dict[str, Any]] = []
        fill_state = fill_states_by_date.get(date_key, {})
        fallback_state = fallback_states_by_date.get(date_key, {})
        for row in rows:
            item = dict(row)
            key = _holding_state_key(item.get("slot"), item.get("code"))
            state = (
                fill_state.get(key)
                or fallback_state.get(key)
                or _lookup_unique_state_by_code(fill_state, item.get("code"))
                or _lookup_unique_state_by_code(fallback_state, item.get("code"))
                or {}
            )
            close = _clean_float(item.get("close"))
            holding_value = _clean_float(item.get("holding_value"))
            shares = _clean_int(item.get("shares"))
            state_qty = _clean_int(state.get("qty"))
            if (
                shares is None
                and state_qty is not None
                and (
                    close is None
                    or holding_value is None
                    or abs(float(holding_value) - float(state_qty) * float(close)) <= 0.01
                )
            ):
                # Only backfill shares when the row is not intentionally exposure-scaled.
                shares = state_qty
                item["shares"] = shares
            avg_cost = _clean_float(state.get("avg_cost"))
            cost_basis = _clean_float(state.get("cost_basis"))
            cost_value: float | None = None
            if cost_basis is not None and state_qty is not None and close is not None and holding_value is not None:
                market_value = float(state_qty) * float(close)
                scale = float(holding_value) / market_value if market_value > 1e-12 else 1.0
                cost_value = round(float(cost_basis) * float(scale), 2)
            elif avg_cost is not None:
                qty_for_cost = state_qty if state_qty is not None else shares
                if qty_for_cost is not None:
                    cost_value = round(float(avg_cost) * float(qty_for_cost), 2)
                    if close is not None and holding_value is not None:
                        market_value = float(qty_for_cost) * float(close)
                        if market_value > 1e-12:
                            scale = float(holding_value) / market_value
                            cost_value = round(float(cost_value) * float(scale), 2)
            unrealized_pnl = (
                round(float(holding_value) - float(cost_value), 2)
                if holding_value is not None and cost_value is not None
                else None
            )
            unrealized_pnl_pct = (
                float(unrealized_pnl) / float(cost_value)
                if unrealized_pnl is not None and cost_value is not None and abs(float(cost_value)) > 1e-12
                else None
            )
            item["cost_price"] = _clean_float(avg_cost, digits=4)
            item["cost_value"] = _clean_float(cost_value, digits=2)
            item["unrealized_pnl"] = _clean_float(unrealized_pnl, digits=2)
            item["unrealized_pnl_pct"] = _clean_float(unrealized_pnl_pct, digits=6)
            day_rows.append(item)
        enriched[date_key] = day_rows
    return enriched, realized_cum_by_date


def _slot_like_terminal_rows(df: pd.DataFrame) -> pd.DataFrame:
    """Keep the final end-of-day row for each slot/date snapshot."""
    if not isinstance(df, pd.DataFrame) or df.empty or "trade_date" not in df.columns:
        return pd.DataFrame()
    work = df.copy()
    work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
    work = work.dropna(subset=["trade_date"]).reset_index(drop=True)
    if work.empty:
        return pd.DataFrame()
    work["_row_seq"] = pd.Series(range(len(work)), index=work.index, dtype="int64")
    work = work.sort_values(["trade_date", "_row_seq"], kind="mergesort")
    terminal = work.groupby("trade_date", sort=False, group_keys=False).tail(1).copy()
    return terminal.sort_values(["trade_date", "_row_seq"], kind="mergesort").drop(columns=["_row_seq"])


def _collect_slot_like_account_metrics_by_date(
    artifacts: PortfolioArtifacts,
) -> dict[str, dict[str, Any]]:
    by_date: dict[str, dict[str, Any]] = {}
    for _, df in _sorted_return_frames(artifacts):
        if not isinstance(df, pd.DataFrame) or df.empty or "trade_date" not in df.columns:
            continue
        work = _slot_like_terminal_rows(df)
        if work.empty:
            continue
        for _, row in work.iterrows():
            date_key = _normalize_trade_date_key(row.get("trade_date"))
            if not date_key:
                continue
            entry = by_date.setdefault(
                date_key,
                {
                    "asset": 0.0,
                    "cash": 0.0,
                    "position_value": 0.0,
                    "has_asset": False,
                    "has_cash": False,
                    "has_position_value": False,
                },
            )
            asset = _clean_float(row.get("equity"))
            effective_ratio = row.get("effective_position_ratio", row.get("utilization_rate"))
            position_value = _normalize_holding_value(
                position_value_abs=row.get("position_value_abs"),
                equity=row.get("equity"),
                effective_ratio=effective_ratio,
                shares=row.get("shares"),
                close=row.get("close"),
            )
            cash = _clean_float(row.get("cash"))
            if asset is not None:
                entry["asset"] += float(asset)
                entry["has_asset"] = True
            if position_value is not None:
                entry["position_value"] += float(position_value)
                entry["has_position_value"] = True
            if cash is not None:
                entry["cash"] += float(cash)
                entry["has_cash"] = True
    return by_date


def _resolve_slot_like_initial_asset(
    *,
    ordered_dates: list[str],
    merged_metrics: dict[str, dict[str, Any]],
    account_metrics: dict[str, dict[str, Any]],
    initial_asset_hint: Any = None,
) -> float | None:
    hinted_asset = _normalize_initial_asset_hint(initial_asset_hint)
    if hinted_asset is not None:
        return hinted_asset
    for date_key in ordered_dates:
        slot_metrics = account_metrics.get(date_key, {})
        if not slot_metrics.get("has_asset"):
            continue
        asset = _clean_float(slot_metrics.get("asset"))
        net_value = _clean_float(merged_metrics.get(date_key, {}).get("net_value"))
        if asset is None:
            continue
        if net_value is not None and abs(float(net_value) - 1.0) <= 1e-6:
            return float(asset)
    for date_key in ordered_dates:
        slot_metrics = account_metrics.get(date_key, {})
        if not slot_metrics.get("has_asset"):
            continue
        asset = _clean_float(slot_metrics.get("asset"))
        if asset is not None:
            return float(asset)
    return None


def _build_slot_like_daily_summary_payload(
    artifacts: PortfolioArtifacts,
    *,
    holdings_by_date: dict[str, list[dict[str, Any]]],
    realized_cum_by_date: dict[str, float] | None = None,
    initial_asset_hint: Any = None,
) -> dict[str, dict[str, Any]]:
    merged_df = artifacts.net_value_df_or_none()
    merged_metrics: dict[str, dict[str, Any]] = {}
    ordered_dates: list[str] = []
    if isinstance(merged_df, pd.DataFrame) and not merged_df.empty and "trade_date" in merged_df.columns:
        work = merged_df.copy()
        work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
        work = work.dropna(subset=["trade_date"]).sort_values("trade_date", kind="mergesort")
        for _, row in work.iterrows():
            date_key = _normalize_trade_date_key(row.get("trade_date"))
            if not date_key:
                continue
            ordered_dates.append(date_key)
            merged_metrics[date_key] = {
                "net_value": row.get("sum_net_value", row.get("net_value")),
                "daily_return": row.get("daily_return"),
            }

    account_metrics = _collect_slot_like_account_metrics_by_date(artifacts)
    all_dates = ordered_dates or sorted(set(account_metrics) | set(holdings_by_date))
    initial_asset = _resolve_slot_like_initial_asset(
        ordered_dates=all_dates,
        merged_metrics=merged_metrics,
        account_metrics=account_metrics,
        initial_asset_hint=initial_asset_hint,
    )

    summary_by_date: dict[str, dict[str, Any]] = {}
    prev_asset: float | None = None
    for date_key in all_dates:
        metrics = merged_metrics.get(date_key, {})
        slot_metrics = account_metrics.get(date_key, {})
        rows = holdings_by_date.get(date_key, [])
        unrealized_pnl = _sum_row_metric(rows, "unrealized_pnl")
        net_value = _clean_float(metrics.get("net_value"))
        position_value = (
            round(float(slot_metrics["position_value"]), 2)
            if slot_metrics.get("has_position_value")
            else _sum_holding_value(rows)
        )
        asset = (
            round(float(initial_asset) * float(net_value), 2)
            if initial_asset is not None and net_value is not None
            else None
        )
        if asset is None and slot_metrics.get("has_asset"):
            asset = round(float(slot_metrics["asset"]), 2)
        cash = (
            round(float(asset) - float(position_value), 2)
            if asset is not None and position_value is not None
            else None
        )
        if cash is None and slot_metrics.get("has_cash"):
            cash = round(float(slot_metrics["cash"]), 2)
        if cash is None and asset is not None and position_value is not None:
            cash = round(float(asset) - float(position_value), 2)
        if position_value is None and asset is not None and cash is not None:
            position_value = round(float(asset) - float(cash), 2)
        if position_value is None and not rows:
            position_value = 0.0
        if cash is None and asset is not None and not rows:
            cash = round(float(asset), 2)

        if asset is not None:
            daily_pnl = 0.0 if prev_asset is None else float(asset) - float(prev_asset)
            cum_pnl = float(asset) - float(initial_asset) if initial_asset is not None else None
            prev_asset = float(asset)
        else:
            daily_pnl = None
            cum_pnl = None

        realized_pnl = (
            _clean_float(realized_cum_by_date.get(date_key))
            if isinstance(realized_cum_by_date, dict) and date_key in realized_cum_by_date
            else (
                round(float(cum_pnl) - float(unrealized_pnl), 2)
                if cum_pnl is not None and unrealized_pnl is not None
                else None
            )
        )

        daily_return = metrics.get("daily_return")
        if daily_return is None and asset is not None and prev_asset is not None:
            prev_for_return = float(asset) - float(daily_pnl or 0.0)
            if abs(prev_for_return) > 1e-12:
                daily_return = float(asset) / prev_for_return - 1.0

        summary_by_date[date_key] = _build_daily_summary_row(
            net_value=net_value if net_value is not None else _average_holding_net_value(rows),
            asset=asset,
            cash=cash,
            position_value=position_value,
            cum_pnl=cum_pnl,
            daily_pnl=daily_pnl,
            realized_pnl=realized_pnl,
            unrealized_pnl=unrealized_pnl,
            daily_return=daily_return,
            holding_count=len(rows),
        )
    return summary_by_date


def _build_broker_daily_summary_payload(
    artifacts: PortfolioArtifacts,
    *,
    holdings_by_date: dict[str, list[dict[str, Any]]],
    realized_cum_by_date: dict[str, float] | None = None,
) -> dict[str, dict[str, Any]]:
    merged_df = artifacts.net_value_df_or_none()
    if not isinstance(merged_df, pd.DataFrame) or merged_df.empty or "trade_date" not in merged_df.columns:
        return {}

    work = merged_df.copy()
    work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
    work = work.dropna(subset=["trade_date"]).sort_values("trade_date", kind="mergesort")
    if work.empty:
        return {}

    summary_by_date: dict[str, dict[str, Any]] = {}
    initial_asset: float | None = None
    prev_asset: float | None = None
    for _, row in work.iterrows():
        date_key = _normalize_trade_date_key(row.get("trade_date"))
        if not date_key:
            continue
        rows = holdings_by_date.get(date_key, [])
        unrealized_pnl = _sum_row_metric(rows, "unrealized_pnl")
        asset = _clean_float(row.get("equity"))
        cash = _clean_float(row.get("cash"))
        position_value = _clean_float(row.get("position_value"))
        if position_value is None:
            position_value = _sum_holding_value(rows)
        if position_value is None and not rows:
            position_value = 0.0
        if cash is None and asset is not None and position_value is not None:
            cash = round(float(asset) - float(position_value), 2)
        if cash is None and asset is not None and not rows:
            cash = round(float(asset), 2)

        if asset is not None and initial_asset is None:
            initial_asset = float(asset)
        if asset is not None:
            daily_pnl = 0.0 if prev_asset is None else float(asset) - float(prev_asset)
            cum_pnl = float(asset) - float(initial_asset) if initial_asset is not None else None
            prev_asset = float(asset)
        else:
            daily_pnl = None
            cum_pnl = None

        realized_pnl = (
            _clean_float(realized_cum_by_date.get(date_key))
            if isinstance(realized_cum_by_date, dict) and date_key in realized_cum_by_date
            else (
                round(float(cum_pnl) - float(unrealized_pnl), 2)
                if cum_pnl is not None and unrealized_pnl is not None
                else None
            )
        )

        daily_return = row.get("daily_return")
        if daily_return is None and asset is not None and prev_asset is not None:
            prev_for_return = float(asset) - float(daily_pnl or 0.0)
            if abs(prev_for_return) > 1e-12:
                daily_return = float(asset) / prev_for_return - 1.0

        summary_by_date[date_key] = _build_daily_summary_row(
            net_value=row.get("sum_net_value", row.get("net_value")),
            asset=asset,
            cash=cash,
            position_value=position_value,
            cum_pnl=cum_pnl,
            daily_pnl=daily_pnl,
            realized_pnl=realized_pnl,
            unrealized_pnl=unrealized_pnl,
            daily_return=daily_return,
            holding_count=len(rows),
        )
    return summary_by_date


def _build_slot_like_daily_holdings_payload(
    artifacts: PortfolioArtifacts,
    *,
    initial_asset_hint: Any = None,
) -> dict[str, list[dict[str, Any]]] | None:
    frames = []
    for slot_name, df in _sorted_return_frames(artifacts):
        slot_label = _slot_label(slot_name)
        if "trade_date" not in df.columns or "stock_code" not in df.columns:
            continue
        keep_cols = [
            col for col in (
                "trade_date",
                "stock_code",
                "stock_name",
                "direction",
                "close",
                "shares",
                "position_value_abs",
                "equity",
                "net_value",
                "position",
                "utilization_rate",
                "utilization_rate_raw",
                "effective_position_ratio",
            )
            if col in df.columns
        ]
        sub = df[keep_cols].copy()
        # Processed slot frames may carry DataFrame attrs (for example slot orders/fills).
        # Clear attrs before concat so pandas does not compare embedded DataFrames.
        sub.attrs = {}
        for col in (
            "stock_name",
            "direction",
            "close",
            "shares",
            "position_value_abs",
            "equity",
            "net_value",
            "position",
            "utilization_rate",
            "utilization_rate_raw",
            "effective_position_ratio",
        ):
            if col not in sub.columns:
                sub[col] = None
        sub["slot"] = slot_label
        frames.append(sub)

    if not frames:
        return None

    all_df = pd.concat(frames, ignore_index=True)
    all_df["stock_code"] = all_df["stock_code"].map(_normalize_holding_code_text)
    all_df = all_df.loc[all_df["stock_code"].ne("")]
    if all_df.empty:
        return None

    all_df["trade_date"] = pd.to_datetime(all_df["trade_date"], errors="coerce")
    all_df = all_df.dropna(subset=["trade_date"])
    if all_df.empty:
        return None

    raw_ratio = pd.to_numeric(all_df["utilization_rate_raw"], errors="coerce")
    effective_ratio_source = all_df["effective_position_ratio"].where(
        all_df["effective_position_ratio"].notna(),
        all_df["utilization_rate"],
    )
    if "position" in all_df.columns:
        effective_ratio_source = effective_ratio_source.where(
            effective_ratio_source.notna(),
            all_df["position"],
        )
    effective_ratio = pd.to_numeric(effective_ratio_source, errors="coerce")
    share_series = pd.to_numeric(all_df["shares"], errors="coerce")
    scaled_mask = raw_ratio.notna() & effective_ratio.notna() & ((raw_ratio - effective_ratio).abs() > 1e-9)
    slot_initial_asset = _resolve_slot_initial_asset_hint(initial_asset_hint, len(frames))
    resolved_equity = pd.to_numeric(all_df["equity"], errors="coerce")
    if slot_initial_asset is not None:
        net_value_series = pd.to_numeric(all_df["net_value"], errors="coerce")
        resolved_equity = resolved_equity.where(
            resolved_equity.notna(),
            net_value_series * float(slot_initial_asset),
        )
    all_df["original_shares"] = share_series
    all_df["shares_scaled"] = scaled_mask
    all_df["shares"] = share_series.where(~scaled_mask)
    all_df["effective_position_ratio"] = effective_ratio
    all_df["resolved_equity"] = resolved_equity
    all_df["holding_value"] = all_df.apply(
        lambda row: _normalize_holding_value(
            position_value_abs=row.get("position_value_abs"),
            equity=row.get("resolved_equity"),
            effective_ratio=row.get("effective_position_ratio"),
            shares=row.get("shares"),
            close=row.get("close"),
        ),
        axis=1,
    )

    all_df = all_df.sort_values(["trade_date", "slot"], kind="mergesort").reset_index(drop=True)
    all_df["trade_date"] = all_df["trade_date"].dt.strftime("%Y-%m-%d")

    by_date: dict[str, list[dict[str, Any]]] = {}
    for date_str, group in all_df.groupby("trade_date", sort=True):
        holdings: list[dict[str, Any]] = []
        for _, row in group.iterrows():
            _append_daily_holding_row(
                rows=holdings,
                slot=row.get("slot"),
                code=row.get("stock_code"),
                name=row.get("stock_name"),
                direction=row.get("direction"),
                close=row.get("close"),
                shares=row.get("shares"),
                original_shares=row.get("original_shares"),
                shares_scaled=row.get("shares_scaled"),
                holding_value=row.get("holding_value"),
                net_value=row.get("net_value"),
                utilization_rate=row.get("utilization_rate"),
                effective_position_ratio=row.get("effective_position_ratio"),
            )
        if holdings:
            by_date[str(date_str)] = holdings
    return by_date or None


def _build_broker_daily_holdings_payload(
    artifacts: PortfolioArtifacts,
) -> dict[str, list[dict[str, Any]]] | None:
    merged_df = artifacts.net_value_df_or_none()
    if not isinstance(merged_df, pd.DataFrame) or merged_df.empty:
        return None
    snapshots = merged_df.attrs.get("daily_position_snapshots") if hasattr(merged_df, "attrs") else None
    if not isinstance(snapshots, list) or not snapshots:
        return None

    work = merged_df.copy()
    if "trade_date" not in work.columns:
        return None
    work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce").dt.normalize()
    work = work.dropna(subset=["trade_date"])
    if work.empty:
        return None

    metrics_by_date: dict[pd.Timestamp, dict[str, Any]] = {}
    for _, row in work.iterrows():
        trade_date = pd.Timestamp(row["trade_date"]).normalize()
        metrics_by_date[trade_date] = {
            "net_value": row.get("sum_net_value", row.get("net_value")),
            "asset": row.get("equity"),
            "raw_asset": row.get("equity_raw", row.get("equity")),
            "portfolio_raw_ratio": (
                row.get("utilization_rate_raw")
                if "utilization_rate_raw" in row.index
                else row.get("utilization_rate") if "utilization_rate" in row.index else None
            ),
            "portfolio_effective_ratio": (
                row.get("effective_position_ratio")
                if "effective_position_ratio" in row.index
                else row.get("utilization_rate") if "utilization_rate" in row.index else None
            ),
        }

    by_date: dict[str, list[dict[str, Any]]] = {}
    for snapshot in snapshots:
        if not isinstance(snapshot, dict):
            continue
        trade_date = pd.to_datetime(snapshot.get("trade_date"), errors="coerce")
        if pd.isna(trade_date):
            continue
        trade_date = pd.Timestamp(trade_date).normalize()
        metrics = metrics_by_date.get(trade_date, {})
        holdings: list[dict[str, Any]] = []
        positions = [item for item in (snapshot.get("positions", []) or []) if isinstance(item, dict)]
        single_position_snapshot = len(positions) == 1
        for item in positions:
            shares = _clean_int(item.get("qty"))
            close = _clean_float(item.get("close"))
            raw_holding_value = _clean_float(item.get("holding_value_raw"))
            if raw_holding_value is None and shares is not None and close is not None:
                raw_holding_value = round(float(shares) * float(close), 2)
            raw_asset = _clean_float(metrics.get("raw_asset"))
            asset = _clean_float(metrics.get("asset"))
            row_util = _clean_float(item.get("utilization_rate"))
            row_effective_ratio = _clean_float(item.get("effective_position_ratio"))
            portfolio_raw_ratio = _clean_float(metrics.get("portfolio_raw_ratio"))
            portfolio_effective_ratio = _clean_float(metrics.get("portfolio_effective_ratio"))
            has_ratio_context = (
                row_util is not None
                or row_effective_ratio is not None
                or portfolio_raw_ratio is not None
                or portfolio_effective_ratio is not None
            )
            if (
                has_ratio_context
                and row_util is None
                and raw_holding_value is not None
                and raw_asset is not None
                and raw_asset > 1e-12
            ):
                row_util = float(raw_holding_value) / float(raw_asset)
            if row_util is None and single_position_snapshot:
                row_util = portfolio_raw_ratio
            if row_effective_ratio is None and single_position_snapshot:
                row_effective_ratio = portfolio_effective_ratio
            scale = 1.0
            if (
                row_util is not None
                and row_effective_ratio is not None
                and row_util > 1e-12
                and abs(row_util - row_effective_ratio) > 1e-9
            ):
                scale = max(min(float(row_effective_ratio) / float(row_util), 1.0), 0.0)
            elif (
                portfolio_raw_ratio is not None
                and portfolio_effective_ratio is not None
                and portfolio_raw_ratio > 1e-12
                and abs(float(portfolio_raw_ratio) - float(portfolio_effective_ratio)) > 1e-9
            ):
                scale = max(min(float(portfolio_effective_ratio) / float(portfolio_raw_ratio), 1.0), 0.0)
            holding_value = _clean_float(item.get("holding_value"))
            if holding_value is None and raw_holding_value is not None:
                holding_value = round(float(raw_holding_value) * float(scale), 2)
            if holding_value is None and close is None:
                continue
            if (
                has_ratio_context
                and row_effective_ratio is None
                and holding_value is not None
                and asset is not None
                and asset > 1e-12
            ):
                row_effective_ratio = float(holding_value) / float(asset)
            if has_ratio_context and row_util is None and row_effective_ratio is not None:
                row_util = row_effective_ratio
            slot = item.get("slot")
            if not str(slot or "").strip():
                slot_id = str(item.get("slot_id", "") or "").strip()
                slot = _slot_label(slot_id) if slot_id else "组合"
            shares_scaled = abs(scale - 1.0) > 1e-9
            _append_daily_holding_row(
                rows=holdings,
                slot=str(slot or "组合"),
                code=item.get("stock_code"),
                name=item.get("stock_name"),
                direction=item.get("direction"),
                close=close,
                shares=shares if not shares_scaled else None,
                original_shares=shares,
                shares_scaled=shares_scaled,
                holding_value=holding_value,
                net_value=item.get("net_value", metrics.get("net_value")),
                utilization_rate=row_util,
                effective_position_ratio=row_effective_ratio,
            )
        if holdings:
            by_date[trade_date.strftime("%Y-%m-%d")] = holdings
    return by_date or None


def build_daily_holdings_payload(
    artifacts: PortfolioArtifacts,
    *,
    initial_asset_hint: Any = None,
) -> dict[str, Any] | None:
    initial_asset_hint_num = _normalize_initial_asset_hint(initial_asset_hint)
    slot_like_holdings = _build_slot_like_daily_holdings_payload(
        artifacts,
        initial_asset_hint=initial_asset_hint_num,
    )
    if slot_like_holdings:
        ordered_dates = _resolve_holding_dates(
            artifacts=artifacts,
            holdings_by_date=slot_like_holdings,
            summary_by_date={},
        )
        enriched_holdings, realized_cum_by_date = _enrich_holdings_rows_with_accounting(
            artifacts,
            holdings_by_date=slot_like_holdings,
            ordered_dates=ordered_dates,
        )
        summary_by_date = _build_slot_like_daily_summary_payload(
            artifacts,
            holdings_by_date=enriched_holdings,
            realized_cum_by_date=realized_cum_by_date,
            initial_asset_hint=initial_asset_hint_num,
        )
        return {
            **artifact_schema_fields("daily_holdings", DAILY_HOLDINGS_SCHEMA_VERSION),
            "dates": _resolve_holding_dates(
                artifacts=artifacts,
                holdings_by_date=enriched_holdings,
                summary_by_date=summary_by_date,
            ),
            "holdings_by_date": enriched_holdings,
            "summary_by_date": summary_by_date,
        }

    broker_holdings = _build_broker_daily_holdings_payload(artifacts)
    if not broker_holdings:
        return None
    ordered_dates = _resolve_holding_dates(
        artifacts=artifacts,
        holdings_by_date=broker_holdings,
        summary_by_date={},
    )
    enriched_holdings, realized_cum_by_date = _enrich_holdings_rows_with_accounting(
        artifacts,
        holdings_by_date=broker_holdings,
        ordered_dates=ordered_dates,
    )
    summary_by_date = _build_broker_daily_summary_payload(
        artifacts,
        holdings_by_date=enriched_holdings,
        realized_cum_by_date=realized_cum_by_date,
    )
    return {
        **artifact_schema_fields("daily_holdings", DAILY_HOLDINGS_SCHEMA_VERSION),
        "dates": _resolve_holding_dates(
            artifacts=artifacts,
            holdings_by_date=enriched_holdings,
            summary_by_date=summary_by_date,
        ),
        "holdings_by_date": enriched_holdings,
        "summary_by_date": summary_by_date,
    }


def _write_json_if_present(path: Path, payload: Any) -> None:
    if payload is None:
        return
    if isinstance(payload, list) and not payload:
        return
    if isinstance(payload, dict) and not payload:
        return
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def export_run(
    run_id: str,
    *,
    artifacts: PortfolioArtifacts | None = None,
    run_result: PortfolioRunResult | None = None,
    cfg=None,
) -> Path:
    """
    Export run artifacts to web/data/{run_id}/ as JSON files.

    Returns the export directory path.
    """
    out_dir = _web_data_dir(run_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    resolved_artifacts = require_explicit_artifacts(
        artifacts=artifacts,
        run_result=run_result,
    )

    _export_net_value(resolved_artifacts, out_dir)
    _export_trades(resolved_artifacts, out_dir)
    _export_positions(resolved_artifacts, out_dir)
    _export_daily_holdings(resolved_artifacts, out_dir)
    _export_market_state(resolved_artifacts, out_dir, cfg=cfg)

    return out_dir


def export_engine_v2_run(run_id: str, run_result: object, *, cfg=None) -> Path:
    """Export native Engine V2 results without projecting them to V1 artifacts."""
    out_dir = _web_data_dir(run_id)
    out_dir.mkdir(parents=True, exist_ok=True)

    net_value_payload = build_engine_v2_net_value_payload(run_result)
    _write_json_if_present(out_dir / "net_value.json", net_value_payload)
    _write_json_if_present(out_dir / "trades.json", build_engine_v2_trades_payload(run_result))
    market_state = compute_market_state_from_net_value_payload(net_value_payload) if net_value_payload else None
    if isinstance(market_state, dict):
        market_state = {
            **artifact_schema_fields("market_state", MARKET_STATE_SCHEMA_VERSION),
            **market_state,
        }
    _write_json_if_present(out_dir / "market_state.json", market_state)
    return out_dir


def build_engine_v2_net_value_payload(run_result: object) -> dict[str, Any] | None:
    ledger = tuple(getattr(run_result, "ledger", ()) or ())
    if not ledger:
        return None
    request = getattr(run_result, "request", None)
    run_spec = getattr(request, "run_spec", None)
    initial_cash = float(getattr(run_spec, "initial_cash", 0.0) or 0.0)
    rows = sorted(ledger, key=lambda item: str(getattr(item, "trade_date", "")))
    dates = [str(getattr(row, "trade_date", "") or "") for row in rows]
    equities = [float(getattr(row, "equity", 0.0) or 0.0) for row in rows]
    net_values = [round(value / initial_cash, 6) if initial_cash else 0.0 for value in equities]
    peak = 0.0
    drawdown: list[float] = []
    for value in net_values:
        peak = max(peak, value)
        drawdown.append(round((value - peak) / peak, 6) if peak else 0.0)
    return {
        **artifact_schema_fields("net_value", NET_VALUE_SCHEMA_VERSION),
        "engine": "v2",
        "run_id": str(getattr(run_result, "run_id", "") or ""),
        "dates": dates,
        "net_value": net_values,
        "drawdown": drawdown,
        "equity": [round(value, 6) for value in equities],
        "cash": [round(float(getattr(row, "cash", 0.0) or 0.0), 6) for row in rows],
    }


def build_engine_v2_trades_payload(run_result: object) -> dict[str, Any] | None:
    orders = tuple(getattr(run_result, "orders", ()) or ())
    fills = tuple(getattr(run_result, "fills", ()) or ())
    rejections = tuple(getattr(run_result, "rejections", ()) or ())
    diagnostics = getattr(run_result, "diagnostics", {}) or {}
    payload: dict[str, Any] = {
        **artifact_schema_fields("trades", TRADES_SCHEMA_VERSION),
        "diagnostics": {
            "engine": "v2",
            "run_id": str(getattr(run_result, "run_id", "") or ""),
            "intent_count": len(tuple(getattr(run_result, "intents", ()) or ())),
            "order_count": len(orders),
            "fill_count": len(fills),
            "rejection_count": len(rejections),
            **(diagnostics if isinstance(diagnostics, dict) else {}),
        },
    }
    order_records = [_engine_v2_order_record(order) for order in orders]
    execution_records = [_engine_v2_fill_record(fill) for fill in fills]
    rejection_records = [_engine_v2_rejection_record(rejection) for rejection in rejections]
    if order_records:
        payload["order_records"] = order_records
    if execution_records:
        payload["execution_records"] = execution_records
    if rejection_records:
        payload["rejection_records"] = rejection_records
    return payload if len(payload) > 2 else None


def _engine_v2_order_record(order: object) -> dict[str, Any]:
    side = getattr(order, "side", None)
    order_type = getattr(order, "order_type", None)
    tif = getattr(order, "tif", None)
    return {
        "order_id": str(getattr(order, "order_id", "") or ""),
        "trade_date": str(getattr(order, "trade_date", "") or ""),
        "stock_code": str(getattr(order, "symbol", "") or ""),
        "side": str(getattr(side, "value", side) or ""),
        "quantity": _clean_float(getattr(order, "quantity", None)),
        "order_type": str(getattr(order_type, "value", order_type) or ""),
        "time_in_force": str(getattr(tif, "value", tif) or ""),
        "limit_price": _clean_float(getattr(order, "limit_price", None)),
        "reason": str(getattr(order, "reason", "") or ""),
        "metadata": dict(getattr(order, "metadata", {}) or {}),
    }


def _engine_v2_fill_record(fill: object) -> dict[str, Any]:
    side = getattr(fill, "side", None)
    return {
        "fill_id": str(getattr(fill, "fill_id", "") or ""),
        "order_id": str(getattr(fill, "order_id", "") or ""),
        "trade_date": str(getattr(fill, "trade_date", "") or ""),
        "stock_code": str(getattr(fill, "symbol", "") or ""),
        "side": str(getattr(side, "value", side) or ""),
        "quantity": _clean_float(getattr(fill, "quantity", None)),
        "price": _clean_float(getattr(fill, "price", None)),
        "gross_amount": _clean_float(getattr(fill, "gross_amount", None)),
        "commission": _clean_float(getattr(fill, "fees", None)),
        "stamp_tax": _clean_float(getattr(fill, "taxes", None)),
        "slippage_cost": _clean_float(getattr(fill, "slippage", None)),
        "total_cost": _clean_float(getattr(fill, "total_cost", None)),
        "metadata": dict(getattr(fill, "metadata", {}) or {}),
    }


def _engine_v2_rejection_record(rejection: object) -> dict[str, Any]:
    side = getattr(rejection, "side", None)
    return {
        "rejection_id": str(getattr(rejection, "rejection_id", "") or ""),
        "order_id": str(getattr(rejection, "order_id", "") or ""),
        "stage": str(getattr(rejection, "stage", "") or ""),
        "trade_date": str(getattr(rejection, "trade_date", "") or ""),
        "stock_code": str(getattr(rejection, "symbol", "") or ""),
        "side": str(getattr(side, "value", side) or ""),
        "requested_quantity": _clean_float(getattr(rejection, "requested_quantity", None)),
        "reason_code": str(getattr(rejection, "reason_code", "") or ""),
        "message": str(getattr(rejection, "message", "") or ""),
        "metadata": dict(getattr(rejection, "metadata", {}) or {}),
    }


def _export_net_value(artifacts: PortfolioArtifacts, out_dir: Path) -> None:
    """Export merged net value curve."""
    _write_json_if_present(out_dir / "net_value.json", build_net_value_payload(artifacts))


def _export_trades(artifacts: PortfolioArtifacts, out_dir: Path) -> None:
    """Export trade segment summary."""
    _write_json_if_present(out_dir / "trades.json", build_trades_payload(artifacts))


def _export_positions(artifacts: PortfolioArtifacts, out_dir: Path) -> None:
    """Export per-portfolio position details."""
    _write_json_if_present(out_dir / "positions.json", build_positions_payload(artifacts))


def _export_daily_holdings(artifacts: PortfolioArtifacts, out_dir: Path) -> None:
    """Export per-day holdings snapshots."""
    _write_json_if_present(out_dir / "daily_holdings.json", build_daily_holdings_payload(artifacts))


def _export_market_state(artifacts: PortfolioArtifacts, out_dir: Path, *, cfg=None) -> None:
    """Export market-state slices computed from the net-value curve."""
    payload = build_market_state_payload(artifacts, cfg=cfg)
    _write_json_if_present(out_dir / "market_state.json", payload)
    print(summarize_market_state_payload(payload))


__all__ = [
    "build_daily_holdings_payload",
    "build_market_state_payload",
    "build_engine_v2_net_value_payload",
    "build_engine_v2_trades_payload",
    "build_net_value_payload",
    "build_positions_payload",
    "build_trades_payload",
    "export_run",
    "export_engine_v2_run",
    "require_explicit_artifacts",
]
