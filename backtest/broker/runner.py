"""
Broker portfolio run loop.
"""
from __future__ import annotations

from collections import defaultdict
import logging
from typing import Any, Dict

import numpy as np
import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DEFAULT_LOT_SIZE,
)
from core.exceptions import DataValidationError
from core.invariants import ensure_trade_date_normalized
from core.logging import get_run_logger, log_warn
from core.output_utils import is_fast_pipeline
from core.caching.price_data_cache import PriceDataCache

from ..constraints import is_limit_locked, is_no_trade_day, max_trade_qty
from ..costs import apply_slippage, cost_from_config, get_tc, is_cost_enabled
from ..force_close import resolve_force_close_mode
from ..portfolio_signals import prepare_portfolio_signals
from ..broker.engine import _max_affordable_buy_qty
from ..risk_control import _resolve_effective_position_ratio, apply_risk_fsm
from .engine import BrokerConfig, SimpleBroker
from .plan import TradePlan, build_trade_plan, load_price_df
from .portfolio_allocator import allocate_weights
from .result import BrokerPortfolioResult
from trading.lot_rules import normalize_buy_qty, normalize_sell_qty

logger = logging.getLogger(__name__)


def _daily_return_from_net_value(net_value: pd.Series) -> pd.Series:
    nv = pd.to_numeric(net_value, errors="coerce")
    daily_return = nv.pct_change().replace([np.inf, -np.inf], np.nan)
    if len(daily_return) > 0:
        first_value = float(nv.iloc[0]) if pd.notna(nv.iloc[0]) else np.nan
        daily_return.iloc[0] = first_value - 1.0 if np.isfinite(first_value) else 0.0
    return daily_return.fillna(0.0)


def _require_fraction(value: object, *, name: str) -> float:
    try:
        pct = float(value)
    except Exception as exc:
        raise DataValidationError(f"{name} 非法，必须是 (0, 1] 区间内的数值。") from exc
    if not (0.0 < pct <= 1.0):
        raise DataValidationError(f"{name}={pct} 非法，必须在 (0, 1] 区间内。")
    return pct


def _build_price_meta(df_price: pd.DataFrame) -> dict[str, Any]:
    df_price = ensure_trade_date_normalized(df_price, col=COL_TRADE_DATE)
    dates = df_price[COL_TRADE_DATE].to_numpy(dtype="datetime64[ns]")
    meta: dict[str, Any] = {
        "dates": dates,
        "open": pd.to_numeric(df_price["open"], errors="coerce").to_numpy(dtype="float64", copy=False),
        "high": pd.to_numeric(df_price["high"], errors="coerce").to_numpy(dtype="float64", copy=False),
        "low": pd.to_numeric(df_price["low"], errors="coerce").to_numpy(dtype="float64", copy=False),
        "close": pd.to_numeric(df_price["close"], errors="coerce").to_numpy(dtype="float64", copy=False),
        "volume": None,
        "stock_name": None,
    }
    if "volume" in df_price.columns:
        meta["volume"] = pd.to_numeric(df_price["volume"], errors="coerce").to_numpy(dtype="float64", copy=False)
    if "stock_name" in df_price.columns:
        meta["stock_name"] = df_price["stock_name"].astype(str).to_numpy(copy=False)
    return meta


def _find_date_idx(meta: dict[str, Any], date_np: np.datetime64) -> int:
    dates = meta["dates"]
    idx = int(np.searchsorted(dates, date_np, side="left"))
    if idx >= len(dates) or dates[idx] != date_np:
        return -1
    return idx


def _safe_value(arr: np.ndarray | None, idx: int) -> float | None:
    if arr is None or idx < 0 or idx >= len(arr):
        return None
    val = arr[idx]
    try:
        f = float(val)
    except Exception:
        return None
    if not np.isfinite(f):
        return None
    return f


def _get_exec_price(meta: dict[str, Any], idx: int, price_type: str) -> float | None:
    field = "open" if str(price_type).strip().lower() == "open" else "close"
    return _safe_value(meta.get(field), idx)


def _get_prev_close(meta: dict[str, Any], idx: int) -> float | None:
    if idx <= 0:
        return None
    return _safe_value(meta.get("close"), idx - 1)


