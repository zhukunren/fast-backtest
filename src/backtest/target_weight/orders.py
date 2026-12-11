"""Frozen target quantities and retryable intents; the broker alone owns assets."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from types import MappingProxyType
from typing import Literal

import numpy as np
import pandas as pd

from backtest.broker.engine import SimpleBroker
from backtest.constraints import check_execution_quote
from backtest.costs import ExecutionCost, calculate_execution_cost, max_affordable_execution
from backtest.decisions import TargetWeightProgramDecision
from backtest.portfolio_quotes import AccountMark, mark_account, quote_bar_for_date
from trading.lot_rules import normalize_buy_qty, normalize_sell_qty, search_buy_lots

from .decision import validate_target_weight_trade_constraints

TARGET_INTENT_COLUMNS = (
    "intent_id",
    "target_id",
    "stock_code",
    "side",
    "initial_qty",
    "target_qty",
    "sizing_price",
    "sizing_source",
    "filled_qty",
    "attempts",
    "status",
    "reason",
    "remaining_qty",
)
TARGET_ORDER_COLUMNS = (
    "order_id",
    "trade_date",
    "stock_code",
    "side",
    "qty",
    "requested_qty",
    "filled_qty",
    "remaining_qty",
    "price",
    "status",
    "reason",
    "source",
    "exec_price_type",
    "note",
    "target_id",
    "intent_id",
    "attempt",
    "target_qty",
    "intent_remaining_qty",
)
TARGET_FILL_COLUMNS = (
    "order_id",
    "trade_date",
    "stock_code",
    "side",
    "qty",
    "price",
    "commission",
    "stamp_tax",
    "slippage_cost",
    "total_cost",
    "cash_delta",
    "cash_before",
    "cash_after",
    "requested_qty",
    "filled_qty",
    "remaining_qty",
    "source",
    "exec_price_type",
    "note",
    "target_id",
    "intent_id",
    "attempt",
    "target_qty",
    "intent_remaining_qty",
    "raw_price",
)


@dataclass(frozen=True, slots=True)
class TargetSnapshot:
    target_id: str
    decision_date: pd.Timestamp
    execution_date: pd.Timestamp | None
    weights: Mapping[str, float]
    eligible_codes: frozenset[str]
    source: str = "target_weight"
    risk_state: str = "NORMAL"
    dd_state: str = "NORMAL"
    risk_cap: float = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "weights", MappingProxyType(dict(self.weights)))
        object.__setattr__(self, "eligible_codes", frozenset(self.eligible_codes))


@dataclass(slots=True)
class OpenOrderAttempt:
    day: pd.Timestamp
    sells_complete: bool = False
    buys_started: bool = False
    buys_complete: bool = False


@dataclass(slots=True)
class TargetIntent:
    intent_id: str
    target_id: str
    stock_code: str
    side: Literal["buy", "sell"]
    initial_qty: int
    target_qty: int
    sizing_price: float | None
    sizing_source: str
    filled_qty: int = 0
    attempts: int = 0
    status: str = "pending"
    reason: str = ""

    @property
    def remaining_qty(self) -> int:
        return max(self.initial_qty - self.filled_qty, 0)

    def to_record(self) -> dict:
        return {**asdict(self), "remaining_qty": self.remaining_qty}


class TargetOrderBook:
    def __init__(self, program: TargetWeightProgramDecision, broker: SimpleBroker, runtime_config) -> None:
        self.program = program
        self.broker = broker
        self.cfg = runtime_config
        validate_target_weight_trade_constraints(runtime_config.trade_constraints)
        self.policy = program.policy
        self.intents: list[TargetIntent] = []
        self.active: list[TargetIntent] = []
        self.order_metadata: dict[str, dict] = {}
        self.fill_metadata: dict[str, dict] = {}
        self.risk_targets: dict[str, dict] = {}
        self.risk_exposure_cap = 1.0
        self._last_attempt: pd.Timestamp | None = None
        self._last_activation: pd.Timestamp | None = None
        self._open_attempt: OpenOrderAttempt | None = None
        self._active_snapshot: TargetSnapshot | None = None

    def _sizing_price(self, code: str, day: pd.Timestamp) -> tuple[float | None, str]:
        quotes = self.program.quote_store
        if code not in quotes.stock_codes:
            position = self.broker.positions.get(code)
            value = float(position.last_price) if position is not None else math.nan
            return (value, "last_known_close") if math.isfinite(value) and value > 0 else (None, "missing")
        bar = quote_bar_for_date(quotes, code=code, date=day)
        if bar is not None and bar["open"] is not None and bar["open"] > 0:
            return float(bar["open"]), "open"
        part = quotes.stock_slice(code)
        dates = quotes.index.trade_dates[part]
        stop = int(np.searchsorted(dates, np.datetime64(day), side="left"))
        close = quotes.column("close")[part]
        for index in range(stop - 1, -1, -1):
            value = float(close[index])
            if math.isfinite(value) and value > 0:
                return value, "last_known_close"
        return None, "missing"

    def activate(self, snapshot: TargetSnapshot, day: pd.Timestamp, mark: AccountMark) -> None:
        if self._open_attempt is not None and not self._open_attempt.buys_complete:
            raise ValueError("cannot replace targets during an unfinished opening execution")
        if self._last_activation is not None and day <= self._last_activation:
            raise ValueError("target activation dates must be strictly increasing")
        for intent in self.active:
            if intent.status == "pending":
                intent.status, intent.reason = "cancelled", "superseded"
        self._last_activation = day
        self._active_snapshot = snapshot
        if snapshot.source == "risk":
            self.risk_targets[snapshot.target_id] = {
                "risk_state": snapshot.risk_state,
                "dd_state": snapshot.dd_state,
                "risk_cap": snapshot.risk_cap,
            }
        self.active = []
        self._size_intents(snapshot, day, mark, set(snapshot.weights) | set(self.broker.positions))

    def refresh_on_ex_date(self, codes: set[str], day: pd.Timestamp, mark: AccountMark) -> None:
        """Rebuild outstanding quantities affected by a new price/share basis."""
        snapshot = self._active_snapshot
        if snapshot is None or not codes:
            return
        affected = set()
        for intent in self.active:
            if intent.status == "pending" and intent.stock_code in codes:
                intent.status, intent.reason = "cancelled", "corporate_action"
                affected.add(intent.stock_code)
        self._size_intents(snapshot, day, mark, affected, suffix=f":{day.date().isoformat()}")

    def _size_intents(
        self, snapshot: TargetSnapshot, day: pd.Timestamp, mark: AccountMark, codes: set[str], *, suffix: str = ""
    ) -> None:
        for code in sorted(codes, key=str.casefold):
            current = self.broker.position_qty(code)
            weight = snapshot.weights.get(code, 0.0)
            price, source = (
                (mark.prices[code], "last_known_close") if code in mark.stale_codes else self._sizing_price(code, day)
            )
            wanted = int(math.floor(mark.equity * weight / price)) if price and weight else 0
            if snapshot.source == "risk":
                # Overnight relative gaps must never turn a forced reduction
                # into a purchase of an existing position.
                wanted = min(current, wanted)
            reason = ""
            if weight and price is None:
                reason = "missing_sizing_price"
                wanted = current
            side: Literal["buy", "sell"] = "buy" if wanted >= current else "sell"
            delta = abs(wanted - current)
            if side == "buy":
                qty = normalize_buy_qty(code, delta, lot_size=self.cfg.portfolio.lot_size)
                if code not in snapshot.eligible_codes and delta:
                    reason = "decision_ineligible"
            else:
                qty = normalize_sell_qty(code, delta, position_qty=current, lot_size=self.cfg.portfolio.lot_size)
            if not delta and not reason:
                continue
            if not qty and not reason:
                reason = "below_lot_size"
            target_qty = current + qty if side == "buy" else current - qty
            intent = TargetIntent(
                intent_id=f"{snapshot.target_id}:{code}:{side}{suffix}",
                target_id=snapshot.target_id,
                stock_code=code,
                side=side,
                initial_qty=qty,
                target_qty=target_qty,
                sizing_price=price,
                sizing_source=source,
                status="rejected" if reason else "pending",
                reason=reason,
            )
            self.active.append(intent)
            self.intents.append(intent)

    @property
    def reduction_pending(self) -> bool:
        return any(intent.status == "pending" and intent.target_id in self.risk_targets for intent in self.active)

    def cancel_pending_buys(self) -> None:
        for intent in self.active:
            if intent.side == "buy" and intent.status == "pending":
                intent.status, intent.reason = "cancelled", "risk_cap_reduced"

    def _eligible_now(self, code: str, day: pd.Timestamp) -> bool:
        row = self.program.quote_store.position(code, day)
        mask = self.program.price_panel.universe_eligible
        return row >= 0 and (mask is None or bool(mask[row]))

    def _tradable_qty(self, intent: TargetIntent, day: pd.Timestamp) -> tuple[int, float | None, str]:
        code, side = intent.stock_code, intent.side
        if code not in self.program.quote_store.stock_codes:
            return 0, None, "missing_quote"
        bar = quote_bar_for_date(self.program.quote_store, code=code, date=day, constraints=self.cfg.trade_constraints)
        if bar is None:
            return 0, None, "missing_quote"
        raw_open = bar["open"]
        price = float(raw_open) if raw_open is not None else None
        if side == "buy" and not self._eligible_now(code, day):
            return 0, price, "execution_ineligible"
        allowed, reason = check_execution_quote(
            price=raw_open,
            volume=None,
            prev_close=bar["previous_close"],
            constraints=self.cfg.trade_constraints,
            side=side,
            stock_code=code,
            stock_name=bar["stock_name"],
            up_limit=bar.get("up_limit"),
            down_limit=bar.get("down_limit"),
            execution_phase_available=bool(price is not None and math.isfinite(price) and price > 0),
        )
        if not allowed:
            return 0, price, reason
        if price is None:
            return 0, None, "missing_quote"
        current = self.broker.position_qty(code)
        gap = current - intent.target_qty if side == "sell" else intent.target_qty - current
        qty = min(intent.remaining_qty, max(gap, 0))
        sellable = None
        if side == "sell":
            sellable = self.broker.sellable_qty(code, trade_date=day.date().isoformat())
            qty = min(qty, sellable)
            if not qty:
                return 0, price, "t_plus_one" if gap > 0 else "target_reached"
        qty = (
            normalize_sell_qty(code, qty, position_qty=sellable, lot_size=self.cfg.portfolio.lot_size)
            if side == "sell"
            else normalize_buy_qty(code, qty, lot_size=self.cfg.portfolio.lot_size)
        )
        return qty, price, "" if qty else "below_lot_size"

    def _record_attempt(self, intent: TargetIntent, day: pd.Timestamp, *, price, qty=0, reason="", budget=None) -> None:
        risk_metadata = self.risk_targets.get(intent.target_id)
        source = "risk" if risk_metadata is not None else "target_weight"
        intent.attempts += 1
        count = len(self.broker.orders)
        cash_before = self.broker.cash
        fill = None
        if reason or qty <= 0:
            self.broker.record_skipped_order(
                trade_date=day.date().isoformat(),
                stock_code=intent.stock_code,
                side=intent.side,
                qty=intent.remaining_qty,
                price=price,
                reason=reason or "below_lot_size",
            )
        elif intent.side == "sell":
            fill = self.broker.sell(
                trade_date=day.date().isoformat(),
                stock_code=intent.stock_code,
                price=price,
                qty=qty,
                note=intent.target_id,
            )
        else:
            fill = self.broker.buy(
                trade_date=day.date().isoformat(),
                stock_code=intent.stock_code,
                price=price,
                qty=qty,
                cash_budget=budget,
            )
        if len(self.broker.orders) == count:
            self.broker.record_skipped_order(
                trade_date=day.date().isoformat(),
                stock_code=intent.stock_code,
                side=intent.side,
                qty=intent.remaining_qty,
                price=price,
                reason="unexecutable_quantity",
            )
        if fill is not None:
            intent.filled_qty += fill.qty
            fill.source, fill.exec_price_type = source, "open"
            self.fill_metadata[fill.order_id] = {"cash_before": cash_before, "cash_after": self.broker.cash}
        order = self.broker.orders[-1]
        order.source, order.exec_price_type = source, "open"
        intent.reason = reason or order.reason
        if intent.remaining_qty == 0:
            intent.status, intent.reason = "filled", ""
        self.order_metadata[order.order_id] = {
            "target_id": intent.target_id,
            "intent_id": intent.intent_id,
            "attempt": intent.attempts,
            "target_qty": intent.target_qty,
            "intent_remaining_qty": intent.remaining_qty,
        }
        if risk_metadata is not None:
            self.order_metadata[order.order_id].update(risk_metadata)

    def _risk_allows_buy(self, code: str, execution, mark: AccountMark) -> bool:
        price = mark.prices.get(code, execution.raw_price)
        equity = mark.equity + execution.cash_delta + price * execution.qty
        cash = self.broker.cash + execution.cash_delta
        if equity <= 0 or cash < max(0.0, self.policy.cash_buffer * equity) - 1e-9:
            return False
        if (
            equity - cash - self.broker.cash_receivable
            > min(self.policy.max_gross_exposure, self.risk_exposure_cap) * equity + 1e-9
        ):
            return False
        previous_value = self.broker.position_qty(code) * price
        allowed_weight = max(self.policy.max_single_weight, previous_value / mark.equity)
        return previous_value + execution.qty * price <= allowed_weight * equity + 1e-9

    def _risk_limited_qty(self, code: str, qty: int, price: float, mark: AccountMark) -> int:
        def evaluate(candidate_qty: int) -> ExecutionCost | None:
            execution = calculate_execution_cost(price, side="buy", qty=candidate_qty, cfg=self.cfg.transaction_cost)
            return execution if execution is not None and self._risk_allows_buy(code, execution, mark) else None

        execution = search_buy_lots(code, qty, lot_size=self.cfg.portfolio.lot_size, evaluate=evaluate)
        return execution.qty if execution is not None else 0

    def _buy_quantities(self, candidates: list[tuple[TargetIntent, int, float]], cash: float) -> dict[str, int]:
        cash_required = {}
        for intent, qty, price in candidates:
            cost = calculate_execution_cost(price, side="buy", qty=qty, cfg=self.cfg.transaction_cost)
            if cost is None:
                raise ValueError("cannot price target buy costs")
            cash_required[intent.intent_id] = cost.cash_required
        total_cost = math.fsum(cash_required.values())
        gaps = math.fsum(intent.remaining_qty * price for intent, _, price in candidates)
        prepared = {}
        for intent, qty, price in candidates:
            budget = (
                cash_required[intent.intent_id] if total_cost <= cash else cash * (intent.remaining_qty * price / gaps)
            )
            prepared[intent.intent_id] = max_affordable_execution(
                cash=budget,
                qty_limit=qty,
                lot_size=self.cfg.portfolio.lot_size,
                raw_price=price,
                cfg=self.cfg.transaction_cost,
                stock_code=intent.stock_code,
            )
        remaining = max(0.0, cash - math.fsum(value.cash_required for value in prepared.values() if value is not None))
        for intent, qty, price in candidates:
            previous = prepared[intent.intent_id]
            previous_cost = previous.cash_required if previous is not None else 0.0
            expanded = max_affordable_execution(
                cash=remaining + previous_cost,
                qty_limit=qty,
                lot_size=self.cfg.portfolio.lot_size,
                raw_price=price,
                cfg=self.cfg.transaction_cost,
                stock_code=intent.stock_code,
            )
            if expanded is not None:
                prepared[intent.intent_id] = expanded
                remaining = max(0.0, remaining + previous_cost - expanded.cash_required)
        return {key: value.qty if value is not None else 0 for key, value in prepared.items()}

    def execute_open(self, day: pd.Timestamp) -> None:
        """Direct-call adapter; the account runner dispatches the two sides separately."""
        if self._last_attempt == day:
            return
        self.execute_open_sells(day)
        self.execute_open_buys(day)

    def execute_open_sells(self, day: pd.Timestamp) -> None:
        if self._last_attempt is not None:
            if day == self._last_attempt:
                return
            if day < self._last_attempt:
                raise ValueError("target execution dates must be non-decreasing")
        self._last_attempt = day
        self._open_attempt = OpenOrderAttempt(day)
        for intent in sorted(self.active, key=lambda item: item.stock_code.casefold()):
            if intent.status != "pending" or intent.side != "sell":
                continue
            qty, price, reason = self._tradable_qty(intent, day)
            if reason:
                self._record_attempt(intent, day, price=price, reason=reason)
                continue
            cost = calculate_execution_cost(price, side="sell", qty=qty, cfg=self.cfg.transaction_cost)
            if cost is None or self.broker.cash + cost.cash_delta < 0:
                self._record_attempt(intent, day, price=price, reason="insufficient_cash_for_sell_fee")
            else:
                self._record_attempt(intent, day, price=price, qty=qty)
        self._open_attempt.sells_complete = True

    def execute_open_buys(self, day: pd.Timestamp) -> None:
        attempt = self._open_attempt
        if attempt is None or attempt.day != day or not attempt.sells_complete:
            raise ValueError("opening buys require that session's completed sell phase")
        if attempt.buys_started:
            if not attempt.buys_complete:
                raise ValueError("opening buy execution previously failed")
            return
        attempt.buys_started = True
        candidates = []
        for intent in sorted(self.active, key=lambda item: item.stock_code.casefold()):
            if intent.status != "pending" or intent.side != "buy":
                continue
            qty, price, reason = self._tradable_qty(intent, day)
            if reason:
                self._record_attempt(intent, day, price=price, reason=reason)
            elif price is None:
                self._record_attempt(intent, day, price=None, reason="missing_quote")
            else:
                candidates.append((intent, qty, price))
        if not candidates:
            attempt.buys_complete = True
            return
        mark = mark_account(self.broker, self.program.quote_store, day, column="open")
        available = max(
            0.0,
            min(
                self.broker.cash - self.policy.cash_buffer * mark.equity,
                min(self.policy.max_gross_exposure, self.risk_exposure_cap) * mark.equity
                - (mark.equity - self.broker.cash),
            ),
        )
        quantities = self._buy_quantities(candidates, available)
        for candidate_index, (intent, _, price) in enumerate(candidates):
            if candidate_index:
                mark = mark_account(self.broker, self.program.quote_store, day, column="open")
            qty = self._risk_limited_qty(intent.stock_code, quantities[intent.intent_id], price, mark)
            reason = "" if qty else "cash_or_exposure_limit"
            if not self.cfg.portfolio.allow_partial_fill and qty < intent.remaining_qty:
                qty, reason = 0, "partial_fill_disabled"
            self._record_attempt(intent, day, price=price, qty=qty, reason=reason, budget=self.broker.cash)
        attempt.buys_complete = True

    def finish(self) -> None:
        for intent in self.active:
            if intent.status == "pending":
                intent.status, intent.reason = "expired", "window_end"

    def frames(self) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        order_records = [
            {**order.to_intent().to_record(), **self.order_metadata.get(order.order_id, {})}
            for order in self.broker.orders
        ]
        fill_records = [
            {
                **fill.to_event().to_record(),
                **self.order_metadata.get(fill.order_id, {}),
                **self.fill_metadata.get(fill.order_id, {}),
                "raw_price": fill.raw_price,
            }
            for fill in self.broker.fills
        ]
        intent_records = [intent.to_record() for intent in self.intents]
        return (
            pd.DataFrame(order_records) if order_records else pd.DataFrame(columns=TARGET_ORDER_COLUMNS),
            pd.DataFrame(fill_records) if fill_records else pd.DataFrame(columns=TARGET_FILL_COLUMNS),
            pd.DataFrame(intent_records) if intent_records else pd.DataFrame(columns=TARGET_INTENT_COLUMNS),
        )
