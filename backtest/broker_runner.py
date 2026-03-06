"""
Broker portfolio run loop.
"""
from __future__ import annotations

from collections import defaultdict
import logging
from typing import Any, Dict

import numpy as np
import pandas as pd

from config import get_config
from core import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DEFAULT_LOT_SIZE,
    MemoryStore,
    ensure_trade_date_normalized,
    get_run_logger,
    get_strategy_spec,
)
from core.exceptions import DataValidationError
from core.global_store import require_store
from core.logging_utils import log_warn
from core.normalizers import dedup_by_date_code
from core.pipeline_io import is_fast_pipeline

from .broker import BrokerConfig, SimpleBroker
from .broker_plan import TradePlan, build_trade_plan, load_price_df
from .constraints import is_limit_locked, is_no_trade_day, max_trade_qty
from .portfolio_allocator import allocate_weights
from .signal_candidates import load_candidate_signals

logger = logging.getLogger(__name__)


def _build_price_meta(df_price: pd.DataFrame) -> dict[str, Any]:
    dates = pd.to_datetime(df_price[COL_TRADE_DATE], errors="raise").dt.normalize().to_numpy(dtype="datetime64[ns]")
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


def _build_close_map_for_codes(
    price_meta: dict[str, dict[str, Any]],
    *,
    codes: list[str] | tuple[str, ...],
    date_np: np.datetime64,
) -> dict[str, float]:
    close_map: dict[str, float] = {}
    for code in codes:
        meta = price_meta.get(code)
        if meta is None:
            continue
        idx = _find_date_idx(meta, date_np)
        if idx < 0:
            continue
        close_val = _safe_value(meta.get("close"), idx)
        if close_val is not None:
            close_map[code] = close_val
    return close_map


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


