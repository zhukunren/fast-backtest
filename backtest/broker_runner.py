"""
Broker portfolio run loop.
"""
from __future__ import annotations

from collections import defaultdict
import logging
from typing import Dict

import numpy as np
import pandas as pd

from config import get_config
from core import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DEFAULT_LOT_SIZE,
    MemoryStore,
    ensure_trade_date_normalized,
    assert_sorted_unique,
    get_run_logger,
    get_strategy_spec,
)
from core.global_store import require_store
from core.normalizers import dedup_by_date_code
from core.pipeline_io import is_fast_pipeline

from .broker import BrokerConfig, SimpleBroker
from .broker_market import get_prev_close, get_price, get_row
from .broker_plan import TradePlan, build_trade_plan, load_price_df
from .constraints import is_limit_locked, is_no_trade_day, max_trade_qty
from .portfolio_allocator import allocate_weights
from .signal_candidates import load_candidate_signals

logger = logging.getLogger(__name__)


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
        raise ValueError("signal_df 为空，无法执行 broker 回测。")
    if not trade_days:
        raise ValueError("trade_days 为空，无法执行 broker 回测。")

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
    assert_sorted_unique(signal_df, [COL_TRADE_DATE, COL_STOCK_CODE], name="broker signal_df")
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

    rank_map = {
        (str(row.stock_code).strip(), pd.Timestamp(row.trade_date).normalize()): idx
        for idx, row in signal_df.iterrows()
    }

    trade_days = [pd.Timestamp(d).normalize() for d in trade_days if pd.notna(d)]
    trade_days = sorted(trade_days)
    last_trade_date = trade_days[-1]

    plans = build_trade_plan(signal_df, trade_days=trade_days, store=store, rank_map=rank_map)
    if not plans:
        raise RuntimeError("broker 模式下未生成任何交易计划。")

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

    price_cache: Dict[str, pd.DataFrame] = {}
    codes = sorted(set(signal_df[COL_STOCK_CODE].astype(str).tolist()))
    for code in codes:
        price_cache[code] = load_price_df(code, store=store)

    constraints = cfg.trade_constraints
    pending_exits: dict[str, str] = {}

    daily_rows = []
    max_positions_cfg = int(cfg.portfolio.max_positions) if cfg.portfolio.max_positions is not None else 0
    if max_positions_cfg <= 0:
        max_positions_cfg = int(spec.portfolio_num_j) * int(spec.portfolio_num_i)
    if max_positions_cfg <= 0:
        max_positions_cfg = 0

    for date in trade_days:
        date = pd.Timestamp(date).normalize()

        close_map = {}
        for code, df_price in price_cache.items():
            close_val = get_price(df_price, date, "close")
            if close_val is not None:
                close_map[code] = close_val
        equity_before = broker.mark_to_market(close_map, trade_date=str(date.date()), log_missing=True)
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
                df_price = price_cache.get(code)
                if df_price is None:
                    pending_exits[code] = "open"
                    continue
                row = get_row(df_price, date)
                if row is None:
                    pending_exits[code] = "open"
                    continue
                price = get_price(df_price, date, price_type)
                if price is None:
                    pending_exits[code] = "open"
                    continue
                prev_close = get_prev_close(df_price, date)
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

        # process entries
        entries = entries_by_date.get(date, [])
        if entries:
            signal_date = entries[0].signal_date
            signals_today = signal_df[signal_df[COL_TRADE_DATE] == signal_date].copy()
            if signals_today.empty:
                signals_today = pd.DataFrame([{COL_STOCK_CODE: p.stock_code} for p in entries])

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
            target_total = equity_before * max_gross
            remaining_target = max(target_total - invested_value, 0.0)
            available_cash = broker.cash * (1 - float(cfg.portfolio.cash_buffer_pct))
            if available_cash < 0:
                available_cash = 0.0
            available_cash = min(available_cash, remaining_target)

            for plan in entries:
                df_price = price_cache.get(plan.stock_code)
                if df_price is None:
                    continue
                row = get_row(df_price, date)
                if row is None:
                    continue
                price = get_price(df_price, date, plan.entry_price_type)
                if price is None:
                    continue
                prev_close = get_prev_close(df_price, date)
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
                    ref_price = close_map.get(plan.stock_code, price)
                    existing_value = float(pos.qty) * float(ref_price)
                max_allowed = equity_before * max_single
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
            final_close_map = dict(close_map)
            for code, pos in list(broker.positions.items()):
                if code not in final_close_map and pos.last_price is not None:
                    final_close_map[code] = pos.last_price
                    logger.warning(
                        "force_close_missing_price code=%s date=%s fallback=last_price",
                        code,
                        str(date.date()),
                    )
                elif code not in final_close_map:
                    logger.warning(
                        "force_close_missing_price code=%s date=%s fallback=none",
                        code,
                        str(date.date()),
                    )
            broker.close_all(trade_date=str(date.date()), price_map=final_close_map)

        # recompute equity after trades using close
        equity = broker.mark_to_market(close_map, trade_date=str(date.date()), log_missing=True)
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
        store.merged_net_value_df = df_out.copy()
        if broker.orders:
            store.portfolio_orders_df = pd.DataFrame([o.__dict__ for o in broker.orders])
        if broker.fills:
            store.portfolio_fills_df = pd.DataFrame([f.__dict__ for f in broker.fills])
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