def _get_price_row(meta: dict[str, Any], idx: int) -> dict[str, Any] | None:
    if idx < 0:
        return None
    return {
        "open": _safe_value(meta.get("open"), idx),
        "high": _safe_value(meta.get("high"), idx),
        "low": _safe_value(meta.get("low"), idx),
        "close": _safe_value(meta.get("close"), idx),
        "volume": _safe_value(meta.get("volume"), idx),
        "stock_name": (str(meta["stock_name"][idx]).strip() if meta.get("stock_name") is not None and 0 <= idx < len(meta["stock_name"]) else None),
    }


def _build_price_map_for_codes(
    price_meta: dict[str, dict[str, Any]],
    *,
    codes: list[str] | tuple[str, ...],
    date_np: np.datetime64,
    field: str,
) -> dict[str, float]:
    out_map: dict[str, float] = {}
    for code in codes:
        meta = price_meta.get(code)
        if meta is None:
            continue
        idx = _find_date_idx(meta, date_np)
        if idx < 0:
            continue
        val = _safe_value(meta.get(field), idx)
        if val is not None:
            out_map[code] = val
    return out_map


def _assert_sorted_with_direction(
    df: pd.DataFrame,
    *,
    sort_cols: list[str],
    sort_asc: list[bool],
    name: str,
) -> None:
    if len(sort_cols) != len(sort_asc):
        raise DataValidationError(f"{name} sort_cols/sort_asc 长度不一致: {len(sort_cols)} vs {len(sort_asc)}")
    if df.empty:
        return
    expected_index = df.sort_values(sort_cols, ascending=sort_asc, kind="mergesort").index.to_numpy()
    if not np.array_equal(expected_index, df.index.to_numpy()):
        sample = df.loc[:, sort_cols].head(5).to_dict(orient="records")
        raise AssertionError(f"{name} 未按 {list(zip(sort_cols, sort_asc))} 排序，sample={sample}")


