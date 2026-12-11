from __future__ import annotations

import logging
import math
from dataclasses import InitVar, dataclass, field
from numbers import Real
from typing import TYPE_CHECKING, Dict, Literal, Optional

from trading.lot_rules import normalize_sell_qty

from ..costs import calculate_execution_cost, cash_can_settle
from .buy_execution import BuyOrderDecision, PreparedBuy, normalize_buy_request, prepare_buy_execution
from .engine_primitives import T1Settlement
from .engine_primitives import finite_positive_price as _finite_positive_price
from .engine_primitives import finite_sum as _finite_sum
from .order import Fill, Order, Position

if TYPE_CHECKING:
    from ..corporate_actions import CorporateAction, CorporateActionAccount, CorporateActionSchedule

logger = logging.getLogger(__name__)


@dataclass
class BrokerConfig:
    initial_cash: float
    lot_size: int = 100
    allow_partial_fill: bool = True
    cash_buffer_pct: float = 0.0
    max_positions: int = 0
    enforce_t1: bool = False


@dataclass
class SimpleBroker:
    """Small per-run broker with explicit mutable lifecycle.

    A broker instance owns cash, positions, orders, fills, and missing-price
    log suppression for one portfolio run. Reuse across runs must call
    ``reset()`` first; normal runner code creates a fresh instance per run.
    """

    cfg: BrokerConfig
    cost_cfg: object
    cash: float = 0.0
    positions: Dict[str, Position] = field(default_factory=dict)
    orders: list[Order] = field(default_factory=list)
    fills: list[Fill] = field(default_factory=list)
    _missing_price_logs: set[tuple[str, str]] = field(default_factory=set, init=False, repr=False)
    action_schedule: InitVar[CorporateActionSchedule | None] = field(default=None, kw_only=True)
    action_account: CorporateActionAccount | None = field(default=None, init=False, repr=False)
    _settlement: T1Settlement = field(default_factory=T1Settlement, init=False, repr=False)

    def __post_init__(self, action_schedule: CorporateActionSchedule | None) -> None:
        if self.cash <= 0:
            self.cash = float(self.cfg.initial_cash)
        if action_schedule is not None:
            from ..corporate_actions import CorporateActionAccount

            self.action_account = CorporateActionAccount(action_schedule)

    def reset(self, *, cash: float | None = None) -> None:
        """Clear run-local state so an explicitly reused instance is clean."""
        self.cash = float(self.cfg.initial_cash if cash is None else cash)
        self.positions.clear()
        self.orders.clear()
        self.fills.clear()
        self._missing_price_logs.clear()
        self.action_account = None
        self._settlement = T1Settlement()

    def _next_order_id(self) -> str:
        return f"order_{len(self.orders) + 1}"

    def _record_order(self, order: Order) -> None:
        self.orders.append(order)

    def _record_fill(self, fill: Fill) -> None:
        if self.cfg.enforce_t1:
            self._settlement.advance(fill.trade_date)
            if fill.side == "buy":
                self._settlement.record_buy(fill.stock_code, int(fill.qty))
        self.fills.append(fill)

    def sellable_qty(self, stock_code: str, *, trade_date: str) -> int:
        if self.cfg.enforce_t1:
            self._settlement.advance(trade_date)
        locked = self.action_account.locked.get(stock_code, 0) if self.action_account else 0
        return max(0, self.position_qty(stock_code) - self._settlement.unsettled_qty(stock_code) - locked)

    def begin_trade_day(self, trade_date: str) -> None:
        """Release prior-session inventory at the shared account day boundary."""
        if self.cfg.enforce_t1:
            self._settlement.advance(trade_date)
        if self.action_account:
            self.cash += self.action_account.open_day(trade_date, self._apply_entitlement)

    def end_trade_day(self, trade_date: str) -> None:
        if self.action_account:
            self.cash += self.action_account.close_day(trade_date, self.position_qty)

    @property
    def cash_receivable(self) -> float:
        return float(self.action_account.receivable) if self.action_account else 0.0

    def _apply_entitlement(self, event: CorporateAction, bonus: int) -> None:
        pos = self.positions.get(event.code)
        if pos is None:
            if bonus:
                self.positions[event.code] = Position(event.code, bonus, 0.0, 0.0)
            return
        if bonus:
            pos.avg_cost *= pos.qty / (pos.qty + bonus)
            pos.qty += bonus
        if pos.last_price > 0:
            pos.last_price = (pos.last_price - float(event.cash)) / (1.0 + float(event.bonus))

    def record_skipped_order(
        self,
        *,
        trade_date: str,
        stock_code: str,
        side: Literal["buy", "sell"],
        qty: int,
        price: float | None,
        reason: str,
    ) -> None:
        """Record a runner-level execution attempt that could not reach the broker."""
        try:
            requested_qty = max(int(qty), 0)
        except (TypeError, ValueError, OverflowError):
            requested_qty = 0
        self._record_order(
            Order(
                order_id=self._next_order_id(),
                trade_date=str(trade_date),
                stock_code=str(stock_code),
                side=side,
                qty=requested_qty,
                price=_finite_positive_price(price) or math.nan,
                status="skipped",
                reason=str(reason or ""),
                requested_qty=requested_qty,
                filled_qty=0,
                remaining_qty=requested_qty,
            )
        )

    def position_qty(self, stock_code: str) -> int:
        pos = self.positions.get(stock_code)
        return int(pos.qty) if pos else 0

    def mark_to_market(
        self, price_map: Dict[str, float], trade_date: str | None = None, *, log_missing: bool = False
    ) -> float:
        position_values: list[float] = []
        date_key = str(trade_date) if trade_date is not None else ""
        for code, pos in self.positions.items():
            price = _finite_positive_price(price_map.get(code))
            if price is None:
                if log_missing and trade_date is not None:
                    key = (code, date_key)
                    if key not in self._missing_price_logs:
                        logger.warning(
                            "mark_to_market_missing_price code=%s date=%s fallback=last_price last_price=%s",
                            code,
                            date_key,
                            pos.last_price,
                        )
                        self._missing_price_logs.add(key)
                price = _finite_positive_price(pos.last_price)
            if price is None:
                continue
            pos.last_price = price
            if trade_date is not None:
                pos.last_date = str(trade_date)
            position_values.append(float(pos.qty) * float(pos.last_price))
        if self.action_account:
            position_values.append(self.cash_receivable)
        return float(math.fsum([float(self.cash)] + position_values))

    def buy(
        self, *, trade_date: str, stock_code: str, price: float, qty: int, cash_budget: float | None = None
    ) -> Optional[Fill]:
        available_cash = float(self.cash)
        if cash_budget is not None:
            if isinstance(cash_budget, bool) or not isinstance(cash_budget, Real):
                raise ValueError("cash_budget must be a real number")
            budget = float(cash_budget)
            if not math.isfinite(budget) or budget < 0:
                raise ValueError("cash_budget must be finite and non-negative")
            available_cash = min(available_cash, budget)
        if self.cfg.enforce_t1:
            self._settlement.advance(trade_date)
        request = normalize_buy_request(
            cfg=self.cfg,
            stock_code=stock_code,
            price=price,
            qty=qty,
            has_position=stock_code in self.positions,
            position_count=len(self.positions),
        )
        if request is None:
            return None
        if isinstance(request, BuyOrderDecision):
            self._record_buy_decision(trade_date, stock_code, request)
            return None
        prepared = prepare_buy_execution(
            request,
            cash=available_cash,
            cost_cfg=self.cost_cfg,
            allow_partial_fill=bool(self.cfg.allow_partial_fill),
            stock_code=stock_code,
        )
        if isinstance(prepared, BuyOrderDecision):
            self._record_buy_decision(trade_date, stock_code, prepared)
            return None
        return self._commit_buy(trade_date, stock_code, prepared)

    def _record_buy_decision(self, trade_date: str, stock_code: str, decision: BuyOrderDecision) -> None:
        self._record_order(
            Order(
                order_id=self._next_order_id(),
                trade_date=trade_date,
                stock_code=stock_code,
                side="buy",
                qty=decision.qty,
                price=decision.price,
                status=decision.status,
                reason=decision.reason,
                requested_qty=decision.qty,
                filled_qty=0,
                remaining_qty=decision.qty,
            )
        )

    def _commit_buy(self, trade_date: str, stock_code: str, prepared: PreparedBuy) -> Fill:
        order_id = self._next_order_id()
        execution = prepared.execution
        requested_qty = prepared.requested_qty
        qty = execution.qty
        price = execution.execution_price
        self._record_order(
            Order(
                order_id=order_id,
                trade_date=trade_date,
                stock_code=stock_code,
                side="buy",
                qty=requested_qty,
                price=price,
                status="filled",
                reason=("partial_fill" if qty < requested_qty else ""),
                requested_qty=requested_qty,
                filled_qty=qty,
                remaining_qty=max(requested_qty - qty, 0),
            )
        )
        self.cash = float(math.fsum([float(self.cash), execution.cash_delta]))

        pos = self.positions.get(stock_code)
        if pos is None:
            pos = Position(stock_code=stock_code, qty=0, avg_cost=0.0, last_price=price)
            self.positions[stock_code] = pos
        new_qty = pos.qty + qty
        weighted_cost = math.fsum([float(pos.avg_cost) * float(pos.qty), price * float(qty)])
        pos.avg_cost = float(weighted_cost / float(new_qty))
        pos.qty = new_qty
        pos.last_price = price
        pos.last_date = trade_date

        fill = Fill(
            order_id=order_id,
            trade_date=trade_date,
            stock_code=stock_code,
            side="buy",
            qty=qty,
            price=price,
            commission=execution.commission,
            stamp_tax=execution.stamp_tax,
            slippage_cost=execution.slippage_cost,
            total_cost=execution.total_cost,
            cash_delta=execution.cash_delta,
            requested_qty=requested_qty,
            raw_price=execution.raw_price,
        )
        self._record_fill(fill)
        return fill

    def sell(
        self, *, trade_date: str, stock_code: str, price: float, qty: Optional[int] = None, note: str = ""
    ) -> Optional[Fill]:
        if self.cfg.enforce_t1:
            self._settlement.advance(trade_date)
        raw_price = _finite_positive_price(price)
        if raw_price is None:
            return None

        pos = self.positions.get(stock_code)
        if pos is None or pos.qty <= 0:
            self._record_order(
                Order(
                    order_id=self._next_order_id(),
                    trade_date=trade_date,
                    stock_code=stock_code,
                    side="sell",
                    qty=0,
                    price=raw_price,
                    status="skipped",
                    reason="no_position",
                    requested_qty=0,
                    filled_qty=0,
                    remaining_qty=0,
                )
            )
            return None

        requested_qty = pos.qty if qty is None else min(int(qty), pos.qty)
        available_qty = int(pos.qty)
        settled_qty = requested_qty
        if self.cfg.enforce_t1 or self.action_account:
            available_qty = self.sellable_qty(stock_code, trade_date=trade_date)
            settled_qty = min(requested_qty, available_qty)
            if settled_qty <= 0 < requested_qty:
                self.record_skipped_order(
                    trade_date=trade_date,
                    stock_code=stock_code,
                    side="sell",
                    qty=requested_qty,
                    price=raw_price,
                    reason="t_plus_one",
                )
                return None
        qty_to_sell = normalize_sell_qty(
            stock_code, settled_qty, position_qty=available_qty, lot_size=max(int(self.cfg.lot_size or 1), 1)
        )
        if qty_to_sell <= 0:
            return None

        execution = calculate_execution_cost(raw_price, side="sell", qty=qty_to_sell, cfg=self.cost_cfg)
        if execution is None:
            return None
        exec_price = float(execution.execution_price)
        commission = float(execution.commission)
        stamp_tax = float(execution.stamp_tax)
        slippage_cost = float(execution.slippage_cost)
        total_cost = float(execution.total_cost)
        proceeds = _finite_sum(float(execution.cash_delta))
        if proceeds is None:
            return None
        updated_cash = _finite_sum(float(self.cash), proceeds)
        if updated_cash is None:
            return None
        if not cash_can_settle(self.cash, proceeds):
            self.record_skipped_order(
                trade_date=trade_date,
                stock_code=stock_code,
                side="sell",
                qty=requested_qty,
                price=raw_price,
                reason="insufficient_cash_for_fees",
            )
            return None
        order_id = self._next_order_id()
        intent_qty = requested_qty if self.cfg.enforce_t1 else qty_to_sell
        self._record_order(
            Order(
                order_id=order_id,
                trade_date=trade_date,
                stock_code=stock_code,
                side="sell",
                qty=intent_qty,
                price=float(exec_price),
                status="filled",
                requested_qty=intent_qty,
                filled_qty=qty_to_sell,
                remaining_qty=max(intent_qty - qty_to_sell, 0),
                reason="t_plus_one" if settled_qty < requested_qty else "",
                note=str(note or ""),
            )
        )
        self.cash = updated_cash
        pos.qty -= qty_to_sell
        pos.last_price = float(exec_price)
        pos.last_date = trade_date
        if pos.qty <= 0:
            self.positions.pop(stock_code, None)

        fill = Fill(
            order_id=order_id,
            trade_date=trade_date,
            stock_code=stock_code,
            side="sell",
            qty=qty_to_sell,
            price=float(exec_price),
            commission=float(commission),
            stamp_tax=float(stamp_tax),
            slippage_cost=float(slippage_cost),
            total_cost=float(total_cost),
            cash_delta=float(proceeds),
            note=str(note or ""),
            requested_qty=intent_qty,
            raw_price=raw_price,
        )
        self._record_fill(fill)
        return fill

    def close_all(self, *, trade_date: str, price_map: Dict[str, float], note: str = "") -> None:
        for code in list(self.positions.keys()):
            price = price_map.get(code)
            if price is None:
                continue
            self.sell(trade_date=trade_date, stock_code=code, price=price, qty=None, note=note)

    def equity(self, price_map: Dict[str, float]) -> float:
        return self.mark_to_market(price_map)