def run_broker_portfolio(
    signal_df: pd.DataFrame,
    trade_days: list[pd.Timestamp],
    *,
    store: MemoryStore,
    logger=None,
    run_id: str | None = None,
    log_dir=None,
) -> pd.DataFrame:
    cfg = get_config()
    fast_pipeline = is_fast_pipeline(cfg)
    store = require_store(store, name="run_broker_portfolio")
    spec = get_strategy_spec()
    if logger is None and run_id and log_dir:
        logger = get_run_logger(run_id, log_dir)
    if signal_df is None or signal_df.empty:
        raise DataValidationError("signal_df 为空，无法执行 broker 回测。")
    if not trade_days:
        raise DataValidationError("trade_days 为空，无法执行 broker 回测。")

    signal_df = ensure_trade_date_normalized(signal_df.copy(), col=COL_TRADE_DATE)

    sort_cols = [COL_TRADE_DATE]
    sort_asc = [True]
    for col, asc in spec.sort_spec:
        if not col or str(col).lower() == COL_TRADE_DATE:
            continue
        sort_cols.append(col)
        sort_asc.append(bool(asc))
    if COL_STOCK_CODE not in sort_cols:
        sort_cols.append(COL_STOCK_CODE)
        sort_asc.append(True)
    signal_df = signal_df.sort_values(sort_cols, ascending=sort_asc, kind="mergesort").reset_index(drop=True)
    if logger:
        logger.info(
            "broker signals loaded rows=%d trade_days=%d",
            len(signal_df),
            len(trade_days),
        )

    cand_df = load_candidate_signals(
        sort_cols=sort_cols,
        sort_asc=sort_asc,
        store=store,
        cfg=cfg,
        fast_pipeline=fast_pipeline,
        signal_dir=cfg.paths.signal_data,
    )
    if cand_df is not None and len(cand_df) > 0:
        signal_df = pd.concat([signal_df, cand_df], ignore_index=True)
        signal_df = dedup_by_date_code(
            signal_df,
            date_col=COL_TRADE_DATE,
            code_col=COL_STOCK_CODE,
            keep="first",
            sort_cols=sort_cols,
            sort_asc=sort_asc,
        )

    signal_df = signal_df.sort_values(sort_cols, ascending=sort_asc, kind="mergesort").reset_index(drop=True)
    dup_mask = signal_df.duplicated(subset=[COL_TRADE_DATE, COL_STOCK_CODE], keep=False)
    if dup_mask.any():
        dup_sample = signal_df.loc[dup_mask, [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
        raise AssertionError(f"broker signal_df 存在重复 trade_date+stock_code，sample={dup_sample}")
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

    trade_days = [pd.Timestamp(d).normalize() for d in trade_days if pd.notna(d)]
    trade_days = sorted(trade_days)
    last_trade_date = trade_days[-1]

    buy_timing = str(getattr(cfg.run, "exec_buy_timing", "")).strip().lower()
    end_day_filtered = 0
    if buy_timing == "next_open":
        last_mask = signal_df[COL_TRADE_DATE].eq(last_trade_date)
        end_day_filtered = int(last_mask.sum())
        if end_day_filtered:
            signal_df = signal_df.loc[~last_mask].reset_index(drop=True)
            log_warn(
                "broker 窗口末日信号无法 next_open 执行："
                f"已过滤 {end_day_filtered} 条 trade_date={last_trade_date.strftime('%Y-%m-%d')}。",
                logger,
            )
            if logger:
                logger.info(
                    "broker_end_day_filtered trade_date=%s dropped=%d",
                    last_trade_date.strftime("%Y-%m-%d"),
                    end_day_filtered,
                )

    # Pre-convert to numpy datetime64 for fast comparisons in the loop
    trade_days_np = np.array(trade_days, dtype="datetime64[ns]")

    plans = build_trade_plan(signal_df, trade_days=trade_days, store=store, rank_map=rank_map)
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
        if fast_pipeline:
            store.portfolio.merged_net_value_df = df_out.copy()
            store.portfolio.portfolio_orders_df = pd.DataFrame()
            store.portfolio.portfolio_fills_df = pd.DataFrame()
        else:
            out_dir = cfg.paths.net_value_unique_date
            out_dir.mkdir(parents=True, exist_ok=True)
            df_out.to_csv(out_dir / "merged_net_value_with_sum.csv", index=False)
            pd.DataFrame().to_csv(out_dir / "portfolio_orders.csv", index=False)
            pd.DataFrame().to_csv(out_dir / "portfolio_fills.csv", index=False)
        return df_out

    entries_by_date: dict[pd.Timestamp, list[TradePlan]] = defaultdict(list)
    exits_by_date: dict[pd.Timestamp, list[TradePlan]] = defaultdict(list)
    for plan in plans:
        entries_by_date[plan.entry_date].append(plan)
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
    codes = sorted(set(signal_df[COL_STOCK_CODE].astype(str).tolist()))
    for code in codes:
        df_price = load_price_df(code, store=store)
        price_meta[code] = _build_price_meta(df_price)

    constraints = cfg.trade_constraints
    pending_exits: dict[str, str] = {}

    daily_rows = []
    max_positions_cfg = int(cfg.portfolio.max_positions) if cfg.portfolio.max_positions is not None else 0
    if max_positions_cfg <= 0:
        max_positions_cfg = int(spec.portfolio_num_j) * int(spec.portfolio_num_i)
    if max_positions_cfg <= 0:
        max_positions_cfg = 0

    for day_idx, date in enumerate(trade_days):
        date_np = trade_days_np[day_idx]

        held_codes_before = tuple(broker.positions.keys())
        close_map_before = _build_close_map_for_codes(price_meta, codes=held_codes_before, date_np=date_np)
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
                if broker.position_qty(code) <= 0:
                    continue
                meta = price_meta.get(code)
                if meta is None:
                    pending_exits[code] = "open"
                    continue
                idx = _find_date_idx(meta, date_np)
                row = _get_price_row(meta, idx)
                if row is None:
                    pending_exits[code] = "open"
                    continue
                price = _get_exec_price(meta, idx, price_type)
                if price is None:
                    pending_exits[code] = "open"
                    continue
                prev_close = _get_prev_close(meta, idx)
                if constraints.enable_no_trade_day and is_no_trade_day(
                    open_price=row.get("open"),
                    high_price=row.get("high"),
                    low_price=row.get("low"),
                    close_price=row.get("close"),
                    volume=row.get("volume") if "volume" in row else None,
                ):
                    pending_exits[code] = "open"
                    continue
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
                    continue
                qty = broker.position_qty(code)
                if constraints.enable_volume_limit and row.get("volume") is not None:
                    max_qty = max_trade_qty(
                        volume=row.get("volume"),
                        participation_rate=constraints.max_participation_rate,
                        lot_size=lot_size,
                    )
                    if max_qty > 0:
                        qty = min(qty, max_qty)
                    else:
                        qty = 0
                if qty <= 0:
                    pending_exits[code] = "open"
                    continue
                broker.sell(
                    trade_date=str(date.date()),
                    stock_code=code,
                    price=price,
                    qty=qty,
                )
                if broker.position_qty(code) > 0:
                    pending_exits[code] = "open"

        # recompute equity after exits for same-day re-entry budget (next_open)
        held_codes_after = tuple(broker.positions.keys())
        close_map_for_budget = _build_close_map_for_codes(price_meta, codes=held_codes_after, date_np=date_np)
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
            elif positions_left is not None and positions_left < len(entries):
                entries = entries[:positions_left]

            weights = allocate_weights(
                signals_today,
                method=cfg.portfolio.position_size_method,
                score_col=score_col,
                max_positions=len(entries) if entries else 0,
            )
            weight_map = {code: w for code, w in weights}

            max_gross = float(cfg.portfolio.max_gross_exposure or 1.0)
            target_total = equity_for_budget * max_gross
            remaining_target = max(target_total - invested_value, 0.0)
            available_cash = broker.cash * (1 - float(cfg.portfolio.cash_buffer_pct))
            if available_cash < 0:
                available_cash = 0.0
            available_cash = min(available_cash, remaining_target)

            for plan in entries:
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

                weight = weight_map.get(plan.stock_code, 0.0)
                if weight <= 0:
                    continue
                budget = available_cash * weight
                max_single = float(cfg.portfolio.max_single_position_pct or 1.0)
                existing_value = 0.0
                pos = broker.positions.get(plan.stock_code)
                if pos is not None:
                    ref_price = close_map_for_budget.get(plan.stock_code, price)
                    existing_value = float(pos.qty) * float(ref_price)
                max_allowed = equity_for_budget * max_single
                remaining_allow = max(max_allowed - existing_value, 0.0)
                budget = min(budget, remaining_allow)
                if budget <= 0:
                    continue
                qty = int(budget // price)
                qty = (qty // lot_size) * lot_size
                if constraints.enable_volume_limit and row.get("volume") is not None:
                    max_qty = max_trade_qty(
                        volume=row.get("volume"),
                        participation_rate=constraints.max_participation_rate,
                        lot_size=lot_size,
                    )
                    if max_qty > 0:
                        qty = min(qty, max_qty)
                if qty <= 0:
                    continue
                broker.buy(
                    trade_date=str(date.date()),
                    stock_code=plan.stock_code,
                    price=price,
                    qty=qty,
                )

        if date == last_trade_date and broker.positions:
            final_close_map = _build_close_map_for_codes(
                price_meta,
                codes=tuple(broker.positions.keys()),
                date_np=date_np,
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
            broker.close_all(trade_date=str(date.date()), price_map=final_close_map)

        # recompute equity after trades using close
        held_codes_after = tuple(broker.positions.keys())
        close_map_after = _build_close_map_for_codes(price_meta, codes=held_codes_after, date_np=date_np)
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

    df_out = pd.DataFrame(daily_rows)
    df_out[COL_TRADE_DATE] = pd.to_datetime(df_out[COL_TRADE_DATE], errors="raise").dt.normalize()
    df_out = df_out.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    df_out["net_value"] = df_out["equity"] / float(cfg.portfolio.initial_capital)
    df_out["daily_return"] = df_out["net_value"].pct_change().fillna(0.0)
    df_out["sum_net_value"] = df_out["net_value"]

    if fast_pipeline:
        store.portfolio.merged_net_value_df = df_out.copy()
        if broker.orders:
            store.portfolio.portfolio_orders_df = pd.DataFrame([o.__dict__ for o in broker.orders])
        if broker.fills:
            store.portfolio.portfolio_fills_df = pd.DataFrame([f.__dict__ for f in broker.fills])
    else:
        out_dir = cfg.paths.net_value_unique_date
        out_dir.mkdir(parents=True, exist_ok=True)
        df_out.to_csv(out_dir / "merged_net_value_with_sum.csv", index=False)
        if broker.orders:
            pd.DataFrame([o.__dict__ for o in broker.orders]).to_csv(out_dir / "portfolio_orders.csv", index=False)
        if broker.fills:
            pd.DataFrame([f.__dict__ for f in broker.fills]).to_csv(out_dir / "portfolio_fills.csv", index=False)

    return df_out


__all__ = ["run_broker_portfolio"]
