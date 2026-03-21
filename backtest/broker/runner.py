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
from core.global_store import MemoryStore, require_store
from core.invariants import ensure_trade_date_normalized
from core.logging_utils import log_warn
from core.normalizers import dedup_by_date_code
from core.pipeline_io import is_fast_pipeline
from core.run_logger import get_run_logger

from ..constraints import is_limit_locked, is_no_trade_day, max_trade_qty
from ..allocation.candidates import load_candidate_signals
from ..risk_control import _resolve_effective_position_ratio, apply_risk_fsm
from ..trade_calendar import normalize_trade_days_index
from .engine import BrokerConfig, SimpleBroker
from .plan import TradePlan, build_trade_plan, load_price_df
from .portfolio_allocator import allocate_weights
from .result import BrokerPortfolioResult

logger = logging.getLogger(__name__)


def _require_fraction(value: object, *, name: str) -> float:
    try:
        pct = float(value)
    except Exception as exc:
        raise DataValidationError(f"{name} 非法，必须是 (0, 1] 区间内的数值。") from exc
    if not (0.0 < pct <= 1.0):
        raise DataValidationError(f"{name}={pct} 非法，必须在 (0, 1] 区间内。")
    return pct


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


def run_broker_portfolio(
    signal_df: pd.DataFrame,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp],
    *,
    store: MemoryStore,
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
    store = require_store(store, name="run_broker_portfolio")
    if logger is None and run_id and log_dir:
        logger = get_run_logger(run_id, log_dir)
    if signal_df is None or signal_df.empty:
        raise DataValidationError("signal_df 为空，无法执行 broker 回测。")
    if trade_days is None or len(trade_days) == 0:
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

    trade_days_idx = normalize_trade_days_index(trade_days, name="trade_days")
    trade_days = trade_days_idx.to_list()
    last_trade_date = trade_days[-1]

    buy_timing = str(
        getattr(execution_policy, "buy_timing", getattr(cfg.run, "exec_buy_timing", ""))
    ).strip().lower()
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

    plans = build_trade_plan(
        signal_df,
        trade_days=trade_days,
        store=store,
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
        df_price = load_price_df(code, store=store, cfg=cfg)
        price_meta[code] = _build_price_meta(df_price)

    constraints = cfg.trade_constraints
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
            elif positions_left is not None and positions_left < len(entries):
                entries = entries[:positions_left]

            weights = allocate_weights(
                signals_today,
                method=cfg.portfolio.position_size_method,
                score_col=score_col,
                max_positions=len(entries) if entries else 0,
            )
            weight_map = {code: w for code, w in weights}

            target_total = equity_for_budget * max_gross_exposure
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

        if date == last_trade_date and broker.positions:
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
            broker.close_all(trade_date=str(date.date()), price_map=final_close_map)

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

    df_out = pd.DataFrame(daily_rows)
    df_out[COL_TRADE_DATE] = pd.to_datetime(df_out[COL_TRADE_DATE], errors="raise").dt.normalize()
    df_out = df_out.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    df_out["net_value"] = df_out["equity"] / float(cfg.portfolio.initial_capital)
    df_out["daily_return"] = df_out["net_value"].pct_change().fillna(0.0)
    df_out["sum_net_value"] = df_out["net_value"]
    orders_df = pd.DataFrame([o.__dict__ for o in broker.orders]) if broker.orders else pd.DataFrame()
    fills_df = pd.DataFrame([f.__dict__ for f in broker.fills]) if broker.fills else pd.DataFrame()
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
            trade_dates = pd.to_datetime(df_out[COL_TRADE_DATE], errors="raise").dt.normalize()
            buy_dates = set(fill_dates.loc[fill_side.eq("buy")].dropna().tolist())
            sell_dates = set(fill_dates.loc[fill_side.eq("sell")].dropna().tolist())
            if buy_dates:
                buy_exec = trade_dates.isin(buy_dates).to_numpy(dtype=bool)
            if sell_dates:
                sell_exec = trade_dates.isin(sell_dates).to_numpy(dtype=bool)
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
        df_out["daily_return"] = (
            df_out["net_value"]
            .pct_change()
            .replace([np.inf, -np.inf], np.nan)
            .fillna(0.0)
        )
        df_out["position_value"] = risk_equity * effective_ratio
        df_out["cash"] = risk_equity - df_out["position_value"]
        df_out["utilization_rate"] = effective_ratio

    if fast_pipeline:
        store.portfolio.merged_net_value_df = df_out.copy()
        store.portfolio.portfolio_orders_df = orders_df
        store.portfolio.portfolio_fills_df = fills_df
    else:
        out_dir = cfg.paths.net_value_unique_date
        out_dir.mkdir(parents=True, exist_ok=True)
        df_out.to_csv(out_dir / "merged_net_value_with_sum.csv", index=False)
        orders_df.to_csv(out_dir / "portfolio_orders.csv", index=False)
        fills_df.to_csv(out_dir / "portfolio_fills.csv", index=False)

    return BrokerPortfolioResult(
        merged_df=df_out,
        orders_df=orders_df,
        fills_df=fills_df,
    )


__all__ = ["run_broker_portfolio"]
