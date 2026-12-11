"""Build synthetic risk fills for independently funded portfolio slots."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import dataclass, field
from functools import partial
from typing import Any, cast

import pandas as pd

from backtest.broker.shadow_costs import build_shadow_strategy_fills_frame as _strategy_fills_frame
from backtest.broker.shadow_costs import build_shadow_strategy_rejections_frame as _strategy_rejections_frame
from backtest.broker.slot_risk_primitives import RiskDayContext as _RiskDayContext
from backtest.broker.slot_risk_primitives import SlotShadowState as _SlotShadowState
from backtest.broker.slot_risk_primitives import build_risk_day_context as _build_risk_day_context
from backtest.broker.slot_risk_primitives import build_slot_snapshot_by_date as _build_slot_snapshot_by_date
from backtest.broker.slot_risk_primitives import normalize_strategy_slot_fills as _normalize_strategy_slot_fills
from backtest.broker.slot_risk_primitives import overlay_snapshot_execution_quote as _overlay_snapshot_execution_quote
from backtest.broker.slot_risk_primitives import trade_price as _trade_price
from backtest.broker.slot_risk_primitives import valuation_price as _valuation_price
from backtest.constraints import RiskQuotePolicy
from backtest.ledger_contracts import SLOT_FILL_COLUMNS, Side, validate_risk_event_links
from backtest.netvalue.slot_rebalance import CashReentryPoint, finish_cash_steps, run_rebalanced_slots
from backtest.risk.execution import RiskOrderRules
from backtest.risk.ledger import RiskLedgerDayResult, RiskLedgerReplay, prepare_risk_days
from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError

_USE_RISK_COST_CONFIG = object()
_MONEY_TOTALS = ("commission", "stamp_tax", "slippage_cost", "fee_cost", "total_cost")
_RISK_FILL_COLUMNS = (*SLOT_FILL_COLUMNS, "before_ratio", "after_ratio", "risk_reason", "risk_state", "dd_state")


@dataclass(frozen=True, slots=True)
class SlotBrokerRiskFillResult:
    fills_df: pd.DataFrame
    strategy_fills_df: pd.DataFrame
    strategy_rejections_df: pd.DataFrame
    daily_accounting_by_slot: dict[str, pd.DataFrame]
    risk_events_df: pd.DataFrame
    corporate_actions: tuple[dict, ...] = ()
    terminal_marks_by_slot: dict[str, dict[str, tuple[object, float]]] = field(default_factory=dict)


def _record_daily_accounting(
    day: _RiskDayContext,
    state: _SlotShadowState,
    accounting: RiskLedgerDayResult,
    *,
    cash_transfer: float | None = None,
    cash_rebalanced: bool = False,
) -> None:
    snapshot = accounting.snapshot
    previous_equity = (
        float(cast(Any, state.daily_rows[-1]["equity"])) if state.daily_rows else float(state.initial_capital)
    )
    previous_equity += cash_transfer or 0.0
    charges = accounting.risk_totals
    strategy_charges = accounting.strategy_totals
    snapshot_row = snapshot.to_record()
    snapshot_row[COL_TRADE_DATE] = snapshot_row.pop("trade_date")
    snapshot_row.update(
        {
            "slot_id": day.slot_id,
            "shares": int(sum(state.quantities.values())),
            "position_value_abs": snapshot.position_value,
            "daily_return": snapshot.equity / previous_equity - 1.0 if previous_equity else 0.0,
            **{f"risk_{name}": float(value) if name in _MONEY_TOTALS else value for name, value in charges.items()},
            **{
                f"strategy_{name}": float(strategy_charges[name]) if name in _MONEY_TOTALS else strategy_charges[name]
                for name in (*_MONEY_TOTALS, "buy_count", "sell_count")
            },
        }
    )
    state.daily_rows.append(snapshot_row)
    if cash_transfer is not None:
        snapshot_row["cash_transfer"] = cash_transfer
        snapshot_row["cash_rebalanced"] = cash_rebalanced


def _execution_quote(
    day: _RiskDayContext, code: str, side: Side, *, quote_policy: RiskQuotePolicy
) -> tuple[float, str | None]:
    rejection = quote_policy.rejection(day.raw_positions.get(code, {}), stock_code=code, side=side)
    if rejection is not None:
        return 0.0, rejection
    price = _trade_price(day, code)
    return price, None if price > 0 else "missing_price"


def _iter_slot_risk_rows(
    *,
    slot_id: str,
    raw_df: pd.DataFrame,
    risk_df: pd.DataFrame,
    strategy_fills_df: pd.DataFrame | None,
    state: _SlotShadowState,
    rules: RiskOrderRules,
    strategy_cost_cfg: Any,
    quote_policy: RiskQuotePolicy,
    quote_resolver: Any,
    synchronize: bool = False,
    order_state: _SlotShadowState | None = None,
) -> Generator[CashReentryPoint, None, None]:
    fills_by_date = _normalize_strategy_slot_fills(strategy_fills_df)
    snapshots_by_date = _build_slot_snapshot_by_date(
        raw_df, require_pre_close=bool(getattr(quote_policy.trade_constraints, "require_pre_close", False))
    )
    _overlay_snapshot_execution_quote(snapshots_by_date, quote_resolver=quote_resolver)
    work, raw_util_col = prepare_risk_days(
        risk_df, invalid_date_message=f"{slot_id}: risk processed trade_date 存在 NaT。"
    )
    replay = RiskLedgerReplay(
        rules,
        strategy_cost_cfg=strategy_cost_cfg,
        valuation_price=_valuation_price,
        trade_price=_trade_price,
        execution_quote=partial(_execution_quote, quote_policy=quote_policy),
        mark_column="mark_price",
        fallback_column="close",
        slot_id=slot_id,
    )
    previous_date = None
    had_position = False
    entry_dates = set()
    if synchronize and "reentry_requested" in raw_df:
        entry_dates = set(pd.to_datetime(raw_df.loc[raw_df["reentry_requested"], COL_TRADE_DATE]).dt.normalize())
    for _, row in work.iterrows():
        trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
        point = None
        if synchronize and trade_date != previous_date:
            if state.action_account:
                replay.settle_actions(state, str(trade_date.date()))
            point = CashReentryPoint(
                str(trade_date.date()),
                state.cash,
                not any(state.quantities.values()),
                trade_date in entry_dates
                or any(fill.get("side") == "buy" for fill in fills_by_date.get(trade_date, [])),
                had_position=had_position,
            )
            yield point
            state.cash = point.cash
            previous_date = trade_date
            had_position = False
        if order_state is not None:
            state.next_order_idx = order_state.next_order_idx
        day = _build_risk_day_context(
            slot_id=slot_id, row=row, raw_positions=snapshots_by_date.get(trade_date, {}), raw_util_col=raw_util_col
        )
        accounting = replay.advance(state, day, fills_by_date.get(trade_date, []))
        had_position = had_position or accounting.had_strategy_position
        _record_daily_accounting(
            day,
            state,
            accounting,
            cash_transfer=point.transfer if point is not None else (0.0 if synchronize else None),
            cash_rebalanced=point.rebalanced if point is not None else False,
        )
        if order_state is not None:
            order_state.next_order_idx = state.next_order_idx


def build_slot_broker_risk_fill_result(
    *,
    raw_processed_dfs: dict[str, pd.DataFrame] | None,
    risk_processed_dfs: dict[str, pd.DataFrame] | None,
    strategy_fills_dfs: dict[str, pd.DataFrame] | None,
    initial_slot_capital: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    strategy_cost_cfg: Any = _USE_RISK_COST_CONFIG,
    starting_order_index: int = 1,
    trade_constraints: Any = None,
    require_buy_eligibility: bool = False,
    quote_resolver: Any = None,
    rebalance_on_reentry: bool = False,
    corporate_actions=None,
    enforce_t1: bool = False,
) -> SlotBrokerRiskFillResult:
    if not isinstance(raw_processed_dfs, dict) or not isinstance(risk_processed_dfs, dict):
        return SlotBrokerRiskFillResult(
            fills_df=pd.DataFrame(),
            strategy_fills_df=pd.DataFrame(),
            strategy_rejections_df=pd.DataFrame(),
            daily_accounting_by_slot={},
            risk_events_df=pd.DataFrame(),
        )
    strategy_fills = strategy_fills_dfs if isinstance(strategy_fills_dfs, dict) else {}
    resolved_strategy_cost_cfg = cost_cfg if strategy_cost_cfg is _USE_RISK_COST_CONFIG else strategy_cost_cfg
    state = _SlotShadowState(
        cash=float(initial_slot_capital),
        initial_capital=float(initial_slot_capital),
        next_order_idx=int(starting_order_index),
    )
    daily_accounting_by_slot: dict[str, pd.DataFrame] = {}
    quote_policy = RiskQuotePolicy(trade_constraints, require_buy_eligibility=require_buy_eligibility)
    rules = RiskOrderRules(
        lot_size, allow_partial_fill, cost_cfg, trade_constraints, report_unfilled=True, enforce_t1=enforce_t1
    )
    slot_states: dict[str, _SlotShadowState] = {}
    streams = {}
    for slot_id, raw_df in sorted(raw_processed_dfs.items(), key=lambda item: str(item[0]).casefold()):
        if not isinstance(raw_df, pd.DataFrame) or raw_df.empty:
            continue
        risk_df = risk_processed_dfs.get(slot_id)
        if not isinstance(risk_df, pd.DataFrame) or risk_df.empty or "effective_position_ratio" not in risk_df.columns:
            continue
        slot_state = _SlotShadowState(
            cash=float(initial_slot_capital),
            initial_capital=float(initial_slot_capital),
            next_order_idx=state.next_order_idx,
        )
        slot_states[str(slot_id)] = slot_state
        if corporate_actions is not None:
            from backtest.corporate_actions import CorporateActionAccount

            slot_state.action_account = CorporateActionAccount(corporate_actions)
        steps = _iter_slot_risk_rows(
            slot_id=str(slot_id),
            raw_df=raw_df,
            risk_df=risk_df,
            strategy_fills_df=strategy_fills.get(slot_id),
            state=slot_state,
            rules=rules,
            strategy_cost_cfg=resolved_strategy_cost_cfg,
            quote_policy=quote_policy,
            quote_resolver=quote_resolver,
            synchronize=rebalance_on_reentry,
            order_state=state if rebalance_on_reentry else None,
        )
        if rebalance_on_reentry:
            streams[str(slot_id)] = steps
        else:
            finish_cash_steps(steps)
            state.next_order_idx = slot_state.next_order_idx
    if rebalance_on_reentry:
        if len(streams) != len(raw_processed_dfs):
            raise DataValidationError("rebalance_on_reentry requires a risk ledger for every configured slot.")
        run_rebalanced_slots(streams)
    for slot_id, slot_state in slot_states.items():
        state.rows.extend(slot_state.rows)
        state.strategy_rows.extend(slot_state.strategy_rows)
        state.strategy_rejections.extend(slot_state.strategy_rejections)
        state.risk_events.extend(slot_state.risk_events)
        daily_accounting_by_slot[str(slot_id)] = (
            pd.DataFrame(slot_state.daily_rows) if slot_state.daily_rows else pd.DataFrame()
        )
    risk_events_df = pd.DataFrame(state.risk_events) if state.risk_events else pd.DataFrame()
    validate_risk_event_links(risk_events_df.to_dict(orient="records"), state.rows)
    return SlotBrokerRiskFillResult(
        fills_df=pd.DataFrame(state.rows, columns=_RISK_FILL_COLUMNS),
        strategy_fills_df=_strategy_fills_frame(cast(list[dict[str, Any]], state.strategy_rows)),
        strategy_rejections_df=_strategy_rejections_frame(cast(list[dict[str, Any]], state.strategy_rejections)),
        daily_accounting_by_slot=daily_accounting_by_slot,
        risk_events_df=risk_events_df,
        corporate_actions=tuple(
            {**row, "slot_id": name}
            for name, slot in sorted(slot_states.items(), key=lambda item: str(item[0]).casefold())
            if slot.action_account
            for row in slot.action_account.journal
        ),
        terminal_marks_by_slot={
            slot_id: {
                code: (slot.daily_rows[-1][COL_TRADE_DATE], slot.last_prices[code])
                for code, quantity in slot.quantities.items()
                if quantity > 0
            }
            for slot_id, slot in slot_states.items()
            if slot.daily_rows
        },
    )


def build_slot_broker_risk_fills(
    *,
    raw_processed_dfs: dict[str, pd.DataFrame] | None,
    risk_processed_dfs: dict[str, pd.DataFrame] | None,
    strategy_fills_dfs: dict[str, pd.DataFrame] | None,
    initial_slot_capital: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    strategy_cost_cfg: Any = _USE_RISK_COST_CONFIG,
    starting_order_index: int = 1,
    trade_constraints: Any = None,
    require_buy_eligibility: bool = False,
    quote_resolver: Any = None,
) -> pd.DataFrame:
    return build_slot_broker_risk_fill_result(
        raw_processed_dfs=raw_processed_dfs,
        risk_processed_dfs=risk_processed_dfs,
        strategy_fills_dfs=strategy_fills_dfs,
        initial_slot_capital=initial_slot_capital,
        lot_size=lot_size,
        allow_partial_fill=allow_partial_fill,
        cost_cfg=cost_cfg,
        strategy_cost_cfg=strategy_cost_cfg,
        starting_order_index=starting_order_index,
        trade_constraints=trade_constraints,
        require_buy_eligibility=require_buy_eligibility,
        quote_resolver=quote_resolver,
    ).fills_df


__all__ = ["SlotBrokerRiskFillResult", "build_slot_broker_risk_fill_result", "build_slot_broker_risk_fills"]
