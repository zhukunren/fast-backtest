"""Typed buy preparation and fill submission for the direct broker engine."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd

from trading.lot_rules import buy_qty_for_budget

from ..constraints import check_execution_quote, volume_limited_qty
from .engine import _finite_positive_price
from .execution_contracts import (
    BrokerExecutionState,
    EntryPreparation,
    PriceRow,
    QuantityPreparation,
    find_date_idx,
    get_exec_price,
    get_prev_close,
    get_price_row,
    plans_for_phase,
    record_skipped_execution,
)
from .plan import EntryRetryIntent, TradePlan
from .portfolio_allocator import allocate_code_weights


class BrokerEntryExecutor:
    """Apply buy-side constraints and commit accepted fills to ``SimpleBroker``."""

    def __init__(self, state: BrokerExecutionState) -> None:
        self.state = state

    def plans_for_phase(self, *, date: pd.Timestamp, phase: str) -> list[TradePlan | EntryRetryIntent]:
        state = self.state
        plans: list[TradePlan | EntryRetryIntent] = [
            *state.entries_by_date.get(date, ()),
            *state.retry_entries_by_date.get(date, ()),
        ]
        plans.sort(key=lambda item: (int(item.priority), item.stock_code))
        return plans_for_phase(plans, price_attr="entry_price_type", phase=phase)

    def _build_entry_scores(self, entries: Sequence[TradePlan | EntryRetryIntent]) -> np.ndarray | None:
        state = self.state
        if not state.score_col or state.score_values is None:
            return None
        rows = np.asarray([plan.signal_row for plan in entries], dtype=np.int64)
        if len(rows) and (rows.min() < 0 or rows.max() >= len(state.score_values)):
            return None
        converted = pd.to_numeric(pd.Series(state.score_values[rows]), errors="coerce")
        if converted.isna().any():
            return None
        return converted.to_numpy(dtype=np.float64, copy=False)

    def prepare_entry_context(self, plan: TradePlan | EntryRetryIntent, *, date_np: np.datetime64) -> EntryPreparation:
        state = self.state
        meta = state.price_meta.get(plan.stock_code)
        if meta is None:
            return EntryPreparation(None, None, "missing_price")
        idx = find_date_idx(meta, date_np)
        row = get_price_row(meta, idx)
        price = get_exec_price(meta, idx, plan.entry_price_type)
        if row is None:
            return EntryPreparation(None, None, "missing_price")
        if price is None:
            return EntryPreparation(row, None, "invalid_price")

        eligibility = meta.get("universe_eligible")
        allowed, reason = check_execution_quote(
            price=price,
            volume=row.get("volume"),
            prev_close=get_prev_close(meta, idx, constraints=state.constraints),
            constraints=state.constraints,
            side="buy",
            stock_code=plan.stock_code,
            stock_name=row.get("stock_name"),
            buy_eligible=eligibility is None or bool(eligibility[idx]),
            up_limit=row.get("up_limit"),
            down_limit=row.get("down_limit"),
        )
        return EntryPreparation(row, price, None if allowed else reason)

    def prepare_entry_quantity(
        self, plan: TradePlan | EntryRetryIntent, *, row: PriceRow, price: float, budget: float
    ) -> QuantityPreparation:
        state = self.state
        valid_price = _finite_positive_price(price)
        try:
            valid_budget = float(budget)
        except (TypeError, ValueError, OverflowError):
            return QuantityPreparation(0, "qty<=0")
        if valid_price is None or not np.isfinite(valid_budget) or valid_budget <= 0:
            return QuantityPreparation(0, "qty<=0")
        requested_qty = buy_qty_for_budget(
            plan.stock_code, budget=valid_budget, sizing_price=valid_price, lot_size=state.lot_size
        )
        if requested_qty <= 0:
            return QuantityPreparation(0, "below_lot_size")
        qty = volume_limited_qty(
            requested_qty,
            volume=row.get("volume"),
            constraints=state.constraints,
            lot_size=state.lot_size,
            stock_code=plan.stock_code,
            side="buy",
        )
        if qty <= 0:
            return QuantityPreparation(0, "volume_limit")
        return QuantityPreparation(qty, None)

    @staticmethod
    def _entry_cycle_signal_row(plan: TradePlan | EntryRetryIntent) -> int:
        if isinstance(plan, EntryRetryIntent):
            return int(plan.cycle_signal_row)
        return int(plan.signal_row)

    @staticmethod
    def _entry_is_retry(plan: TradePlan | EntryRetryIntent) -> bool:
        return isinstance(plan, EntryRetryIntent)

    def process_entries(
        self,
        entries: Sequence[TradePlan | EntryRetryIntent],
        *,
        date: pd.Timestamp,
        date_np: np.datetime64,
        equity_for_budget: float,
        invested_value: float,
        price_map_for_budget: Mapping[str, float],
    ) -> None:
        if not entries:
            return
        state = self.state
        broker = state.broker
        scores_today = self._build_entry_scores(entries)
        positions_left = state.max_positions - len(broker.positions) if state.max_positions > 0 else None
        if positions_left is not None and positions_left <= 0:
            return
        remaining_target = max(equity_for_budget * state.max_gross_exposure - invested_value, 0.0)
        cash_reserve = max(float(broker.cash) * float(state.cfg.portfolio.cash_buffer_pct), 0.0)
        available_cash = max(float(broker.cash) - cash_reserve, 0.0)
        remaining_buy_budget = min(available_cash, remaining_target)
        for entry_idx, plan in enumerate(entries):
            cycle_signal_row = self._entry_cycle_signal_row(plan)
            if self._entry_is_retry(plan) and cycle_signal_row in state.filled_entry_cycles:
                continue
            if broker.position_qty(plan.stock_code) > 0:
                record_skipped_execution(
                    state,
                    date=date,
                    stock_code=plan.stock_code,
                    side="buy",
                    qty=0,
                    price=None,
                    reason="already_holding",
                )
                continue
            positions_left = state.max_positions - len(broker.positions) if state.max_positions > 0 else None
            if (positions_left is not None and positions_left <= 0) or remaining_buy_budget <= 0:
                break
            remaining_indices = [
                idx
                for idx in range(entry_idx, len(entries))
                if not broker.position_qty(entries[idx].stock_code)
                and not (
                    self._entry_is_retry(entries[idx])
                    and self._entry_cycle_signal_row(entries[idx]) in state.filled_entry_cycles
                )
            ]
            slots_for_weights = positions_left if positions_left is not None else len(remaining_indices)
            remaining_scores = [scores_today[idx] for idx in remaining_indices] if scores_today is not None else None
            weights = allocate_code_weights(
                (entries[idx].stock_code for idx in remaining_indices),
                method=state.cfg.portfolio.position_size_method,
                scores=remaining_scores,
                max_positions=slots_for_weights if slots_for_weights > 0 else 0,
            )
            current_weight = float(weights[0][1]) if weights else 0.0
            if current_weight <= 0:
                continue
            preparation = self.prepare_entry_context(plan, date_np=date_np)
            if preparation.reason is not None:
                record_skipped_execution(
                    state,
                    date=date,
                    stock_code=plan.stock_code,
                    side="buy",
                    qty=0,
                    price=preparation.price,
                    reason=preparation.reason,
                )
                continue
            assert preparation.row is not None and preparation.price is not None
            budget = remaining_buy_budget * current_weight
            position = broker.positions.get(plan.stock_code)
            existing_value = 0.0
            if position is not None:
                ref_price = (
                    _finite_positive_price(price_map_for_budget.get(plan.stock_code))
                    or _finite_positive_price(position.last_price)
                    or preparation.price
                )
                existing_value = float(position.qty) * float(ref_price)
            remaining_allowance = max(equity_for_budget * state.max_single_position_pct - existing_value, 0.0)
            budget = min(budget, remaining_allowance)
            if budget <= 0:
                continue
            quantity = self.prepare_entry_quantity(plan, row=preparation.row, price=preparation.price, budget=budget)
            if quantity.qty <= 0:
                record_skipped_execution(
                    state,
                    date=date,
                    stock_code=plan.stock_code,
                    side="buy",
                    qty=0,
                    price=preparation.price,
                    reason=quantity.reason or "qty<=0",
                )
                continue
            cash_before = float(broker.cash)
            fill = broker.buy(
                trade_date=str(date.date()),
                stock_code=plan.stock_code,
                price=preparation.price,
                qty=quantity.qty,
                # Allocation sets requested shares; fees use the shared cash
                # pool, still bounded by exposure and the single-position cap.
                cash_budget=min(remaining_buy_budget, remaining_allowance),
            )
            if fill is not None:
                state.filled_entry_cycles.add(cycle_signal_row)
                remaining_buy_budget = max(remaining_buy_budget - max(cash_before - float(broker.cash), 0.0), 0.0)


__all__ = ["BrokerEntryExecutor"]
