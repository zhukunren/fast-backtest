"""Shared daily replay and valuation for risk shadow ledgers."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Generic, Protocol, TypeVar, cast

import pandas as pd

from backtest.broker.engine_primitives import T1Settlement
from backtest.broker.shadow_costs import apply_shadow_strategy_fills
from backtest.costs import fill_totals
from backtest.ledger_contracts import DailySnapshot, Side
from backtest.risk.execution import (
    RiskOrderRules,
    desired_risk_quantities,
    reconcile_risk_positions,
    strategy_buy_guard,
)
from backtest.risk.fill_metadata import append_risk_event, append_strategy_rejection_events
from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError


class _MarkedLedger(Protocol):
    cash: float
    initial_capital: float
    last_prices: dict[str, float]
    action_account: Any

    @property
    def qty(self) -> dict[str, int]: ...


class _ReplayLedger(_MarkedLedger, Protocol):
    next_order_idx: int
    rows: list[dict[str, Any]]
    risk_events: list[dict[str, Any]]
    strategy_rows: list[dict[str, Any]]
    strategy_rejections: list[dict[str, Any]]


class _RiskDay(Protocol):
    @property
    def trade_date(self) -> pd.Timestamp: ...

    @property
    def trade_date_text(self) -> str: ...

    @property
    def raw_positions(self) -> dict[str, dict[str, Any]]: ...

    @property
    def raw_ratio(self) -> float: ...

    @property
    def effective_ratio(self) -> float: ...

    @property
    def risk_state(self) -> str: ...

    @property
    def dd_state(self) -> str: ...

    @property
    def risk_reason(self) -> str: ...

    @property
    def note(self) -> str: ...


_LedgerT = TypeVar("_LedgerT", bound=_ReplayLedger)
_DayT = TypeVar("_DayT", bound=_RiskDay)


@dataclass(frozen=True, slots=True)
class RiskLedgerDayResult:
    snapshot: DailySnapshot
    risk_totals: dict[str, float | int]
    strategy_totals: dict[str, float | int]
    had_strategy_position: bool


@dataclass(slots=True)
class RiskLedgerReplay(Generic[_LedgerT, _DayT]):
    """Apply the same ordered daily stages to one portfolio or one funded slot."""

    rules: RiskOrderRules
    strategy_cost_cfg: Any
    valuation_price: Callable[[_LedgerT, _DayT, str], float]
    trade_price: Callable[[_DayT, str], float]
    execution_quote: Callable[[_DayT, str, Side], tuple[float, str | None]]
    mark_column: str
    fallback_column: str
    slot_id: str | None = None
    _previous_state: tuple[str, str] = field(default=("NORMAL", "NORMAL"), init=False)
    _has_prior_risk_reduction: bool = field(default=False, init=False)
    _settlement: T1Settlement = field(default_factory=T1Settlement, init=False)

    def settle_actions(self, ledger: _LedgerT, date: str) -> None:
        account = getattr(ledger, "action_account", None)
        if account is None:
            return

        def accrue(event, bonus):
            ledger.qty[event.code] = ledger.qty.get(event.code, 0) + bonus
            if event.code in ledger.last_prices:
                ledger.last_prices[event.code] = (ledger.last_prices[event.code] - float(event.cash)) / (
                    1 + float(event.bonus)
                )

        ledger.cash += account.open_day(date, accrue)

    def advance(
        self,
        ledger: _LedgerT,
        day: _DayT,
        fills: list[dict[str, Any]],
        *,
        reported_ratios: tuple[Any, Any] | None = None,
    ) -> RiskLedgerDayResult:
        self.settle_actions(ledger, day.trade_date_text)
        settlement = self._settlement if self.rules.enforce_t1 else None
        if settlement is not None:
            settlement.advance(day.trade_date_text)
        event_prefix = self.slot_id or ""
        current_state = (day.risk_state, day.dd_state)
        if current_state != self._previous_state:
            # Portfolio state events report the input ratios, even when replay uses normalized values.
            before_ratio, after_ratio = (
                (float(reported_ratios[0] or 0.0), float(reported_ratios[1] or 0.0))
                if reported_ratios is not None
                else (day.raw_ratio, day.effective_ratio)
            )
            append_risk_event(
                ledger.risk_events,
                day,
                event_prefix=event_prefix,
                event_type="state_transition",
                before_ratio=before_ratio,
                after_ratio=after_ratio,
                reason=str(day.risk_reason or "risk state transition"),
                note=str(day.note or ""),
            )
        self._previous_state = current_state

        rejected_start = len(ledger.strategy_rejections)
        strategy_rows = apply_shadow_strategy_fills(
            ledger,
            fills,
            cost_cfg=self.strategy_cost_cfg,
            lot_size=self.rules.lot_size,
            allow_partial_fill=self.rules.allow_partial_fill,
            buy_guard=strategy_buy_guard(
                ledger,
                day,
                has_prior_risk_reduction=self._has_prior_risk_reduction,
                valuation_price=self.valuation_price,
            ),
            rejections=ledger.strategy_rejections,
            settlement=settlement,
        )
        rejected_rows = ledger.strategy_rejections[rejected_start:]
        if self.slot_id is not None:
            for row in (*strategy_rows, *rejected_rows):
                row["slot_id"] = str(row.get("slot_id", self.slot_id) or self.slot_id)
        append_strategy_rejection_events(ledger.risk_events, day, rejected_rows, event_prefix=event_prefix)
        ledger.strategy_rows.extend(strategy_rows)
        had_strategy_position = self.slot_id is not None and (
            any(ledger.qty.values()) or any(fill.get("side") == "buy" for fill in strategy_rows)
        )

        emitted_start = len(ledger.rows)
        position_label = self.slot_id if self.slot_id is not None else "broker"
        reduced = reconcile_risk_positions(
            ledger,
            day,
            desired_risk_quantities(
                ledger,
                day,
                lot_size=self.rules.lot_size,
                valuation_price=self.valuation_price,
                trade_price=self.trade_price,
                cost_cfg=self.rules.cost_cfg,
                failure_message=lambda: f"{position_label} {day.trade_date_text}: 风控目标无法同时满足非负现金与仓位上限。",
            ),
            rules=self.rules,
            execution_quote=partial(self.execution_quote, day),
            valuation_price=self.valuation_price,
            event_prefix=event_prefix,
            settlement=settlement,
        )
        self._has_prior_risk_reduction |= bool(reduced)
        risk_rows = ledger.rows[emitted_start:]
        if self.slot_id is not None:
            for fill in risk_rows:
                fill.update(
                    slot_id=self.slot_id,
                    stock_name=day.raw_positions.get(str(fill["stock_code"]), {}).get("stock_name", ""),
                    exec_price_type="close",
                )

        if getattr(ledger, "action_account", None):
            ledger.cash += ledger.action_account.close_day(day.trade_date_text, lambda code: ledger.qty.get(code, 0))
        snapshot = daily_risk_snapshot(
            ledger,
            trade_date=day.trade_date,
            positions=day.raw_positions,
            mark_column=self.mark_column,
            fallback_column=self.fallback_column,
        )
        return RiskLedgerDayResult(snapshot, fill_totals(risk_rows), fill_totals(strategy_rows), had_strategy_position)


def prepare_risk_days(frame: pd.DataFrame, *, invalid_date_message: str) -> tuple[pd.DataFrame, str]:
    work = frame.copy()
    work[COL_TRADE_DATE] = pd.to_datetime(work[COL_TRADE_DATE], errors="coerce").dt.normalize()
    if work[COL_TRADE_DATE].isna().any():
        raise DataValidationError(invalid_date_message)
    work = work.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    raw_util_col = "utilization_rate_raw" if "utilization_rate_raw" in work.columns else "utilization_rate"
    return work, raw_util_col


def normalize_fill_columns(fills: pd.DataFrame | None, *, require_cash_delta: bool) -> pd.DataFrame:
    normalized = fills.copy() if isinstance(fills, pd.DataFrame) else pd.DataFrame()
    if normalized.empty:
        return normalized
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="coerce").dt.normalize()
    normalized["stock_code"] = normalized["stock_code"].astype(str).str.strip()
    normalized["side"] = normalized["side"].astype(str).str.strip().str.lower()
    normalized["qty"] = pd.to_numeric(normalized["qty"], errors="coerce").fillna(0).astype(int)
    cash_delta = normalized["cash_delta"] if require_cash_delta else normalized.get("cash_delta")
    normalized["cash_delta"] = pd.to_numeric(cash_delta, errors="coerce") if cash_delta is not None else None
    return normalized


def ordered_strategy_fills(frame: pd.DataFrame, *, sequence_columns: tuple[str, ...]) -> pd.DataFrame:
    if "source" in frame.columns:
        source = frame["source"].astype(str).str.strip().str.lower()
        frame = frame.loc[source.ne("risk")]
    return frame.sort_values(["trade_date", *sequence_columns], kind="mergesort").reset_index(drop=True)


def group_fills_by_date(frame: pd.DataFrame) -> dict[pd.Timestamp, list[dict[str, Any]]]:
    grouped: dict[pd.Timestamp, list[dict[str, Any]]] = defaultdict(list)
    for _, row in frame.iterrows():
        trade_date = row.get("trade_date")
        if pd.notna(trade_date):
            grouped[pd.Timestamp(trade_date).normalize()].append(cast(dict[str, Any], row.to_dict()))
    return grouped


def daily_risk_snapshot(
    ledger: _MarkedLedger,
    *,
    trade_date: pd.Timestamp,
    positions: Mapping[str, Mapping[str, Any]],
    mark_column: str,
    fallback_column: str,
) -> DailySnapshot:
    for code, item in positions.items():
        value = pd.to_numeric(item.get(mark_column, item.get(fallback_column, 0.0)), errors="coerce")
        price = float(value) if pd.notna(value) else 0.0
        if math.isfinite(price) and price > 0:
            ledger.last_prices[code] = price
    position_value = sum(
        int(qty) * float(ledger.last_prices.get(code, 0.0) or 0.0)
        for code, qty in sorted(ledger.qty.items(), key=lambda item: item[0].casefold())
    )
    account = getattr(ledger, "action_account", None)
    receivable = float(account.receivable) if account else 0.0
    equity = float(ledger.cash + position_value + receivable)
    return DailySnapshot(
        trade_date=trade_date,
        cash=float(ledger.cash),
        position_value=float(position_value),
        cash_receivable=receivable,
        equity=equity,
        net_value=equity / ledger.initial_capital,
        utilization_rate=float(position_value / equity) if equity else 0.0,
    )
