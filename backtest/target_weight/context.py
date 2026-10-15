"""Causal market and actual-account snapshots for target-weight decisions."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, cast

import numpy as np
import pandas as pd

from backtest.broker.engine import SimpleBroker
from backtest.broker.engine_primitives import finite_positive_price
from backtest.decisions.contracts import TargetWeightProgramDecision
from backtest.panel_native import PanelIndex, QuoteStore
from core.exceptions import DataValidationError
from strategies.portfolio import TargetWeightContext


@dataclass(frozen=True, slots=True)
class AccountMark:
    equity: float
    prices: Mapping[str, float]
    stale_codes: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "prices", MappingProxyType(dict(self.prices)))
        object.__setattr__(self, "stale_codes", tuple(self.stale_codes))


def _decision_day(day: object) -> pd.Timestamp:
    value = pd.Timestamp(cast(Any, day))
    if pd.isna(value) or value.tz is not None or value != value.normalize():
        raise DataValidationError("account snapshot requires a timezone-naive trading date")
    return value


def _date_rows(index: PanelIndex, day: pd.Timestamp) -> np.ndarray:
    dates = index.unique_trade_dates
    value = np.datetime64(day, "ns")
    date_id = int(np.searchsorted(dates, value))
    if date_id == len(dates) or dates[date_id] != value:
        return np.empty(0, dtype=np.int64)
    return index.date_rows(date_id)


def mark_account(broker: SimpleBroker, quotes: QuoteStore, day: object, *, column: str) -> AccountMark:
    """Value actual positions using this phase's quotes and prior account marks."""
    timestamp = _decision_day(day)
    if column not in {"open", "close"}:
        raise DataValidationError("target-weight valuation phase must use open or close")
    if not math.isfinite(broker.cash) or broker.cash < 0:
        raise DataValidationError("broker cash must be finite and non-negative")
    try:
        source = quotes.column(column)
    except KeyError as exc:
        raise DataValidationError(f"valuation requires quote column {column!r}") from exc
    prices: dict[str, float] = {}
    stale: list[str] = []
    for code in sorted(broker.positions, key=str.casefold):
        position = broker.positions[code]
        if position.qty < 0 or not math.isfinite(position.qty) or int(position.qty) != position.qty:
            raise DataValidationError(f"broker position quantity must be a non-negative integer: {code}")
        if position.qty == 0:
            continue
        if position.last_date is not None and pd.Timestamp(position.last_date) > timestamp:
            raise DataValidationError(f"broker position contains a future account mark: {code}")
        try:
            row = quotes.position(code, timestamp)
        except KeyError:
            row = -1
        price = finite_positive_price(source[row]) if row >= 0 else None
        if price is None:
            price = finite_positive_price(position.last_price)
            if price is None:
                raise DataValidationError(f"non-zero position has no valid current or historical mark: {code}")
            stale.append(code)
        prices[code] = price
    try:
        equity = broker.mark_to_market(prices, trade_date=timestamp.date().isoformat())
    except (OverflowError, ValueError) as exc:
        raise DataValidationError("broker equity must be finite and non-negative") from exc
    if not math.isfinite(equity) or equity < 0:
        raise DataValidationError("broker equity must be finite and non-negative")
    return AccountMark(equity=float(equity), prices=prices, stale_codes=tuple(stale))


def build_decision_context(
    program: TargetWeightProgramDecision,
    broker: SimpleBroker,
    day: object,
    *,
    execution_date: pd.Timestamp | None,
    last_target_weights: Mapping[str, float],
    execution_feedback: tuple[Mapping[str, object], ...] = (),
) -> TargetWeightContext:
    """Build a detached close snapshot without copying or exposing full history."""
    timestamp = _decision_day(day)
    calendar = program.trade_days
    position = int(calendar.searchsorted(timestamp))
    if position == len(calendar) or calendar[position] != timestamp:
        raise DataValidationError("decision date is not in the official trading calendar")
    next_day = calendar[position + 1] if position + 1 < len(calendar) else None
    if execution_date is not None and _decision_day(execution_date) != next_day:
        raise DataValidationError("execution_date must be the next official trading session")
    panel = program.price_panel
    store = program.column_store
    columns = sorted(set(panel.columns) | set(store.names), key=str.casefold)
    generated = {"quote_available", "new_buy_eligible", "mark_price_stale"}
    required = set(program.plan.mode_contract.get("input_fields", ()))
    missing = sorted(required - set(columns) - generated, key=str.casefold)
    if missing:
        raise DataValidationError(f"TARGET_WEIGHT_INPUT_FIELDS are missing from the feature snapshot: {missing}")
    rows = _date_rows(panel.index, timestamp)
    frame = pd.DataFrame({name: store.column(name)[rows] for name in columns})
    frame["quote_available"] = True
    mask = panel.universe_eligible
    frame["new_buy_eligible"] = True if mask is None else mask[rows]
    held_codes = sorted((code for code, pos in broker.positions.items() if pos.qty != 0), key=str.casefold)
    missing_codes = sorted(set(held_codes) - set(frame["stock_code"]), key=str.casefold)
    if missing_codes:
        # Missing quotes are explicit rows; historical OHLCV is never carried
        # forward as a fabricated current bar.
        unavailable = pd.DataFrame(
            {"stock_code": missing_codes, "trade_date": timestamp, "quote_available": False, "new_buy_eligible": False}
        )
        construction = program.plan.mode_contract["portfolio_construction"]
        if construction["allocation_method"] != "custom":
            eligibility = construction["eligibility_col"]
            # These account-only rows have no current feature observation and
            # cannot be allocation candidates. Keep the declared boolean mask
            # boolean instead of allowing concat to introduce NaN/object dtype.
            # Invalid masks on actual market rows still fail provider checks.
            if pd.api.types.is_bool_dtype(frame[eligibility].dtype):
                unavailable[eligibility] = False
        frame = (
            unavailable.reindex(columns=frame.columns)
            if frame.empty
            else pd.concat([frame, unavailable], ignore_index=True)
        )
    mark = mark_account(broker, program.quote_store, timestamp, column="close")
    frame["mark_price_stale"] = frame["stock_code"].isin(mark.stale_codes)
    frame = frame.sort_values("stock_code", kind="stable").reset_index(drop=True)
    quantities = {code: int(broker.positions[code].qty) for code in held_codes}
    weights = (
        {code: quantities[code] * mark.prices[code] / mark.equity for code in held_codes} if mark.equity > 0 else {}
    )
    return TargetWeightContext(
        trade_date=timestamp,
        market_slice=frame,
        last_target_weights=last_target_weights,
        actual_weights=weights,
        parameters=program.parameters,
        positions=quantities,
        sellable_quantities={
            code: broker.sellable_qty(code, trade_date=timestamp.date().isoformat()) for code in held_codes
        },
        average_costs={code: float(broker.positions[code].avg_cost) for code in held_codes},
        mark_prices={code: mark.prices[code] for code in held_codes},
        cash=float(broker.cash),
        equity=mark.equity,
        execution_date=execution_date,
        policy=program.policy,
        execution_feedback=execution_feedback,
    )


__all__ = ["AccountMark", "build_decision_context", "mark_account"]
