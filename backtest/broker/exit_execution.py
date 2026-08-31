"""Typed sell preparation and fill submission for the direct broker engine."""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from ..constraints import is_limit_locked, is_no_trade_day, max_trade_qty
from .execution_contracts import (
    BrokerExecutionState,
    build_price_map_for_codes,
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

    def _try_exit(
        self,
        *,
        code: str,
        price_type: str,
        date: pd.Timestamp,
        date_np: np.datetime64,
    ) -> None:
        state = self.state
        broker = state.broker
        requested_qty = broker.position_qty(code)
        if requested_qty <= 0:
            return
        meta = state.price_meta.get(code)
        if meta is None:
            record_skipped_execution(
                state,
                date=date,
                stock_code=code,
                side="sell",
                qty=requested_qty,
                price=None,
                reason="missing_price",
            )
            state.pending_exits[code] = "open"
            return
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
            state.pending_exits[code] = "open"
            return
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
            state.pending_exits[code] = "open"
            return

        constraints = state.constraints
        if constraints.enable_no_trade_day and is_no_trade_day(
            open_price=row.get("open"),
            high_price=row.get("high"),
            low_price=row.get("low"),
            close_price=row.get("close"),
            volume=row.get("volume"),
        ):
            record_skipped_execution(
                state,
                date=date,
                stock_code=code,
                side="sell",
                qty=requested_qty,
                price=price,
                reason="no_trade_day",
            )
            state.pending_exits[code] = "open"
            return
        if constraints.enable_limit and is_limit_locked(
            open_price=row.get("open"),
            high_price=row.get("high"),
            low_price=row.get("low"),
            close_price=row.get("close"),
            prev_close=get_prev_close(meta, idx),
            limit_up_pct=constraints.limit_up_pct,
            limit_down_pct=constraints.limit_down_pct,
            side="sell",
            stock_code=code,
            stock_name=row.get("stock_name"),
        ):
            record_skipped_execution(
                state,
                date=date,
                stock_code=code,
                side="sell",
                qty=requested_qty,
                price=price,
                reason="limit_locked",
            )
            state.pending_exits[code] = "open"
            return

        qty = requested_qty
        if constraints.enable_volume_limit and row.get("volume") is not None:
            max_qty = max_trade_qty(
                volume=row["volume"],
                participation_rate=constraints.max_participation_rate,
                lot_size=state.lot_size,
                stock_code=code,
                side="sell",
                position_qty=qty,
            )
            qty = min(qty, max_qty) if max_qty > 0 else 0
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
            state.pending_exits[code] = "open"
            return
        broker.sell(
            trade_date=str(date.date()),
            stock_code=code,
            price=price,
            qty=qty,
        )
        if broker.position_qty(code) > 0:
            state.pending_exits[code] = "open"

    def execute_exit_plans(
        self,
        plans: Sequence[TradePlan],
        *,
        date: pd.Timestamp,
        date_np: np.datetime64,
    ) -> None:
        exit_map: dict[str, str] = {}
        for plan in plans:
            if plan.stock_code not in exit_map:
                exit_map[plan.stock_code] = plan.exit_price_type
        for code, price_type in exit_map.items():
            self._try_exit(
                code=code,
                price_type=price_type,
                date=date,
                date_np=date_np,
            )

    def _process_pending_open_exits(
        self,
        *,
        date: pd.Timestamp,
        date_np: np.datetime64,
    ) -> set[str]:
        state = self.state
        pending_codes = tuple(sorted(state.pending_exits, key=str.casefold))
        state.pending_exits.clear()
        for code in pending_codes:
            self._try_exit(
                code=code,
                price_type="open",
                date=date,
                date_np=date_np,
            )
        return set(pending_codes)

    def process_open_exits(
        self,
        *,
        date: pd.Timestamp,
        date_np: np.datetime64,
    ) -> None:
        state = self.state
        pending_codes = self._process_pending_open_exits(date=date, date_np=date_np)
        plans = plans_for_phase(
            state.exits_by_date.get(date, ()),
            price_attr="exit_price_type",
            phase="open",
        )
        if pending_codes:
            plans = [plan for plan in plans if plan.stock_code not in pending_codes]
        if plans:
            self.execute_exit_plans(plans, date=date, date_np=date_np)

    def process_close_exits(
        self,
        *,
        date: pd.Timestamp,
        date_np: np.datetime64,
    ) -> None:
        plans = plans_for_phase(
            self.state.exits_by_date.get(date, ()),
            price_attr="exit_price_type",
            phase="close",
        )
        if plans:
            self.execute_exit_plans(plans, date=date, date_np=date_np)

    def process_intraday_exits(
        self,
        *,
        date: pd.Timestamp,
        date_np: np.datetime64,
    ) -> None:
        state = self.state
        if not state.allow_intraday:
            return
        plans = state.intraday_exits_by_date.get(date, ())
        if plans:
            self.execute_exit_plans(plans, date=date, date_np=date_np)

    def process_window_close(
        self,
        *,
        date: pd.Timestamp,
        date_np: np.datetime64,
    ) -> None:
        state = self.state
        broker = state.broker
        if date != state.last_trade_date or not broker.positions:
            return
        if state.force_close_mode == "tradable_only":
            for code in tuple(broker.positions):
                self._try_exit(
                    code=code,
                    price_type="close",
                    date=date,
                    date_np=date_np,
                )
            return
        if state.force_close_mode != "force":
            return
        final_close_map = build_price_map_for_codes(
            state.price_meta,
            codes=tuple(broker.positions),
            date_np=date_np,
            field="close",
        )
        for code, position in list(broker.positions.items()):
            if code not in final_close_map and position.last_price is not None:
                final_close_map[code] = position.last_price
                if state.logger:
                    state.logger.warning(
                        "force_close_missing_price code=%s date=%s fallback=last_price",
                        code,
                        str(date.date()),
                    )
            elif code not in final_close_map and state.logger:
                state.logger.warning(
                    "force_close_missing_price code=%s date=%s fallback=none",
                    code,
                    str(date.date()),
                )
        broker.close_all(
            trade_date=str(date.date()),
            price_map=final_close_map,
            note="forced_window_close",
        )


__all__ = ["BrokerExitExecutor"]
