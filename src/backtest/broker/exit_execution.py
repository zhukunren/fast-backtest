"""Typed sell preparation and fill submission for the direct broker engine."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from ..constraints import check_execution_quote, volume_limited_qty
from ..execution_semantics import EXIT_RETRY_PRICE_TYPE
from .execution_contracts import (
    BrokerExecutionState,
    find_date_idx,
    get_exec_price,
    get_prev_close,
    get_price_row,
    get_raw_exec_price,
    plans_for_phase,
    record_skipped_execution,
)
from .plan import TradePlan


class BrokerExitExecutor:
    """Apply sell-side constraints and commit accepted fills to ``SimpleBroker``."""

    def __init__(self, state: BrokerExecutionState) -> None:
        self.state = state

    def _try_exit(self, *, code: str, price_type: str, date: pd.Timestamp, date_np: np.datetime64) -> None:
        state = self.state
        requested_qty = state.broker.position_qty(code)
        if requested_qty <= 0:
            return
        remaining_qty = self._sell_held_position(
            code=code, price_type=price_type, date=date, date_np=date_np, requested_qty=requested_qty
        )
        if remaining_qty > 0:
            state.pending_exits.add(code)

    def _sell_held_position(
        self, *, code: str, price_type: str, date: pd.Timestamp, date_np: np.datetime64, requested_qty: int
    ) -> int:
        state = self.state
        meta = state.price_meta.get(code)
        if meta is None:
            record_skipped_execution(
                state, date=date, stock_code=code, side="sell", qty=requested_qty, price=None, reason="missing_price"
            )
            return requested_qty
        idx = find_date_idx(meta, date_np)
        row = get_price_row(meta, idx)
        price = get_exec_price(meta, idx, price_type)
        raw_price = get_raw_exec_price(meta, idx, price_type)
        if row is None:
            record_skipped_execution(
                state,
                date=date,
                stock_code=code,
                side="sell",
                qty=requested_qty,
                price=raw_price,
                reason="missing_price",
            )
            return requested_qty
        if price is None:
            record_skipped_execution(
                state,
                date=date,
                stock_code=code,
                side="sell",
                qty=requested_qty,
                price=raw_price,
                reason="invalid_price",
            )
            return requested_qty

        constraints = state.constraints
        allowed, reason = check_execution_quote(
            price=price,
            volume=row.get("volume"),
            prev_close=get_prev_close(meta, idx, constraints=constraints),
            constraints=constraints,
            side="sell",
            stock_code=code,
            stock_name=row.get("stock_name"),
            up_limit=row.get("up_limit"),
            down_limit=row.get("down_limit"),
        )
        if not allowed:
            record_skipped_execution(
                state, date=date, stock_code=code, side="sell", qty=requested_qty, price=price, reason=reason
            )
            return requested_qty

        qty = volume_limited_qty(
            requested_qty,
            volume=row.get("volume"),
            constraints=constraints,
            lot_size=state.lot_size,
            stock_code=code,
            side="sell",
            position_qty=requested_qty,
        )
        if qty <= 0:
            record_skipped_execution(
                state,
                date=date,
                stock_code=code,
                side="sell",
                qty=requested_qty,
                price=price,
                reason="volume_limit" if constraints.enable_volume_limit else "qty<=0",
            )
            return requested_qty
        state.broker.sell(trade_date=str(date.date()), stock_code=code, price=price, qty=qty)
        return state.broker.position_qty(code)

    def execute_exit_plans(self, plans: Sequence[TradePlan], *, date: pd.Timestamp, date_np: np.datetime64) -> None:
        exit_map: dict[str, str] = {}
        for plan in plans:
            if plan.stock_code not in exit_map:
                exit_map[plan.stock_code] = plan.exit_price_type
        for code, price_type in exit_map.items():
            self._try_exit(code=code, price_type=price_type, date=date, date_np=date_np)

    def _process_pending_open_exits(self, *, date: pd.Timestamp, date_np: np.datetime64) -> set[str]:
        state = self.state
        pending_codes = state.pending_exits.copy()
        state.pending_exits.clear()
        for code in sorted(pending_codes, key=str.casefold):
            self._try_exit(code=code, price_type=EXIT_RETRY_PRICE_TYPE, date=date, date_np=date_np)
        return pending_codes

    def process_open_exits(self, *, date: pd.Timestamp, date_np: np.datetime64) -> None:
        state = self.state
        pending_codes = self._process_pending_open_exits(date=date, date_np=date_np)
        plans = plans_for_phase(state.exits_by_date.get(date, ()), price_attr="exit_price_type", phase="open")
        if pending_codes:
            plans = [plan for plan in plans if plan.stock_code not in pending_codes]
        if plans:
            self.execute_exit_plans(plans, date=date, date_np=date_np)

    def process_close_exits(self, *, date: pd.Timestamp, date_np: np.datetime64) -> None:
        plans = plans_for_phase(self.state.exits_by_date.get(date, ()), price_attr="exit_price_type", phase="close")
        if plans:
            self.execute_exit_plans(plans, date=date, date_np=date_np)

    def process_intraday_exits(self, *, date: pd.Timestamp, date_np: np.datetime64) -> None:
        state = self.state
        if not state.allow_intraday:
            return
        plans = state.intraday_exits_by_date.get(date, ())
        if plans:
            self.execute_exit_plans(plans, date=date, date_np=date_np)


__all__ = ["BrokerExitExecutor"]