def _snapshot_positions(
    broker: SimpleBroker,
    *,
    close_map: dict[str, float],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for code, pos in sorted(broker.positions.items(), key=lambda item: str(item[0]).casefold()):
        qty = int(getattr(pos, "qty", 0) or 0)
        if qty <= 0:
            continue
        price = close_map.get(code)
        if price is None:
            price = getattr(pos, "last_price", None)
        if price is None:
            continue
        rows.append(
            {
                "stock_code": str(code),
                "qty": qty,
                "close": float(price),
            }
        )
    return rows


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


def _build_risk_fill_row(
    *,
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
) -> dict[str, Any] | None:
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
    return {
        "order_id": f"risk_{order_idx}",
        "trade_date": trade_date,
        "stock_code": stock_code,
        "side": side,
        "qty": int(qty),
        "price": exec_price,
        "commission": float(breakdown.commission),
        "stamp_tax": float(breakdown.stamp_tax),
        "slippage_cost": float(slippage_cost),
        "total_cost": total_cost,
        "cash_delta": float(cash_delta),
        "note": note,
        "source": "risk",
        "before_ratio": float(before_ratio),
        "after_ratio": float(after_ratio),
        "risk_reason": str(risk_reason or ""),
        "risk_state": str(risk_state or ""),
        "dd_state": str(dd_state or ""),
    }


def _build_synthetic_risk_fills_df(
    *,
    df_out: pd.DataFrame,
    fills_df: pd.DataFrame,
    daily_position_snapshots: list[dict[str, Any]],
    initial_cash: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg,
) -> pd.DataFrame:
    if not daily_position_snapshots:
        return pd.DataFrame()
    if "effective_position_ratio" not in df_out.columns:
        return pd.DataFrame()

    norm = fills_df.copy() if isinstance(fills_df, pd.DataFrame) else pd.DataFrame()
    if not norm.empty:
        norm["trade_date"] = pd.to_datetime(norm["trade_date"], errors="coerce").dt.normalize()
        norm["stock_code"] = norm["stock_code"].astype(str).str.strip()
        norm["side"] = norm["side"].astype(str).str.strip().str.lower()
        norm["qty"] = pd.to_numeric(norm["qty"], errors="coerce").fillna(0).astype(int)
        norm["cash_delta"] = pd.to_numeric(norm.get("cash_delta"), errors="coerce")
        norm["_seq"] = pd.Series(range(len(norm)), index=norm.index, dtype="int64")
        order_num = norm["order_id"].astype(str).str.extract(r"(\d+)$", expand=False) if "order_id" in norm.columns else pd.Series(index=norm.index, dtype="object")
        norm["_order_num"] = pd.to_numeric(order_num, errors="coerce")
        if "source" in norm.columns:
            norm = norm.loc[~norm["source"].astype(str).str.strip().str.lower().eq("risk")].copy()
        norm = norm.sort_values(["trade_date", "_order_num", "_seq"], kind="mergesort").reset_index(drop=True)

    fills_by_date: dict[pd.Timestamp, list[dict[str, Any]]] = defaultdict(list)
    for _, row in norm.iterrows():
        trade_date = row.get("trade_date")
        if pd.isna(trade_date):
            continue
        fills_by_date[pd.Timestamp(trade_date).normalize()].append(row.to_dict())

    snapshot_by_date: dict[pd.Timestamp, dict[str, dict[str, Any]]] = {}
    for snapshot in daily_position_snapshots:
        trade_date = pd.to_datetime(snapshot.get("trade_date"), errors="coerce")
        if pd.isna(trade_date):
            continue
        positions: dict[str, dict[str, Any]] = {}
        for item in snapshot.get("positions", []) or []:
            code = str(item.get("stock_code", "")).strip()
            qty = int(item.get("qty", 0) or 0)
            price = item.get("close")
            if not code or qty <= 0 or price is None:
                continue
            positions[code] = {"qty": qty, "close": float(price)}
        snapshot_by_date[pd.Timestamp(trade_date).normalize()] = positions

    shadow_qty: dict[str, int] = {}
    shadow_cash = float(initial_cash)
    risk_rows: list[dict[str, Any]] = []
    risk_order_idx = 1
    work = df_out.copy()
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
            f"风控调仓 组合仓位 {raw_util:.4f} -> {effective_ratio:.4f}"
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
            part for part in (
                f"净值风控 {risk_state}" if risk_state else "",
                f"回撤风控 {dd_state}" if dd_state else "",
            ) if part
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
                    exec_price = float(apply_slippage(price, "buy", float(getattr(get_tc(cost_cfg), "slippage_bps", 0.0) or 0.0) if is_cost_enabled(cost_cfg) else 0.0))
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
                    )
                    if probe is None or float(probe["cash_delta"]) * -1 > float(shadow_cash) + 1e-9:
                        buy_qty = 0
                if buy_qty <= 0:
                    continue
                risk_row = _build_risk_fill_row(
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


def run_broker_portfolio(
    signal_df: pd.DataFrame,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp],
    *,
    candidate_df: pd.DataFrame | None = None,
    price_frames: dict[str, pd.DataFrame] | None = None,
    logger=None,
    run_id: str | None = None,
    log_dir=None,
    ctx=None,
    cfg=None,
    spec=None,
    execution_policy=None,
    risk_cfg=None,
) -> BrokerPortfolioResult:
    cfg = cfg or getattr(ctx, "cfg", None)
    spec = spec or getattr(ctx, "spec", None)
    execution_policy = execution_policy or getattr(ctx, "execution_policy", None)
    risk_cfg = risk_cfg or getattr(ctx, "risk_cfg", None)
    if cfg is None or spec is None or execution_policy is None:
        raise DataValidationError(
            "run_broker_portfolio 需要显式传入 cfg/spec/execution_policy（或提供包含这些字段的 ctx）。"
    )
    fast_pipeline = is_fast_pipeline(cfg)
    if logger is None and run_id and log_dir:
        logger = get_run_logger(run_id, log_dir)
    if signal_df is None or signal_df.empty:
        raise DataValidationError("signal_df 为空，无法执行 broker 回测。")
    if trade_days is None or len(trade_days) == 0:
        raise DataValidationError("trade_days 为空，无法执行 broker 回测。")

    buy_timing = str(
        getattr(execution_policy, "buy_timing", getattr(cfg.run, "exec_buy_timing", ""))
    ).strip().lower()
    prepared_signals = prepare_portfolio_signals(
        signal_df,
        trade_days,
        spec=spec,
        cfg=cfg,
        candidate_df=candidate_df,
        fast_pipeline=fast_pipeline,
        buy_timing=buy_timing,
    )
    signal_df = prepared_signals.signal_df
    sort_cols = prepared_signals.sort_cols
    sort_asc = prepared_signals.sort_asc
    trade_days_idx = prepared_signals.trade_days_idx
    trade_days = trade_days_idx.to_list()
    last_trade_date = trade_days[-1]
    if logger:
        logger.info(
            "broker signals loaded rows=%d trade_days=%d",
            len(signal_df),
            len(trade_days),
        )
    if prepared_signals.end_day_filtered_topn:
        log_warn(
            "broker 窗口末日信号无法 next_open 执行："
            f"已过滤 {prepared_signals.end_day_filtered_topn} 条 trade_date={last_trade_date.strftime('%Y-%m-%d')}。",
            logger,
        )
        if logger:
            logger.info(
                "broker_end_day_filtered trade_date=%s dropped=%d",
                last_trade_date.strftime("%Y-%m-%d"),
                prepared_signals.end_day_filtered_topn,
            )
    if prepared_signals.end_day_filtered_candidate:
        log_warn(
            "broker 窗口末日候补信号无法 next_open 执行："
            f"已过滤 {prepared_signals.end_day_filtered_candidate} 条 trade_date={last_trade_date.strftime('%Y-%m-%d')}。",
            logger,
        )
    _assert_sorted_with_direction(signal_df, sort_cols=sort_cols, sort_asc=sort_asc, name="broker signal_df")

    rank_map: dict[tuple[str, pd.Timestamp], int] = {}
    for idx, row in enumerate(signal_df.itertuples(index=False), start=0):
        code = str(getattr(row, "stock_code")).strip()
        trade_date = pd.Timestamp(getattr(row, "trade_date")).normalize()
        rank_map[(code, trade_date)] = idx
    signals_by_date: dict[pd.Timestamp, pd.DataFrame] = {
        pd.Timestamp(date).normalize(): group.reset_index(drop=True)
        for date, group in signal_df.groupby(COL_TRADE_DATE, sort=False)
    }

    # Pre-convert to numpy datetime64 for fast comparisons in the loop
    trade_days_np = np.array(trade_days, dtype="datetime64[ns]")
    allow_missing_stock_data = bool(getattr(cfg.run, "allow_missing_stock_data", False))
    price_cache_obj = PriceDataCache(
        cfg=cfg,
        runtime_cache=getattr(ctx, "runtime_cache", None),
        frames=price_frames,
        use_runtime_cache=True,
        allow_missing=allow_missing_stock_data,
    )

    plans = build_trade_plan(
        signal_df,
        trade_days=trade_days,
        price_frames=price_frames,
        price_cache=price_cache_obj,
        rank_map=rank_map,
        execution_policy=execution_policy,
        cfg=cfg,
    )
    if not plans:
        log_warn("broker 模式下无可执行交易计划，返回空仓净值曲线。", logger)
        df_out = pd.DataFrame(
            {
                COL_TRADE_DATE: trade_days,
                "equity": [float(cfg.portfolio.initial_capital)] * len(trade_days),
                "cash": [float(cfg.portfolio.initial_capital)] * len(trade_days),
                "position_value": [0.0] * len(trade_days),
                "utilization_rate": [0.0] * len(trade_days),
                "net_value": [1.0] * len(trade_days),
                "daily_return": [0.0] * len(trade_days),
                "sum_net_value": [1.0] * len(trade_days),
            }
        )
        return BrokerPortfolioResult(
            merged_df=df_out,
            orders_df=pd.DataFrame(),
            fills_df=pd.DataFrame(),
        )

    sell_timing = str(getattr(execution_policy, "sell_timing", "")).strip().lower()
    allow_intraday = bool(getattr(execution_policy, "allow_intraday", False))
    if sell_timing != "signal_close":
        allow_intraday = False

    entries_by_date: dict[pd.Timestamp, list[TradePlan]] = defaultdict(list)
    exits_by_date: dict[pd.Timestamp, list[TradePlan]] = defaultdict(list)
    intraday_exits_by_date: dict[pd.Timestamp, list[TradePlan]] = defaultdict(list)
    for plan in plans:
        entries_by_date[plan.entry_date].append(plan)
        if plan.exit_date is None:
            continue
        if allow_intraday and plan.exit_date == plan.entry_date:
            intraday_exits_by_date[plan.exit_date].append(plan)
        else:
            exits_by_date[plan.exit_date].append(plan)

    lot_size = int(cfg.portfolio.lot_size or DEFAULT_LOT_SIZE)
    broker = SimpleBroker(
        cfg=BrokerConfig(
            initial_cash=float(cfg.portfolio.initial_capital),
            lot_size=lot_size,
            allow_partial_fill=bool(cfg.portfolio.allow_partial_fill),
            cash_buffer_pct=float(cfg.portfolio.cash_buffer_pct),
        ),
        cost_cfg=cfg.transaction_cost,
    )

    score_col = None
    if spec.sort_spec:
        score_col = spec.sort_spec[0][0]

    price_meta: dict[str, dict[str, Any]] = {}
    codes = sorted({str(plan.stock_code).strip() for plan in plans}, key=str.casefold)
    for code in codes:
        df_price = load_price_df(code, cfg=cfg, price_frames=price_frames, price_cache=price_cache_obj)
        price_meta[code] = _build_price_meta(df_price)

    constraints = cfg.trade_constraints
    force_close_mode = resolve_force_close_mode(cfg, default="force")
    pending_exits: dict[str, str] = {}
    budget_price_field = "open" if buy_timing == "next_open" else "close"
    max_gross_exposure = _require_fraction(
        getattr(cfg.portfolio, "max_gross_exposure", 1.0),
        name="portfolio.max_gross_exposure",
    )
    max_single_position_pct = _require_fraction(
        getattr(cfg.portfolio, "max_single_position_pct", 1.0),
        name="portfolio.max_single_position_pct",
    )

    daily_rows = []
    daily_position_snapshots: list[dict[str, Any]] = []
    max_positions_cfg = int(cfg.portfolio.max_positions) if cfg.portfolio.max_positions is not None else 0
    if max_positions_cfg <= 0:
        max_positions_cfg = int(spec.portfolio_num_j) * int(spec.portfolio_num_i)
    if max_positions_cfg <= 0:
        max_positions_cfg = 0

    def _try_exit(*, code: str, price_type: str, date: pd.Timestamp, date_np: np.datetime64) -> None:
        if broker.position_qty(code) <= 0:
            return
        meta = price_meta.get(code)
        if meta is None:
            pending_exits[code] = "open"
            return
        idx = _find_date_idx(meta, date_np)
        row = _get_price_row(meta, idx)
        if row is None:
            pending_exits[code] = "open"
            return
        price = _get_exec_price(meta, idx, price_type)
        if price is None:
            pending_exits[code] = "open"
            return
        prev_close = _get_prev_close(meta, idx)
        if constraints.enable_no_trade_day and is_no_trade_day(
            open_price=row.get("open"),
            high_price=row.get("high"),
            low_price=row.get("low"),
            close_price=row.get("close"),
            volume=row.get("volume") if "volume" in row else None,
        ):
            pending_exits[code] = "open"
            return
        if constraints.enable_limit and is_limit_locked(
            open_price=row.get("open"),
            high_price=row.get("high"),
            low_price=row.get("low"),
            close_price=row.get("close"),
            prev_close=prev_close,
            limit_up_pct=constraints.limit_up_pct,
            limit_down_pct=constraints.limit_down_pct,
            side="sell",
            stock_code=code,
            stock_name=row.get("stock_name"),
        ):
            pending_exits[code] = "open"
            return
        qty = broker.position_qty(code)
        if constraints.enable_volume_limit and row.get("volume") is not None:
            max_qty = max_trade_qty(
                volume=row.get("volume"),
                participation_rate=constraints.max_participation_rate,
                lot_size=lot_size,
                stock_code=code,
                side="sell",
                position_qty=qty,
            )
            if max_qty > 0:
                qty = min(qty, max_qty)
            else:
                qty = 0
        if qty <= 0:
            pending_exits[code] = "open"
            return
        broker.sell(
            trade_date=str(date.date()),
            stock_code=code,
            price=price,
            qty=qty,
        )
        if broker.position_qty(code) > 0:
            pending_exits[code] = "open"

    for day_idx, date in enumerate(trade_days):
        date_np = trade_days_np[day_idx]

        held_codes_before = tuple(broker.positions.keys())
        close_map_before = _build_price_map_for_codes(
            price_meta,
            codes=held_codes_before,
            date_np=date_np,
            field="close",
        )
        equity_before = broker.mark_to_market(close_map_before, trade_date=str(date.date()), log_missing=True)
        invested_value = equity_before - broker.cash

        # process exits first
        exit_plans = exits_by_date.get(date, [])
        if pending_exits:
            for code, ptype in pending_exits.items():
                exit_plans.append(
                    TradePlan(
                        stock_code=code,
                        signal_date=date,
                        entry_date=date,
                        exit_date=date,
                        entry_price_type="open",
                        exit_price_type=ptype,
                    )
                )
            pending_exits = {}
        if exit_plans:
            exit_map: dict[str, str] = {}
            for plan in exit_plans:
                if plan.stock_code in exit_map:
                    continue
                exit_map[plan.stock_code] = plan.exit_price_type
            for code, price_type in exit_map.items():
                _try_exit(code=code, price_type=price_type, date=date, date_np=date_np)

        # recompute equity after exits for same-day re-entry budget (next_open)
        held_codes_after = tuple(broker.positions.keys())
        close_map_for_budget = _build_price_map_for_codes(
            price_meta,
            codes=held_codes_after,
            date_np=date_np,
            field=budget_price_field,
        )
        equity_for_budget = broker.mark_to_market(close_map_for_budget, trade_date=str(date.date()), log_missing=True)
        invested_value = equity_for_budget - broker.cash

        # process entries
        entries = entries_by_date.get(date, [])
        if entries:
            signal_rows = []
            for plan in entries:
                row = {COL_STOCK_CODE: plan.stock_code}
                sig_df = signals_by_date.get(plan.signal_date)
                if sig_df is not None and (not sig_df.empty):
                    match = sig_df.loc[
                        sig_df[COL_STOCK_CODE].astype(str) == str(plan.stock_code),
                        :
                    ]
                    if not match.empty:
                        if score_col and score_col in match.columns:
                            row[score_col] = match.iloc[0][score_col]
                signal_rows.append(row)

            signals_today = pd.DataFrame(signal_rows)
            if score_col and score_col in signals_today.columns:
                if pd.to_numeric(signals_today[score_col], errors="coerce").isna().any():
                    signals_today = signals_today.drop(columns=[score_col])

            max_positions = int(max_positions_cfg or 0)
            positions_left = max_positions - len(broker.positions) if max_positions > 0 else None
            if positions_left is not None and positions_left <= 0:
                entries = []

            target_total = equity_for_budget * max_gross_exposure
            remaining_target = max(target_total - invested_value, 0.0)
            available_cash = broker.cash * (1 - float(cfg.portfolio.cash_buffer_pct))
            if available_cash < 0:
                available_cash = 0.0
            remaining_buy_budget = min(available_cash, remaining_target)

            for entry_idx, plan in enumerate(entries):
                positions_left = max_positions - len(broker.positions) if max_positions > 0 else None
                if positions_left is not None and positions_left <= 0:
                    break
                if remaining_buy_budget <= 0:
                    break

                # Recompute from the remaining ranked candidates so a blocked buy
                # can hand the open slot to the next candidate on the same day.
                remaining_signals = signals_today.iloc[entry_idx:].reset_index(drop=True)
                slots_for_weights = positions_left if positions_left is not None else len(remaining_signals)
                weights = allocate_weights(
                    remaining_signals,
                    method=cfg.portfolio.position_size_method,
                    score_col=score_col,
                    max_positions=slots_for_weights if slots_for_weights > 0 else 0,
                )
                current_weight = float(weights[0][1]) if weights else 0.0
                if current_weight <= 0:
                    continue

                meta = price_meta.get(plan.stock_code)
                if meta is None:
                    continue
                idx = _find_date_idx(meta, date_np)
                row = _get_price_row(meta, idx)
                if row is None:
                    continue
                price = _get_exec_price(meta, idx, plan.entry_price_type)
                if price is None:
                    continue
                prev_close = _get_prev_close(meta, idx)
                if constraints.enable_no_trade_day and is_no_trade_day(
                    open_price=row.get("open"),
                    high_price=row.get("high"),
                    low_price=row.get("low"),
                    close_price=row.get("close"),
                    volume=row.get("volume") if "volume" in row else None,
                ):
                    continue
                if constraints.enable_limit and is_limit_locked(
                    open_price=row.get("open"),
                    high_price=row.get("high"),
                    low_price=row.get("low"),
                    close_price=row.get("close"),
                    prev_close=prev_close,
                    limit_up_pct=constraints.limit_up_pct,
                    limit_down_pct=constraints.limit_down_pct,
                    side="buy",
                    stock_code=plan.stock_code,
                    stock_name=row.get("stock_name"),
                ):
                    continue

                budget = remaining_buy_budget * current_weight
                existing_value = 0.0
                pos = broker.positions.get(plan.stock_code)
                if pos is not None:
                    ref_price = close_map_for_budget.get(plan.stock_code, price)
                    existing_value = float(pos.qty) * float(ref_price)
                max_allowed = equity_for_budget * max_single_position_pct
                remaining_allow = max(max_allowed - existing_value, 0.0)
                budget = min(budget, remaining_allow)
                if budget <= 0:
                    continue
                qty = normalize_buy_qty(plan.stock_code, int(budget // price), lot_size=lot_size)
                if constraints.enable_volume_limit and row.get("volume") is not None:
                    max_qty = max_trade_qty(
                        volume=row.get("volume"),
                        participation_rate=constraints.max_participation_rate,
                        lot_size=lot_size,
                        stock_code=plan.stock_code,
                        side="buy",
                    )
                    if max_qty > 0:
                        qty = min(qty, max_qty)
                    else:
                        qty = 0
                if qty <= 0:
                    continue
                cash_before = float(broker.cash)
                fill = broker.buy(
                    trade_date=str(date.date()),
                    stock_code=plan.stock_code,
                    price=price,
                    qty=qty,
                )
                if fill is not None:
                    spent = max(cash_before - float(broker.cash), 0.0)
                    remaining_buy_budget = max(remaining_buy_budget - spent, 0.0)

        if allow_intraday:
            intraday_plans = intraday_exits_by_date.get(date, [])
            if intraday_plans:
                exit_map: dict[str, str] = {}
                for plan in intraday_plans:
                    if plan.stock_code in exit_map:
                        continue
                    exit_map[plan.stock_code] = plan.exit_price_type
                for code, price_type in exit_map.items():
                    _try_exit(code=code, price_type=price_type, date=date, date_np=date_np)

        if date == last_trade_date and broker.positions and force_close_mode == "tradable_only":
            for code in tuple(broker.positions.keys()):
                _try_exit(code=code, price_type="close", date=date, date_np=date_np)

        if date == last_trade_date and broker.positions and force_close_mode == "force":
            final_close_map = _build_price_map_for_codes(
                price_meta,
                codes=tuple(broker.positions.keys()),
                date_np=date_np,
                field="close",
            )
            for code, pos in list(broker.positions.items()):
                if code not in final_close_map and pos.last_price is not None:
                    final_close_map[code] = pos.last_price
                    if logger:
                        logger.warning(
                            "force_close_missing_price code=%s date=%s fallback=last_price",
                            code,
                            str(date.date()),
                        )
                elif code not in final_close_map:
                    if logger:
                        logger.warning(
                            "force_close_missing_price code=%s date=%s fallback=none",
                            code,
                            str(date.date()),
                        )
            broker.close_all(
                trade_date=str(date.date()),
                price_map=final_close_map,
                note="forced_window_close",
            )

        # recompute equity after trades using close
        held_codes_after = tuple(broker.positions.keys())
        close_map_after = _build_price_map_for_codes(
            price_meta,
            codes=held_codes_after,
            date_np=date_np,
            field="close",
        )
        equity = broker.mark_to_market(close_map_after, trade_date=str(date.date()), log_missing=True)
        position_value = equity - broker.cash
        utilization = position_value / equity if equity else 0.0

        daily_rows.append(
            {
                COL_TRADE_DATE: date,
                "equity": equity,
                "cash": broker.cash,
                "position_value": position_value,
                "utilization_rate": utilization,
            }
        )
        daily_position_snapshots.append(
            {
                "trade_date": str(date.date()),
                "positions": _snapshot_positions(broker, close_map=close_map_after),
            }
        )

    df_out = pd.DataFrame(daily_rows)
    df_out = ensure_trade_date_normalized(df_out, col=COL_TRADE_DATE)
    df_out = df_out.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    df_out["net_value"] = df_out["equity"] / float(cfg.portfolio.initial_capital)
    df_out["daily_return"] = _daily_return_from_net_value(df_out["net_value"])
    df_out["sum_net_value"] = df_out["net_value"]
    orders_df = pd.DataFrame([o.__dict__ for o in broker.orders]) if broker.orders else pd.DataFrame()
    fills_df = pd.DataFrame([f.__dict__ for f in broker.fills]) if broker.fills else pd.DataFrame()
    if not fills_df.empty and "source" not in fills_df.columns:
        fills_df["source"] = "strategy"
    if risk_cfg is not None and bool(getattr(risk_cfg, "enabled", False)):
        pos_arr = (
            pd.to_numeric(df_out["position_value"], errors="coerce")
            .fillna(0.0)
            .to_numpy(dtype="float64", copy=False)
            > 1e-12
        ).astype(int)
        buy_exec = np.zeros(len(df_out), dtype=bool)
        sell_exec = np.zeros(len(df_out), dtype=bool)
        if not fills_df.empty and {"trade_date", "side"}.issubset(fills_df.columns):
            fill_dates = pd.to_datetime(fills_df["trade_date"], errors="coerce").dt.normalize()
            fill_side = fills_df["side"].astype(str).str.strip().str.lower()
            trade_dates = df_out[COL_TRADE_DATE]
            buy_dates = set(fill_dates.loc[fill_side.eq("buy")].dropna().tolist())
            sell_dates = set(fill_dates.loc[fill_side.eq("sell")].dropna().tolist())
            prev_pos_arr = np.roll(pos_arr, 1)
            if len(prev_pos_arr) > 0:
                prev_pos_arr[0] = 0
            end_flat_arr = pos_arr == 0
            if buy_dates:
                buy_exec = trade_dates.isin(buy_dates).to_numpy(dtype=bool) & (prev_pos_arr == 0)
            if sell_dates:
                # Risk FSM only treats sell_exec as a full end-of-day exit.
                # Partial减仓/换仓日仍可能保留组合持仓，不应被降维成全部清仓。
                sell_exec = trade_dates.isin(sell_dates).to_numpy(dtype=bool) & end_flat_arr
        daily_returns = pd.to_numeric(df_out["daily_return"], errors="coerce").fillna(0.0).to_numpy(dtype="float64", copy=False)
        risk_cols = apply_risk_fsm(
            daily_returns,
            buy_exec,
            sell_exec,
            pos_arr,
            enable_nv=bool(getattr(risk_cfg, "enable_nv", False)),
            enable_dd=bool(getattr(risk_cfg, "enable_dd", False)),
            warn_dd=float(getattr(risk_cfg, "warn_dd", -0.10)),
            danger_dd=float(getattr(risk_cfg, "danger_dd", -0.20)),
            lock_dd=float(getattr(risk_cfg, "lock_dd", -0.30)),
            nv_warn=float(getattr(risk_cfg, "nv_warn", 0.9)),
            nv_danger=float(getattr(risk_cfg, "nv_danger", 0.8)),
            nv_clear=float(getattr(risk_cfg, "nv_clear", 0.5)),
            nv_ratios=tuple(float(x) for x in tuple(getattr(risk_cfg, "nv_ratios", (1.0, 0.8, 0.5, 0.3)))),
            dd_ratios=tuple(float(x) for x in tuple(getattr(risk_cfg, "dd_ratios", (1.0, 0.8, 0.5, 0.3)))),
        )
        for key, val in risk_cols.items():
            df_out[key] = val
        if "net_value_raw" not in df_out.columns:
            df_out["net_value_raw"] = df_out["net_value"]
        if "equity_raw" not in df_out.columns:
            df_out["equity_raw"] = df_out["equity"]
        if "cash_raw" not in df_out.columns:
            df_out["cash_raw"] = df_out["cash"]
        if "position_value_raw" not in df_out.columns:
            df_out["position_value_raw"] = df_out["position_value"]
        if "utilization_rate_raw" not in df_out.columns:
            df_out["utilization_rate_raw"] = pd.to_numeric(df_out["utilization_rate"], errors="coerce").fillna(0.0)
        effective_ratio = _resolve_effective_position_ratio(
            raw_ratio=df_out["utilization_rate_raw"],
            final_ratio=df_out["final_position_ratio"],
        )
        risk_equity = (
            pd.to_numeric(df_out["equity_final"], errors="coerce").fillna(0.0)
            * float(cfg.portfolio.initial_capital)
        )
        df_out["effective_position_ratio"] = effective_ratio
        df_out["equity"] = risk_equity
        df_out["net_value"] = df_out["equity_final"]
        df_out["sum_net_value"] = df_out["net_value"]
        df_out["daily_return"] = _daily_return_from_net_value(df_out["net_value"])
        df_out["position_value"] = risk_equity * effective_ratio
        df_out["cash"] = risk_equity - df_out["position_value"]
        df_out["utilization_rate"] = effective_ratio
        risk_fills_df = _build_synthetic_risk_fills_df(
            df_out=df_out,
            fills_df=fills_df,
            daily_position_snapshots=daily_position_snapshots,
            initial_cash=float(cfg.portfolio.initial_capital),
            lot_size=lot_size,
            allow_partial_fill=bool(cfg.portfolio.allow_partial_fill),
            cost_cfg=cfg.transaction_cost,
        )
        if not isinstance(fills_df, pd.DataFrame):
            fills_df = pd.DataFrame()
        fills_df.attrs["risk_fills_df"] = risk_fills_df
    elif isinstance(fills_df, pd.DataFrame):
        fills_df.attrs["risk_fills_df"] = pd.DataFrame()

    df_out.attrs["daily_position_snapshots"] = list(daily_position_snapshots)

    return BrokerPortfolioResult(
        merged_df=df_out,
        orders_df=orders_df,
        fills_df=fills_df,
    )


__all__ = ["run_broker_portfolio"]
