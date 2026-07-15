"""Build daily holding snapshots and summaries for web exports."""
from __future__ import annotations

from typing import Any

import pandas as pd

from backtest.result import CurvePayload, LedgerExecutionArtifacts, RunResult
from core.artifact_schema import DAILY_HOLDINGS_SCHEMA_VERSION, artifact_schema_fields
from web.export_common import (
    _clean_float,
    _clean_int,
    _normalize_holding_code_text,
    _normalize_initial_asset_hint,
    _resolve_slot_initial_asset_hint,
    _slot_label,
    _sorted_return_frames,
)


def _net_value_df(result: RunResult) -> pd.DataFrame | None:
    payload = result.payload
    return payload.equity_curve if isinstance(payload, CurvePayload) else None


def _ledger_execution(result: RunResult) -> LedgerExecutionArtifacts | None:
    payload = result.payload
    execution = payload.execution if isinstance(payload, CurvePayload) else None
    return execution if isinstance(execution, LedgerExecutionArtifacts) else None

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
    artifacts: RunResult,
    holdings_by_date: dict[str, list[dict[str, Any]]],
    summary_by_date: dict[str, dict[str, Any]],
) -> list[str]:
    dates: list[str] = []
    seen: set[str] = set()
    merged_df = _net_value_df(artifacts)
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


def _normalized_portfolio_fills_df(artifacts: RunResult) -> pd.DataFrame:
    execution = _ledger_execution(artifacts)
    if execution is None:
        return pd.DataFrame()

    frames: list[pd.DataFrame] = []
    if not execution.fills_df.empty:
        base_df = execution.fills_df.copy()
        if "source" in base_df.columns and not execution.risk_fills_df.empty:
            source_series = base_df["source"].astype(str).str.strip().str.lower()
            base_df = base_df.loc[~source_series.eq("risk")].copy()
        frames.append(base_df)
    if not execution.risk_fills_df.empty:
        frames.append(execution.risk_fills_df.copy())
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
    artifacts: RunResult,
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
    artifacts: RunResult,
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
    artifacts: RunResult,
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
    artifacts: RunResult,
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
    artifacts: RunResult,
    *,
    holdings_by_date: dict[str, list[dict[str, Any]]],
    realized_cum_by_date: dict[str, float] | None = None,
    initial_asset_hint: Any = None,
) -> dict[str, dict[str, Any]]:
    merged_df = _net_value_df(artifacts)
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
    artifacts: RunResult,
    *,
    holdings_by_date: dict[str, list[dict[str, Any]]],
    realized_cum_by_date: dict[str, float] | None = None,
) -> dict[str, dict[str, Any]]:
    merged_df = _net_value_df(artifacts)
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
    artifacts: RunResult,
    *,
    initial_asset_hint: Any = None,
) -> dict[str, list[dict[str, Any]]] | None:
    optional_columns = (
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
        # Empty slot rows carry all-NA price columns; omit them so pandas keeps
        # the dtype from populated slots rather than relying on deprecated inference.
        sub = sub.dropna(axis="columns", how="all")
        sub["slot"] = slot_label
        frames.append(sub)

    if not frames:
        return None

    all_df = pd.concat(frames, ignore_index=True)
    for col in optional_columns:
        if col not in all_df.columns:
            all_df[col] = None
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
    artifacts: RunResult,
) -> dict[str, list[dict[str, Any]]] | None:
    merged_df = _net_value_df(artifacts)
    if not isinstance(merged_df, pd.DataFrame) or merged_df.empty:
        return None
    execution = _ledger_execution(artifacts)
    snapshots = execution.daily_position_snapshots if execution is not None else ()
    if not snapshots:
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
    artifacts: RunResult,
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
