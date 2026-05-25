"""Build a reproducible semantic-gap report for V1/V2 real-data runs."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.v2_acceptance_support import (  # noqa: E402
    DEFAULT_STRATEGY,
    DEFAULT_WINDOWS,
    AcceptanceCase,
    df_len,
    df_trade_date,
    iso_now,
    json_safe,
    parse_windows,
    run_case_engine,
    to_float,
    to_json_number,
    write_json,
)


SCHEMA_VERSION = 8
DATE_COLUMNS = frozenset({"trade_date", "buy_date", "sell_date", "entry_date", "exit_date", "买入日", "卖出日"})


def _default_output_dir() -> Path:
    return ROOT / "output" / "tools" / "v2_semantic_gap"


def _as_frame(df: Any) -> pd.DataFrame | None:
    return df if isinstance(df, pd.DataFrame) and not df.empty else None


def _accessor_frame(result: Any, accessor_name: str) -> pd.DataFrame | None:
    if result is None or not hasattr(result, accessor_name):
        return None
    try:
        return _as_frame(getattr(result, accessor_name)())
    except Exception:
        return None


def _accessor_frame_allow_empty(result: Any, accessor_name: str) -> pd.DataFrame | None:
    if result is None or not hasattr(result, accessor_name):
        return None
    try:
        df = getattr(result, accessor_name)()
    except Exception:
        return None
    return df if isinstance(df, pd.DataFrame) else None


def _column(df: pd.DataFrame | None, candidates: tuple[str, ...]) -> str | None:
    if df is None:
        return None
    for column in candidates:
        if column in df.columns:
            return column
    return None


def _normalize_trade_date(value: Any) -> str:
    try:
        ts = pd.Timestamp(value)
        if pd.isna(ts):
            return ""
        return ts.strftime("%Y-%m-%d")
    except Exception:
        return str(value)[:10]


def _records(df: pd.DataFrame | None, *, columns: tuple[str, ...], limit: int) -> list[dict[str, Any]]:
    if df is None:
        return []
    cols = [column for column in columns if column in df.columns]
    if not cols:
        cols = list(df.columns[: min(8, len(df.columns))])
    work = df.loc[:, cols].head(max(0, int(limit))).copy()
    for column in work.columns:
        if column in DATE_COLUMNS:
            work[column] = work[column].map(_normalize_trade_date)
    return [json_safe(record) for record in work.to_dict(orient="records")]


def _selection_key_records(
    df: pd.DataFrame | None,
    *,
    side_filter: str | None = None,
    limit: int,
) -> list[dict[str, str]]:
    if df is None or "trade_date" not in df.columns:
        return []
    symbol_col = _column(df, ("stock_code", "symbol"))
    if symbol_col is None:
        return []
    work = df.copy()
    if side_filter is not None and "side" in work.columns:
        side = work["side"].astype(str).str.strip().str.lower()
        work = work.loc[side.eq(str(side_filter).strip().lower())].copy()
    if work.empty:
        return []
    work["trade_date"] = work["trade_date"].map(_normalize_trade_date)
    work["stock_code"] = work[symbol_col].astype(str).str.strip()
    work = work.loc[work["trade_date"].astype(str).ne("") & work["stock_code"].ne("")]
    if work.empty:
        return []
    work = work.drop_duplicates(subset=["trade_date", "stock_code"], keep="first")
    work = work.sort_values(["trade_date", "stock_code"], kind="mergesort").head(max(0, int(limit)))
    return [
        {"trade_date": str(row["trade_date"]), "stock_code": str(row["stock_code"])}
        for row in work.loc[:, ["trade_date", "stock_code"]].to_dict(orient="records")
    ]


def _selection_key_set(
    df: pd.DataFrame | None,
    *,
    side_filter: str | None = None,
) -> set[tuple[str, str]]:
    if df is None or "trade_date" not in df.columns:
        return set()
    symbol_col = _column(df, ("stock_code", "symbol"))
    if symbol_col is None:
        return set()
    work = df.copy()
    if side_filter is not None and "side" in work.columns:
        side = work["side"].astype(str).str.strip().str.lower()
        work = work.loc[side.eq(str(side_filter).strip().lower())].copy()
    if work.empty:
        return set()
    work["trade_date"] = work["trade_date"].map(_normalize_trade_date)
    work["stock_code"] = work[symbol_col].astype(str).str.strip()
    out: set[tuple[str, str]] = set()
    for row in work.loc[:, ["trade_date", "stock_code"]].to_dict(orient="records"):
        trade_date = str(row.get("trade_date") or "").strip()
        stock_code = str(row.get("stock_code") or "").strip()
        if trade_date and stock_code:
            out.add((trade_date, stock_code))
    return out


def _selection_records_from_keys(keys: set[tuple[str, str]], *, limit: int) -> list[dict[str, str]]:
    return [
        {"trade_date": trade_date, "stock_code": stock_code}
        for trade_date, stock_code in sorted(keys, key=lambda item: (item[0], item[1]))[: max(0, int(limit))]
    ]


def _selection_overlap_summary(
    *,
    v1_topn_df: pd.DataFrame | None,
    v2_intents_df: pd.DataFrame | None,
    v2_orders_df: pd.DataFrame | None,
    max_records: int,
) -> dict[str, Any]:
    v1_topn = _selection_key_set(v1_topn_df)
    v2_entry_intents = _selection_key_set(v2_intents_df, side_filter="long")
    v2_buy_orders = _selection_key_set(v2_orders_df, side_filter="buy")
    return {
        "v1_topn_count": len(v1_topn),
        "v2_entry_intent_count": len(v2_entry_intents),
        "v2_buy_order_count": len(v2_buy_orders),
        "intent_overlap_count": len(v1_topn & v2_entry_intents),
        "intent_missing_from_v2": _selection_records_from_keys(v1_topn - v2_entry_intents, limit=max_records),
        "intent_extra_in_v2": _selection_records_from_keys(v2_entry_intents - v1_topn, limit=max_records),
        "order_overlap_count": len(v1_topn & v2_buy_orders),
        "order_missing_from_v2": _selection_records_from_keys(v1_topn - v2_buy_orders, limit=max_records),
        "order_extra_in_v2": _selection_records_from_keys(v2_buy_orders - v1_topn, limit=max_records),
    }


def _group_counts(df: pd.DataFrame | None, *, columns: tuple[str, ...], limit: int) -> list[dict[str, Any]]:
    if df is None:
        return []
    cols = [column for column in columns if column in df.columns]
    if not cols:
        return []
    work = df.loc[:, cols].copy()
    if "trade_date" in work.columns:
        work["trade_date"] = work["trade_date"].map(_normalize_trade_date)
    grouped = work.groupby(cols, dropna=False).size().reset_index(name="count")
    grouped = grouped.sort_values(cols, kind="mergesort").head(max(0, int(limit)))
    return [json_safe(record) for record in grouped.to_dict(orient="records")]


def _unique_count(df: pd.DataFrame | None, column: str | None) -> int:
    if df is None or column is None:
        return 0
    return int(df[column].dropna().astype(str).str.strip().replace("", pd.NA).dropna().nunique())


def _unique_symbols_from_csv_column(df: pd.DataFrame | None, column: str) -> int:
    if df is None or column not in df.columns:
        return 0
    symbols: set[str] = set()
    for value in df[column].dropna().astype(str):
        for symbol in value.split(","):
            normalized = symbol.strip()
            if normalized:
                symbols.add(normalized)
    return len(symbols)


def _frame_overview(df: pd.DataFrame | None) -> dict[str, Any]:
    date_col = _column(df, ("trade_date", "buy_date", "entry_date"))
    symbol_col = _column(df, ("stock_code", "symbol"))
    return {
        "available": df is not None,
        "rows": df_len(df) if df is not None else 0,
        "columns": list(df.columns) if df is not None else [],
        "first_trade_date": df_trade_date(df, 0) if date_col == "trade_date" else None,
        "last_trade_date": df_trade_date(df, -1) if date_col == "trade_date" else None,
        "unique_symbols": _unique_count(df, symbol_col),
    }


def _stage_sequence_frame(record: Mapping[str, Any], key: str, *, rename: Mapping[str, str] | None = None) -> pd.DataFrame | None:
    stage = _stage_diagnostics(record)
    rows = stage.get(key)
    if not isinstance(rows, list) or not rows:
        return None
    normalized: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        item = dict(row)
        for source, target in (rename or {}).items():
            if target not in item and source in item:
                item[target] = item[source]
        if "symbol" in item and "stock_code" not in item:
            item["stock_code"] = item["symbol"]
        if "quantity" in item and "qty" not in item:
            item["qty"] = item["quantity"]
        if "filled_quantity" in item and "filled_qty" not in item:
            item["filled_qty"] = item["filled_quantity"]
        normalized.append(item)
    if not normalized:
        return None
    return pd.DataFrame(normalized)


def _native_intents_frame(record: Mapping[str, Any]) -> pd.DataFrame | None:
    return _stage_sequence_frame(record, "intent_head")


def _native_fills_frame(record: Mapping[str, Any]) -> pd.DataFrame | None:
    return _stage_sequence_frame(record, "trade_log")


def _native_rejections_frame(record: Mapping[str, Any]) -> pd.DataFrame | None:
    return _stage_sequence_frame(record, "rejections")


def _native_orders_frame(record: Mapping[str, Any]) -> pd.DataFrame | None:
    df = _stage_sequence_frame(
        record,
        "broker_report",
        rename={
            "order_requested_quantity": "qty",
            "filled_quantity": "filled_qty",
        },
    )
    if df is not None and "priority_trade_date" in df.columns:
        priority_dates = df["priority_trade_date"].fillna("").astype(str).str.strip()
        df["trade_date"] = df["trade_date"].mask(priority_dates.ne(""), priority_dates)
    return df


def _native_daily_state_frame(record: Mapping[str, Any]) -> pd.DataFrame | None:
    return _stage_sequence_frame(record, "curve")


def _daily_symbol_summary(df: pd.DataFrame | None, *, limit_dates: int, symbols_per_date: int) -> list[dict[str, Any]]:
    if df is None or "trade_date" not in df.columns:
        return []
    symbol_col = _column(df, ("stock_code", "symbol"))
    if symbol_col is None:
        return []
    work = df.copy()
    work["trade_date"] = work["trade_date"].map(_normalize_trade_date)
    sort_cols = ["trade_date"]
    if "score" in work.columns:
        work["_score_sort"] = pd.to_numeric(work["score"], errors="coerce").fillna(float("-inf"))
        work = work.sort_values(["trade_date", "_score_sort", symbol_col], ascending=[True, False, True], kind="mergesort")
    else:
        work = work.sort_values(["trade_date", symbol_col], kind="mergesort")
    out = []
    for trade_date, group in work.groupby("trade_date", sort=False):
        symbols = group[symbol_col].astype(str).tolist()[:symbols_per_date]
        item: dict[str, Any] = {
            "trade_date": str(trade_date),
            "count": int(len(group)),
            "symbols": symbols,
        }
        if "score" in group.columns:
            item["scores"] = [
                to_json_number(value)
                for value in pd.to_numeric(group["score"], errors="coerce").tolist()[:symbols_per_date]
            ]
        out.append(item)
        if len(out) >= limit_dates:
            break
    return out


def _topn_summary(df: pd.DataFrame | None, *, max_records: int) -> dict[str, Any]:
    summary = _frame_overview(df)
    summary["daily_symbols"] = _daily_symbol_summary(df, limit_dates=max_records, symbols_per_date=10)
    summary["head"] = _records(
        df,
        columns=("trade_date", "stock_code", "score", "direction", "time_ok", "rank"),
        limit=max_records,
    )
    return summary


def _orders_summary(df: pd.DataFrame | None, *, max_records: int) -> dict[str, Any]:
    summary = _frame_overview(df)
    summary["by_date_side_status"] = _group_counts(
        df,
        columns=("trade_date", "side", "status"),
        limit=max_records,
    )
    summary["head"] = _records(
        df,
        columns=(
            "trade_date",
            "stock_code",
            "side",
            "qty",
            "filled_qty",
            "price",
            "status",
            "reason",
            "sizing_cash_date",
            "sizing_settled_cash_before",
            "sizing_pending_proceeds_before",
            "sizing_margin_headroom_before",
            "sizing_margin_debt_before",
            "sizing_buying_power_before",
            "sizing_settled_cash_after",
            "sizing_pending_proceeds_after",
            "sizing_margin_headroom_after",
            "sizing_margin_debt_after",
            "sizing_buying_power_after",
            "note",
        ),
        limit=max_records,
    )
    return summary


def _fills_summary(df: pd.DataFrame | None, *, max_records: int) -> dict[str, Any]:
    summary = _frame_overview(df)
    summary["by_date_side"] = _group_counts(df, columns=("trade_date", "side"), limit=max_records)
    summary["head"] = _records(
        df,
        columns=(
            "trade_date",
            "stock_code",
            "side",
            "qty",
            "price",
            "cash_delta",
            "settled_cash_before",
            "pending_proceeds_before",
            "buying_power_before",
            "settled_cash_after",
            "pending_proceeds_after",
            "buying_power_after",
            "position_quantity_before",
            "position_quantity_after",
            "source",
            "note",
        ),
        limit=max_records,
    )
    return summary


def _cashflow_transition_summary(df: pd.DataFrame | None, *, max_records: int) -> dict[str, Any]:
    summary = _frame_overview(df)
    summary["head"] = _records(
        df,
        columns=(
            "trade_date",
            "stock_code",
            "side",
            "qty",
            "cash_delta",
            "settled_cash_before",
            "pending_proceeds_before",
            "buying_power_before",
            "settled_cash_after",
            "pending_proceeds_after",
            "buying_power_after",
            "position_quantity_before",
            "position_quantity_after",
            "partial_fill",
            "unfilled_quantity",
        ),
        limit=max_records,
    )
    return summary


def _daily_state_summary(df: pd.DataFrame | None, *, max_records: int) -> dict[str, Any]:
    summary = _frame_overview(df)
    summary["unique_active_symbols"] = _unique_symbols_from_csv_column(df, "active_symbols")
    if df is None or df.empty:
        summary.update(
            {
                "max_active_position_count": 0,
                "final_active_position_count": 0,
                "run_end_pending_proceeds": False,
                "head": [],
            }
        )
        return summary

    if "active_position_count" in df.columns:
        active_positions = pd.to_numeric(df["active_position_count"], errors="coerce").fillna(0)
    else:
        active_positions = pd.Series(0.0, index=df.index)
    final = df.iloc[-1]
    final_pending = to_float(final.get("pending_proceeds")) or 0.0
    summary.update(
        {
            "max_active_position_count": int(active_positions.max()),
            "final_active_position_count": int(to_float(final.get("active_position_count")) or 0),
            "final_active_symbols": str(final.get("active_symbols") or ""),
            "final_settled_cash": to_json_number(final.get("settled_cash")),
            "final_pending_proceeds": to_json_number(final_pending),
            "final_buying_power": to_json_number(final.get("buying_power")),
            "final_equity": to_json_number(final.get("equity")),
            "run_end_pending_proceeds": bool(final_pending > 1e-9),
        }
    )
    summary["head"] = _records(
        df,
        columns=(
            "trade_date",
            "active_position_count",
            "active_symbols",
            "settled_cash",
            "available_cash",
            "pending_proceeds",
            "buying_power",
            "position_value",
            "equity",
            "sum_net_value",
        ),
        limit=max_records,
    )
    return summary


def _order_execution_attribution_summary(
    *,
    orders_df: pd.DataFrame | None,
    fills_df: pd.DataFrame | None,
    rejections_df: pd.DataFrame | None,
    max_records: int,
) -> dict[str, Any]:
    if orders_df is None:
        return {
            "available": False,
            "rows": 0,
            "partial_fill_with_rejected_remainder_orders": 0,
            "fully_filled_orders": 0,
            "zero_fill_rejected_orders": 0,
            "open_unfilled_or_skipped_orders": 0,
            "head": [],
        }

    fill_by_order = _fill_attribution_by_order(fills_df)
    rejection_by_order = _rejection_attribution_by_order(rejections_df)
    rows: list[dict[str, Any]] = []
    counts = {
        "partial_fill_with_rejected_remainder_orders": 0,
        "fully_filled_orders": 0,
        "zero_fill_rejected_orders": 0,
        "open_unfilled_or_skipped_orders": 0,
    }
    for record in orders_df.to_dict(orient="records"):
        order_id = str(record.get("order_id") or "")
        requested_quantity = to_float(record.get("qty")) or 0.0
        fill_info = fill_by_order.get(order_id, {})
        rejection_info = rejection_by_order.get(order_id, {})
        filled_quantity = to_float(fill_info.get("filled_quantity"))
        if filled_quantity is None:
            filled_quantity = to_float(record.get("filled_qty")) or 0.0
        rejected_quantity = to_float(rejection_info.get("rejected_quantity"))
        if rejected_quantity is None:
            rejected_quantity = max(0.0, requested_quantity - filled_quantity) if rejection_info else 0.0
        unaccounted_quantity = max(0.0, requested_quantity - filled_quantity - rejected_quantity)
        fill_ratio = filled_quantity / requested_quantity if requested_quantity > 0 else None
        interpretation = _order_execution_interpretation(
            requested_quantity=requested_quantity,
            filled_quantity=filled_quantity,
            rejected_quantity=rejected_quantity,
        )
        counts[interpretation + "_orders"] = counts.get(interpretation + "_orders", 0) + 1
        rows.append(
            {
                "order_id": order_id,
                "order_trade_date": _normalize_trade_date(record.get("trade_date")),
                "stock_code": str(record.get("stock_code") or ""),
                "side": str(record.get("side") or ""),
                "reason": str(record.get("reason") or ""),
                "order_status": str(record.get("status") or ""),
                "requested_quantity": to_json_number(requested_quantity),
                "filled_quantity": to_json_number(filled_quantity),
                "rejected_quantity": to_json_number(rejected_quantity),
                "unaccounted_quantity": to_json_number(unaccounted_quantity),
                "fill_ratio": to_json_number(fill_ratio),
                "fill_trade_dates": fill_info.get("fill_trade_dates", []),
                "rejection_trade_dates": rejection_info.get("rejection_trade_dates", []),
                "rejection_execution_dates": rejection_info.get("rejection_execution_dates", []),
                "rejection_reason_codes": rejection_info.get("reason_codes", []),
                "rejection_stages": rejection_info.get("stages", []),
                "interpretation": interpretation,
            }
        )

    rows = sorted(rows, key=lambda row: (str(row["order_trade_date"]), str(row["order_id"])))
    summary = {
        "available": True,
        "rows": len(rows),
        **counts,
        "head": rows[: max(0, int(max_records))],
    }
    return json_safe(summary)


def _fill_attribution_by_order(df: pd.DataFrame | None) -> dict[str, dict[str, Any]]:
    if df is None or df.empty or "order_id" not in df.columns:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for order_id, group in df.groupby(df["order_id"].astype(str), sort=False):
        qty = pd.to_numeric(group["qty"] if "qty" in group.columns else pd.Series(dtype=float), errors="coerce").fillna(0.0)
        dates = []
        if "trade_date" in group.columns:
            dates = sorted(
                {
                    date
                    for date in group["trade_date"].map(_normalize_trade_date).astype(str).tolist()
                    if date
                }
            )
        out[str(order_id)] = {
            "filled_quantity": float(qty.sum()),
            "fill_trade_dates": dates,
        }
    return out


def _rejection_attribution_by_order(df: pd.DataFrame | None) -> dict[str, dict[str, Any]]:
    if df is None or df.empty or "order_id" not in df.columns:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for order_id, group in df.groupby(df["order_id"].astype(str), sort=False):
        remaining = (
            pd.to_numeric(group["remaining_quantity"], errors="coerce")
            if "remaining_quantity" in group.columns
            else pd.Series(dtype=float)
        )
        rejected_quantity = None if remaining.dropna().empty else float(remaining.fillna(0.0).sum())
        reason_codes = _sorted_nonempty_values(group, "reason_code")
        stages = _sorted_nonempty_values(group, "stage")
        rejection_trade_dates = _sorted_normalized_dates(group, "trade_date")
        rejection_execution_dates = _sorted_normalized_dates(group, "next_bar_trade_date")
        out[str(order_id)] = {
            "rejected_quantity": rejected_quantity,
            "reason_codes": reason_codes,
            "stages": stages,
            "rejection_trade_dates": rejection_trade_dates,
            "rejection_execution_dates": rejection_execution_dates,
        }
    return out


def _sorted_nonempty_values(df: pd.DataFrame, column: str) -> list[str]:
    if column not in df.columns:
        return []
    values = {str(value).strip() for value in df[column].dropna().tolist() if str(value).strip()}
    return sorted(values, key=str.casefold)


def _sorted_normalized_dates(df: pd.DataFrame, column: str) -> list[str]:
    if column not in df.columns:
        return []
    values = {_normalize_trade_date(value) for value in df[column].dropna().tolist()}
    return sorted(value for value in values if value)


def _order_execution_interpretation(
    *,
    requested_quantity: float,
    filled_quantity: float,
    rejected_quantity: float,
) -> str:
    eps = 1e-9
    if filled_quantity > eps and rejected_quantity > eps:
        return "partial_fill_with_rejected_remainder"
    if requested_quantity > eps and filled_quantity + eps >= requested_quantity and rejected_quantity <= eps:
        return "fully_filled"
    if filled_quantity <= eps and rejected_quantity > eps:
        return "zero_fill_rejected"
    return "open_unfilled_or_skipped"


def _rejections_summary(df: pd.DataFrame | None, *, max_records: int) -> dict[str, Any]:
    summary = _frame_overview(df)
    summary["by_reason"] = _group_counts(df, columns=("reason_code",), limit=max_records)
    summary["by_stage_reason"] = _group_counts(df, columns=("stage", "reason_code"), limit=max_records)
    summary["by_date_side_reason"] = _group_counts(
        df,
        columns=("trade_date", "side", "reason_code"),
        limit=max_records,
    )
    summary["portfolio_sizing_skip_keys"] = _portfolio_sizing_skip_key_records(df)
    summary["head"] = _records(
        df,
        columns=(
            "trade_date",
            "stock_code",
            "side",
            "stage",
            "reason_code",
            "requested_quantity",
            "filled_quantity",
            "remaining_quantity",
            "max_cash_qty",
            "max_position_qty",
            "max_maintenance_qty",
            "available_cash_before",
            "settled_cash_before",
            "pending_proceeds_before",
            "buying_power_before",
            "blocking_reason_code",
            "last_attempt_reason_code",
            "next_bar_trade_date",
            "reference_price_source",
            "message",
        ),
        limit=max_records,
    )
    return summary


_PORTFOLIO_SIZING_SKIP_REASON_CODES = {"insufficient_cash", "sizing_insufficient_cash"}


def _portfolio_sizing_skip_key_records(df: pd.DataFrame | None) -> list[dict[str, str]]:
    if df is None or df.empty:
        return []
    required_columns = {"trade_date", "stock_code", "stage", "reason_code"}
    if not required_columns.issubset(set(df.columns)):
        return []

    work = df.copy()
    stages = work["stage"].astype(str).str.strip().str.lower()
    reason_codes = work["reason_code"].astype(str).str.strip().str.lower()
    work = work.loc[
        (stages == "portfolio") & reason_codes.isin(_PORTFOLIO_SIZING_SKIP_REASON_CODES),
        ["trade_date", "stock_code"],
    ]

    records: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for row in work.to_dict(orient="records"):
        trade_date = _normalize_trade_date(row.get("trade_date"))
        stock_code = str(row.get("stock_code") or "").strip()
        if not trade_date or not stock_code:
            continue
        key = (trade_date, stock_code)
        if key in seen:
            continue
        seen.add(key)
        records.append({"trade_date": trade_date, "stock_code": stock_code})

    return sorted(records, key=lambda item: (item["trade_date"], item["stock_code"]))


def _cash_position_guard_summary(df: pd.DataFrame | None, *, max_records: int) -> dict[str, Any]:
    summary = _frame_overview(df)
    summary["by_guard_family"] = _guard_family_counts(df, limit=max_records)
    summary["head"] = _records(
        df,
        columns=(
            "trade_date",
            "stock_code",
            "side",
            "reason_code",
            "requested_quantity",
            "filled_quantity",
            "remaining_quantity",
            "max_cash_qty",
            "max_position_qty",
            "max_maintenance_qty",
            "available_cash_before",
            "settled_cash_before",
            "pending_proceeds_before",
            "buying_power_before",
            "maintenance_margin_requirement_before",
            "next_bar_trade_date",
        ),
        limit=max_records,
    )
    return summary


def _guard_family_counts(df: pd.DataFrame | None, *, limit: int) -> list[dict[str, Any]]:
    if df is None or df.empty or "reason_code" not in df.columns:
        return []
    work = df.copy()
    work["guard_family"] = work["reason_code"].map(_guard_family)
    grouped = work.groupby(["guard_family", "reason_code"], dropna=False).size().reset_index(name="count")
    grouped = grouped.sort_values(["guard_family", "reason_code"], kind="mergesort").head(max(0, int(limit)))
    return [json_safe(record) for record in grouped.to_dict(orient="records")]


def _portfolio_sizing_skip_keys(v2: Mapping[str, Any]) -> set[tuple[str, str]]:
    summary = v2.get("rejections_summary")
    if not isinstance(summary, Mapping):
        return set()
    full_keys = _selection_records_to_keys(summary.get("portfolio_sizing_skip_keys"))
    if full_keys:
        return full_keys
    head = summary.get("head")
    if not isinstance(head, list):
        return set()

    keys: set[tuple[str, str]] = set()
    for row in head:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("stage") or "").strip().lower() != "portfolio":
            continue
        reason_code = str(row.get("reason_code") or "").strip().lower()
        if reason_code not in _PORTFOLIO_SIZING_SKIP_REASON_CODES:
            continue
        trade_date = _normalize_trade_date(row.get("trade_date"))
        stock_code = str(row.get("stock_code") or "").strip()
        if trade_date and stock_code:
            keys.add((trade_date, stock_code))
    return keys


def _selection_records_to_keys(records: Any) -> set[tuple[str, str]]:
    if not isinstance(records, list):
        return set()
    keys: set[tuple[str, str]] = set()
    for row in records:
        if not isinstance(row, Mapping):
            continue
        trade_date = _normalize_trade_date(row.get("trade_date"))
        stock_code = str(row.get("stock_code") or "").strip()
        if trade_date and stock_code:
            keys.add((trade_date, stock_code))
    return keys


def _guard_family(reason_code: Any) -> str:
    text = str(reason_code or "").strip().lower()
    if "cash" in text:
        return "cash"
    if "position" in text or text == "no_position":
        return "position"
    if "maintenance" in text:
        return "maintenance"
    if "borrow" in text:
        return "borrow"
    if "locate" in text:
        return "locate"
    if "liquidity" in text or "volume" in text:
        return "liquidity"
    return "other"


def _segments_summary(df: pd.DataFrame | None, *, max_records: int) -> dict[str, Any]:
    summary = _frame_overview(df)
    summary["by_symbol"] = _group_counts(df, columns=("stock_code",), limit=max_records)
    summary["by_entry_date"] = _segment_date_counts(df, ("buy_date", "entry_date", "买入日"), limit=max_records)
    summary["by_exit_date"] = _segment_date_counts(df, ("sell_date", "exit_date", "卖出日"), limit=max_records)
    summary["by_entry_exit_date"] = _segment_entry_exit_counts(df, limit=max_records)
    summary["head"] = _records(
        df,
        columns=(
            "trade_date",
            "stock_code",
            "买入日",
            "卖出日",
            "盈亏",
            "buy_date",
            "sell_date",
            "entry_date",
            "exit_date",
            "entry_price",
            "exit_price",
            "trade_return",
            "slot_id",
        ),
        limit=max_records,
    )
    return summary


def _segment_date_counts(df: pd.DataFrame | None, candidates: tuple[str, ...], *, limit: int) -> list[dict[str, Any]]:
    column = _column(df, candidates)
    if df is None or column is None:
        return []
    work = pd.DataFrame({"date": df[column].map(_normalize_trade_date)})
    work = work.loc[work["date"].astype(str).str.strip().ne("")]
    if work.empty:
        return []
    grouped = work.groupby("date", dropna=False).size().reset_index(name="count")
    grouped = grouped.sort_values("date", kind="mergesort").head(max(0, int(limit)))
    return [json_safe(record) for record in grouped.to_dict(orient="records")]


def _segment_entry_exit_counts(df: pd.DataFrame | None, *, limit: int) -> list[dict[str, Any]]:
    entry_col = _column(df, ("buy_date", "entry_date", "买入日"))
    exit_col = _column(df, ("sell_date", "exit_date", "卖出日"))
    if df is None or entry_col is None or exit_col is None:
        return []
    work = pd.DataFrame(
        {
            "entry_date": df[entry_col].map(_normalize_trade_date),
            "exit_date": df[exit_col].map(_normalize_trade_date),
        }
    )
    work = work.loc[
        work["entry_date"].astype(str).str.strip().ne("")
        & work["exit_date"].astype(str).str.strip().ne("")
    ]
    if work.empty:
        return []
    grouped = work.groupby(["entry_date", "exit_date"], dropna=False).size().reset_index(name="count")
    grouped = grouped.sort_values(["entry_date", "exit_date"], kind="mergesort").head(max(0, int(limit)))
    return [json_safe(record) for record in grouped.to_dict(orient="records")]


def _net_value_summary(df: pd.DataFrame | None, record: Mapping[str, Any], *, max_records: int) -> dict[str, Any]:
    metrics = record.get("metrics") if isinstance(record.get("metrics"), Mapping) else {}
    summary = {
        "available": df is not None,
        "rows": df_len(df) if df is not None else 0,
        "first_trade_date": df_trade_date(df, 0) if df is not None else None,
        "last_trade_date": df_trade_date(df, -1) if df is not None else None,
        "final_net_value": metrics.get("final_net_value"),
        "max_drawdown": metrics.get("max_drawdown"),
        "head": _records(df, columns=("trade_date", "sum_net_value"), limit=max_records),
        "tail": [],
    }
    if df is not None:
        summary["tail"] = _records(df.tail(max_records), columns=("trade_date", "sum_net_value"), limit=max_records)
    return summary


def _price_io_summary(record: Mapping[str, Any]) -> dict[str, Any]:
    stage = _stage_diagnostics(record)
    if not isinstance(stage, Mapping):
        return {}
    native_prefix = "v2_native_price_frame_"
    legacy_prefix = "v2_price_frame_"

    def _pick(suffix: str) -> Any:
        native_key = f"{native_prefix}{suffix}"
        if native_key in stage:
            return stage.get(native_key)
        return stage.get(f"{legacy_prefix}{suffix}")

    return {
        "requested": _pick("requested_count"),
        "loaded": _pick("loaded_count"),
        "skipped": _pick("skipped_count"),
        "read_start_date": _pick("read_start_date"),
        "read_end_date": _pick("read_end_date"),
        "skipped_sample": _pick("skipped"),
    }


def _rule_profile_summary(record: Mapping[str, Any]) -> dict[str, Any]:
    stage = _stage_diagnostics(record)
    if not isinstance(stage, Mapping):
        return {"available": False}
    fields = {
        "template_id": stage.get("rule_profile_template_id"),
        "template_version": stage.get("rule_profile_template_version"),
        "runtime_mode": stage.get("rule_profile_runtime_mode"),
        "volume_limit_enabled": stage.get("rule_volume_limit_enabled"),
        "max_volume_fraction": stage.get("rule_max_volume_fraction"),
        "lot_size": stage.get("rule_lot_size"),
        "slippage_bps": stage.get("rule_slippage_bps"),
        "commission_rate": stage.get("rule_commission_rate"),
        "stamp_duty_rate": stage.get("rule_stamp_duty_rate"),
    }
    available = any(value is not None and value != "" for value in fields.values())
    return {"available": available, **json_safe(fields)}


def _stage_diagnostics(record: Mapping[str, Any]) -> Mapping[str, Any]:
    stage = record.get("stage_diagnostics")
    return stage if isinstance(stage, Mapping) else {}


def _intent_summary(record: Mapping[str, Any]) -> dict[str, Any]:
    stage = _stage_diagnostics(record)
    available = "intent_count" in stage
    intent_count = int(to_float(stage.get("intent_count")) or 0) if available else 0
    return {
        "available": available,
        "rows": intent_count,
        "head": json_safe(stage.get("intent_head") or []),
        "side_counts": json_safe(stage.get("intent_side_counts") or {}),
        "source": "stage_diagnostics.intent_count" if available else "",
        "reason": "" if available else "root V2 projection does not expose intent diagnostics",
    }


def _root_selection_rows(record: Mapping[str, Any], key: str) -> int | None:
    stage = _stage_diagnostics(record)
    if key not in stage:
        return None
    return int(to_float(stage.get(key)) or 0)


def _resolve_root_topn_df(result: Any) -> pd.DataFrame | None:
    topn_df = _accessor_frame(result, "topn_df_or_none")
    if topn_df is not None:
        return topn_df
    artifacts = result.artifacts_or_none() if result is not None and hasattr(result, "artifacts_or_none") else None
    signals = artifacts.signals_or_empty() if artifacts is not None and hasattr(artifacts, "signals_or_empty") else None
    candidate = getattr(signals, "topn_df", None) if signals is not None else None
    return _as_frame(candidate)


def _resolve_root_candidate_df(result: Any) -> pd.DataFrame | None:
    candidate_df = _accessor_frame(result, "candidate_df_or_none")
    if candidate_df is not None:
        return candidate_df
    artifacts = result.artifacts_or_none() if result is not None and hasattr(result, "artifacts_or_none") else None
    signals = artifacts.signals_or_empty() if artifacts is not None and hasattr(artifacts, "signals_or_empty") else None
    candidate = getattr(signals, "candidate_df", None) if signals is not None else None
    return _as_frame(candidate)


def build_engine_evidence(session_run: Any, *, max_records: int) -> dict[str, Any]:
    outcome = getattr(session_run, "outcome", None)
    result = getattr(outcome, "result", None) if outcome is not None else None
    record = dict(getattr(session_run, "record", {}) or {})
    topn_df = _resolve_root_topn_df(result)
    candidate_df = _resolve_root_candidate_df(result)
    trade_segments_df = _accessor_frame(result, "trade_segments_df_or_none")
    topn_trade_segments_df = _accessor_frame(result, "topn_trade_segments_df_or_none")
    intents_df = _accessor_frame(result, "portfolio_intents_df_or_none")
    orders_df = _accessor_frame(result, "portfolio_orders_df_or_none")
    fills_df = _accessor_frame(result, "portfolio_fills_df_or_none")
    rejections_df = _accessor_frame_allow_empty(result, "portfolio_rejections_df_or_none")
    daily_state_df = _accessor_frame_allow_empty(result, "portfolio_daily_state_df_or_none")
    if intents_df is None:
        intents_df = _native_intents_frame(record)
    if orders_df is None:
        orders_df = _native_orders_frame(record)
    if fills_df is None:
        fills_df = _native_fills_frame(record)
    if rejections_df is None:
        rejections_df = _native_rejections_frame(record)
    if daily_state_df is None:
        daily_state_df = _native_daily_state_frame(record)
    net_value_df = result.net_value_df_or_none() if result is not None and hasattr(result, "net_value_df_or_none") else None
    net_value_df = _as_frame(net_value_df)
    intent_summary = _intent_summary(record)
    topn_overview = _frame_overview(topn_df)
    root_topn_rows = _root_selection_rows(record, "v2_root_selection_topn_rows")
    if root_topn_rows is not None and not bool(topn_overview.get("available")):
        topn_overview["rows"] = root_topn_rows
        topn_overview["available"] = root_topn_rows > 0
        topn_overview["reason"] = "root selection diagnostics"
    candidate_overview = _frame_overview(candidate_df)
    root_candidate_rows = _root_selection_rows(record, "v2_root_selection_candidate_rows")
    if root_candidate_rows is not None and not bool(candidate_overview.get("available")):
        candidate_overview["rows"] = root_candidate_rows
        candidate_overview["available"] = root_candidate_rows > 0
        candidate_overview["reason"] = "root selection diagnostics"

    return {
        "record": record,
        "artifact_availability": {
            "net_value": _frame_overview(net_value_df),
            "intents": intent_summary,
            "topn": topn_overview,
            "candidate": candidate_overview,
            "trade_segments": _frame_overview(trade_segments_df),
            "topn_trade_segments": _frame_overview(topn_trade_segments_df),
            "portfolio_intents": _frame_overview(intents_df),
            "portfolio_orders": _frame_overview(orders_df),
            "portfolio_fills": _frame_overview(fills_df),
            "rejections_detail": _frame_overview(rejections_df),
            "portfolio_daily_state": _frame_overview(daily_state_df),
        },
        "net_value_summary": _net_value_summary(net_value_df, record, max_records=max_records),
        "intent_summary": intent_summary,
        "intents_summary": _topn_summary(intents_df, max_records=max_records),
        "entry_intent_keys": _selection_key_records(intents_df, side_filter="long", limit=max_records),
        "topn_summary": _topn_summary(topn_df, max_records=max_records),
        "candidate_summary": _topn_summary(candidate_df, max_records=max_records),
        "orders_summary": _orders_summary(orders_df, max_records=max_records),
        "fills_summary": _fills_summary(fills_df, max_records=max_records),
        "cashflow_transition_summary": _cashflow_transition_summary(fills_df, max_records=max_records),
        "daily_state_summary": _daily_state_summary(daily_state_df, max_records=max_records),
        "rejections_summary": _rejections_summary(rejections_df, max_records=max_records),
        "cash_position_guard_summary": _cash_position_guard_summary(rejections_df, max_records=max_records),
        "order_execution_attribution": _order_execution_attribution_summary(
            orders_df=orders_df,
            fills_df=fills_df,
            rejections_df=rejections_df,
            max_records=max_records,
        ),
        "trade_segments_summary": _segments_summary(trade_segments_df, max_records=max_records),
        "topn_trade_segments_summary": _segments_summary(topn_trade_segments_df, max_records=max_records),
        "price_io_summary": _price_io_summary(record),
        "rule_profile_summary": _rule_profile_summary(record),
    }


def _engine_frame_bundle(session_run: Any) -> dict[str, pd.DataFrame | None]:
    outcome = getattr(session_run, "outcome", None)
    result = getattr(outcome, "result", None) if outcome is not None else None
    record = dict(getattr(session_run, "record", {}) or {})
    intents_df = _accessor_frame(result, "portfolio_intents_df_or_none")
    orders_df = _accessor_frame(result, "portfolio_orders_df_or_none")
    if intents_df is None:
        intents_df = _native_intents_frame(record)
    if orders_df is None:
        orders_df = _native_orders_frame(record)
    return {
        "topn": _resolve_root_topn_df(result),
        "portfolio_intents": intents_df,
        "portfolio_orders": orders_df,
    }


def _rows(evidence: Mapping[str, Any], artifact: str) -> int:
    availability = evidence.get("artifact_availability")
    if not isinstance(availability, Mapping):
        return 0
    summary = availability.get(artifact)
    if not isinstance(summary, Mapping):
        return 0
    return int(summary.get("rows", 0) or 0)


def _metric(evidence: Mapping[str, Any], key: str) -> float | None:
    record = evidence.get("record")
    if not isinstance(record, Mapping):
        return None
    metrics = record.get("metrics")
    if not isinstance(metrics, Mapping):
        return None
    return to_float(metrics.get(key))


def _v2_rejection_count(evidence: Mapping[str, Any]) -> int:
    record = evidence.get("record")
    if not isinstance(record, Mapping):
        return 0
    stage = record.get("stage_diagnostics")
    if not isinstance(stage, Mapping):
        return 0
    return int(to_float(stage.get("rejection_count")) or 0)


def _v2_intent_count(evidence: Mapping[str, Any]) -> int | None:
    record = evidence.get("record")
    if not isinstance(record, Mapping):
        return None
    stage = _stage_diagnostics(record)
    if "intent_count" not in stage:
        return None
    return int(to_float(stage.get("intent_count")) or 0)


def _v2_entry_intent_count(evidence: Mapping[str, Any]) -> int | None:
    record = evidence.get("record")
    if not isinstance(record, Mapping):
        return None
    stage = _stage_diagnostics(record)
    side_counts = stage.get("intent_side_counts")
    if not isinstance(side_counts, Mapping):
        return None
    return int(to_float(side_counts.get("long")) or 0)


def _v2_price_skipped(evidence: Mapping[str, Any]) -> int:
    record = evidence.get("record")
    if not isinstance(record, Mapping):
        return 0
    stage = record.get("stage_diagnostics")
    if not isinstance(stage, Mapping):
        return 0
    for key in ("v2_native_price_frame_skipped_count", "v2_price_frame_skipped_count"):
        value = to_float(stage.get(key))
        if value is not None:
            return int(value)
    return 0


def classify_semantic_gap(*, v2: Mapping[str, Any], v1: Mapping[str, Any]) -> dict[str, Any]:
    categories: list[str] = []
    observations: list[str] = []

    v1_topn_rows = _rows(v1, "topn")
    v2_topn_rows = _rows(v2, "topn")
    v2_intent_rows = _rows(v2, "portfolio_intents")
    v1_trade_segment_rows = _rows(v1, "trade_segments")
    v2_order_rows = _rows(v2, "portfolio_orders")
    v2_fill_rows = _rows(v2, "portfolio_fills")
    v2_intent_count = _v2_intent_count(v2)
    v2_entry_intent_count = _v2_entry_intent_count(v2)
    v2_rejection_count = _v2_rejection_count(v2)
    v2_price_skipped = _v2_price_skipped(v2)

    if v2_price_skipped > 0:
        categories.append("io_skip_context")
        observations.append(f"V2 skipped {v2_price_skipped} missing price frames.")
    if v1_topn_rows > 0 and v2_topn_rows == 0:
        categories.append("signal_or_topn_gap")
        if v2_intent_count is None:
            observations.append("V1 exposes TopN signals, while root V2 projection does not expose TopN/intents.")
        else:
            observations.append(f"V1 exposes TopN signals; V2 exposes intent_count={v2_intent_count} but no TopN frame.")
    selection_overlap = v2.get("selection_overlap")
    if isinstance(selection_overlap, Mapping):
        extra_intents = selection_overlap.get("intent_extra_in_v2")
        missing_intents = selection_overlap.get("intent_missing_from_v2")
        extra_orders = selection_overlap.get("order_extra_in_v2")
        missing_orders = selection_overlap.get("order_missing_from_v2")
        if extra_intents or missing_intents:
            categories.append("topn_selection_alignment_gap")
            observations.append(
                "V1 TopN and V2 entry intent date+symbol selection differ: "
                f"intent_overlap={selection_overlap.get('intent_overlap_count')} "
                f"order_overlap={selection_overlap.get('order_overlap_count')}."
            )
        elif extra_orders or missing_orders:
            missing_order_keys = _selection_records_to_keys(missing_orders)
            sizing_skip_keys = _portfolio_sizing_skip_keys(v2)
            if missing_order_keys and missing_order_keys.issubset(sizing_skip_keys):
                categories.append("portfolio_sizing_gap")
                observations.append(
                    "V1 TopN and V2 entry intents align, but V2 portfolio sizing skipped selected entries: "
                    f"order_overlap={selection_overlap.get('order_overlap_count')} "
                    f"sizing_skip_count={len(missing_order_keys)}."
                )
            else:
                categories.append("order_generation_gap")
                observations.append(
                    "V1 TopN and V2 entry intents align, but V2 buy orders differ from selected entries: "
                    f"order_overlap={selection_overlap.get('order_overlap_count')}."
                )
    if v1_topn_rows > 0 and v2_intent_count == 0:
        categories.append("intent_generation_gap")
        observations.append("V1 has TopN signals but V2 generated zero intents.")
    elif v1_topn_rows > 0 and v2_entry_intent_count == 0:
        categories.append("entry_intent_generation_gap")
        observations.append(f"V2 generated intents={v2_intent_count} but zero long entry intents.")
    elif v1_topn_rows > 0 and v2_order_rows == 0:
        categories.append("order_generation_gap")
        if v2_intent_count is None:
            observations.append("V1 has TopN signals but V2 generated no projected orders; V2 intent count is unavailable.")
        else:
            observations.append(f"V2 generated intents={v2_intent_count} but no projected orders.")
    if v2_order_rows > 0 and (v2_rejection_count > 0 or v2_fill_rows != v2_order_rows):
        categories.append("execution_or_rejection_gap")
        rejection_reason_text = _rejection_reason_observation(v2)
        order_attribution_text = _order_attribution_observation(v2)
        rule_profile_text = _rule_profile_observation(v2)
        guard_text = _cash_position_guard_observation(v2)
        observations.append(
            f"V2 projected orders={v2_order_rows}, fills={v2_fill_rows}, rejections={v2_rejection_count}"
            f"{rejection_reason_text}{order_attribution_text}{rule_profile_text}{guard_text}."
        )
    if v1_trade_segment_rows != v2_fill_rows:
        categories.append("diagnostic_metric_gap")
        observations.append(
            f"V1 trade_segments rows={v1_trade_segment_rows}, V2 fills rows={v2_fill_rows}; these are not identical metrics."
        )

    v2_final = _metric(v2, "final_net_value")
    v1_final = _metric(v1, "final_net_value")
    v2_drawdown = _metric(v2, "max_drawdown")
    v1_drawdown = _metric(v1, "max_drawdown")
    final_delta = None if v2_final is None or v1_final is None else v2_final - v1_final
    drawdown_delta = None if v2_drawdown is None or v1_drawdown is None else v2_drawdown - v1_drawdown
    if (final_delta is not None and abs(final_delta) > 1e-6) or (
        drawdown_delta is not None and abs(drawdown_delta) > 1e-6
    ):
        categories.append("ledger_or_net_value_gap")
        observations.append(
            f"Net value delta={final_delta}, drawdown delta={drawdown_delta}."
        )

    categories = sorted(set(categories), key=str.casefold)
    primary = "no_observable_gap"
    for candidate in (
        "intent_generation_gap",
        "entry_intent_generation_gap",
        "order_generation_gap",
        "topn_selection_alignment_gap",
        "portfolio_sizing_gap",
        "execution_or_rejection_gap",
        "ledger_or_net_value_gap",
        "signal_or_topn_gap",
        "diagnostic_metric_gap",
        "io_skip_context",
    ):
        if candidate in categories:
            primary = candidate
            break

    return {
        "primary": primary,
        "categories": categories,
        "observations": observations,
        "deltas": {
            "final_net_value": to_json_number(final_delta),
            "max_drawdown": to_json_number(drawdown_delta),
            "v1_topn_rows": v1_topn_rows,
            "v2_topn_rows": v2_topn_rows,
            "v2_intent_rows": v2_intent_rows,
            "v1_trade_segment_rows": v1_trade_segment_rows,
            "v2_intent_count": v2_intent_count,
            "v2_entry_intent_count": v2_entry_intent_count,
            "v2_order_rows": v2_order_rows,
            "v2_fill_rows": v2_fill_rows,
            "v2_rejection_count": v2_rejection_count,
            "v2_price_skipped": v2_price_skipped,
        },
    }


def _rejection_reason_observation(evidence: Mapping[str, Any]) -> str:
    summary = evidence.get("rejections_summary")
    if not isinstance(summary, Mapping):
        return ""
    by_reason = summary.get("by_reason")
    if not isinstance(by_reason, list) or not by_reason:
        return ""
    parts = []
    for row in by_reason[:5]:
        if not isinstance(row, Mapping):
            continue
        reason = str(row.get("reason_code") or "unknown")
        count = int(to_float(row.get("count")) or 0)
        parts.append(f"{reason}={count}")
    if not parts:
        return ""
    return " reason_counts=" + ",".join(parts)


def _order_attribution_observation(evidence: Mapping[str, Any]) -> str:
    summary = evidence.get("order_execution_attribution")
    if not isinstance(summary, Mapping) or not bool(summary.get("available")):
        return ""
    keys = (
        "partial_fill_with_rejected_remainder_orders",
        "fully_filled_orders",
        "zero_fill_rejected_orders",
        "open_unfilled_or_skipped_orders",
    )
    parts = [f"{key}={int(to_float(summary.get(key)) or 0)}" for key in keys]
    return " order_attribution=" + ",".join(parts)


def _rule_profile_observation(evidence: Mapping[str, Any]) -> str:
    summary = evidence.get("rule_profile_summary")
    if not isinstance(summary, Mapping) or not bool(summary.get("available")):
        return ""
    enabled = summary.get("volume_limit_enabled")
    max_fraction = summary.get("max_volume_fraction")
    return f" rule_profile=volume_limit_enabled={enabled},max_volume_fraction={max_fraction}"


def _cash_position_guard_observation(evidence: Mapping[str, Any]) -> str:
    summary = evidence.get("cash_position_guard_summary")
    if not isinstance(summary, Mapping):
        return ""
    rows = summary.get("by_guard_family")
    if not isinstance(rows, list) or not rows:
        return ""
    parts = []
    for row in rows[:5]:
        if not isinstance(row, Mapping):
            continue
        family = str(row.get("guard_family") or "other")
        reason = str(row.get("reason_code") or "unknown")
        count = int(to_float(row.get("count")) or 0)
        parts.append(f"{family}:{reason}={count}")
    if not parts:
        return ""
    return " guard_families=" + ",".join(parts)


def run_gap_report(
    *,
    strategy: str,
    windows: tuple[tuple[str, str], ...],
    output_dir: Path,
    verbose: bool,
    max_records: int,
) -> dict[str, Any]:
    output_dir = Path(output_dir).resolve()
    cases: list[dict[str, Any]] = []
    for start_time, end_time in windows:
        case = AcceptanceCase(strategy=strategy, start_time=start_time, end_time=end_time)
        print(f"[gap] case={case.case_id}")
        runs = {}
        evidence = {}
        frames = {}
        for engine in ("v2", "v1"):
            print(f"[gap] running engine={engine} window={start_time}-{end_time}")
            session_run = run_case_engine(
                case=case,
                engine=engine,
                output_dir=output_dir,
                verbose=verbose,
                keep_outcome=True,
            )
            runs[engine] = session_run.record
            evidence[engine] = build_engine_evidence(session_run, max_records=max_records)
            frames[engine] = _engine_frame_bundle(session_run)
            print(f"[gap] done engine={engine} status={session_run.record.get('status')}")
        evidence["v2"]["selection_overlap"] = _selection_overlap_summary(
            v1_topn_df=frames.get("v1", {}).get("topn"),
            v2_intents_df=frames.get("v2", {}).get("portfolio_intents"),
            v2_orders_df=frames.get("v2", {}).get("portfolio_orders"),
            max_records=max_records,
        )
        gap = classify_semantic_gap(v2=evidence["v2"], v1=evidence["v1"])
        cases.append(
            {
                "case_id": case.case_id,
                "strategy": case.strategy,
                "start_time": case.start_time,
                "end_time": case.end_time,
                "runs": runs,
                "evidence": evidence,
                "gap_classification": gap,
            }
        )
        print(f"[gap] primary={gap.get('primary')}")

    return {
        "artifact_type": "v2_semantic_gap_report",
        "schema_version": SCHEMA_VERSION,
        "generated_at": iso_now(),
        "strategy": strategy,
        "windows": [{"start_time": start, "end_time": end} for start, end in windows],
        "summary": summarize_gap_report(cases),
        "cases": cases,
    }


def summarize_gap_report(cases: list[Mapping[str, Any]]) -> dict[str, Any]:
    primary_counts: dict[str, int] = {}
    category_counts: dict[str, int] = {}
    for case in cases:
        gap = case.get("gap_classification")
        if not isinstance(gap, Mapping):
            continue
        primary = str(gap.get("primary") or "unknown")
        primary_counts[primary] = primary_counts.get(primary, 0) + 1
        for category in gap.get("categories") or []:
            text = str(category)
            category_counts[text] = category_counts.get(text, 0) + 1
    return {
        "case_count": len(cases),
        "primary_counts": dict(sorted(primary_counts.items(), key=lambda item: item[0].casefold())),
        "category_counts": dict(sorted(category_counts.items(), key=lambda item: item[0].casefold())),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build V1/V2 semantic-gap evidence using the shared root session entrypoint.",
    )
    parser.add_argument("--strategy", default=DEFAULT_STRATEGY, help="Strategy module/path to run.")
    parser.add_argument(
        "--window",
        action="append",
        default=[],
        help="Repeatable window in YYYYMMDD:YYYYMMDD form. Defaults to the documented 3-window matrix.",
    )
    parser.add_argument("--output-dir", default=str(_default_output_dir()), help="Root output directory for case artifacts.")
    parser.add_argument("--json-out", default=None, help="Optional JSON report path.")
    parser.add_argument("--verbose", action="store_true", help="Allow underlying session console output.")
    parser.add_argument("--max-records", type=int, default=10, help="Max sample records per artifact section.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_dir = Path(args.output_dir)
    payload = run_gap_report(
        strategy=str(args.strategy),
        windows=parse_windows(args.window),
        output_dir=output_dir,
        verbose=bool(args.verbose),
        max_records=max(1, int(args.max_records)),
    )
    json_out = Path(args.json_out) if args.json_out else output_dir / "v2_semantic_gap_report.json"
    write_json(json_out, payload)
    print(f"[gap] report={json_out}")
    print(json.dumps(payload["summary"], ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
