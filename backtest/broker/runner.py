"""
Broker portfolio run loop.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

import numpy as np
import numpy.typing as npt
import pandas as pd

from core.constants import COL_TRADE_DATE, DEFAULT_LOT_SIZE
from core.exceptions import DataValidationError
from core.logging import close_run_logger_safely, get_run_logger, log_warn

from ..execution_state_machine import AccountDay, AccountPhases, run_account_days
from ..panel_native import QuoteStore, SelectionBatch
from ..portfolio_quotes import mark_account_prices, snapshot_account
from .engine import BrokerConfig, SimpleBroker
from .entry_execution import BrokerEntryExecutor
from .execution_contracts import PriceMeta
from .execution_contracts import build_price_map_for_codes as _build_price_map_for_codes
from .execution_contracts import build_price_meta as _build_price_meta
from .exit_execution import BrokerExitExecutor
from .plan import EntryRetryIntent, TradePlan, build_entry_retry_intents, build_trade_plan, ordered_selection_rows
from .result import BrokerPortfolioResult, BrokerResultProjector
from .snapshots import build_current_quote_validity as _build_current_quote_validity
from .snapshots import build_execution_state as _build_execution_state
from .snapshots import snapshot_positions as _snapshot_positions

logger = logging.getLogger(__name__)


def _require_fraction(value: object, *, name: str) -> float:
    try:
        pct = float(cast(Any, value))
    except Exception as exc:
        raise DataValidationError(f"{name} 非法，必须是 (0, 1] 区间内的数值。") from exc
    if not (0.0 < pct <= 1.0):
        raise DataValidationError(f"{name}={pct} 非法，必须在 (0, 1] 区间内。")
    return pct


@dataclass(slots=True)
class _BrokerExecution:
    cfg: Any
    spec: Any
    execution_policy: Any
    risk_cfg: Any
    logger: Any
    quote_store: QuoteStore
    trade_days: list[pd.Timestamp]
    trade_days_np: npt.NDArray[np.datetime64]
    last_trade_date: pd.Timestamp
    entries_by_date: dict[pd.Timestamp, list[TradePlan]]
    retry_entries_by_date: dict[pd.Timestamp, list[EntryRetryIntent]]
    exits_by_date: dict[pd.Timestamp, list[TradePlan]]
    intraday_exits_by_date: dict[pd.Timestamp, list[TradePlan]]
    allow_intraday: bool
    lot_size: int
    broker: SimpleBroker
    score_col: str | None
    score_values: np.ndarray | None
    price_meta: dict[str, PriceMeta]
    constraints: Any
    max_gross_exposure: float
    max_single_position_pct: float
    max_positions: int
    pending_exits: set[str] = field(default_factory=set)
    filled_entry_cycles: set[int] = field(default_factory=set)
    daily_rows: list[dict[str, Any]] = field(default_factory=list)
    daily_position_snapshots: list[dict[str, Any]] = field(default_factory=list)


def _log_signal_preparation(
    *,
    signal_rows: int,
    trade_days: int,
    dropped_selected: int,
    dropped_candidate: int,
    logger: Any,
    last_trade_date: pd.Timestamp,
) -> None:
    if logger:
        logger.info("broker signals loaded rows=%d trade_days=%d", signal_rows, trade_days)
    if dropped_selected:
        log_warn(
            "broker 窗口末日信号无法 next_open 执行："
            f"已过滤 {dropped_selected} 条 "
            f"trade_date={last_trade_date.strftime('%Y-%m-%d')}。",
            logger,
        )
        if logger:
            logger.info(
                "broker_end_day_filtered trade_date=%s dropped=%d",
                last_trade_date.strftime("%Y-%m-%d"),
                dropped_selected,
            )
    if dropped_candidate:
        log_warn(
            "broker 窗口末日候补信号无法 next_open 执行："
            f"已过滤 {dropped_candidate} 条 "
            f"trade_date={last_trade_date.strftime('%Y-%m-%d')}。",
            logger,
        )


def _group_trade_plans(
    plans: list[TradePlan], *, allow_intraday: bool
) -> tuple[
    dict[pd.Timestamp, list[TradePlan]], dict[pd.Timestamp, list[TradePlan]], dict[pd.Timestamp, list[TradePlan]]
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


def _group_retry_entry_intents(intents: list[EntryRetryIntent]) -> dict[pd.Timestamp, list[EntryRetryIntent]]:
    by_date: dict[pd.Timestamp, list[EntryRetryIntent]] = defaultdict(list)
    for intent in intents:
        by_date[intent.entry_date].append(intent)
    return by_date


def _resolve_max_positions(cfg: Any, spec: Any) -> int:
    configured = int(cfg.portfolio.max_positions) if cfg.portfolio.max_positions is not None else 0
    if configured <= 0:
        configured = int(spec.portfolio_num_j) * int(spec.portfolio_num_i)
    return max(configured, 0)


def _prepare_broker_execution(
    selection: SelectionBatch,
    quote_store: QuoteStore,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp],
    *,
    cfg: Any,
    spec: Any,
    execution_policy: Any,
    risk_cfg: Any,
    logger: Any,
) -> _BrokerExecution | BrokerPortfolioResult:
    buy_timing = str(getattr(execution_policy, "buy_timing", getattr(cfg.run, "exec_buy_timing", ""))).strip().lower()
    signal_rows, trade_days_idx, dropped_selected, dropped_candidate = ordered_selection_rows(
        selection, quote_store, trade_days=trade_days, buy_timing=buy_timing
    )
    trade_days_list = trade_days_idx.to_list()
    last_trade_date = trade_days_list[-1]
    _log_signal_preparation(
        signal_rows=len(signal_rows),
        trade_days=len(trade_days_list),
        dropped_selected=dropped_selected,
        dropped_candidate=dropped_candidate,
        logger=logger,
        last_trade_date=last_trade_date,
    )
    plans = build_trade_plan(
        selection, quote_store, trade_days=trade_days_list, execution_policy=execution_policy, cfg=cfg
    )
    retry_entry_intents = build_entry_retry_intents(
        selection, quote_store, trade_days=trade_days_list, execution_policy=execution_policy, cfg=cfg
    )
    if not plans:
        log_warn("broker 模式下无可执行交易计划，返回空仓净值曲线。", logger)
        return BrokerResultProjector.empty(trade_days_list, initial_capital=float(cfg.portfolio.initial_capital))

    sell_timing = str(getattr(execution_policy, "sell_timing", "")).strip().lower()
    allow_intraday = bool(getattr(execution_policy, "allow_intraday", False))
    if sell_timing != "signal_close":
        allow_intraday = False
    entries_by_date, exits_by_date, intraday_exits_by_date = _group_trade_plans(plans, allow_intraday=allow_intraday)
    retry_entries_by_date = _group_retry_entry_intents(retry_entry_intents)
    lot_size = int(cfg.portfolio.lot_size or DEFAULT_LOT_SIZE)
    broker = SimpleBroker(
        cfg=BrokerConfig(
            initial_cash=float(cfg.portfolio.initial_capital),
            lot_size=lot_size,
            allow_partial_fill=bool(cfg.portfolio.allow_partial_fill),
            cash_buffer_pct=float(cfg.portfolio.cash_buffer_pct),
            # Retry entries can fill later than the static plan's entry date.
            enforce_t1=(not allow_intraday or bool(getattr(execution_policy, "shift_t1_sell", False))),
        ),
        cost_cfg=cfg.transaction_cost,
    )
    score_col = spec.sort_spec[0][0] if spec.sort_spec else None
    score_values = None
    if score_col and score_col in quote_store.columns:
        score_values = np.asarray(quote_store.column(score_col))
    price_meta: dict[str, PriceMeta] = {}
    for code in sorted({str(plan.stock_code).strip() for plan in plans}, key=str.casefold):
        price_meta[code] = _build_price_meta(quote_store, code)
    return _BrokerExecution(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        logger=logger,
        quote_store=quote_store,
        trade_days=trade_days_list,
        trade_days_np=np.array(trade_days_list, dtype="datetime64[ns]"),
        last_trade_date=last_trade_date,
        entries_by_date=entries_by_date,
        retry_entries_by_date=retry_entries_by_date,
        exits_by_date=exits_by_date,
        intraday_exits_by_date=intraday_exits_by_date,
        allow_intraday=allow_intraday,
        lot_size=lot_size,
        broker=broker,
        score_col=score_col,
        score_values=score_values,
        price_meta=price_meta,
        constraints=cfg.trade_constraints,
        max_gross_exposure=_require_fraction(
            getattr(cfg.portfolio, "max_gross_exposure", 1.0), name="portfolio.max_gross_exposure"
        ),
        max_single_position_pct=_require_fraction(
            getattr(cfg.portfolio, "max_single_position_pct", 1.0), name="portfolio.max_single_position_pct"
        ),
        max_positions=_resolve_max_positions(cfg, spec),
    )


def _run_broker_day(
    run: _BrokerExecution,
    *,
    entry_executor: BrokerEntryExecutor,
    exit_executor: BrokerExitExecutor,
    date: pd.Timestamp,
    date_np: np.datetime64,
    phase: str,
) -> None:
    broker = run.broker
    price_meta = run.price_meta
    if phase == "open_exits":
        # Execute each bar in chronological order. In particular, a close fill
        # cannot finance an entry that was supposed to occur at that day's open.
        exit_executor.process_open_exits(date=date, date_np=date_np)
        return
    if phase == "open_entries":
        open_map_for_budget = _build_price_map_for_codes(
            price_meta, codes=tuple(broker.positions), date_np=date_np, field="open"
        )
        open_equity_for_budget = mark_account_prices(broker, open_map_for_budget, date, log_missing=True).equity
        open_invested_value = open_equity_for_budget - broker.cash - broker.cash_receivable
        entry_executor.process_entries(
            entry_executor.plans_for_phase(date=date, phase="open"),
            date=date,
            date_np=date_np,
            equity_for_budget=open_equity_for_budget,
            invested_value=open_invested_value,
            price_map_for_budget=open_map_for_budget,
        )
        return
    if phase == "close_exits":
        exit_executor.process_close_exits(date=date, date_np=date_np)
        return
    if phase == "close_entries":
        close_map_for_budget = _build_price_map_for_codes(
            price_meta, codes=tuple(broker.positions), date_np=date_np, field="close"
        )
        close_equity_for_budget = mark_account_prices(broker, close_map_for_budget, date, log_missing=True).equity
        close_invested_value = close_equity_for_budget - broker.cash - broker.cash_receivable
        entry_executor.process_entries(
            entry_executor.plans_for_phase(date=date, phase="close"),
            date=date,
            date_np=date_np,
            equity_for_budget=close_equity_for_budget,
            invested_value=close_invested_value,
            price_map_for_budget=close_map_for_budget,
        )
        return
    if phase == "intraday_exits":
        exit_executor.process_intraday_exits(date=date, date_np=date_np)
        return
    if phase != "snapshot":
        raise DataValidationError(f"unsupported broker execution phase: {phase!r}")

    if broker.action_account:
        broker.cash += broker.action_account.close_day(date.date().isoformat(), broker.position_qty)
    close_map_after = _build_price_map_for_codes(
        price_meta, codes=tuple(broker.positions), date_np=date_np, field="close"
    )
    mark = mark_account_prices(broker, close_map_after, date, log_missing=True)
    snapshot = snapshot_account(broker, mark, date)
    snapshot_row = snapshot.to_record()
    if broker.action_account:
        snapshot_row["cash_receivable"] = broker.cash_receivable
        snapshot_row["pending_share_credit_qty"] = sum(broker.action_account.pending_credit.values())
        snapshot_row["locked_action_qty"] = sum(broker.action_account.locked.values())
    snapshot_row[COL_TRADE_DATE] = snapshot_row.pop("trade_date")
    run.daily_rows.append(snapshot_row)
    run.daily_position_snapshots.append(
        {
            "trade_date": str(date.date()),
            "positions": _snapshot_positions(
                broker,
                close_map=close_map_after,
                current_quote_validity=_build_current_quote_validity(
                    price_meta, codes=tuple(broker.positions), date_np=date_np
                ),
                execution_state_by_code=_build_execution_state(
                    price_meta, codes=tuple(broker.positions), date_np=date_np, constraints=run.constraints
                ),
            ),
        }
    )


def _run_broker_days(run: _BrokerExecution, *, check_cancelled: Callable[[], None] | None = None) -> None:
    entry_executor = BrokerEntryExecutor(run)
    exit_executor = BrokerExitExecutor(run)

    def phase(name: str):
        def execute(day: AccountDay) -> None:
            _run_broker_day(
                run,
                entry_executor=entry_executor,
                exit_executor=exit_executor,
                date=day.date,
                date_np=day.date_np,
                phase=name,
            )

        return execute

    run_account_days(
        broker=run.broker,
        trade_days=run.trade_days,
        phases=AccountPhases(
            open_exits=phase("open_exits"),
            open_entries=phase("open_entries"),
            close_exits=phase("close_exits"),
            close_entries=phase("close_entries"),
            same_day_exits=phase("intraday_exits"),
            snapshot=phase("snapshot"),
        ),
        check_cancelled=check_cancelled,
    )


def run_broker_portfolio(
    selection: SelectionBatch,
    quote_store: QuoteStore,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp],
    *,
    logger=None,
    run_id: str | None = None,
    log_dir=None,
    cfg=None,
    spec=None,
    execution_policy=None,
    risk_cfg=None,
    check_cancelled: Callable[[], None] | None = None,
) -> BrokerPortfolioResult:
    if check_cancelled is not None:
        check_cancelled()
    if cfg is None or spec is None or execution_policy is None:
        raise DataValidationError("run_broker_portfolio 需要显式传入 cfg/spec/execution_policy。")
    owned_logger = None
    if logger is None and run_id and log_dir:
        logger = get_run_logger(run_id, log_dir)
        owned_logger = logger
    try:
        if not isinstance(selection, SelectionBatch) or not len(selection.selected_rows):
            raise DataValidationError("SelectionBatch.selected_rows 为空，无法执行 broker 回测。")
        if not isinstance(quote_store, QuoteStore):
            raise DataValidationError("broker requires QuoteStore")
        if trade_days is None or len(trade_days) == 0:
            raise DataValidationError("trade_days 为空，无法执行 broker 回测。")
        prepared = _prepare_broker_execution(
            selection,
            quote_store,
            trade_days,
            cfg=cfg,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
            logger=logger,
        )
        if check_cancelled is not None:
            check_cancelled()
        if isinstance(prepared, BrokerPortfolioResult):
            return prepared
        schedule = getattr(cfg, "corporate_actions", None)
        if schedule is not None:
            from ..corporate_actions import CorporateActionAccount

            prepared.broker.action_account = CorporateActionAccount(schedule)
        _run_broker_days(prepared, check_cancelled=check_cancelled)
        return BrokerResultProjector(prepared).build()
    finally:
        close_run_logger_safely(owned_logger)


__all__ = ["run_broker_portfolio"]
