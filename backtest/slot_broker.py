from __future__ import annotations

from collections import defaultdict

import pandas as pd

from core.constants import COL_TRADE_DATE
from core.invariants import ensure_trade_date_normalized

from .broker.engine import _max_affordable_buy_qty
from .costs import apply_slippage, cost_from_config, get_tc, is_cost_enabled
from trading.lot_rules import normalize_sell_qty


_FILL_COLUMNS = [
    "order_id",
    "slot_id",
    "trade_date",
    "stock_code",
    "stock_name",
    "side",
    "qty",
    "price",
    "commission",
    "stamp_tax",
    "slippage_cost",
    "total_cost",
    "cash_delta",
    "cash_before",
    "cash_after",
    "shares_before",
    "shares_after",
    "exec_price_type",
    "source",
    "note",
]

_ORDER_COLUMNS = [
    "order_id",
    "slot_id",
    "trade_date",
    "stock_code",
    "stock_name",
    "side",
    "qty",
    "filled_qty",
    "price",
    "status",
    "reason",
    "cash_before",
    "cash_after",
    "shares_before",
    "shares_after",
    "exec_price_type",
    "source",
    "note",
]


def _empty_fill_df() -> pd.DataFrame:
    return pd.DataFrame(columns=_FILL_COLUMNS)


def _empty_order_df() -> pd.DataFrame:
    return pd.DataFrame(columns=_ORDER_COLUMNS)


def _normalize_slot_fill_frame(slot_id: str, df: pd.DataFrame | None) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()
    out = df.copy()
    out["slot_id"] = str(slot_id)
    out = ensure_trade_date_normalized(out, col="trade_date")
    if "source" not in out.columns:
        out["source"] = "strategy"
    if "_slot_event_seq" not in out.columns:
        out["_slot_event_seq"] = pd.Series(range(1, len(out) + 1), index=out.index, dtype="int64")
    return out


def _normalize_slot_order_frame(slot_id: str, df: pd.DataFrame | None) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()
    out = df.copy()
    out["slot_id"] = str(slot_id)
    out = ensure_trade_date_normalized(out, col="trade_date")
    if "source" not in out.columns:
        out["source"] = "strategy"
    if "_slot_event_seq" not in out.columns:
        out["_slot_event_seq"] = pd.Series(range(1, len(out) + 1), index=out.index, dtype="int64")
    if "filled_qty" not in out.columns:
        out["filled_qty"] = pd.to_numeric(out.get("qty"), errors="coerce").fillna(0).astype(int)
    return out


def build_slot_broker_risk_orders(risk_fills_df: pd.DataFrame | None) -> pd.DataFrame:
    if not isinstance(risk_fills_df, pd.DataFrame) or risk_fills_df.empty:
        return pd.DataFrame(columns=_ORDER_COLUMNS)
    work = risk_fills_df.copy()
    if "trade_date" in work.columns:
        work = ensure_trade_date_normalized(work, col="trade_date")
    if "source" not in work.columns:
        work["source"] = "risk"
    work["filled_qty"] = pd.to_numeric(work.get("qty"), errors="coerce").fillna(0).astype(int)
    work["status"] = "filled"
    if "reason" not in work.columns:
        if "risk_reason" in work.columns:
            work["reason"] = work["risk_reason"].astype(str)
        else:
            work["reason"] = ""
    return work.loc[:, [col for col in _ORDER_COLUMNS if col in work.columns]]


