"""
Broker portfolio run loop.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import logging
from typing import Any

import numpy as np
import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DEFAULT_LOT_SIZE,
)
from core.exceptions import DataValidationError
from core.invariants import ensure_trade_date_normalized
from core.logging import close_run_logger_safely, get_run_logger, log_warn
from core.output_utils import is_fast_pipeline
from core.caching.price_data_cache import PriceDataCache

from ..constraints import is_limit_locked, is_no_trade_day, max_trade_qty
from ..force_close import resolve_force_close_mode
from ..portfolio_signals import prepare_portfolio_signals
from ..risk_control import _resolve_effective_position_ratio, apply_risk_fsm
from .engine import BrokerConfig, SimpleBroker
from .plan import TradePlan, build_trade_plan, load_price_df
from .portfolio_allocator import allocate_weights
from .risk_fills import build_synthetic_risk_fill_result as _build_synthetic_risk_fill_result
from .risk_overlay import daily_return_from_net_value as _daily_return_from_net_value
from .risk_overlay import risk_execution_flags as _risk_execution_flags
from .result import BrokerPortfolioResult
from .snapshots import build_current_quote_validity as _build_current_quote_validity, snapshot_positions as _snapshot_positions
from trading.lot_rules import normalize_buy_qty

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


@dataclass(slots=True)
class _BrokerExecution:
    cfg: Any
    spec: Any
    execution_policy: Any
    risk_cfg: Any
    logger: Any
    signal_df: pd.DataFrame
    trade_days: list[pd.Timestamp]
    trade_days_np: np.ndarray
    last_trade_date: pd.Timestamp
    signals_by_date: dict[pd.Timestamp, pd.DataFrame]
    entries_by_date: dict[pd.Timestamp, list[TradePlan]]
    exits_by_date: dict[pd.Timestamp, list[TradePlan]]
    intraday_exits_by_date: dict[pd.Timestamp, list[TradePlan]]
    allow_intraday: bool
    lot_size: int
    broker: SimpleBroker
    score_col: str | None
    price_meta: dict[str, dict[str, Any]]
    constraints: Any
    force_close_mode: str
    budget_price_field: str
    max_gross_exposure: float
    max_single_position_pct: float
    max_positions: int
    pending_exits: dict[str, str] = field(default_factory=dict)
    daily_rows: list[dict[str, Any]] = field(default_factory=list)
    daily_position_snapshots: list[dict[str, Any]] = field(default_factory=list)


def _empty_broker_result(trade_days: list[pd.Timestamp], *, initial_capital: float) -> BrokerPortfolioResult:
    df_out = pd.DataFrame(
        {
            COL_TRADE_DATE: trade_days,
            "equity": [float(initial_capital)] * len(trade_days),
            "cash": [float(initial_capital)] * len(trade_days),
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
        risk_fills_df=pd.DataFrame(),
        daily_position_snapshots=(),
    )


def _log_signal_preparation(prepared, *, logger: Any, last_trade_date: pd.Timestamp) -> None:
    if logger:
        logger.info(
            "broker signals loaded rows=%d trade_days=%d",
            len(prepared.signal_df),
            len(prepared.trade_days_idx),
        )
    if prepared.end_day_filtered_topn:
        log_warn(
            "broker 窗口末日信号无法 next_open 执行："
            f"已过滤 {prepared.end_day_filtered_topn} 条 "
            f"trade_date={last_trade_date.strftime('%Y-%m-%d')}。",
            logger,
        )
        if logger:
            logger.info(
                "broker_end_day_filtered trade_date=%s dropped=%d",
                last_trade_date.strftime("%Y-%m-%d"),
                prepared.end_day_filtered_topn,
            )
    if prepared.end_day_filtered_candidate:
        log_warn(
            "broker 窗口末日候补信号无法 next_open 执行："
            f"已过滤 {prepared.end_day_filtered_candidate} 条 "
            f"trade_date={last_trade_date.strftime('%Y-%m-%d')}。",
            logger,
        )


def _build_rank_map(signal_df: pd.DataFrame) -> dict[tuple[str, pd.Timestamp], int]:
    rank_map: dict[tuple[str, pd.Timestamp], int] = {}
    for idx, row in enumerate(signal_df.itertuples(index=False)):
        code = str(getattr(row, "stock_code")).strip()
        trade_date = pd.Timestamp(getattr(row, "trade_date")).normalize()
        rank_map[(code, trade_date)] = idx
    return rank_map


def _group_trade_plans(
    plans: list[TradePlan],
    *,
    allow_intraday: bool,
) -> tuple[
    dict[pd.Timestamp, list[TradePlan]],
    dict[pd.Timestamp, list[TradePlan]],
    dict[pd.Timestamp, list[TradePlan]],
]:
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
    return entries_by_date, exits_by_date, intraday_exits_by_date


def _resolve_max_positions(cfg: Any, spec: Any) -> int:
    configured = int(cfg.portfolio.max_positions) if cfg.portfolio.max_positions is not None else 0
    if configured <= 0:
        configured = int(spec.portfolio_num_j) * int(spec.portfolio_num_i)
    return max(configured, 0)


def _prepare_broker_execution(
    signal_df: pd.DataFrame,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp],
    *,
    candidate_df: pd.DataFrame | None,
    price_frames: dict[str, pd.DataFrame] | None,
    runtime_cache: object | None,
    cfg: Any,
    spec: Any,
    execution_policy: Any,
    risk_cfg: Any,
    logger: Any,
) -> _BrokerExecution | BrokerPortfolioResult:
    buy_timing = str(
        getattr(execution_policy, "buy_timing", getattr(cfg.run, "exec_buy_timing", ""))
    ).strip().lower()
    prepared = prepare_portfolio_signals(
        signal_df,
        trade_days,
        spec=spec,
        cfg=cfg,
        candidate_df=candidate_df,
        fast_pipeline=is_fast_pipeline(cfg),
        buy_timing=buy_timing,
    )
    signal_df = prepared.signal_df
    trade_days_list = prepared.trade_days_idx.to_list()
    last_trade_date = trade_days_list[-1]
    _log_signal_preparation(prepared, logger=logger, last_trade_date=last_trade_date)
    _assert_sorted_with_direction(
        signal_df,
        sort_cols=prepared.sort_cols,
        sort_asc=prepared.sort_asc,
        name="broker signal_df",
    )
    rank_map = _build_rank_map(signal_df)
    signals_by_date = {
        pd.Timestamp(date).normalize(): group.reset_index(drop=True)
        for date, group in signal_df.groupby(COL_TRADE_DATE, sort=False)
    }
    allow_missing_stock_data = bool(getattr(cfg.run, "allow_missing_stock_data", False))
    price_cache = PriceDataCache(
        cfg=cfg,
        runtime_cache=runtime_cache,
        frames=price_frames,
        use_runtime_cache=True,
        allow_missing=allow_missing_stock_data,
    )
    plans = build_trade_plan(
        signal_df,
        trade_days=trade_days_list,
        price_frames=price_frames,
        price_cache=price_cache,
        rank_map=rank_map,
        execution_policy=execution_policy,
        cfg=cfg,
    )
    if not plans:
        log_warn("broker 模式下无可执行交易计划，返回空仓净值曲线。", logger)
        return _empty_broker_result(
            trade_days_list,
            initial_capital=float(cfg.portfolio.initial_capital),
        )

    sell_timing = str(getattr(execution_policy, "sell_timing", "")).strip().lower()
    allow_intraday = bool(getattr(execution_policy, "allow_intraday", False))
    if sell_timing != "signal_close":
        allow_intraday = False
    entries_by_date, exits_by_date, intraday_exits_by_date = _group_trade_plans(
        plans,
        allow_intraday=allow_intraday,
    )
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
    score_col = spec.sort_spec[0][0] if spec.sort_spec else None
    price_meta: dict[str, dict[str, Any]] = {}
    for code in sorted({str(plan.stock_code).strip() for plan in plans}, key=str.casefold):
        price_df = load_price_df(code, cfg=cfg, price_frames=price_frames, price_cache=price_cache)
        price_meta[code] = _build_price_meta(price_df)
    return _BrokerExecution(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        logger=logger,
        signal_df=signal_df,
        trade_days=trade_days_list,
        trade_days_np=np.array(trade_days_list, dtype="datetime64[ns]"),
        last_trade_date=last_trade_date,
        signals_by_date=signals_by_date,
        entries_by_date=entries_by_date,
        exits_by_date=exits_by_date,
        intraday_exits_by_date=intraday_exits_by_date,
        allow_intraday=allow_intraday,
        lot_size=lot_size,
        broker=broker,
        score_col=score_col,
        price_meta=price_meta,
        constraints=cfg.trade_constraints,
        force_close_mode=resolve_force_close_mode(cfg, default="force"),
        budget_price_field="open" if buy_timing == "next_open" else "close",
        max_gross_exposure=_require_fraction(
            getattr(cfg.portfolio, "max_gross_exposure", 1.0),
            name="portfolio.max_gross_exposure",
        ),
        max_single_position_pct=_require_fraction(
            getattr(cfg.portfolio, "max_single_position_pct", 1.0),
            name="portfolio.max_single_position_pct",
        ),
        max_positions=_resolve_max_positions(cfg, spec),
    )


def _try_exit(
    run: _BrokerExecution,
    *,
    code: str,
    price_type: str,
    date: pd.Timestamp,
    date_np: np.datetime64,
) -> None:
    broker = run.broker
    if broker.position_qty(code) <= 0:
        return
    meta = run.price_meta.get(code)
    if meta is None:
        run.pending_exits[code] = "open"
        return
    idx = _find_date_idx(meta, date_np)
    row = _get_price_row(meta, idx)
    price = _get_exec_price(meta, idx, price_type)
    if row is None or price is None:
        run.pending_exits[code] = "open"
        return
    constraints = run.constraints
    if constraints.enable_no_trade_day and is_no_trade_day(
        open_price=row.get("open"),
        high_price=row.get("high"),
        low_price=row.get("low"),
        close_price=row.get("close"),
        volume=row.get("volume") if "volume" in row else None,
    ):
        run.pending_exits[code] = "open"
        return
    if constraints.enable_limit and is_limit_locked(
        open_price=row.get("open"),
        high_price=row.get("high"),
        low_price=row.get("low"),
        close_price=row.get("close"),
        prev_close=_get_prev_close(meta, idx),
        limit_up_pct=constraints.limit_up_pct,
        limit_down_pct=constraints.limit_down_pct,
        side="sell",
        stock_code=code,
        stock_name=row.get("stock_name"),
    ):
        run.pending_exits[code] = "open"
        return
    qty = broker.position_qty(code)
    if constraints.enable_volume_limit and row.get("volume") is not None:
        max_qty = max_trade_qty(
            volume=row.get("volume"),
            participation_rate=constraints.max_participation_rate,
            lot_size=run.lot_size,
            stock_code=code,
            side="sell",
            position_qty=qty,
        )
        qty = min(qty, max_qty) if max_qty > 0 else 0
    if qty <= 0:
        run.pending_exits[code] = "open"
        return
    broker.sell(trade_date=str(date.date()), stock_code=code, price=price, qty=qty)
    if broker.position_qty(code) > 0:
        run.pending_exits[code] = "open"


def _execute_exit_plans(
    run: _BrokerExecution,
    plans: list[TradePlan],
    *,
    date: pd.Timestamp,
    date_np: np.datetime64,
) -> None:
    exit_map: dict[str, str] = {}
    for plan in plans:
        if plan.stock_code not in exit_map:
            exit_map[plan.stock_code] = plan.exit_price_type
    for code, price_type in exit_map.items():
        _try_exit(run, code=code, price_type=price_type, date=date, date_np=date_np)


def _process_regular_exits(
    run: _BrokerExecution,
    *,
    date: pd.Timestamp,
    date_np: np.datetime64,
) -> None:
    exit_plans = run.exits_by_date.get(date, [])
    if run.pending_exits:
        for code, price_type in tuple(run.pending_exits.items()):
            exit_plans.append(
                TradePlan(
                    stock_code=code,
                    signal_date=date,
                    entry_date=date,
                    exit_date=date,
                    entry_price_type="open",
                    exit_price_type=price_type,
                )
            )
        run.pending_exits.clear()
    if exit_plans:
        _execute_exit_plans(run, exit_plans, date=date, date_np=date_np)


def _build_entry_signals(run: _BrokerExecution, entries: list[TradePlan]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for plan in entries:
        row: dict[str, Any] = {COL_STOCK_CODE: plan.stock_code}
        signal_frame = run.signals_by_date.get(plan.signal_date)
        if signal_frame is not None and not signal_frame.empty:
            match = signal_frame.loc[
                signal_frame[COL_STOCK_CODE].astype(str) == str(plan.stock_code),
                :,
            ]
            if not match.empty and run.score_col and run.score_col in match.columns:
                row[run.score_col] = match.iloc[0][run.score_col]
        rows.append(row)
    signals_today = pd.DataFrame(rows)
    if run.score_col and run.score_col in signals_today.columns:
        if pd.to_numeric(signals_today[run.score_col], errors="coerce").isna().any():
            signals_today = signals_today.drop(columns=[run.score_col])
    return signals_today


def _entry_price_context(
    run: _BrokerExecution,
    plan: TradePlan,
    *,
    date_np: np.datetime64,
) -> tuple[dict[str, Any], float] | None:
    meta = run.price_meta.get(plan.stock_code)
    if meta is None:
        return None
    idx = _find_date_idx(meta, date_np)
    row = _get_price_row(meta, idx)
    price = _get_exec_price(meta, idx, plan.entry_price_type)
    if row is None or price is None:
        return None
    constraints = run.constraints
    if constraints.enable_no_trade_day and is_no_trade_day(
        open_price=row.get("open"),
        high_price=row.get("high"),
        low_price=row.get("low"),
        close_price=row.get("close"),
        volume=row.get("volume") if "volume" in row else None,
    ):
        return None
    if constraints.enable_limit and is_limit_locked(
        open_price=row.get("open"),
        high_price=row.get("high"),
        low_price=row.get("low"),
        close_price=row.get("close"),
        prev_close=_get_prev_close(meta, idx),
        limit_up_pct=constraints.limit_up_pct,
        limit_down_pct=constraints.limit_down_pct,
        side="buy",
        stock_code=plan.stock_code,
        stock_name=row.get("stock_name"),
    ):
        return None
    return row, price


def _entry_qty(
    run: _BrokerExecution,
    plan: TradePlan,
    *,
    row: dict[str, Any],
    price: float,
    budget: float,
) -> int:
    qty = normalize_buy_qty(plan.stock_code, int(budget // price), lot_size=run.lot_size)
    if run.constraints.enable_volume_limit and row.get("volume") is not None:
        max_qty = max_trade_qty(
            volume=row.get("volume"),
            participation_rate=run.constraints.max_participation_rate,
            lot_size=run.lot_size,
            stock_code=plan.stock_code,
            side="buy",
        )
        qty = min(qty, max_qty) if max_qty > 0 else 0
    return qty


def _process_entries(
    run: _BrokerExecution,
    entries: list[TradePlan],
    *,
    date: pd.Timestamp,
    date_np: np.datetime64,
    equity_for_budget: float,
    invested_value: float,
    close_map_for_budget: dict[str, float],
) -> None:
    if not entries:
        return
    broker = run.broker
    signals_today = _build_entry_signals(run, entries)
    positions_left = run.max_positions - len(broker.positions) if run.max_positions > 0 else None
    if positions_left is not None and positions_left <= 0:
        return
    remaining_target = max(equity_for_budget * run.max_gross_exposure - invested_value, 0.0)
    available_cash = max(broker.cash * (1.0 - float(run.cfg.portfolio.cash_buffer_pct)), 0.0)
    remaining_buy_budget = min(available_cash, remaining_target)
    for entry_idx, plan in enumerate(entries):
        positions_left = run.max_positions - len(broker.positions) if run.max_positions > 0 else None
        if (positions_left is not None and positions_left <= 0) or remaining_buy_budget <= 0:
            break
        remaining_signals = signals_today.iloc[entry_idx:].reset_index(drop=True)
        slots_for_weights = positions_left if positions_left is not None else len(remaining_signals)
        weights = allocate_weights(
            remaining_signals,
            method=run.cfg.portfolio.position_size_method,
            score_col=run.score_col,
            max_positions=slots_for_weights if slots_for_weights > 0 else 0,
        )
        current_weight = float(weights[0][1]) if weights else 0.0
        if current_weight <= 0:
            continue
        price_context = _entry_price_context(run, plan, date_np=date_np)
        if price_context is None:
            continue
        row, price = price_context
        budget = remaining_buy_budget * current_weight
        position = broker.positions.get(plan.stock_code)
        existing_value = 0.0
        if position is not None:
            ref_price = close_map_for_budget.get(plan.stock_code, price)
            existing_value = float(position.qty) * float(ref_price)
        remaining_allowance = max(
            equity_for_budget * run.max_single_position_pct - existing_value,
            0.0,
        )
        budget = min(budget, remaining_allowance)
        if budget <= 0:
            continue
        qty = _entry_qty(run, plan, row=row, price=price, budget=budget)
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
            remaining_buy_budget = max(
                remaining_buy_budget - max(cash_before - float(broker.cash), 0.0),
                0.0,
            )


def _process_intraday_exits(
    run: _BrokerExecution,
    *,
    date: pd.Timestamp,
    date_np: np.datetime64,
) -> None:
    if not run.allow_intraday:
        return
    plans = run.intraday_exits_by_date.get(date, [])
    if plans:
        _execute_exit_plans(run, plans, date=date, date_np=date_np)


def _process_window_close(
    run: _BrokerExecution,
    *,
    date: pd.Timestamp,
    date_np: np.datetime64,
) -> None:
    broker = run.broker
    if date != run.last_trade_date or not broker.positions:
        return
    if run.force_close_mode == "tradable_only":
        for code in tuple(broker.positions):
            _try_exit(run, code=code, price_type="close", date=date, date_np=date_np)
        return
    if run.force_close_mode != "force":
        return
    final_close_map = _build_price_map_for_codes(
        run.price_meta,
        codes=tuple(broker.positions),
        date_np=date_np,
        field="close",
    )
    for code, position in list(broker.positions.items()):
        if code not in final_close_map and position.last_price is not None:
            final_close_map[code] = position.last_price
            if run.logger:
                run.logger.warning(
                    "force_close_missing_price code=%s date=%s fallback=last_price",
                    code,
                    str(date.date()),
                )
        elif code not in final_close_map and run.logger:
            run.logger.warning(
                "force_close_missing_price code=%s date=%s fallback=none",
                code,
                str(date.date()),
            )
    broker.close_all(
        trade_date=str(date.date()),
        price_map=final_close_map,
        note="forced_window_close",
    )


def _run_broker_days(run: _BrokerExecution) -> None:
    broker = run.broker
    price_meta = run.price_meta
    for day_idx, date in enumerate(run.trade_days):
        date_np = run.trade_days_np[day_idx]
        close_map_before = _build_price_map_for_codes(
            price_meta,
            codes=tuple(broker.positions),
            date_np=date_np,
            field="close",
        )
        broker.mark_to_market(close_map_before, trade_date=str(date.date()), log_missing=True)
        _process_regular_exits(run, date=date, date_np=date_np)

        close_map_for_budget = _build_price_map_for_codes(
            price_meta,
            codes=tuple(broker.positions),
            date_np=date_np,
            field=run.budget_price_field,
        )
        equity_for_budget = broker.mark_to_market(
            close_map_for_budget,
            trade_date=str(date.date()),
            log_missing=True,
        )
        invested_value = equity_for_budget - broker.cash
        _process_entries(
            run,
            run.entries_by_date.get(date, []),
            date=date,
            date_np=date_np,
            equity_for_budget=equity_for_budget,
            invested_value=invested_value,
            close_map_for_budget=close_map_for_budget,
        )
        _process_intraday_exits(run, date=date, date_np=date_np)
        _process_window_close(run, date=date, date_np=date_np)

        close_map_after = _build_price_map_for_codes(
            price_meta,
            codes=tuple(broker.positions),
            date_np=date_np,
            field="close",
        )
        equity = broker.mark_to_market(close_map_after, trade_date=str(date.date()), log_missing=True)
        position_value = equity - broker.cash
        run.daily_rows.append(
            {
                COL_TRADE_DATE: date,
                "equity": equity,
                "cash": broker.cash,
                "position_value": position_value,
                "utilization_rate": position_value / equity if equity else 0.0,
            }
        )
        run.daily_position_snapshots.append(
            {
                "trade_date": str(date.date()),
                "positions": _snapshot_positions(
                    broker,
                    close_map=close_map_after,
                    current_quote_validity=_build_current_quote_validity(
                        price_meta,
                        codes=tuple(broker.positions),
                        date_np=date_np,
                    ),
                ),
            }
        )


def _build_broker_frames(run: _BrokerExecution) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    df_out = ensure_trade_date_normalized(pd.DataFrame(run.daily_rows), col=COL_TRADE_DATE)
    df_out = df_out.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    df_out["net_value"] = df_out["equity"] / float(run.cfg.portfolio.initial_capital)
    df_out["daily_return"] = _daily_return_from_net_value(df_out["net_value"])
    df_out["sum_net_value"] = df_out["net_value"]
    orders_df = pd.DataFrame([order.__dict__ for order in run.broker.orders]) if run.broker.orders else pd.DataFrame()
    fills_df = pd.DataFrame([fill.__dict__ for fill in run.broker.fills]) if run.broker.fills else pd.DataFrame()
    if not fills_df.empty and "source" not in fills_df.columns:
        fills_df["source"] = "strategy"
    return df_out, orders_df, fills_df


def _apply_risk_overlay(
    run: _BrokerExecution,
    df_out: pd.DataFrame,
    fills_df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, tuple[dict[str, Any], ...]]:
    risk_cfg = run.risk_cfg
    if risk_cfg is None or not bool(getattr(risk_cfg, "enabled", False)):
        snapshots = tuple(dict(item) for item in run.daily_position_snapshots)
        return df_out, fills_df, pd.DataFrame(), snapshots
    position, buy_exec, sell_exec = _risk_execution_flags(df_out, fills_df)
    raw_position_ratio = (
        pd.to_numeric(df_out["utilization_rate"], errors="coerce")
        .fillna(0.0)
        .to_numpy(dtype="float64", copy=False)
    )
    daily_returns = pd.to_numeric(df_out["daily_return"], errors="coerce").fillna(0.0).to_numpy(
        dtype="float64",
        copy=False,
    )
    risk_cols = apply_risk_fsm(
        daily_returns,
        buy_exec,
        sell_exec,
        position,
        enable_nv=bool(getattr(risk_cfg, "enable_nv", False)),
        enable_dd=bool(getattr(risk_cfg, "enable_dd", False)),
        warn_dd=float(getattr(risk_cfg, "warn_dd", -0.10)),
        danger_dd=float(getattr(risk_cfg, "danger_dd", -0.20)),
        lock_dd=float(getattr(risk_cfg, "lock_dd", -0.30)),
        nv_warn=float(getattr(risk_cfg, "nv_warn", 0.9)),
        nv_danger=float(getattr(risk_cfg, "nv_danger", 0.8)),
        nv_clear=float(getattr(risk_cfg, "nv_clear", 0.5)),
        nv_ratios=tuple(float(value) for value in getattr(risk_cfg, "nv_ratios", (1.0, 0.8, 0.5, 0.3))),
        dd_ratios=tuple(float(value) for value in getattr(risk_cfg, "dd_ratios", (1.0, 0.8, 0.5, 0.3))),
        daily_return_scope="portfolio",
        portfolio_position_ratio=raw_position_ratio,
    )
    for key, value in risk_cols.items():
        df_out[key] = value
    raw_columns = {
        "net_value_raw": "net_value",
        "equity_raw": "equity",
        "cash_raw": "cash",
        "position_value_raw": "position_value",
    }
    for raw_name, source_name in raw_columns.items():
        if raw_name not in df_out.columns:
            df_out[raw_name] = df_out[source_name]
    if "utilization_rate_raw" not in df_out.columns:
        df_out["utilization_rate_raw"] = pd.to_numeric(
            df_out["utilization_rate"],
            errors="coerce",
        ).fillna(0.0)
    effective_ratio = _resolve_effective_position_ratio(
        raw_ratio=df_out["utilization_rate_raw"],
        final_ratio=df_out["final_position_ratio"],
    )
    risk_equity_model = (
        pd.to_numeric(df_out["equity_final"], errors="coerce").fillna(0.0)
        * float(run.cfg.portfolio.initial_capital)
    )
    df_out["effective_position_ratio"] = effective_ratio
    df_out["equity_risk_model"] = risk_equity_model
    risk_fill_result = _build_synthetic_risk_fill_result(
        df_out=df_out,
        fills_df=fills_df,
        daily_position_snapshots=run.daily_position_snapshots,
        initial_cash=float(run.cfg.portfolio.initial_capital),
        lot_size=run.lot_size,
        allow_partial_fill=bool(run.cfg.portfolio.allow_partial_fill),
        cost_cfg=run.cfg.transaction_cost,
    )
    risk_fills_df = risk_fill_result.fills_df
    accounting_df = risk_fill_result.daily_accounting_df
    if accounting_df.empty or len(accounting_df) != len(df_out):
        raise DataValidationError("broker 风控影子账本缺失，无法闭合 cash + position_value = equity。")
    accounting_df = ensure_trade_date_normalized(accounting_df, col=COL_TRADE_DATE)
    accounting_df = accounting_df.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    output_dates = pd.to_datetime(df_out[COL_TRADE_DATE], errors="coerce").dt.normalize()
    accounting_dates = pd.to_datetime(accounting_df[COL_TRADE_DATE], errors="coerce").dt.normalize()
    if not output_dates.reset_index(drop=True).equals(accounting_dates.reset_index(drop=True)):
        raise DataValidationError("broker 风控影子账本日期与净值日期不一致。")

    accounting_columns = (
        "cash",
        "position_value",
        "equity",
        "utilization_rate",
        "risk_fill_count",
        "risk_buy_count",
        "risk_sell_count",
        "risk_commission",
        "risk_stamp_tax",
        "risk_slippage_cost",
        "risk_fee_cost",
        "risk_total_cost",
        "strategy_fill_count",
        "strategy_buy_count",
        "strategy_sell_count",
        "strategy_commission",
        "strategy_stamp_tax",
        "strategy_slippage_cost",
        "strategy_fee_cost",
        "strategy_total_cost",
    )
    for column in accounting_columns:
        df_out[column] = pd.to_numeric(accounting_df[column], errors="raise").to_numpy(copy=False)
    initial_capital = float(run.cfg.portfolio.initial_capital)
    df_out["net_value"] = df_out["equity"] / initial_capital
    df_out["equity_final"] = df_out["net_value"]
    df_out["sum_net_value"] = df_out["net_value"]
    df_out["daily_return"] = _daily_return_from_net_value(df_out["net_value"])
    df_out["cash_equity"] = df_out["cash"] / initial_capital
    df_out["invested_equity"] = df_out["position_value"] / initial_capital
    peak = df_out["net_value"].cummax()
    df_out["drawdown"] = df_out["net_value"] / peak - 1.0
    return (
        df_out,
        risk_fill_result.strategy_fills_df,
        risk_fills_df,
        risk_fill_result.daily_position_snapshots,
    )


def run_broker_portfolio(
    signal_df: pd.DataFrame,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp],
    *,
    candidate_df: pd.DataFrame | None = None,
    price_frames: dict[str, pd.DataFrame] | None = None,
    logger=None,
    run_id: str | None = None,
    log_dir=None,
    cfg=None,
    spec=None,
    execution_policy=None,
    risk_cfg=None,
    runtime_cache=None,
) -> BrokerPortfolioResult:
    if cfg is None or spec is None or execution_policy is None:
        raise DataValidationError(
            "run_broker_portfolio 需要显式传入 cfg/spec/execution_policy。"
        )
    owned_logger = None
    if logger is None and run_id and log_dir:
        logger = get_run_logger(run_id, log_dir)
        owned_logger = logger
    try:
        if signal_df is None or signal_df.empty:
            raise DataValidationError("signal_df 为空，无法执行 broker 回测。")
        if trade_days is None or len(trade_days) == 0:
            raise DataValidationError("trade_days 为空，无法执行 broker 回测。")
        prepared = _prepare_broker_execution(
            signal_df,
            trade_days,
            candidate_df=candidate_df,
            price_frames=price_frames,
            runtime_cache=runtime_cache,
            cfg=cfg,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
            logger=logger,
        )
        if isinstance(prepared, BrokerPortfolioResult):
            return prepared
        _run_broker_days(prepared)
        df_out, orders_df, fills_df = _build_broker_frames(prepared)
        df_out, fills_df, risk_fills_df, daily_position_snapshots = _apply_risk_overlay(
            prepared,
            df_out,
            fills_df,
        )
        return BrokerPortfolioResult(
            merged_df=df_out,
            orders_df=orders_df,
            fills_df=fills_df,
            risk_fills_df=risk_fills_df,
            daily_position_snapshots=daily_position_snapshots,
        )
    finally:
        close_run_logger_safely(owned_logger)


__all__ = ["run_broker_portfolio"]