def build_slot_broker_orders_and_fills(
    *,
    slot_orders: dict[str, pd.DataFrame] | None,
    slot_fills: dict[str, pd.DataFrame] | None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    order_map = slot_orders if isinstance(slot_orders, dict) else {}
    fill_map = slot_fills if isinstance(slot_fills, dict) else {}
    slot_ids = sorted(set(order_map) | set(fill_map), key=str.casefold)
    if not slot_ids:
        return _empty_order_df(), _empty_fill_df()

    fill_frames: list[pd.DataFrame] = []
    order_frames: list[pd.DataFrame] = []
    for slot_id in slot_ids:
        slot_fills_df = fill_map.get(slot_id)
        normalized = _normalize_slot_fill_frame(str(slot_id), slot_fills_df)
        if not normalized.empty:
            fill_frames.append(normalized)
        slot_orders_df = order_map.get(slot_id)
        normalized_orders = _normalize_slot_order_frame(str(slot_id), slot_orders_df)
        if not normalized_orders.empty:
            order_frames.append(normalized_orders)

    if fill_frames:
        fills_df = pd.concat(fill_frames, ignore_index=True)
        fills_df = fills_df.sort_values(["trade_date", "slot_id", "_slot_event_seq"], kind="mergesort").reset_index(drop=True)
        fills_df["order_id"] = [f"order_{idx}" for idx in range(1, len(fills_df) + 1)]
        fills_df = fills_df.loc[:, [col for col in _FILL_COLUMNS if col in fills_df.columns]]
    else:
        fills_df = _empty_fill_df()

    if order_frames:
        orders_df = pd.concat(order_frames, ignore_index=True)
        orders_df = orders_df.sort_values(["trade_date", "slot_id", "_slot_event_seq"], kind="mergesort").reset_index(drop=True)
        orders_df["order_id"] = [f"order_{idx}" for idx in range(1, len(orders_df) + 1)]
        if not fills_df.empty and "status" in orders_df.columns:
            filled_order_ids = orders_df.loc[
                orders_df["status"].astype(str).str.strip().str.lower().eq("filled"),
                "order_id",
            ].tolist()
            if len(filled_order_ids) == len(fills_df):
                fills_df["order_id"] = filled_order_ids
        orders_df = orders_df.loc[:, [col for col in _ORDER_COLUMNS if col in orders_df.columns]]
        return orders_df, fills_df

    if fill_frames:
        orders_df = fills_df.loc[
            :,
            [
                "order_id",
                "slot_id",
                "trade_date",
                "stock_code",
                "stock_name",
                "side",
                "qty",
                "price",
                "exec_price_type",
                "source",
                "note",
            ],
        ].copy()
        orders_df["filled_qty"] = orders_df["qty"]
        orders_df["status"] = "filled"
        orders_df["reason"] = ""
        orders_df["cash_before"] = pd.Series(dtype="float64")
        orders_df["cash_after"] = pd.Series(dtype="float64")
        orders_df["shares_before"] = pd.Series(dtype="float64")
        orders_df["shares_after"] = pd.Series(dtype="float64")
        orders_df = orders_df.loc[:, _ORDER_COLUMNS]
        return orders_df, fills_df

    return _empty_order_df(), fills_df


def _build_risk_fill_row(
    *,
    slot_id: str,
    trade_date: str,
    stock_code: str,
    side: str,
    qty: int,
    raw_price: float,
    cost_cfg,
    note: str,
    before_ratio: float,
    after_ratio: float,
    risk_reason: str,
    risk_state: str,
    dd_state: str,
    order_idx: int,
    cash_before: float,
    shares_before: int,
) -> dict[str, object] | None:
    if qty <= 0 or raw_price <= 0:
        return None
    slippage_bps = float(getattr(get_tc(cost_cfg), "slippage_bps", 0.0) or 0.0) if is_cost_enabled(cost_cfg) else 0.0
    exec_price = float(apply_slippage(raw_price, side, slippage_bps))
    notional = float(qty) * exec_price
    if side == "buy":
        slippage_cost = max(exec_price - float(raw_price), 0.0) * qty
    else:
        slippage_cost = max(float(raw_price) - exec_price, 0.0) * qty
    breakdown = cost_from_config(cost_cfg, side=side, notional=notional, slippage_cost=0.0)
    total_cost = float(breakdown.total)
    cash_delta = -(notional + total_cost) if side == "buy" else (notional - total_cost)
    shares_after = shares_before + qty if side == "buy" else max(shares_before - qty, 0)
    return {
        "order_id": f"risk_{order_idx}",
        "slot_id": str(slot_id),
        "trade_date": trade_date,
        "stock_code": stock_code,
        "stock_name": "",
        "side": side,
        "qty": int(qty),
        "price": exec_price,
        "commission": float(breakdown.commission),
        "stamp_tax": float(breakdown.stamp_tax),
        "slippage_cost": float(slippage_cost),
        "total_cost": total_cost,
        "cash_delta": float(cash_delta),
        "cash_before": float(cash_before),
        "cash_after": float(cash_before + cash_delta),
        "shares_before": int(shares_before),
        "shares_after": int(shares_after),
        "exec_price_type": "close",
        "source": "risk",
        "note": str(note or ""),
        "before_ratio": float(before_ratio),
        "after_ratio": float(after_ratio),
        "risk_reason": str(risk_reason or ""),
        "risk_state": str(risk_state or ""),
        "dd_state": str(dd_state or ""),
    }


def _resolve_risk_reason(
    *,
    before_ratio: float,
    after_ratio: float,
    risk_state: str,
    dd_state: str,
) -> str:
    risk_state = str(risk_state or "").strip().upper()
    dd_state = str(dd_state or "").strip().upper()
    if after_ratio > before_ratio + 1e-12:
        return "风控恢复"
    if risk_state and risk_state != "NORMAL" and dd_state and dd_state != "NORMAL":
        return "净值/回撤风控触发"
    if dd_state and dd_state != "NORMAL":
        return "回撤风控触发"
    if risk_state and risk_state != "NORMAL":
        return "净值风控触发"
    return "风控调仓"


def _normalize_strategy_slot_fills(df: pd.DataFrame | None) -> dict[pd.Timestamp, list[dict[str, object]]]:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return {}
    norm = df.copy()
    norm["trade_date"] = pd.to_datetime(norm["trade_date"], errors="coerce").dt.normalize()
    norm["stock_code"] = norm["stock_code"].astype(str).str.strip()
    norm["side"] = norm["side"].astype(str).str.strip().str.lower()
    norm["qty"] = pd.to_numeric(norm["qty"], errors="coerce").fillna(0).astype(int)
    norm["cash_delta"] = pd.to_numeric(norm.get("cash_delta"), errors="coerce")
    if "_slot_event_seq" not in norm.columns:
        norm["_slot_event_seq"] = pd.Series(range(1, len(norm) + 1), index=norm.index, dtype="int64")
    norm = norm.loc[norm["source"].astype(str).str.strip().str.lower().ne("risk")] if "source" in norm.columns else norm
    norm = norm.sort_values(["trade_date", "_slot_event_seq"], kind="mergesort").reset_index(drop=True)
    out: dict[pd.Timestamp, list[dict[str, object]]] = defaultdict(list)
    for _, row in norm.iterrows():
        trade_date = row.get("trade_date")
        if pd.isna(trade_date):
            continue
        out[pd.Timestamp(trade_date).normalize()].append(row.to_dict())
    return out


def _build_slot_snapshot_by_date(df: pd.DataFrame) -> dict[pd.Timestamp, dict[str, dict[str, float | int]]]:
    """Build per-day end-of-day snapshots for a single slot-like processed frame.

    The input is a single slot's processed daily frame, not a portfolio-level
    multi-position ledger. When the same trade date appears multiple times, the
    later row represents the later state transition for that slot on that day,
    so the last row intentionally wins. Flat / invalid rows intentionally reset
    the slot's end-of-day snapshot to empty for that date.
    """
    out: dict[pd.Timestamp, dict[str, dict[str, float | int]]] = {}
    work = df.copy()
    work = ensure_trade_date_normalized(work, col=COL_TRADE_DATE)
    for row in work.itertuples(index=False):
        trade_date = pd.Timestamp(getattr(row, COL_TRADE_DATE)).normalize()
        stock_code = str(getattr(row, "stock_code", "") or "").strip()
        shares = int(pd.to_numeric(getattr(row, "shares", 0), errors="coerce") or 0)
        close = float(pd.to_numeric(getattr(row, "close", 0.0), errors="coerce") or 0.0)
        if not stock_code or shares <= 0 or close <= 0:
            out[trade_date] = {}
            continue
        out[trade_date] = {
            stock_code: {
                "qty": shares,
                "close": close,
            }
        }
    return out


def build_slot_broker_risk_fills(
    *,
    raw_processed_dfs: dict[str, pd.DataFrame] | None,
    risk_processed_dfs: dict[str, pd.DataFrame] | None,
    strategy_fills_dfs: dict[str, pd.DataFrame] | None,
    initial_slot_capital: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg,
    starting_order_index: int = 1,
) -> pd.DataFrame:
    if not isinstance(raw_processed_dfs, dict) or not isinstance(risk_processed_dfs, dict):
        return pd.DataFrame()
    strategy_fills = strategy_fills_dfs if isinstance(strategy_fills_dfs, dict) else {}

    risk_rows: list[dict[str, object]] = []
    risk_order_idx = int(starting_order_index)
    for slot_id, raw_df in sorted(raw_processed_dfs.items(), key=lambda item: str(item[0]).casefold()):
        if not isinstance(raw_df, pd.DataFrame) or raw_df.empty:
            continue
        risk_df = risk_processed_dfs.get(slot_id)
        if not isinstance(risk_df, pd.DataFrame) or risk_df.empty:
            continue
        if "effective_position_ratio" not in risk_df.columns:
            continue

        fills_by_date = _normalize_strategy_slot_fills(strategy_fills.get(slot_id))
        snapshot_by_date = _build_slot_snapshot_by_date(raw_df)
        shadow_qty: dict[str, int] = {}
        shadow_cash = float(initial_slot_capital)
        work = risk_df.copy()
        work[COL_TRADE_DATE] = pd.to_datetime(work[COL_TRADE_DATE], errors="coerce").dt.normalize()
        raw_util_col = "utilization_rate_raw" if "utilization_rate_raw" in work.columns else "utilization_rate"

        for _, row in work.iterrows():
            trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
            trade_date_str = trade_date.strftime("%Y-%m-%d")

            for fill in fills_by_date.get(trade_date, []):
                code = str(fill.get("stock_code", "")).strip()
                qty = int(fill.get("qty", 0) or 0)
                if not code or qty <= 0:
                    continue
                side = str(fill.get("side", "")).strip().lower()
                cash_delta = float(fill.get("cash_delta")) if pd.notna(fill.get("cash_delta")) else 0.0
                current_qty = int(shadow_qty.get(code, 0) or 0)
                if side == "buy":
                    shadow_qty[code] = current_qty + qty
                    shadow_cash += cash_delta
                elif side == "sell":
                    sell_qty = min(current_qty, qty)
                    if sell_qty <= 0:
                        continue
                    scale = sell_qty / qty if qty > 0 else 0.0
                    remain_qty = current_qty - sell_qty
                    if remain_qty > 0:
                        shadow_qty[code] = remain_qty
                    else:
                        shadow_qty.pop(code, None)
                    shadow_cash += cash_delta * scale

            raw_positions = snapshot_by_date.get(trade_date, {})
            raw_util = float(pd.to_numeric(row.get(raw_util_col), errors="coerce")) if pd.notna(row.get(raw_util_col)) else 0.0
            effective_ratio = float(pd.to_numeric(row.get("effective_position_ratio"), errors="coerce")) if pd.notna(row.get("effective_position_ratio")) else raw_util
            scale = 0.0
            if raw_util > 1e-12 and effective_ratio > 0:
                scale = min(max(effective_ratio / raw_util, 0.0), 1.0)

            desired_qty: dict[str, int] = {}
            for code, item in raw_positions.items():
                qty = int(item["qty"])
                target_qty = normalize_sell_qty(
                    code,
                    int(qty * scale),
                    position_qty=qty,
                    lot_size=lot_size,
                )
                target_qty = min(target_qty, qty)
                if target_qty > 0:
                    desired_qty[code] = target_qty

            all_codes = sorted(set(shadow_qty) | set(desired_qty), key=str.casefold)
            ratio_note = (
                f"风控调仓 槽位仓位 {raw_util:.4f} -> {effective_ratio:.4f}"
                if raw_util > 1e-12 or effective_ratio > 1e-12
                else "风控调仓"
            )
            risk_state = str(row.get("risk_state", "") or "").strip()
            dd_state = str(row.get("dd_state", "") or "").strip()
            risk_reason = _resolve_risk_reason(
                before_ratio=raw_util,
                after_ratio=effective_ratio,
                risk_state=risk_state,
                dd_state=dd_state,
            )
            state_note = "；".join(
                part
                for part in (
                    f"净值风控 {risk_state}" if risk_state else "",
                    f"回撤风控 {dd_state}" if dd_state else "",
                )
                if part
            )
            note = f"{risk_reason}；{ratio_note}；{state_note}" if state_note else f"{risk_reason}；{ratio_note}"

            for code in all_codes:
                current_qty = int(shadow_qty.get(code, 0) or 0)
                target_qty = int(desired_qty.get(code, 0) or 0)
                delta = target_qty - current_qty
                price = float(raw_positions.get(code, {}).get("close", 0.0) or 0.0)
                if delta < 0:
                    sell_qty = min(-delta, current_qty)
                    risk_row = _build_risk_fill_row(
                        slot_id=str(slot_id),
                        trade_date=trade_date_str,
                        stock_code=code,
                        side="sell",
                        qty=sell_qty,
                        raw_price=price,
                        cost_cfg=cost_cfg,
                        note=note,
                        before_ratio=raw_util,
                        after_ratio=effective_ratio,
                        risk_reason=risk_reason,
                        risk_state=risk_state,
                        dd_state=dd_state,
                        order_idx=risk_order_idx,
                        cash_before=float(shadow_cash),
                        shares_before=current_qty,
                    )
                    if risk_row is None:
                        continue
                    risk_rows.append(risk_row)
                    risk_order_idx += 1
                    shadow_qty[code] = current_qty - sell_qty
                    if shadow_qty[code] > 0:
                        pass
                    else:
                        shadow_qty.pop(code, None)
                    shadow_cash += float(risk_row["cash_delta"])
                elif delta > 0:
                    buy_qty = delta
                    if price <= 0:
                        continue
                    if allow_partial_fill:
                        exec_price = float(
                            apply_slippage(
                                price,
                                "buy",
                                float(getattr(get_tc(cost_cfg), "slippage_bps", 0.0) or 0.0) if is_cost_enabled(cost_cfg) else 0.0,
                            )
                        )
                        buy_qty, *_ = _max_affordable_buy_qty(
                            cash=float(shadow_cash),
                            qty_limit=buy_qty,
                            lot_size=lot_size,
                            exec_price=exec_price,
                            cost_cfg=cost_cfg,
                            stock_code=code,
                        )
                    else:
                        probe = _build_risk_fill_row(
                            slot_id=str(slot_id),
                            trade_date=trade_date_str,
                            stock_code=code,
                            side="buy",
                            qty=buy_qty,
                            raw_price=price,
                            cost_cfg=cost_cfg,
                            note=note,
                            before_ratio=raw_util,
                            after_ratio=effective_ratio,
                            risk_reason=risk_reason,
                            risk_state=risk_state,
                            dd_state=dd_state,
                            order_idx=risk_order_idx,
                            cash_before=float(shadow_cash),
                            shares_before=current_qty,
                        )
                        if probe is None or float(probe["cash_delta"]) * -1 > float(shadow_cash) + 1e-9:
                            buy_qty = 0
                    if buy_qty <= 0:
                        continue
                    risk_row = _build_risk_fill_row(
                        slot_id=str(slot_id),
                        trade_date=trade_date_str,
                        stock_code=code,
                        side="buy",
                        qty=buy_qty,
                        raw_price=price,
                        cost_cfg=cost_cfg,
                        note=note,
                        before_ratio=raw_util,
                        after_ratio=effective_ratio,
                        risk_reason=risk_reason,
                        risk_state=risk_state,
                        dd_state=dd_state,
                        order_idx=risk_order_idx,
                        cash_before=float(shadow_cash),
                        shares_before=current_qty,
                    )
                    if risk_row is None:
                        continue
                    risk_rows.append(risk_row)
                    risk_order_idx += 1
                    shadow_qty[code] = current_qty + buy_qty
                    shadow_cash += float(risk_row["cash_delta"])

    if not risk_rows:
        return pd.DataFrame()
    return pd.DataFrame(risk_rows)


__all__ = ["build_slot_broker_orders_and_fills", "build_slot_broker_risk_fills", "build_slot_broker_risk_orders"]
