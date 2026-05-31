"""Minimal order-building policy for Phase 4 of Engine V2."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from itertools import groupby
from typing import Any, Mapping, Sequence

import pandas as pd
from pandas.api.types import is_datetime64_any_dtype

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.cashflow import (
    PendingCashBucket,
    add_pending_cash,
    pending_cash_total,
    settle_pending_cash,
    spend_cash,
)
from engine_v2.domain.enums import ExecutionSide, ExecutionTiming, IntentSide, OrderType, PositionSide, TimeInForce
from engine_v2.domain.intents import IntentLike, SignalIntent
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection
from engine_v2.execution.margin import effective_max_margin_loan, resolve_margin_buffer_ratio, resolve_max_margin_loan
from engine_v2.portfolio.context import PortfolioContext

from .normalizer import IntentNormalizer
from .protocols import PortfolioBuildResult
from .rankers import TopNRankPolicy
from .sizers import EqualWeightSizingPolicy, ScoreWeightedSizingPolicy


@dataclass(slots=True)
class TopNEqualWeightPortfolioPolicy:
    """
    First concrete V2 portfolio policy.

    Phase 4 remains intentionally small:
    - only ``SignalIntent`` is supported
    - only long / exit_long flows are supported
    - sizing uses execution-aware price proxies with conservative cash estimates
    """

    top_n: int
    lot_size: int = 100
    reference_price_col: str = "close"
    next_open_proxy_col: str = "open"
    commission_rate: float = 0.0
    min_commission: float = 0.0
    stamp_duty_rate: float = 0.0
    slippage_bps: float = 0.0
    sizing_denominator: int | None = None
    buy_timing: str = "next_open"
    sell_timing: str = "next_open"
    intent_normalizer: IntentNormalizer = field(default_factory=IntentNormalizer)
    sizing_policy: EqualWeightSizingPolicy = field(default_factory=EqualWeightSizingPolicy)
    rank_policy: TopNRankPolicy = field(init=False)
    _price_proxy_frame_cache: dict[tuple[object, ...], tuple[pd.DatetimeIndex, pd.DataFrame]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    _calendar_trade_dates_cache: dict[tuple[int, int], tuple[str, ...]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        if self.lot_size <= 0:
            raise InvalidEngineRequestError("TopNEqualWeightPortfolioPolicy.lot_size must be positive.")
        if self.commission_rate < 0:
            raise InvalidEngineRequestError("TopNEqualWeightPortfolioPolicy.commission_rate must be non-negative.")
        if self.min_commission < 0:
            raise InvalidEngineRequestError("TopNEqualWeightPortfolioPolicy.min_commission must be non-negative.")
        if self.stamp_duty_rate < 0:
            raise InvalidEngineRequestError("TopNEqualWeightPortfolioPolicy.stamp_duty_rate must be non-negative.")
        self.buy_timing = _normalize_portfolio_execution_timing(
            self.buy_timing,
            field_name="TopNEqualWeightPortfolioPolicy.buy_timing",
            allowed=("next_open",),
        )
        self.sell_timing = _normalize_portfolio_execution_timing(
            self.sell_timing,
            field_name="TopNEqualWeightPortfolioPolicy.sell_timing",
            allowed=("next_open", "signal_close"),
        )
        if self.sizing_denominator is not None and self.sizing_denominator <= 0:
            raise InvalidEngineRequestError("TopNEqualWeightPortfolioPolicy.sizing_denominator must be positive.")
        if self.sizing_denominator is not None:
            self.sizing_policy = EqualWeightSizingPolicy(
                gross_weight=float(self.sizing_policy.gross_weight),
                denominator=int(self.sizing_denominator),
            )
        self.rank_policy = TopNRankPolicy(top_n=self.top_n)

    def build_orders(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> tuple[Order, ...]:
        normalized = self.intent_normalizer.normalize(intents)
        if not normalized:
            return PortfolioBuildResult()

        orders: list[Order] = []
        rejections: list[OrderRejection] = []
        order_index = 1
        max_margin_loan = resolve_max_margin_loan(run_spec=context.run_spec, override=None)
        margin_buffer_ratio = resolve_margin_buffer_ratio(run_spec=context.run_spec, override=None)
        settled_cash = float(context.run_spec.initial_cash if context.cash is None else context.cash)
        margin_headroom = (
            float(context.margin_headroom)
            if context.margin_headroom is not None
            else effective_max_margin_loan(
                max_margin_loan=max_margin_loan,
                margin_buffer_ratio=margin_buffer_ratio,
            )
        )
        cash_state = _PortfolioSizingCashState(
            settled_cash=settled_cash,
            pending_proceeds=tuple(context.pending_proceeds),
            margin_headroom=margin_headroom,
            margin_debt=float(context.margin_debt),
            trade_dates=self._calendar_trade_dates(context=context),
            settlement_lag=int(getattr(context.run_spec, "sell_cash_settlement_lag", 1)),
        )
        position_qty = _aggregate_long_positions(context)

        for trade_date, grouped in groupby(normalized, key=lambda item: item.trade_date):
            day_intents = list(grouped)
            exit_sizing_cash_date = self._estimated_execution_date(
                trade_date=trade_date,
                context=context,
                side=ExecutionSide.SELL,
            )
            cash_state = cash_state.roll_to(exit_sizing_cash_date)
            exit_intents = sorted(
                (intent for intent in day_intents if intent.side.value == "exit_long"),
                key=lambda item: item.symbol,
            )
            for intent in exit_intents:
                quantity = position_qty.get(intent.symbol, 0.0)
                if quantity <= 0:
                    continue
                order_request = _resolve_signal_order_request(intent=intent, default_reason="signal_exit")
                reference_price = self._lookup_price_proxy(
                    symbol=intent.symbol,
                    trade_date=trade_date,
                    context=context,
                    side=ExecutionSide.SELL,
                )
                if reference_price is not None:
                    sell_net_estimate = self._estimate_sell_order_net(
                        reference_price=reference_price,
                        quantity=quantity,
                    )
                else:
                    sell_net_estimate = None
                position_qty[intent.symbol] = 0.0
                cash_state_before = cash_state
                if sell_net_estimate is not None:
                    cash_state = cash_state.add_pending(amount=sell_net_estimate, trade_date=exit_sizing_cash_date)
                orders.append(
                    Order(
                        order_id=_make_order_id(trade_date=trade_date, symbol=intent.symbol, index=order_index),
                        trade_date=trade_date,
                        symbol=intent.symbol,
                        side=ExecutionSide.SELL,
                        quantity=quantity,
                        order_type=order_request.order_type,
                        tif=order_request.tif,
                        limit_price=order_request.limit_price,
                        reason=order_request.reason,
                        metadata={
                            "order_sequence": order_index,
                            "intent_score": intent.score,
                            "price_proxy": reference_price,
                            "price_proxy_timing": self._proxy_timing(side=ExecutionSide.SELL),
                            "estimated_cash_release": sell_net_estimate,
                            "sizing_cash_date": exit_sizing_cash_date,
                            **_cash_state_metadata(
                                prefix="sizing",
                                before=cash_state_before,
                                after=cash_state,
                            ),
                            "source": self._metadata_source(),
                            **order_request.metadata,
                        },
                    )
                )
                order_index += 1

            selected = self.rank_policy.select(day_intents)
            if not selected:
                continue

            entry_sizing_cash_date = self._estimated_execution_date(
                trade_date=trade_date,
                context=context,
                side=ExecutionSide.BUY,
            )
            cash_state = cash_state.roll_to(entry_sizing_cash_date)
            day_budget_base = _topn_budget_base(
                context=context,
                cash_state=cash_state,
                use_equity=self.sizing_policy.denominator is not None,
            )
            day_available_cash = cash_state.buying_power
            weights = self.sizing_policy.allocate(selected)
            for intent in selected:
                order_request = _resolve_signal_order_request(intent=intent, default_reason="top_n_entry")
                reference_price = self._lookup_price_proxy(
                    symbol=intent.symbol,
                    trade_date=trade_date,
                    context=context,
                    side=ExecutionSide.BUY,
                )
                candidate_order_id = _make_order_id(trade_date=trade_date, symbol=intent.symbol, index=order_index)
                if reference_price is None:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="missing_price_proxy",
                            message="No execution-aware price proxy was available for sizing.",
                            metadata={"intent_score": intent.score},
                        )
                    )
                    order_index += 1
                    continue

                target_weight = weights[intent.symbol]
                sizing_buying_power_before = cash_state.buying_power
                budget = min(day_budget_base * target_weight, day_available_cash)
                quantity = self._shares_from_budget(budget=budget, reference_price=reference_price)
                if quantity <= 0:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="insufficient_cash",
                            message="Budget was insufficient for the minimum trade lot under the current price proxy.",
                            metadata={
                                "budget": budget,
                                "price_proxy": reference_price,
                                "target_weight": target_weight,
                                "order_sequence": order_index,
                                "sizing_buying_power_before": sizing_buying_power_before,
                                "sizing_settled_cash_before": cash_state.settled_cash,
                                "sizing_pending_proceeds_before": cash_state.pending_total,
                                "sizing_margin_headroom_before": cash_state.margin_headroom,
                                "sizing_margin_debt_before": cash_state.margin_debt,
                                "sizing_cash_date": entry_sizing_cash_date,
                            },
                        )
                    )
                    order_index += 1
                    continue

                estimated_cash_cost = self._estimate_buy_order_cost(
                    reference_price=reference_price,
                    quantity=quantity,
                )
                if estimated_cash_cost > day_available_cash + 1e-9:
                    quantity = self._shares_from_budget(budget=day_available_cash, reference_price=reference_price)
                    estimated_cash_cost = self._estimate_buy_order_cost(
                        reference_price=reference_price,
                        quantity=quantity,
                    )
                if quantity <= 0:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="insufficient_cash",
                            message="Available cash was exhausted after earlier orders on the same day.",
                            metadata={
                            "available_cash": day_available_cash,
                            "price_proxy": reference_price,
                            "order_sequence": order_index,
                            "sizing_cash_date": entry_sizing_cash_date,
                            "sizing_buying_power_before": sizing_buying_power_before,
                                "sizing_settled_cash_before": cash_state.settled_cash,
                                "sizing_pending_proceeds_before": cash_state.pending_total,
                                "sizing_margin_headroom_before": cash_state.margin_headroom,
                                "sizing_margin_debt_before": cash_state.margin_debt,
                            },
                        )
                    )
                    order_index += 1
                    continue

                cash_state_before = cash_state
                cash_state = cash_state.spend(amount=estimated_cash_cost)
                day_available_cash -= estimated_cash_cost
                position_qty[intent.symbol] = position_qty.get(intent.symbol, 0.0) + quantity
                orders.append(
                    Order(
                        order_id=candidate_order_id,
                        trade_date=trade_date,
                        symbol=intent.symbol,
                        side=ExecutionSide.BUY,
                        quantity=quantity,
                        order_type=order_request.order_type,
                        tif=order_request.tif,
                        limit_price=order_request.limit_price,
                        reason=order_request.reason,
                        metadata={
                            "order_sequence": order_index,
                            "intent_score": intent.score,
                            "price_proxy": reference_price,
                            "price_proxy_timing": self._proxy_timing(side=ExecutionSide.BUY),
                            "target_weight": target_weight,
                            "reserved_cash": estimated_cash_cost,
                            "estimated_cash_cost": estimated_cash_cost,
                            "sizing_cash_date": entry_sizing_cash_date,
                            **_cash_state_metadata(
                                prefix="sizing",
                                before=cash_state_before,
                                after=cash_state,
                            ),
                            "source": self._metadata_source(),
                            **order_request.metadata,
                        },
                    )
                )
                order_index += 1

        return PortfolioBuildResult(orders=tuple(orders), rejections=tuple(rejections))

    def _lookup_price_proxy(
        self,
        *,
        symbol: str,
        trade_date: str,
        context: PortfolioContext,
        side: ExecutionSide,
    ) -> float | None:
        frame = context.market_data.prices.frames.get(symbol)
        if not isinstance(frame, pd.DataFrame):
            raise InvalidEngineRequestError(f"Missing price frame for symbol={symbol!r}.")
        if "trade_date" not in frame.columns:
            raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing 'trade_date'.")
        dates, normalized = self._normalized_price_frame(frame=frame)
        timing = self._proxy_timing(side=side)

        if timing == "next_open":
            if self.next_open_proxy_col not in normalized.columns:
                raise InvalidEngineRequestError(
                    f"Price frame for symbol={symbol!r} missing {self.next_open_proxy_col!r}."
                )
            position = int(dates.searchsorted(pd.Timestamp(trade_date), side="right"))
            if position >= len(normalized):
                return None
            return _coerce_positive_price(
                price=normalized[self.next_open_proxy_col].iloc[position],
                symbol=symbol,
                column=self.next_open_proxy_col,
            )

        if self.reference_price_col not in normalized.columns:
            raise InvalidEngineRequestError(
                f"Price frame for symbol={symbol!r} missing {self.reference_price_col!r}."
            )
        target_date = pd.Timestamp(trade_date)
        position = int(dates.searchsorted(target_date, side="left"))
        if position >= len(normalized) or dates[position] != target_date:
            return None
        return _coerce_positive_price(
            price=normalized[self.reference_price_col].iloc[position],
            symbol=symbol,
            column=self.reference_price_col,
        )

    def _normalized_price_frame(self, *, frame: pd.DataFrame) -> tuple[pd.DatetimeIndex, pd.DataFrame]:
        cache_key = (id(frame), len(frame), tuple(frame.columns))
        cached = self._price_proxy_frame_cache.get(cache_key)
        if cached is not None:
            return cached

        normalized = frame
        if not is_datetime64_any_dtype(frame["trade_date"]):
            normalized = frame.copy()
            normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")

        if not normalized["trade_date"].is_monotonic_increasing:
            normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

        result = (pd.DatetimeIndex(normalized["trade_date"]), normalized)
        self._price_proxy_frame_cache[cache_key] = result
        return result

    def _shares_from_budget(self, *, budget: float, reference_price: float) -> float:
        fill_price = self._estimate_buy_fill_price(reference_price=reference_price)
        if fill_price <= 0:
            raise InvalidEngineRequestError("estimated_per_share must be positive.")
        if budget <= 0:
            return 0.0
        raw_quantity = self._affordable_buy_quantity_from_budget(budget=budget, fill_price=fill_price)
        return self._round_down_to_lot(raw_quantity)

    def _estimate_buy_cost_per_share(self, *, reference_price: float) -> float:
        return self._estimate_buy_order_cost(reference_price=reference_price, quantity=1.0)

    def _estimate_buy_order_cost(self, *, reference_price: float, quantity: float) -> float:
        if quantity <= 0:
            return 0.0
        fill_price = self._estimate_buy_fill_price(reference_price=reference_price)
        return self._buy_order_cost_from_fill_price(fill_price=fill_price, quantity=quantity)

    def _estimate_buy_fill_price(self, *, reference_price: float) -> float:
        fill_price = reference_price * (1.0 + self.slippage_bps / 10_000.0)
        return float(fill_price)

    def _affordable_buy_quantity_from_budget(self, *, budget: float, fill_price: float) -> float:
        if budget <= 0:
            return 0.0
        upper_bound = float(budget / fill_price)
        if upper_bound <= 0:
            raise InvalidEngineRequestError("estimated_per_share must be positive.")
        if self._buy_order_cost_from_fill_price(fill_price=fill_price, quantity=upper_bound) <= budget + 1e-9:
            return upper_bound
        low = 0.0
        high = upper_bound
        for _ in range(48):
            mid = float((low + high) / 2.0)
            required_cash = self._buy_order_cost_from_fill_price(fill_price=fill_price, quantity=mid)
            if required_cash <= budget + 1e-9:
                low = mid
            else:
                high = mid
        return float(low)

    def _buy_order_cost_from_fill_price(self, *, fill_price: float, quantity: float) -> float:
        if quantity <= 0:
            return 0.0
        gross_amount = float(fill_price * quantity)
        commission = max(float(gross_amount * self.commission_rate), float(self.min_commission))
        return float(gross_amount + commission)

    def _round_down_to_lot(self, quantity: float) -> float:
        if quantity <= 0:
            return 0.0
        lots = int(float(quantity) // self.lot_size)
        return float(lots * self.lot_size)

    def _estimate_sell_net_per_share(self, *, reference_price: float) -> float:
        return self._estimate_sell_order_net(reference_price=reference_price, quantity=1.0)

    def _estimate_sell_order_net(self, *, reference_price: float, quantity: float) -> float:
        if quantity <= 0:
            return 0.0
        fill_price = reference_price * (1.0 - self.slippage_bps / 10_000.0)
        gross_amount = float(fill_price * quantity)
        commission = max(float(gross_amount * self.commission_rate), float(self.min_commission))
        taxes = float(gross_amount * self.stamp_duty_rate)
        return float(gross_amount - commission - taxes)

    def _proxy_timing(self, *, side: ExecutionSide) -> str:
        return self._timing_for_side(side=side)

    def _timing_for_side(self, *, side: ExecutionSide) -> str:
        if side in {ExecutionSide.BUY, ExecutionSide.BUY_TO_COVER, ExecutionSide.SHORT_SELL}:
            return self.buy_timing
        return self.sell_timing

    def _estimated_execution_date(
        self,
        *,
        trade_date: str,
        context: PortfolioContext,
        side: ExecutionSide,
    ) -> str:
        timing = self._timing_for_side(side=side)
        if timing == "signal_close":
            return trade_date
        if context.run_spec.execution_timing is not ExecutionTiming.NEXT_OPEN:
            return trade_date
        trade_dates = self._calendar_trade_dates(context=context)
        position = bisect_right(trade_dates, trade_date)
        if position >= len(trade_dates):
            return trade_date
        return trade_dates[position]

    def _calendar_trade_dates(self, *, context: PortfolioContext) -> tuple[str, ...]:
        raw_dates = context.market_data.calendar.trade_dates
        if not raw_dates:
            return ()
        cache_key = (id(raw_dates), len(raw_dates))
        cached = self._calendar_trade_dates_cache.get(cache_key)
        if cached is not None:
            return cached
        dates = pd.to_datetime(list(raw_dates), errors="raise")
        resolved = tuple(sorted(pd.Timestamp(value).strftime("%Y-%m-%d") for value in dates))
        self._calendar_trade_dates_cache[cache_key] = resolved
        return resolved

    def _metadata_source(self) -> str:
        return "topn_equal_weight_policy"


@dataclass(slots=True)
class SequentialEntryPortfolioPolicy(TopNEqualWeightPortfolioPolicy):
    """Build entries one by one while consuming current buying power."""

    def build_orders(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> tuple[Order, ...]:
        normalized = self.intent_normalizer.normalize(intents)
        if not normalized:
            return PortfolioBuildResult()

        orders: list[Order] = []
        rejections: list[OrderRejection] = []
        order_index = 1
        max_margin_loan = resolve_max_margin_loan(run_spec=context.run_spec, override=None)
        margin_buffer_ratio = resolve_margin_buffer_ratio(run_spec=context.run_spec, override=None)
        settled_cash = float(context.run_spec.initial_cash if context.cash is None else context.cash)
        margin_headroom = (
            float(context.margin_headroom)
            if context.margin_headroom is not None
            else effective_max_margin_loan(
                max_margin_loan=max_margin_loan,
                margin_buffer_ratio=margin_buffer_ratio,
            )
        )
        cash_state = _PortfolioSizingCashState(
            settled_cash=settled_cash,
            pending_proceeds=tuple(context.pending_proceeds),
            margin_headroom=margin_headroom,
            margin_debt=float(context.margin_debt),
            trade_dates=self._calendar_trade_dates(context=context),
            settlement_lag=int(getattr(context.run_spec, "sell_cash_settlement_lag", 1)),
        )
        position_qty = _aggregate_long_positions(context)

        for trade_date, grouped in groupby(normalized, key=lambda item: item.trade_date):
            day_intents = list(grouped)
            exit_sizing_cash_date = self._estimated_execution_date(
                trade_date=trade_date,
                context=context,
                side=ExecutionSide.SELL,
            )
            cash_state = cash_state.roll_to(exit_sizing_cash_date)
            exit_intents = sorted(
                (intent for intent in day_intents if intent.side.value == "exit_long"),
                key=lambda item: item.symbol,
            )
            for intent in exit_intents:
                quantity = position_qty.get(intent.symbol, 0.0)
                if quantity <= 0:
                    continue
                order_request = _resolve_signal_order_request(intent=intent, default_reason="signal_exit")
                reference_price = self._lookup_price_proxy(
                    symbol=intent.symbol,
                    trade_date=trade_date,
                    context=context,
                    side=ExecutionSide.SELL,
                )
                if reference_price is not None:
                    sell_net_estimate = self._estimate_sell_order_net(
                        reference_price=reference_price,
                        quantity=quantity,
                    )
                else:
                    sell_net_estimate = None
                position_qty[intent.symbol] = 0.0
                cash_state_before = cash_state
                if sell_net_estimate is not None:
                    cash_state = cash_state.add_pending(amount=sell_net_estimate, trade_date=exit_sizing_cash_date)
                orders.append(
                    Order(
                        order_id=_make_order_id(trade_date=trade_date, symbol=intent.symbol, index=order_index),
                        trade_date=trade_date,
                        symbol=intent.symbol,
                        side=ExecutionSide.SELL,
                        quantity=quantity,
                        order_type=order_request.order_type,
                        tif=order_request.tif,
                        limit_price=order_request.limit_price,
                        reason=order_request.reason,
                        metadata={
                            "order_sequence": order_index,
                            "intent_score": intent.score,
                            "price_proxy": reference_price,
                            "price_proxy_timing": self._proxy_timing(side=ExecutionSide.SELL),
                            "estimated_cash_release": sell_net_estimate,
                            "sizing_cash_date": exit_sizing_cash_date,
                            "entry_mode": "sequential_entry",
                            **_cash_state_metadata(
                                prefix="sizing",
                                before=cash_state_before,
                                after=cash_state,
                            ),
                            "source": "sequential_entry_policy",
                            **order_request.metadata,
                        },
                    )
                )
                order_index += 1

            selected = list(self.rank_policy.select(day_intents))
            if selected:
                entry_sizing_cash_date = self._estimated_execution_date(
                    trade_date=trade_date,
                    context=context,
                    side=ExecutionSide.BUY,
                )
                cash_state = cash_state.roll_to(entry_sizing_cash_date)
            while selected:
                intent = selected.pop(0)
                remaining_candidates = len(selected) + 1
                order_request = _resolve_signal_order_request(intent=intent, default_reason="sequential_entry")
                reference_price = self._lookup_price_proxy(
                    symbol=intent.symbol,
                    trade_date=trade_date,
                    context=context,
                    side=ExecutionSide.BUY,
                )
                candidate_order_id = _make_order_id(trade_date=trade_date, symbol=intent.symbol, index=order_index)
                if reference_price is None:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="missing_price_proxy",
                            message="No execution-aware price proxy was available for sizing.",
                            metadata={
                                "intent_score": intent.score,
                                "entry_mode": "sequential_entry",
                                "sequential_budget_mode": "remaining_candidates_equal_weight",
                            },
                        )
                    )
                    order_index += 1
                    continue

                target_weight = 1.0 / float(remaining_candidates)
                sizing_buying_power_before = cash_state.buying_power
                budget = sizing_buying_power_before * target_weight
                quantity = self._shares_from_budget(budget=budget, reference_price=reference_price)
                if quantity <= 0:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="insufficient_cash",
                            message="Budget was insufficient for the minimum trade lot under the current price proxy.",
                            metadata={
                                "budget": budget,
                                "price_proxy": reference_price,
                                "target_weight": target_weight,
                                "order_sequence": order_index,
                                "entry_mode": "sequential_entry",
                                "sequential_budget_mode": "remaining_candidates_equal_weight",
                                "remaining_entry_candidates_before": remaining_candidates,
                                "sizing_buying_power_before": sizing_buying_power_before,
                                "sizing_settled_cash_before": cash_state.settled_cash,
                                "sizing_pending_proceeds_before": cash_state.pending_total,
                                "sizing_margin_headroom_before": cash_state.margin_headroom,
                                "sizing_margin_debt_before": cash_state.margin_debt,
                                "sizing_cash_date": entry_sizing_cash_date,
                            },
                        )
                    )
                    order_index += 1
                    continue

                estimated_cash_cost = self._estimate_buy_order_cost(
                    reference_price=reference_price,
                    quantity=quantity,
                )
                if estimated_cash_cost > cash_state.buying_power + 1e-9:
                    quantity = self._shares_from_budget(
                        budget=cash_state.buying_power,
                        reference_price=reference_price,
                    )
                    estimated_cash_cost = self._estimate_buy_order_cost(
                        reference_price=reference_price,
                        quantity=quantity,
                    )
                if quantity <= 0:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="insufficient_cash",
                            message="Buying power was exhausted after earlier sequential entries.",
                            metadata={
                                "available_cash": cash_state.buying_power,
                                "price_proxy": reference_price,
                                "order_sequence": order_index,
                                "entry_mode": "sequential_entry",
                                "sequential_budget_mode": "remaining_candidates_equal_weight",
                                "remaining_entry_candidates_before": remaining_candidates,
                                "sizing_cash_date": entry_sizing_cash_date,
                                "sizing_buying_power_before": sizing_buying_power_before,
                                "sizing_settled_cash_before": cash_state.settled_cash,
                                "sizing_pending_proceeds_before": cash_state.pending_total,
                                "sizing_margin_headroom_before": cash_state.margin_headroom,
                                "sizing_margin_debt_before": cash_state.margin_debt,
                            },
                        )
                    )
                    order_index += 1
                    continue

                cash_state_before = cash_state
                cash_state = cash_state.spend(amount=estimated_cash_cost)
                position_qty[intent.symbol] = position_qty.get(intent.symbol, 0.0) + quantity
                orders.append(
                    Order(
                        order_id=candidate_order_id,
                        trade_date=trade_date,
                        symbol=intent.symbol,
                        side=ExecutionSide.BUY,
                        quantity=quantity,
                        order_type=order_request.order_type,
                        tif=order_request.tif,
                        limit_price=order_request.limit_price,
                        reason=order_request.reason,
                        metadata={
                            "order_sequence": order_index,
                            "intent_score": intent.score,
                            "price_proxy": reference_price,
                            "price_proxy_timing": self._proxy_timing(side=ExecutionSide.BUY),
                            "target_weight": target_weight,
                            "budget": budget,
                            "reserved_cash": estimated_cash_cost,
                            "estimated_cash_cost": estimated_cash_cost,
                            "sizing_cash_date": entry_sizing_cash_date,
                            "entry_mode": "sequential_entry",
                            "sequential_budget_mode": "remaining_candidates_equal_weight",
                            "remaining_entry_candidates_before": remaining_candidates,
                            **_cash_state_metadata(
                                prefix="sizing",
                                before=cash_state_before,
                                after=cash_state,
                            ),
                            "source": "sequential_entry_policy",
                            **order_request.metadata,
                        },
                    )
                )
                order_index += 1

        return PortfolioBuildResult(orders=tuple(orders), rejections=tuple(rejections))


@dataclass(slots=True)
class ScoreWeightedTopNPortfolioPolicy(TopNEqualWeightPortfolioPolicy):
    """Select TopN entry intents and size them by positive signal score."""

    sizing_policy: ScoreWeightedSizingPolicy = field(default_factory=ScoreWeightedSizingPolicy)

    def __post_init__(self) -> None:
        gross_weight = float(getattr(self.sizing_policy, "gross_weight", 1.0))
        score_floor = float(getattr(self.sizing_policy, "score_floor", 0.0))
        TopNEqualWeightPortfolioPolicy.__post_init__(self)
        self.sizing_policy = ScoreWeightedSizingPolicy(
            gross_weight=gross_weight,
            denominator=self.sizing_denominator,
            score_floor=score_floor,
        )

    def _metadata_source(self) -> str:
        return "score_weighted_topn_policy"


@dataclass(slots=True)
class GridRebalancePortfolioPolicy(TopNEqualWeightPortfolioPolicy):
    """Long-only grid policy with base entry, threshold add, and threshold reduce."""

    grid_step_pct: float = 0.05
    grid_add_pct: float = 0.25
    grid_reduce_pct: float = 0.25
    max_add_count: int = 1

    def __post_init__(self) -> None:
        TopNEqualWeightPortfolioPolicy.__post_init__(self)
        if self.grid_step_pct <= 0:
            raise InvalidEngineRequestError("GridRebalancePortfolioPolicy.grid_step_pct must be positive.")
        if self.grid_add_pct <= 0:
            raise InvalidEngineRequestError("GridRebalancePortfolioPolicy.grid_add_pct must be positive.")
        if self.grid_reduce_pct <= 0 or self.grid_reduce_pct > 1:
            raise InvalidEngineRequestError("GridRebalancePortfolioPolicy.grid_reduce_pct must be in (0, 1].")
        if self.max_add_count < 0:
            raise InvalidEngineRequestError("GridRebalancePortfolioPolicy.max_add_count must be non-negative.")

    def build_orders(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> tuple[Order, ...]:
        normalized = self.intent_normalizer.normalize(intents)
        if not normalized:
            return PortfolioBuildResult()

        orders: list[Order] = []
        rejections: list[OrderRejection] = []
        order_index = 1
        max_margin_loan = resolve_max_margin_loan(run_spec=context.run_spec, override=None)
        margin_buffer_ratio = resolve_margin_buffer_ratio(run_spec=context.run_spec, override=None)
        settled_cash = float(context.run_spec.initial_cash if context.cash is None else context.cash)
        margin_headroom = (
            float(context.margin_headroom)
            if context.margin_headroom is not None
            else effective_max_margin_loan(
                max_margin_loan=max_margin_loan,
                margin_buffer_ratio=margin_buffer_ratio,
            )
        )
        cash_state = _PortfolioSizingCashState(
            settled_cash=settled_cash,
            pending_proceeds=tuple(context.pending_proceeds),
            margin_headroom=margin_headroom,
            margin_debt=float(context.margin_debt),
            trade_dates=self._calendar_trade_dates(context=context),
            settlement_lag=int(getattr(context.run_spec, "sell_cash_settlement_lag", 1)),
        )
        position_qty = _aggregate_long_positions(context)
        position_cost_basis = _aggregate_long_position_cost_basis(context)
        grid_add_counts = _aggregate_grid_add_counts(context)

        for trade_date, grouped in groupby(normalized, key=lambda item: item.trade_date):
            day_intents = list(grouped)
            exit_sizing_cash_date = self._estimated_execution_date(
                trade_date=trade_date,
                context=context,
                side=ExecutionSide.SELL,
            )
            cash_state = cash_state.roll_to(exit_sizing_cash_date)
            exit_intents = sorted(
                (intent for intent in day_intents if intent.side.value == "exit_long"),
                key=lambda item: item.symbol,
            )
            for intent in exit_intents:
                quantity = position_qty.get(intent.symbol, 0.0)
                if quantity <= 0:
                    continue
                order_request = _resolve_signal_order_request(intent=intent, default_reason="grid_exit")
                reference_price = self._lookup_price_proxy(
                    symbol=intent.symbol,
                    trade_date=trade_date,
                    context=context,
                    side=ExecutionSide.SELL,
                )
                sell_net_estimate = (
                    self._estimate_sell_order_net(reference_price=reference_price, quantity=quantity)
                    if reference_price is not None
                    else None
                )
                position_qty[intent.symbol] = 0.0
                cash_state_before = cash_state
                if sell_net_estimate is not None:
                    cash_state = cash_state.add_pending(amount=sell_net_estimate, trade_date=exit_sizing_cash_date)
                orders.append(
                    Order(
                        order_id=_make_order_id(trade_date=trade_date, symbol=intent.symbol, index=order_index),
                        trade_date=trade_date,
                        symbol=intent.symbol,
                        side=ExecutionSide.SELL,
                        quantity=quantity,
                        order_type=order_request.order_type,
                        tif=order_request.tif,
                        limit_price=order_request.limit_price,
                        reason=order_request.reason,
                        metadata={
                            "order_sequence": order_index,
                            "intent_score": intent.score,
                            "price_proxy": reference_price,
                            "price_proxy_timing": self._proxy_timing(side=ExecutionSide.SELL),
                            "estimated_cash_release": sell_net_estimate,
                            "sizing_cash_date": exit_sizing_cash_date,
                            "entry_mode": "grid_rebalance",
                            "grid_action": "exit",
                            "source": "grid_rebalance_policy",
                            **_cash_state_metadata(
                                prefix="sizing",
                                before=cash_state_before,
                                after=cash_state,
                            ),
                            **order_request.metadata,
                        },
                    )
                )
                order_index += 1

            selected = list(self.rank_policy.select(day_intents))
            if not selected:
                continue

            entry_sizing_cash_date = self._estimated_execution_date(
                trade_date=trade_date,
                context=context,
                side=ExecutionSide.BUY,
            )
            cash_state = cash_state.roll_to(entry_sizing_cash_date)
            day_budget_base = _topn_budget_base(
                context=context,
                cash_state=cash_state,
                use_equity=self.sizing_policy.denominator is not None,
            )
            base_weight = 1.0 / float(self.sizing_policy.denominator or max(1, len(selected)))

            for intent in selected:
                order_request = _resolve_signal_order_request(intent=intent, default_reason="grid_rebalance")
                candidate_order_id = _make_order_id(trade_date=trade_date, symbol=intent.symbol, index=order_index)
                current_price = self._lookup_current_reference_price(
                    symbol=intent.symbol,
                    trade_date=trade_date,
                    context=context,
                )
                if current_price is None:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="missing_price_proxy",
                            message="No same-day grid reference price was available.",
                            metadata={
                                "intent_score": intent.score,
                                "entry_mode": "grid_rebalance",
                                "grid_step_pct": self.grid_step_pct,
                            },
                        )
                    )
                    order_index += 1
                    continue

                held_quantity = position_qty.get(intent.symbol, 0.0)
                cost_basis = position_cost_basis.get(intent.symbol)
                if held_quantity <= 0:
                    budget = min(day_budget_base * base_weight, cash_state.buying_power)
                    quantity = self._shares_from_budget(budget=budget, reference_price=current_price)
                    estimated_cash_cost = self._estimate_buy_order_cost(
                        reference_price=current_price,
                        quantity=quantity,
                    )
                    if quantity <= 0:
                        rejections.append(
                            _build_portfolio_rejection(
                                order_id=candidate_order_id,
                                trade_date=trade_date,
                                symbol=intent.symbol,
                                requested_quantity=0.0,
                                reason_code="insufficient_cash",
                                message="Grid base-entry budget was insufficient for the minimum trade lot.",
                                metadata={
                                    "budget": budget,
                                    "price_proxy": current_price,
                                    "order_sequence": order_index,
                                    "entry_mode": "grid_rebalance",
                                    "grid_action": "base_entry",
                                    "sizing_cash_date": entry_sizing_cash_date,
                                    "sizing_buying_power_before": cash_state.buying_power,
                                },
                            )
                        )
                        order_index += 1
                        continue
                    cash_state_before = cash_state
                    cash_state = cash_state.spend(amount=estimated_cash_cost)
                    position_qty[intent.symbol] = held_quantity + quantity
                    position_cost_basis[intent.symbol] = current_price
                    orders.append(
                        Order(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            side=ExecutionSide.BUY,
                            quantity=quantity,
                            order_type=order_request.order_type,
                            tif=order_request.tif,
                            limit_price=order_request.limit_price,
                            reason=order_request.reason,
                            metadata={
                                "order_sequence": order_index,
                                "intent_score": intent.score,
                                "price_proxy": current_price,
                                "price_proxy_timing": self.reference_price_col,
                                "target_weight": base_weight,
                                "reserved_cash": estimated_cash_cost,
                                "estimated_cash_cost": estimated_cash_cost,
                                "sizing_cash_date": entry_sizing_cash_date,
                                "entry_mode": "grid_rebalance",
                                "grid_action": "base_entry",
                                "grid_step_pct": self.grid_step_pct,
                                "grid_add_pct": self.grid_add_pct,
                                "grid_reduce_pct": self.grid_reduce_pct,
                                "source": "grid_rebalance_policy",
                                **_cash_state_metadata(
                                    prefix="sizing",
                                    before=cash_state_before,
                                    after=cash_state,
                                ),
                                **order_request.metadata,
                            },
                        )
                    )
                    order_index += 1
                    continue

                if cost_basis is None or cost_basis <= 0:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="missing_cost_basis",
                            message="Grid rebalance requires positive cost_basis for existing positions.",
                            metadata={
                                "entry_mode": "grid_rebalance",
                                "held_quantity": held_quantity,
                            },
                        )
                    )
                    order_index += 1
                    continue

                add_trigger_price = cost_basis * (1.0 - self.grid_step_pct)
                reduce_trigger_price = cost_basis * (1.0 + self.grid_step_pct)
                grid_add_count_before = grid_add_counts.get(intent.symbol, 0)
                if current_price <= add_trigger_price and grid_add_count_before < self.max_add_count:
                    budget = min(day_budget_base * base_weight * self.grid_add_pct, cash_state.buying_power)
                    quantity = self._shares_from_budget(budget=budget, reference_price=current_price)
                    estimated_cash_cost = self._estimate_buy_order_cost(
                        reference_price=current_price,
                        quantity=quantity,
                    )
                    if quantity <= 0:
                        rejections.append(
                            _build_portfolio_rejection(
                                order_id=candidate_order_id,
                                trade_date=trade_date,
                                symbol=intent.symbol,
                                requested_quantity=0.0,
                                reason_code="insufficient_cash",
                                message="Grid add budget was insufficient for the minimum trade lot.",
                                metadata={
                                    "budget": budget,
                                    "price_proxy": current_price,
                                    "order_sequence": order_index,
                                    "entry_mode": "grid_rebalance",
                                    "grid_action": "add",
                                    "grid_add_trigger_price": add_trigger_price,
                                    "grid_add_count_before": grid_add_count_before,
                                    "max_add_count": self.max_add_count,
                                    "cost_basis": cost_basis,
                                    "sizing_cash_date": entry_sizing_cash_date,
                                    "sizing_buying_power_before": cash_state.buying_power,
                                },
                            )
                        )
                        order_index += 1
                        continue
                    cash_state_before = cash_state
                    cash_state = cash_state.spend(amount=estimated_cash_cost)
                    position_qty[intent.symbol] = held_quantity + quantity
                    position_cost_basis[intent.symbol] = (
                        (held_quantity * cost_basis) + (quantity * current_price)
                    ) / (held_quantity + quantity)
                    grid_add_counts[intent.symbol] = grid_add_count_before + 1
                    orders.append(
                        Order(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            side=ExecutionSide.BUY,
                            quantity=quantity,
                            order_type=order_request.order_type,
                            tif=order_request.tif,
                            limit_price=order_request.limit_price,
                            reason=order_request.reason,
                            metadata={
                                "order_sequence": order_index,
                                "intent_score": intent.score,
                                "price_proxy": current_price,
                                "price_proxy_timing": self.reference_price_col,
                                "target_weight": base_weight * self.grid_add_pct,
                                "reserved_cash": estimated_cash_cost,
                                "estimated_cash_cost": estimated_cash_cost,
                                "sizing_cash_date": entry_sizing_cash_date,
                                "entry_mode": "grid_rebalance",
                                "grid_action": "add",
                                "grid_step_pct": self.grid_step_pct,
                                "grid_add_pct": self.grid_add_pct,
                                "grid_add_trigger_price": add_trigger_price,
                                "grid_add_count_before": grid_add_count_before,
                                "grid_add_count_after": grid_add_counts[intent.symbol],
                                "max_add_count": self.max_add_count,
                                "cost_basis": cost_basis,
                                "source": "grid_rebalance_policy",
                                **_cash_state_metadata(
                                    prefix="sizing",
                                    before=cash_state_before,
                                    after=cash_state,
                                ),
                                **order_request.metadata,
                            },
                        )
                    )
                    order_index += 1
                    continue

                if current_price <= add_trigger_price:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="grid_max_add_count_reached",
                            message="Grid add trigger fired but max_add_count was already reached.",
                            metadata={
                                "entry_mode": "grid_rebalance",
                                "grid_action": "add",
                                "held_quantity": held_quantity,
                                "cost_basis": cost_basis,
                                "grid_reference_price": current_price,
                                "grid_add_trigger_price": add_trigger_price,
                                "grid_add_count_before": grid_add_count_before,
                                "max_add_count": self.max_add_count,
                            },
                        )
                    )
                    order_index += 1
                    continue

                if current_price >= reduce_trigger_price:
                    quantity = self._grid_reduce_quantity(held_quantity)
                    if quantity <= 0:
                        rejections.append(
                            _build_portfolio_rejection(
                                order_id=candidate_order_id,
                                trade_date=trade_date,
                                symbol=intent.symbol,
                                requested_quantity=0.0,
                                reason_code="grid_reduce_below_lot",
                                message="Grid reduce trigger fired but quantity was below one lot.",
                                metadata={
                                    "entry_mode": "grid_rebalance",
                                    "grid_action": "reduce",
                                    "held_quantity": held_quantity,
                                    "grid_reduce_pct": self.grid_reduce_pct,
                                },
                            )
                        )
                        order_index += 1
                        continue
                    sell_price = self._lookup_price_proxy(
                        symbol=intent.symbol,
                        trade_date=trade_date,
                        context=context,
                        side=ExecutionSide.SELL,
                    )
                    sell_net_estimate = (
                        self._estimate_sell_order_net(reference_price=sell_price, quantity=quantity)
                        if sell_price is not None
                        else None
                    )
                    position_qty[intent.symbol] = max(0.0, held_quantity - quantity)
                    cash_state_before = cash_state
                    if sell_net_estimate is not None:
                        cash_state = cash_state.add_pending(amount=sell_net_estimate, trade_date=exit_sizing_cash_date)
                    orders.append(
                        Order(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            side=ExecutionSide.SELL,
                            quantity=quantity,
                            order_type=order_request.order_type,
                            tif=order_request.tif,
                            limit_price=order_request.limit_price,
                            reason=order_request.reason,
                            metadata={
                                "order_sequence": order_index,
                                "intent_score": intent.score,
                                "price_proxy": sell_price,
                                "price_proxy_timing": self._proxy_timing(side=ExecutionSide.SELL),
                                "grid_reference_price": current_price,
                                "estimated_cash_release": sell_net_estimate,
                                "sizing_cash_date": exit_sizing_cash_date,
                                "entry_mode": "grid_rebalance",
                                "grid_action": "reduce",
                                "grid_step_pct": self.grid_step_pct,
                                "grid_reduce_pct": self.grid_reduce_pct,
                                "grid_reduce_trigger_price": reduce_trigger_price,
                                "cost_basis": cost_basis,
                                "source": "grid_rebalance_policy",
                                **_cash_state_metadata(
                                    prefix="sizing",
                                    before=cash_state_before,
                                    after=cash_state,
                                ),
                                **order_request.metadata,
                            },
                        )
                    )
                    order_index += 1
                    continue

                rejections.append(
                    _build_portfolio_rejection(
                        order_id=candidate_order_id,
                        trade_date=trade_date,
                        symbol=intent.symbol,
                        requested_quantity=0.0,
                        reason_code="grid_no_trigger",
                        message="Grid thresholds were not crossed.",
                        metadata={
                            "entry_mode": "grid_rebalance",
                            "held_quantity": held_quantity,
                            "cost_basis": cost_basis,
                            "grid_reference_price": current_price,
                            "grid_add_trigger_price": add_trigger_price,
                            "grid_reduce_trigger_price": reduce_trigger_price,
                            "grid_add_count_before": grid_add_count_before,
                            "max_add_count": self.max_add_count,
                            "grid_step_pct": self.grid_step_pct,
                            "grid_add_pct": self.grid_add_pct,
                            "grid_reduce_pct": self.grid_reduce_pct,
                        },
                    )
                )
                order_index += 1

        return PortfolioBuildResult(orders=tuple(orders), rejections=tuple(rejections))

    def _lookup_current_reference_price(
        self,
        *,
        symbol: str,
        trade_date: str,
        context: PortfolioContext,
    ) -> float | None:
        frame = context.market_data.prices.frames.get(symbol)
        if not isinstance(frame, pd.DataFrame):
            raise InvalidEngineRequestError(f"Missing price frame for symbol={symbol!r}.")
        if "trade_date" not in frame.columns:
            raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing 'trade_date'.")
        if self.reference_price_col not in frame.columns:
            raise InvalidEngineRequestError(
                f"Price frame for symbol={symbol!r} missing {self.reference_price_col!r}."
            )
        dates, normalized = self._normalized_price_frame(frame=frame)
        target_date = pd.Timestamp(trade_date)
        position = int(dates.searchsorted(target_date, side="left"))
        if position >= len(normalized) or dates[position] != target_date:
            return None
        return _coerce_positive_price(
            price=normalized[self.reference_price_col].iloc[position],
            symbol=symbol,
            column=self.reference_price_col,
        )

    def _grid_reduce_quantity(self, held_quantity: float) -> float:
        raw_quantity = float(held_quantity) * float(self.grid_reduce_pct)
        lots = int(raw_quantity // self.lot_size)
        return float(lots * self.lot_size)


@dataclass(slots=True)
class PyramidAddPortfolioPolicy(TopNEqualWeightPortfolioPolicy):
    """Add to existing winners when same-symbol signal remains in the TopN set."""

    pyramid_step_pct: float = 0.05
    pyramid_add_pct: float = 0.25
    max_add_count: int = 1

    def __post_init__(self) -> None:
        TopNEqualWeightPortfolioPolicy.__post_init__(self)
        if self.pyramid_step_pct <= 0:
            raise InvalidEngineRequestError("PyramidAddPortfolioPolicy.pyramid_step_pct must be positive.")
        if self.pyramid_add_pct <= 0:
            raise InvalidEngineRequestError("PyramidAddPortfolioPolicy.pyramid_add_pct must be positive.")
        if self.max_add_count <= 0:
            raise InvalidEngineRequestError("PyramidAddPortfolioPolicy.max_add_count must be positive.")

    def build_orders(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> tuple[Order, ...]:
        normalized = self.intent_normalizer.normalize(intents)
        if not normalized:
            return PortfolioBuildResult()

        orders: list[Order] = []
        rejections: list[OrderRejection] = []
        order_index = 1
        cash_state = _initial_sizing_cash_state(policy=self, context=context)
        position_qty = _aggregate_long_positions(context)
        position_cost_basis = _aggregate_long_position_cost_basis(context)
        add_counts = _aggregate_pyramid_add_counts(context)

        for trade_date, grouped in groupby(normalized, key=lambda item: item.trade_date):
            day_intents = list(grouped)
            cash_state, order_index = _append_signal_exit_orders(
                policy=self,
                trade_date=trade_date,
                day_intents=day_intents,
                context=context,
                cash_state=cash_state,
                position_qty=position_qty,
                orders=orders,
                order_index=order_index,
            )
            selected = self.rank_policy.select(day_intents)
            if not selected:
                continue
            entry_sizing_cash_date = self._estimated_execution_date(
                trade_date=trade_date,
                context=context,
                side=ExecutionSide.BUY,
            )
            cash_state = cash_state.roll_to(entry_sizing_cash_date)
            day_budget_base = _topn_budget_base(
                context=context,
                cash_state=cash_state,
                use_equity=self.sizing_policy.denominator is not None,
            )
            base_weight = 1.0 / float(self.sizing_policy.denominator or max(1, len(selected)))

            for intent in selected:
                order_request = _resolve_signal_order_request(intent=intent, default_reason="pyramid_add")
                candidate_order_id = _make_order_id(trade_date=trade_date, symbol=intent.symbol, index=order_index)
                held_quantity = position_qty.get(intent.symbol, 0.0)
                cost_basis = position_cost_basis.get(intent.symbol)
                current_price = self._lookup_current_reference_price(
                    symbol=intent.symbol,
                    trade_date=trade_date,
                    context=context,
                )
                if current_price is None:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="missing_price_proxy",
                            message="No same-day pyramid reference price was available.",
                            metadata={
                                "intent_score": intent.score,
                                "entry_mode": "pyramid_add",
                                "pyramid_step_pct": self.pyramid_step_pct,
                            },
                        )
                    )
                    order_index += 1
                    continue
                if held_quantity <= 0:
                    budget = min(day_budget_base * base_weight, cash_state.buying_power)
                    quantity = self._shares_from_budget(budget=budget, reference_price=current_price)
                    estimated_cash_cost = self._estimate_buy_order_cost(
                        reference_price=current_price,
                        quantity=quantity,
                    )
                    if quantity <= 0:
                        rejections.append(
                            _build_portfolio_rejection(
                                order_id=candidate_order_id,
                                trade_date=trade_date,
                                symbol=intent.symbol,
                                requested_quantity=0.0,
                                reason_code="insufficient_cash",
                                message="Pyramid base-entry budget was insufficient for the minimum trade lot.",
                                metadata={
                                    "budget": budget,
                                    "price_proxy": current_price,
                                    "order_sequence": order_index,
                                    "entry_mode": "pyramid_add",
                                    "pyramid_action": "base_entry",
                                    "sizing_cash_date": entry_sizing_cash_date,
                                    "sizing_buying_power_before": cash_state.buying_power,
                                },
                            )
                        )
                        order_index += 1
                        continue
                    cash_state_before = cash_state
                    cash_state = cash_state.spend(amount=estimated_cash_cost)
                    position_qty[intent.symbol] = held_quantity + quantity
                    position_cost_basis[intent.symbol] = current_price
                    orders.append(
                        Order(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            side=ExecutionSide.BUY,
                            quantity=quantity,
                            order_type=order_request.order_type,
                            tif=order_request.tif,
                            limit_price=order_request.limit_price,
                            reason=order_request.reason,
                            metadata={
                                "order_sequence": order_index,
                                "intent_score": intent.score,
                                "price_proxy": current_price,
                                "price_proxy_timing": self.reference_price_col,
                                "target_weight": base_weight,
                                "reserved_cash": estimated_cash_cost,
                                "estimated_cash_cost": estimated_cash_cost,
                                "sizing_cash_date": entry_sizing_cash_date,
                                "entry_mode": "pyramid_add",
                                "pyramid_action": "base_entry",
                                "pyramid_step_pct": self.pyramid_step_pct,
                                "pyramid_add_pct": self.pyramid_add_pct,
                                "source": "pyramid_add_policy",
                                **_cash_state_metadata(prefix="sizing", before=cash_state_before, after=cash_state),
                                **order_request.metadata,
                            },
                        )
                    )
                    order_index += 1
                    continue

                if cost_basis is None or cost_basis <= 0:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="missing_cost_basis",
                            message="Pyramid add requires positive cost_basis for existing positions.",
                            metadata={"entry_mode": "pyramid_add", "held_quantity": held_quantity},
                        )
                    )
                    order_index += 1
                    continue

                add_trigger_price = cost_basis * (1.0 + self.pyramid_step_pct)
                add_count_before = add_counts.get(intent.symbol, 0)
                if current_price < add_trigger_price:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="pyramid_no_trigger",
                            message="Pyramid add trigger was not crossed.",
                            metadata={
                                "entry_mode": "pyramid_add",
                                "pyramid_action": "add",
                                "held_quantity": held_quantity,
                                "cost_basis": cost_basis,
                                "pyramid_reference_price": current_price,
                                "pyramid_add_trigger_price": add_trigger_price,
                                "pyramid_add_count_before": add_count_before,
                                "max_add_count": self.max_add_count,
                                "pyramid_step_pct": self.pyramid_step_pct,
                                "pyramid_add_pct": self.pyramid_add_pct,
                            },
                        )
                    )
                    order_index += 1
                    continue
                if add_count_before >= self.max_add_count:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="pyramid_max_add_count_reached",
                            message="Pyramid add trigger fired but max_add_count was already reached.",
                            metadata={
                                "entry_mode": "pyramid_add",
                                "pyramid_action": "add",
                                "held_quantity": held_quantity,
                                "cost_basis": cost_basis,
                                "pyramid_reference_price": current_price,
                                "pyramid_add_trigger_price": add_trigger_price,
                                "pyramid_add_count_before": add_count_before,
                                "max_add_count": self.max_add_count,
                            },
                        )
                    )
                    order_index += 1
                    continue
                budget = min(day_budget_base * base_weight * self.pyramid_add_pct, cash_state.buying_power)
                quantity = self._shares_from_budget(budget=budget, reference_price=current_price)
                estimated_cash_cost = self._estimate_buy_order_cost(reference_price=current_price, quantity=quantity)
                if quantity <= 0:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=candidate_order_id,
                            trade_date=trade_date,
                            symbol=intent.symbol,
                            requested_quantity=0.0,
                            reason_code="insufficient_cash",
                            message="Pyramid add budget was insufficient for the minimum trade lot.",
                            metadata={
                                "budget": budget,
                                "price_proxy": current_price,
                                "order_sequence": order_index,
                                "entry_mode": "pyramid_add",
                                "pyramid_action": "add",
                                "pyramid_add_trigger_price": add_trigger_price,
                                "pyramid_add_count_before": add_count_before,
                                "max_add_count": self.max_add_count,
                                "cost_basis": cost_basis,
                                "sizing_cash_date": entry_sizing_cash_date,
                                "sizing_buying_power_before": cash_state.buying_power,
                            },
                        )
                    )
                    order_index += 1
                    continue
                cash_state_before = cash_state
                cash_state = cash_state.spend(amount=estimated_cash_cost)
                position_qty[intent.symbol] = held_quantity + quantity
                position_cost_basis[intent.symbol] = (
                    (held_quantity * cost_basis) + (quantity * current_price)
                ) / (held_quantity + quantity)
                add_counts[intent.symbol] = add_count_before + 1
                orders.append(
                    Order(
                        order_id=candidate_order_id,
                        trade_date=trade_date,
                        symbol=intent.symbol,
                        side=ExecutionSide.BUY,
                        quantity=quantity,
                        order_type=order_request.order_type,
                        tif=order_request.tif,
                        limit_price=order_request.limit_price,
                        reason=order_request.reason,
                        metadata={
                            "order_sequence": order_index,
                            "intent_score": intent.score,
                            "price_proxy": current_price,
                            "price_proxy_timing": self.reference_price_col,
                            "target_weight": base_weight * self.pyramid_add_pct,
                            "reserved_cash": estimated_cash_cost,
                            "estimated_cash_cost": estimated_cash_cost,
                            "sizing_cash_date": entry_sizing_cash_date,
                            "entry_mode": "pyramid_add",
                            "pyramid_action": "add",
                            "pyramid_step_pct": self.pyramid_step_pct,
                            "pyramid_add_pct": self.pyramid_add_pct,
                            "pyramid_add_trigger_price": add_trigger_price,
                            "pyramid_add_count_before": add_count_before,
                            "pyramid_add_count_after": add_counts[intent.symbol],
                            "max_add_count": self.max_add_count,
                            "cost_basis": cost_basis,
                            "source": "pyramid_add_policy",
                            **_cash_state_metadata(prefix="sizing", before=cash_state_before, after=cash_state),
                            **order_request.metadata,
                        },
                    )
                )
                order_index += 1

        return PortfolioBuildResult(orders=tuple(orders), rejections=tuple(rejections))

    def _lookup_current_reference_price(
        self,
        *,
        symbol: str,
        trade_date: str,
        context: PortfolioContext,
    ) -> float | None:
        return GridRebalancePortfolioPolicy._lookup_current_reference_price(
            self,
            symbol=symbol,
            trade_date=trade_date,
            context=context,
        )


@dataclass(slots=True)
class RebalanceToTargetPortfolioPolicy(TopNEqualWeightPortfolioPolicy):
    """Rebalance TopN candidates and existing holdings toward equal target weights."""

    rebalance_tolerance_pct: float = 0.02

    def __post_init__(self) -> None:
        TopNEqualWeightPortfolioPolicy.__post_init__(self)
        if self.rebalance_tolerance_pct < 0:
            raise InvalidEngineRequestError(
                "RebalanceToTargetPortfolioPolicy.rebalance_tolerance_pct must be non-negative."
            )

    def build_orders(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> tuple[Order, ...]:
        normalized = self.intent_normalizer.normalize(intents)
        if not normalized:
            return PortfolioBuildResult()

        orders: list[Order] = []
        rejections: list[OrderRejection] = []
        order_index = 1
        cash_state = _initial_sizing_cash_state(policy=self, context=context)
        position_qty = _aggregate_long_positions(context)

        for trade_date, grouped in groupby(normalized, key=lambda item: item.trade_date):
            day_intents = list(grouped)
            cash_state, order_index = _append_signal_exit_orders(
                policy=self,
                trade_date=trade_date,
                day_intents=day_intents,
                context=context,
                cash_state=cash_state,
                position_qty=position_qty,
                orders=orders,
                order_index=order_index,
            )
            selected = self.rank_policy.select(day_intents)
            if not selected:
                continue
            selected_symbols = {intent.symbol for intent in selected}
            all_symbols = sorted(set(position_qty) | selected_symbols, key=str.casefold)
            reference_prices: dict[str, float] = {}
            missing_symbols: list[str] = []
            for symbol in all_symbols:
                current_price = self._lookup_current_reference_price(
                    symbol=symbol,
                    trade_date=trade_date,
                    context=context,
                )
                if current_price is None:
                    missing_symbols.append(symbol)
                    continue
                reference_prices[symbol] = current_price
            if missing_symbols:
                for symbol in missing_symbols:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=_make_order_id(trade_date=trade_date, symbol=symbol, index=order_index),
                            trade_date=trade_date,
                            symbol=symbol,
                            requested_quantity=0.0,
                            reason_code="missing_price_proxy",
                            message="No same-day rebalance reference price was available.",
                            metadata={"entry_mode": "rebalance_to_target"},
                        )
                    )
                    order_index += 1
                continue

            entry_sizing_cash_date = self._estimated_execution_date(
                trade_date=trade_date,
                context=context,
                side=ExecutionSide.BUY,
            )
            exit_sizing_cash_date = self._estimated_execution_date(
                trade_date=trade_date,
                context=context,
                side=ExecutionSide.SELL,
            )
            cash_state = cash_state.roll_to(min(entry_sizing_cash_date, exit_sizing_cash_date))
            equity = max(float(context.equity if context.equity is not None else cash_state.buying_power), 0.0)
            if equity <= 0:
                continue
            target_weight = 1.0 / float(self.sizing_policy.denominator or max(1, len(selected)))
            target_values = {intent.symbol: equity * target_weight for intent in selected}

            for symbol in all_symbols:
                held_quantity = position_qty.get(symbol, 0.0)
                current_price = reference_prices[symbol]
                current_value = held_quantity * current_price
                target_value = target_values.get(symbol, 0.0)
                drift = current_value - target_value
                tolerance_value = equity * float(self.rebalance_tolerance_pct)
                if abs(drift) <= tolerance_value:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=_make_order_id(trade_date=trade_date, symbol=symbol, index=order_index),
                            trade_date=trade_date,
                            symbol=symbol,
                            requested_quantity=0.0,
                            reason_code="rebalance_within_tolerance",
                            message="Rebalance drift was within tolerance.",
                            metadata={
                                "entry_mode": "rebalance_to_target",
                                "rebalance_action": "hold",
                                "current_value": current_value,
                                "target_value": target_value,
                                "rebalance_tolerance_pct": self.rebalance_tolerance_pct,
                                "rebalance_tolerance_value": tolerance_value,
                            },
                        )
                    )
                    order_index += 1
                    continue
                if drift > 0:
                    quantity = self._round_down_to_lot(drift / current_price)
                    if quantity <= 0:
                        rejections.append(
                            _build_portfolio_rejection(
                                order_id=_make_order_id(trade_date=trade_date, symbol=symbol, index=order_index),
                                trade_date=trade_date,
                                symbol=symbol,
                                requested_quantity=0.0,
                                reason_code="rebalance_reduce_below_lot",
                                message="Rebalance reduce quantity was below one lot.",
                                metadata={
                                    "entry_mode": "rebalance_to_target",
                                    "rebalance_action": "reduce",
                                    "current_value": current_value,
                                    "target_value": target_value,
                                },
                            )
                        )
                        order_index += 1
                        continue
                    quantity = min(quantity, held_quantity)
                    order_request = _signal_order_request_for_symbol(
                        day_intents=day_intents,
                        symbol=symbol,
                        default_reason="rebalance_reduce",
                    )
                    sell_net_estimate = self._estimate_sell_order_net(reference_price=current_price, quantity=quantity)
                    cash_state_before = cash_state
                    cash_state = cash_state.add_pending(amount=sell_net_estimate, trade_date=exit_sizing_cash_date)
                    position_qty[symbol] = max(0.0, held_quantity - quantity)
                    orders.append(
                        Order(
                            order_id=_make_order_id(trade_date=trade_date, symbol=symbol, index=order_index),
                            trade_date=trade_date,
                            symbol=symbol,
                            side=ExecutionSide.SELL,
                            quantity=quantity,
                            order_type=order_request.order_type,
                            tif=order_request.tif,
                            limit_price=order_request.limit_price,
                            reason=order_request.reason,
                            metadata={
                                "order_sequence": order_index,
                                "price_proxy": current_price,
                                "price_proxy_timing": self.reference_price_col,
                                "estimated_cash_release": sell_net_estimate,
                                "sizing_cash_date": exit_sizing_cash_date,
                                "entry_mode": "rebalance_to_target",
                                "rebalance_action": "reduce",
                                "current_value": current_value,
                                "target_value": target_value,
                                "target_weight": target_weight if symbol in selected_symbols else 0.0,
                                "rebalance_tolerance_pct": self.rebalance_tolerance_pct,
                                "source": "rebalance_to_target_policy",
                                **_cash_state_metadata(prefix="sizing", before=cash_state_before, after=cash_state),
                                **order_request.metadata,
                            },
                        )
                    )
                    order_index += 1
                    continue

                cash_state = cash_state.roll_to(entry_sizing_cash_date)
                buy_budget = min(abs(drift), cash_state.buying_power)
                quantity = self._shares_from_budget(budget=buy_budget, reference_price=current_price)
                estimated_cash_cost = self._estimate_buy_order_cost(reference_price=current_price, quantity=quantity)
                if quantity <= 0:
                    rejections.append(
                        _build_portfolio_rejection(
                            order_id=_make_order_id(trade_date=trade_date, symbol=symbol, index=order_index),
                            trade_date=trade_date,
                            symbol=symbol,
                            requested_quantity=0.0,
                            reason_code="insufficient_cash",
                            message="Rebalance buy budget was insufficient for the minimum trade lot.",
                            metadata={
                                "budget": buy_budget,
                                "price_proxy": current_price,
                                "order_sequence": order_index,
                                "entry_mode": "rebalance_to_target",
                                "rebalance_action": "increase",
                                "current_value": current_value,
                                "target_value": target_value,
                                "sizing_cash_date": entry_sizing_cash_date,
                                "sizing_buying_power_before": cash_state.buying_power,
                            },
                        )
                    )
                    order_index += 1
                    continue
                order_request = _signal_order_request_for_symbol(
                    day_intents=day_intents,
                    symbol=symbol,
                    default_reason="rebalance_increase",
                )
                cash_state_before = cash_state
                cash_state = cash_state.spend(amount=estimated_cash_cost)
                position_qty[symbol] = held_quantity + quantity
                orders.append(
                    Order(
                        order_id=_make_order_id(trade_date=trade_date, symbol=symbol, index=order_index),
                        trade_date=trade_date,
                        symbol=symbol,
                        side=ExecutionSide.BUY,
                        quantity=quantity,
                        order_type=order_request.order_type,
                        tif=order_request.tif,
                        limit_price=order_request.limit_price,
                        reason=order_request.reason,
                        metadata={
                            "order_sequence": order_index,
                            "price_proxy": current_price,
                            "price_proxy_timing": self.reference_price_col,
                            "target_weight": target_weight,
                            "budget": buy_budget,
                            "reserved_cash": estimated_cash_cost,
                            "estimated_cash_cost": estimated_cash_cost,
                            "sizing_cash_date": entry_sizing_cash_date,
                            "entry_mode": "rebalance_to_target",
                            "rebalance_action": "increase",
                            "current_value": current_value,
                            "target_value": target_value,
                            "rebalance_tolerance_pct": self.rebalance_tolerance_pct,
                            "source": "rebalance_to_target_policy",
                            **_cash_state_metadata(prefix="sizing", before=cash_state_before, after=cash_state),
                            **order_request.metadata,
                        },
                    )
                )
                order_index += 1

        return PortfolioBuildResult(orders=tuple(orders), rejections=tuple(rejections))

    def _lookup_current_reference_price(
        self,
        *,
        symbol: str,
        trade_date: str,
        context: PortfolioContext,
    ) -> float | None:
        return GridRebalancePortfolioPolicy._lookup_current_reference_price(
            self,
            symbol=symbol,
            trade_date=trade_date,
            context=context,
        )


@dataclass(frozen=True, slots=True)
class RiskOverlayReducePortfolioPolicy:
    """Reduce existing positions when portfolio drawdown crosses a threshold, otherwise delegate."""

    inner: Any
    risk_drawdown_pct: float = 0.10
    risk_reduce_pct: float = 0.50
    lot_size: int = 100
    sell_timing: str = "next_open"
    commission_rate: float = 0.0
    min_commission: float = 0.0
    stamp_duty_rate: float = 0.0
    slippage_bps: float = 0.0

    def __post_init__(self) -> None:
        if self.risk_drawdown_pct <= 0:
            raise InvalidEngineRequestError("RiskOverlayReducePortfolioPolicy.risk_drawdown_pct must be positive.")
        if self.risk_reduce_pct <= 0 or self.risk_reduce_pct > 1:
            raise InvalidEngineRequestError("RiskOverlayReducePortfolioPolicy.risk_reduce_pct must be in (0, 1].")
        if self.lot_size <= 0:
            raise InvalidEngineRequestError("RiskOverlayReducePortfolioPolicy.lot_size must be positive.")
        normalized_sell_timing = _normalize_portfolio_execution_timing(
            self.sell_timing,
            field_name="RiskOverlayReducePortfolioPolicy.sell_timing",
            allowed=("next_open", "signal_close"),
        )
        object.__setattr__(self, "sell_timing", normalized_sell_timing)

    def build_orders(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> PortfolioBuildResult:
        if not self._risk_triggered(context=context):
            return _normalize_portfolio_build_result(self.inner.build_orders(intents=intents, context=context))

        helper = TopNEqualWeightPortfolioPolicy(
            top_n=1,
            lot_size=self.lot_size,
            commission_rate=self.commission_rate,
            min_commission=self.min_commission,
            stamp_duty_rate=self.stamp_duty_rate,
            slippage_bps=self.slippage_bps,
            sell_timing=self.sell_timing,
        )
        trade_date = _context_trade_date(context) or _first_intent_trade_date(intents) or str(context.run_spec.start_date)
        exit_sizing_cash_date = helper._estimated_execution_date(
            trade_date=trade_date,
            context=context,
            side=ExecutionSide.SELL,
        )
        orders: list[Order] = []
        rejections: list[OrderRejection] = []
        position_qty = _aggregate_long_positions(context)
        cash_state = _initial_sizing_cash_state(policy=helper, context=context)
        risk_peak_equity = _resolve_context_float(context, "context_peak_equity", "portfolio_peak_equity")
        current_equity = _resolve_context_float(context, "context_ledger_equity", "portfolio_equity")
        risk_drawdown = _resolve_context_float(context, "context_drawdown_pct", "portfolio_drawdown_pct")
        order_index = 1
        cash_state, order_index = _append_signal_exit_orders(
            policy=helper,
            trade_date=trade_date,
            day_intents=tuple(intent for intent in intents if getattr(intent, "trade_date", None) == trade_date),
            context=context,
            cash_state=cash_state,
            position_qty=position_qty,
            orders=orders,
            order_index=order_index,
        )
        for symbol in sorted(position_qty, key=str.casefold):
            held_quantity = position_qty[symbol]
            raw_quantity = held_quantity * float(self.risk_reduce_pct)
            quantity = helper._round_down_to_lot(raw_quantity)
            candidate_order_id = _make_order_id(trade_date=trade_date, symbol=symbol, index=order_index)
            if quantity <= 0:
                rejections.append(
                    _build_portfolio_rejection(
                        order_id=candidate_order_id,
                        trade_date=trade_date,
                        symbol=symbol,
                        requested_quantity=0.0,
                        reason_code="risk_reduce_below_lot",
                        message="Risk overlay reduce quantity was below one lot.",
                        metadata={
                            "entry_mode": "batch_topn",
                            "risk_overlay_action": "reduce",
                            "held_quantity": held_quantity,
                            "risk_reduce_pct": self.risk_reduce_pct,
                            "source": "risk_overlay_reduce_policy",
                        },
                    )
                )
                order_index += 1
                continue
            sell_price = helper._lookup_price_proxy(
                symbol=symbol,
                trade_date=trade_date,
                context=context,
                side=ExecutionSide.SELL,
            )
            sell_net_estimate = (
                helper._estimate_sell_order_net(reference_price=sell_price, quantity=quantity)
                if sell_price is not None
                else None
            )
            orders.append(
                Order(
                    order_id=candidate_order_id,
                    trade_date=trade_date,
                    symbol=symbol,
                    side=ExecutionSide.SELL,
                    quantity=quantity,
                    reason="risk_overlay_reduce",
                    metadata={
                        "order_sequence": order_index,
                        "price_proxy": sell_price,
                        "price_proxy_timing": helper._proxy_timing(side=ExecutionSide.SELL),
                        "estimated_cash_release": sell_net_estimate,
                        "sizing_cash_date": exit_sizing_cash_date,
                        "entry_mode": "batch_topn",
                        "risk_overlay_action": "reduce",
                        "risk_drawdown_pct": self.risk_drawdown_pct,
                        "risk_reduce_pct": self.risk_reduce_pct,
                        "risk_peak_equity": risk_peak_equity,
                        "risk_current_equity": current_equity,
                        "risk_current_drawdown_pct": risk_drawdown,
                        "source": "risk_overlay_reduce_policy",
                    },
                )
            )
            order_index += 1

        return PortfolioBuildResult(orders=tuple(orders), rejections=tuple(rejections))

    def _risk_triggered(self, *, context: PortfolioContext) -> bool:
        raw_drawdown = _resolve_context_float(context, "context_drawdown_pct", "portfolio_drawdown_pct")
        if raw_drawdown is not None:
            drawdown = abs(float(raw_drawdown))
            return drawdown >= float(self.risk_drawdown_pct)
        peak_equity = _resolve_context_float(context, "context_peak_equity", "portfolio_peak_equity")
        current_equity = _resolve_context_float(context, "context_ledger_equity", "portfolio_equity")
        if peak_equity is None or current_equity is None:
            return False
        if peak_equity <= 0:
            return False
        drawdown = max(0.0, float(peak_equity - current_equity) / float(peak_equity))
        return drawdown >= float(self.risk_drawdown_pct)


@dataclass(slots=True)
class SignalPassthroughPortfolioPolicy:
    """
    Minimal portfolio policy that preserves exact order instructions from signal metadata.

    This policy is intentionally narrow: it only accepts ``SignalIntent`` inputs that
    already carry an explicit ``requested_quantity`` and simply materializes them into
    orders without equal-weight sizing or cash preallocation.
    """

    intent_normalizer: IntentNormalizer = field(
        default_factory=lambda: IntentNormalizer(
            frozenset(
                (
                    IntentSide.LONG,
                    IntentSide.EXIT_LONG,
                    IntentSide.SHORT,
                    IntentSide.EXIT_SHORT,
                )
            )
        )
    )

    def build_orders(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> tuple[Order, ...]:
        del context

        normalized = self.intent_normalizer.normalize(intents)
        if not normalized:
            return PortfolioBuildResult()

        normalized = tuple(
            sorted(
                normalized,
                key=lambda item: (
                    item.trade_date,
                    _parse_requested_order_sequence(item.metadata if isinstance(item.metadata, Mapping) else {}) or 0,
                    item.symbol,
                    item.side.value,
                ),
            )
        )
        orders: list[Order] = []
        order_index = 1
        for trade_date, grouped in groupby(normalized, key=lambda item: item.trade_date):
            for intent in grouped:
                order_request = _resolve_signal_order_request(intent=intent, default_reason="signal_passthrough")
                metadata = intent.metadata if isinstance(intent.metadata, Mapping) else {}
                quantity = _parse_requested_quantity(metadata)
                requested_order_sequence = _parse_requested_order_sequence(metadata)
                order_sequence = requested_order_sequence or order_index
                request_metadata = dict(order_request.metadata)
                if requested_order_sequence is not None:
                    request_metadata["requested_order_sequence"] = requested_order_sequence
                orders.append(
                    Order(
                        order_id=_make_order_id(trade_date=trade_date, symbol=intent.symbol, index=order_index),
                        trade_date=trade_date,
                        symbol=intent.symbol,
                        side=_resolve_signal_execution_side(intent),
                        quantity=quantity,
                        order_type=order_request.order_type,
                        tif=order_request.tif,
                        limit_price=order_request.limit_price,
                        reason=order_request.reason,
                        metadata={
                            "order_sequence": order_sequence,
                            "intent_score": intent.score,
                            "requested_quantity": quantity,
                            "source": "signal_passthrough_policy",
                            **request_metadata,
                        },
                    )
                )
                order_index += 1

        return PortfolioBuildResult(orders=tuple(orders))


@dataclass(frozen=True, slots=True)
class ManagedExitPortfolioPolicy:
    """Apply rule-managed long exits and entry cooldown before delegating."""

    inner: Any
    managed_exit_mode: str = "disabled"
    hold_n_days: int = 0
    take_profit_pct: float = 0.0
    stop_loss_pct: float = 0.0
    trailing_stop_pct: float = 0.0
    cooldown_after_exit_days: int = 0

    def __post_init__(self) -> None:
        allowed_modes = {
            "disabled",
            "hold_n_days",
            "take_profit_stop_loss",
            "hold_n_days_or_take_profit_stop_loss",
        }
        if self.managed_exit_mode not in allowed_modes:
            raise InvalidEngineRequestError("ManagedExitPortfolioPolicy.managed_exit_mode is unsupported.")
        if self.hold_n_days < 0:
            raise InvalidEngineRequestError("ManagedExitPortfolioPolicy.hold_n_days must be non-negative.")
        if self.take_profit_pct < 0:
            raise InvalidEngineRequestError("ManagedExitPortfolioPolicy.take_profit_pct must be non-negative.")
        if self.stop_loss_pct < 0:
            raise InvalidEngineRequestError("ManagedExitPortfolioPolicy.stop_loss_pct must be non-negative.")
        if self.trailing_stop_pct < 0:
            raise InvalidEngineRequestError("ManagedExitPortfolioPolicy.trailing_stop_pct must be non-negative.")
        if self.cooldown_after_exit_days < 0:
            raise InvalidEngineRequestError(
                "ManagedExitPortfolioPolicy.cooldown_after_exit_days must be non-negative."
            )
        if self.managed_exit_mode in {"hold_n_days", "hold_n_days_or_take_profit_stop_loss"}:
            if self.hold_n_days <= 0:
                raise InvalidEngineRequestError(
                    "ManagedExitPortfolioPolicy.hold_n_days must be positive for hold-day exits."
                )
        if self.managed_exit_mode in {"take_profit_stop_loss", "hold_n_days_or_take_profit_stop_loss"}:
            if self.take_profit_pct <= 0 and self.stop_loss_pct <= 0:
                raise InvalidEngineRequestError(
                    "ManagedExitPortfolioPolicy requires take_profit_pct or stop_loss_pct for profit/loss exits."
                )
        if self.managed_exit_mode == "disabled":
            if self.hold_n_days or self.take_profit_pct or self.stop_loss_pct:
                raise InvalidEngineRequestError(
                    "ManagedExitPortfolioPolicy disabled mode requires hold/profit/loss parameters to be zero."
                )

    def build_orders(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> PortfolioBuildResult:
        normalized_existing = tuple(intents)
        filtered_intents, cooldown_rejections = self._filter_cooldown_intents(
            intents=normalized_existing,
            context=context,
        )
        synthetic_exits = (
            self._build_managed_exit_intents(
                intents=filtered_intents,
                context=context,
            )
            if self._has_active_exit_overlay() and context.existing_positions
            else ()
        )
        result = _normalize_portfolio_build_result(
            self.inner.build_orders(intents=(*filtered_intents, *synthetic_exits), context=context)
        )
        if not cooldown_rejections:
            return result
        return PortfolioBuildResult(
            orders=result.orders,
            rejections=(*cooldown_rejections, *result.rejections),
        )

    def _has_active_exit_overlay(self) -> bool:
        return self.managed_exit_mode != "disabled" or self.trailing_stop_pct > 0

    def _filter_cooldown_intents(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> tuple[tuple[IntentLike, ...], tuple[OrderRejection, ...]]:
        if self.cooldown_after_exit_days <= 0:
            return tuple(intents), ()
        exit_dates = _resolve_recent_exit_dates_by_symbol(context=context)
        if not exit_dates:
            return tuple(intents), ()
        context_trade_date = _context_trade_date(context)
        filtered: list[IntentLike] = []
        rejections: list[OrderRejection] = []
        for index, intent in enumerate(intents, start=1):
            if not isinstance(intent, SignalIntent) or intent.side is not IntentSide.LONG:
                filtered.append(intent)
                continue
            lookup_key = intent.symbol.casefold()
            last_exit_date = exit_dates.get(lookup_key)
            if last_exit_date is None:
                filtered.append(intent)
                continue
            trade_date = context_trade_date or pd.Timestamp(intent.trade_date).strftime("%Y-%m-%d")
            elapsed_days = _holding_trade_days(open_date=last_exit_date, trade_date=trade_date, context=context)
            if elapsed_days > self.cooldown_after_exit_days:
                filtered.append(intent)
                continue
            rejections.append(
                _build_portfolio_rejection(
                    order_id=f"cooldown:{trade_date}:{intent.symbol}:{index}",
                    trade_date=trade_date,
                    symbol=intent.symbol,
                    requested_quantity=0.0,
                    reason_code="cooldown_after_exit",
                    message="Entry intent was rejected by cooldown_after_exit_days.",
                    metadata={
                        "intent_score": float(intent.score),
                        "last_exit_date": last_exit_date,
                        "cooldown_after_exit_days": int(self.cooldown_after_exit_days),
                        "cooldown_elapsed_trade_days": int(elapsed_days),
                        "source": "managed_exit_portfolio_policy",
                    },
                )
            )
        return tuple(filtered), tuple(rejections)

    def _build_managed_exit_intents(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> tuple[SignalIntent, ...]:
        context_trade_date = _context_trade_date(context)
        if context_trade_date is None:
            return ()
        explicit_exit_symbols = {
            intent.symbol
            for intent in intents
            if isinstance(intent, SignalIntent)
            and intent.trade_date == context_trade_date
            and intent.side is IntentSide.EXIT_LONG
        }

        reasons_by_symbol: dict[str, set[str]] = {}
        for lot in sorted(context.existing_positions, key=lambda item: (item.symbol, item.open_date)):
            if lot.side is not PositionSide.LONG:
                raise InvalidEngineRequestError("ManagedExitPortfolioPolicy only supports long positions.")
            if lot.symbol in explicit_exit_symbols:
                continue
            reasons = self._exit_reasons_for_lot(lot=lot, trade_date=context_trade_date, context=context)
            if not reasons:
                continue
            bucket = reasons_by_symbol.setdefault(lot.symbol, set())
            bucket.update(reasons)
        synthetic: list[SignalIntent] = []
        reason_order = ("hold_n_days", "take_profit", "stop_loss", "trailing_stop")
        for symbol in sorted(reasons_by_symbol, key=str.casefold):
            reasons = tuple(reason for reason in reason_order if reason in reasons_by_symbol[symbol])
            synthetic.append(
                SignalIntent(
                    trade_date=context_trade_date,
                    symbol=symbol,
                    side=IntentSide.EXIT_LONG,
                    score=float(1_000_000.0 + len(reasons)),
                    metadata={
                        "requested_reason": "managed_exit",
                        "managed_exit_mode": self.managed_exit_mode,
                        "managed_exit_reasons": tuple(reasons),
                        "hold_n_days": int(self.hold_n_days),
                        "take_profit_pct": float(self.take_profit_pct),
                        "stop_loss_pct": float(self.stop_loss_pct),
                        "trailing_stop_pct": float(self.trailing_stop_pct),
                        "cooldown_after_exit_days": int(self.cooldown_after_exit_days),
                        "managed_exit_source": "managed_exit_portfolio_policy",
                    },
                )
            )
        return tuple(synthetic)

    def _exit_reasons_for_lot(
        self,
        *,
        lot: PositionLot,
        trade_date: str,
        context: PortfolioContext,
    ) -> tuple[str, ...]:
        reasons: list[str] = []
        if self.managed_exit_mode in {"hold_n_days", "hold_n_days_or_take_profit_stop_loss"}:
            holding_days = _holding_trade_days(
                open_date=lot.open_date,
                trade_date=trade_date,
                context=context,
            )
            if holding_days >= self.hold_n_days:
                reasons.append("hold_n_days")

        if self.managed_exit_mode in {"take_profit_stop_loss", "hold_n_days_or_take_profit_stop_loss"}:
            reference_price = _lookup_same_day_close(symbol=lot.symbol, trade_date=trade_date, context=context)
            cost_basis = float(lot.cost_basis)
            if cost_basis <= 0:
                raise InvalidEngineRequestError("ManagedExitPortfolioPolicy requires positive cost_basis.")
            if self.take_profit_pct > 0 and reference_price >= cost_basis * (1.0 + self.take_profit_pct):
                reasons.append("take_profit")
            if self.stop_loss_pct > 0 and reference_price <= cost_basis * (1.0 - self.stop_loss_pct):
                reasons.append("stop_loss")

        if self.trailing_stop_pct > 0:
            reference_price = _lookup_same_day_close(symbol=lot.symbol, trade_date=trade_date, context=context)
            trailing_high = _lookup_trailing_high_close(lot=lot, trade_date=trade_date, context=context)
            if reference_price <= trailing_high * (1.0 - self.trailing_stop_pct):
                reasons.append("trailing_stop")

        return tuple(reasons)


def _aggregate_long_positions(context: PortfolioContext) -> dict[str, float]:
    quantities: dict[str, float] = {}
    for lot in context.existing_positions:
        if lot.side is not PositionSide.LONG:
            raise InvalidEngineRequestError("Phase 4 portfolio policy only supports long existing positions.")
        quantities[lot.symbol] = quantities.get(lot.symbol, 0.0) + float(lot.quantity)
    return quantities


def _aggregate_long_position_cost_basis(context: PortfolioContext) -> dict[str, float]:
    quantities: dict[str, float] = {}
    costs: dict[str, float] = {}
    for lot in context.existing_positions:
        if lot.side is not PositionSide.LONG:
            raise InvalidEngineRequestError("Phase 4 portfolio policy only supports long existing positions.")
        quantity = float(lot.quantity)
        quantities[lot.symbol] = quantities.get(lot.symbol, 0.0) + quantity
        costs[lot.symbol] = costs.get(lot.symbol, 0.0) + quantity * float(lot.cost_basis)
    return {
        symbol: costs[symbol] / quantity
        for symbol, quantity in quantities.items()
        if quantity > 0
    }


def _aggregate_grid_add_counts(context: PortfolioContext) -> dict[str, int]:
    counts: dict[str, int] = {}
    for lot in context.existing_positions:
        if lot.side is not PositionSide.LONG:
            raise InvalidEngineRequestError("Phase 4 portfolio policy only supports long existing positions.")
        metadata = lot.metadata if isinstance(lot.metadata, Mapping) else {}
        raw_count = metadata.get("grid_add_count")
        if raw_count is None:
            raw_count = metadata.get("grid_add_count_after")
        if raw_count is None:
            continue
        try:
            count = int(raw_count)
        except (TypeError, ValueError) as exc:
            raise InvalidEngineRequestError("PositionLot.metadata.grid_add_count must be an integer.") from exc
        if count < 0:
            raise InvalidEngineRequestError("PositionLot.metadata.grid_add_count must be non-negative.")
        counts[lot.symbol] = max(counts.get(lot.symbol, 0), count)
    return counts


def _aggregate_pyramid_add_counts(context: PortfolioContext) -> dict[str, int]:
    counts: dict[str, int] = {}
    for lot in context.existing_positions:
        if lot.side is not PositionSide.LONG:
            raise InvalidEngineRequestError("Phase 4 portfolio policy only supports long existing positions.")
        metadata = lot.metadata if isinstance(lot.metadata, Mapping) else {}
        raw_count = metadata.get("pyramid_add_count")
        if raw_count is None:
            raw_count = metadata.get("pyramid_add_count_after")
        if raw_count is None:
            continue
        try:
            count = int(raw_count)
        except (TypeError, ValueError) as exc:
            raise InvalidEngineRequestError("PositionLot.metadata.pyramid_add_count must be an integer.") from exc
        if count < 0:
            raise InvalidEngineRequestError("PositionLot.metadata.pyramid_add_count must be non-negative.")
        counts[lot.symbol] = max(counts.get(lot.symbol, 0), count)
    return counts


def _topn_budget_base(
    *,
    context: PortfolioContext,
    cash_state: "_PortfolioSizingCashState",
    use_equity: bool,
) -> float:
    if use_equity and context.equity is not None:
        equity = float(context.equity)
        if equity <= 0 and cash_state.margin_headroom <= 0:
            return 0.0
        return max(0.0, equity) + max(0.0, cash_state.margin_headroom)
    return cash_state.buying_power


def _normalize_portfolio_build_result(result: PortfolioBuildResult | Sequence[Order]) -> PortfolioBuildResult:
    if isinstance(result, PortfolioBuildResult):
        return result
    return PortfolioBuildResult(orders=tuple(result))


def _initial_sizing_cash_state(
    *,
    policy: TopNEqualWeightPortfolioPolicy,
    context: PortfolioContext,
) -> "_PortfolioSizingCashState":
    max_margin_loan = resolve_max_margin_loan(run_spec=context.run_spec, override=None)
    margin_buffer_ratio = resolve_margin_buffer_ratio(run_spec=context.run_spec, override=None)
    settled_cash = float(context.run_spec.initial_cash if context.cash is None else context.cash)
    margin_headroom = (
        float(context.margin_headroom)
        if context.margin_headroom is not None
        else effective_max_margin_loan(
            max_margin_loan=max_margin_loan,
            margin_buffer_ratio=margin_buffer_ratio,
        )
    )
    return _PortfolioSizingCashState(
        settled_cash=settled_cash,
        pending_proceeds=tuple(context.pending_proceeds),
        margin_headroom=margin_headroom,
        margin_debt=float(context.margin_debt),
        trade_dates=policy._calendar_trade_dates(context=context),
        settlement_lag=int(getattr(context.run_spec, "sell_cash_settlement_lag", 1)),
    )


def _append_signal_exit_orders(
    *,
    policy: TopNEqualWeightPortfolioPolicy,
    trade_date: str,
    day_intents: Sequence[SignalIntent],
    context: PortfolioContext,
    cash_state: "_PortfolioSizingCashState",
    position_qty: dict[str, float],
    orders: list[Order],
    order_index: int,
) -> tuple["_PortfolioSizingCashState", int]:
    exit_sizing_cash_date = policy._estimated_execution_date(
        trade_date=trade_date,
        context=context,
        side=ExecutionSide.SELL,
    )
    cash_state = cash_state.roll_to(exit_sizing_cash_date)
    exit_intents = sorted(
        (intent for intent in day_intents if intent.side.value == "exit_long"),
        key=lambda item: item.symbol,
    )
    for intent in exit_intents:
        quantity = position_qty.get(intent.symbol, 0.0)
        if quantity <= 0:
            continue
        order_request = _resolve_signal_order_request(intent=intent, default_reason="signal_exit")
        reference_price = policy._lookup_price_proxy(
            symbol=intent.symbol,
            trade_date=trade_date,
            context=context,
            side=ExecutionSide.SELL,
        )
        sell_net_estimate = (
            policy._estimate_sell_order_net(reference_price=reference_price, quantity=quantity)
            if reference_price is not None
            else None
        )
        position_qty[intent.symbol] = 0.0
        cash_state_before = cash_state
        if sell_net_estimate is not None:
            cash_state = cash_state.add_pending(amount=sell_net_estimate, trade_date=exit_sizing_cash_date)
        orders.append(
            Order(
                order_id=_make_order_id(trade_date=trade_date, symbol=intent.symbol, index=order_index),
                trade_date=trade_date,
                symbol=intent.symbol,
                side=ExecutionSide.SELL,
                quantity=quantity,
                order_type=order_request.order_type,
                tif=order_request.tif,
                limit_price=order_request.limit_price,
                reason=order_request.reason,
                metadata={
                    "order_sequence": order_index,
                    "intent_score": intent.score,
                    "price_proxy": reference_price,
                    "price_proxy_timing": policy._proxy_timing(side=ExecutionSide.SELL),
                    "estimated_cash_release": sell_net_estimate,
                    "sizing_cash_date": exit_sizing_cash_date,
                    **_cash_state_metadata(prefix="sizing", before=cash_state_before, after=cash_state),
                    "source": policy._metadata_source(),
                    **order_request.metadata,
                },
            )
        )
        order_index += 1
    return cash_state, order_index


def _signal_order_request_for_symbol(
    *,
    day_intents: Sequence[SignalIntent],
    symbol: str,
    default_reason: str,
) -> "_SignalOrderRequest":
    for intent in day_intents:
        if intent.symbol == symbol:
            return _resolve_signal_order_request(intent=intent, default_reason=default_reason)
    return _SignalOrderRequest(
        order_type=OrderType.MARKET,
        tif=TimeInForce.DAY,
        limit_price=None,
        reason=default_reason,
        metadata={},
    )


def _first_intent_trade_date(intents: Sequence[IntentLike]) -> str | None:
    for intent in intents:
        trade_date = getattr(intent, "trade_date", None)
        if trade_date is not None and str(trade_date).strip():
            return pd.Timestamp(str(trade_date)).strftime("%Y-%m-%d")
    return None


def _resolve_context_float(context: PortfolioContext, *keys: str) -> float | None:
    if not isinstance(context.metadata, Mapping):
        return None
    for key in keys:
        if key not in context.metadata:
            continue
        value = context.metadata[key]
        if value is None:
            continue
        try:
            numeric = float(value)
        except (TypeError, ValueError) as exc:
            raise InvalidEngineRequestError(f"PortfolioContext.metadata.{key} must be numeric.") from exc
        if pd.isna(numeric):
            continue
        return numeric
    return None


def _context_trade_date(context: PortfolioContext) -> str | None:
    raw = context.metadata.get("context_trade_date") if isinstance(context.metadata, Mapping) else None
    if raw is None or str(raw).strip() == "":
        return None
    return pd.Timestamp(str(raw)).strftime("%Y-%m-%d")


def _holding_trade_days(*, open_date: str, trade_date: str, context: PortfolioContext) -> int:
    trade_dates = _resolve_calendar_trade_dates(context=context)
    if not trade_dates:
        opened = pd.Timestamp(open_date)
        current = pd.Timestamp(trade_date)
        if current < opened:
            return 0
        return int((current - opened).days)
    open_stamp = pd.Timestamp(open_date).strftime("%Y-%m-%d")
    current_stamp = pd.Timestamp(trade_date).strftime("%Y-%m-%d")
    return sum(1 for item in trade_dates if open_stamp < item <= current_stamp)


def _lookup_same_day_close(*, symbol: str, trade_date: str, context: PortfolioContext) -> float:
    frame = context.market_data.prices.frames.get(symbol)
    if not isinstance(frame, pd.DataFrame):
        raise InvalidEngineRequestError(f"Missing price frame for symbol={symbol!r}.")
    if "trade_date" not in frame.columns:
        raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing 'trade_date'.")
    if "close" not in frame.columns:
        raise InvalidEngineRequestError(f"Price frame for symbol={symbol!r} missing 'close'.")
    normalized = frame
    if not is_datetime64_any_dtype(frame["trade_date"]):
        normalized = frame.copy()
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
    if not normalized["trade_date"].is_monotonic_increasing:
        normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    dates = pd.DatetimeIndex(normalized["trade_date"])
    target = pd.Timestamp(trade_date)
    position = int(dates.searchsorted(target, side="left"))
    if position >= len(normalized) or dates[position] != target:
        raise InvalidEngineRequestError(
            f"No same-day close price was available for symbol={symbol!r} trade_date={trade_date!r}."
        )
    return _coerce_positive_price(
        price=normalized["close"].iloc[position],
        symbol=symbol,
        column="close",
    )


def _lookup_trailing_high_close(*, lot: PositionLot, trade_date: str, context: PortfolioContext) -> float:
    candidates: list[float] = []
    metadata = lot.metadata if isinstance(lot.metadata, Mapping) else {}
    for key in ("trailing_high_price", "highest_price_since_entry", "highest_close_since_entry"):
        if key not in metadata:
            continue
        candidates.append(_coerce_positive_price(price=metadata[key], symbol=lot.symbol, column=key))

    frame = context.market_data.prices.frames.get(lot.symbol)
    if not isinstance(frame, pd.DataFrame):
        raise InvalidEngineRequestError(f"Missing price frame for symbol={lot.symbol!r}.")
    if "trade_date" not in frame.columns:
        raise InvalidEngineRequestError(f"Price frame for symbol={lot.symbol!r} missing 'trade_date'.")
    if "close" not in frame.columns:
        raise InvalidEngineRequestError(f"Price frame for symbol={lot.symbol!r} missing 'close'.")
    normalized = frame
    if not is_datetime64_any_dtype(frame["trade_date"]):
        normalized = frame.copy()
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
    if not normalized["trade_date"].is_monotonic_increasing:
        normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    open_date = pd.Timestamp(lot.open_date)
    current_date = pd.Timestamp(trade_date)
    mask = (normalized["trade_date"] >= open_date) & (normalized["trade_date"] <= current_date)
    close_values = pd.to_numeric(normalized.loc[mask, "close"], errors="raise")
    if not close_values.empty:
        candidates.append(_coerce_positive_price(price=float(close_values.max()), symbol=lot.symbol, column="close"))
    if not candidates:
        raise InvalidEngineRequestError(
            f"ManagedExitPortfolioPolicy requires close history for trailing stop symbol={lot.symbol!r}."
        )
    return max(candidates)


def _resolve_recent_exit_dates_by_symbol(*, context: PortfolioContext) -> dict[str, str]:
    if not isinstance(context.metadata, Mapping):
        return {}
    for key in ("last_exit_dates_by_symbol", "recent_exit_dates_by_symbol", "cooldown_exit_dates_by_symbol"):
        raw = context.metadata.get(key)
        if not isinstance(raw, Mapping):
            continue
        resolved: dict[str, str] = {}
        for symbol, exit_date in raw.items():
            symbol_text = str(symbol).strip()
            if not symbol_text or exit_date is None or str(exit_date).strip() == "":
                continue
            resolved[symbol_text.casefold()] = pd.Timestamp(str(exit_date)).strftime("%Y-%m-%d")
        return resolved
    return {}


@dataclass(frozen=True, slots=True)
class _PortfolioSizingCashState:
    settled_cash: float
    pending_proceeds: tuple[PendingCashBucket, ...]
    margin_headroom: float
    margin_debt: float
    trade_dates: tuple[str, ...]
    settlement_lag: int

    @property
    def pending_total(self) -> float:
        return pending_cash_total(self.pending_proceeds)

    @property
    def buying_power(self) -> float:
        return float(self.settled_cash + self.pending_total + self.margin_headroom)

    def roll_to(self, trade_date: str) -> "_PortfolioSizingCashState":
        settled_cash, pending_proceeds = settle_pending_cash(
            settled_cash=self.settled_cash,
            buckets=self.pending_proceeds,
            trade_date=trade_date,
        )
        settled_cash, margin_headroom, margin_debt = _repay_sizing_margin_debt(
            settled_cash=settled_cash,
            margin_headroom=self.margin_headroom,
            margin_debt=self.margin_debt,
        )
        return _PortfolioSizingCashState(
            settled_cash=settled_cash,
            pending_proceeds=pending_proceeds,
            margin_headroom=margin_headroom,
            margin_debt=margin_debt,
            trade_dates=self.trade_dates,
            settlement_lag=self.settlement_lag,
        )

    def spend(self, *, amount: float) -> "_PortfolioSizingCashState":
        if amount < 0:
            raise InvalidEngineRequestError("Portfolio sizing spend amount must be non-negative.")
        if amount > self.buying_power + 1e-9:
            raise InvalidEngineRequestError("Portfolio sizing spend amount exceeded total buying power.")
        cash_buying_power = float(self.settled_cash + self.pending_total)
        cash_spend = min(float(amount), cash_buying_power)
        settled_cash, pending_proceeds = spend_cash(
            amount=cash_spend,
            settled_cash=self.settled_cash,
            buckets=self.pending_proceeds,
        )
        margin_spend = max(0.0, float(amount) - cash_spend)
        return _PortfolioSizingCashState(
            settled_cash=settled_cash,
            pending_proceeds=pending_proceeds,
            margin_headroom=max(0.0, float(self.margin_headroom - margin_spend)),
            margin_debt=float(self.margin_debt + margin_spend),
            trade_dates=self.trade_dates,
            settlement_lag=self.settlement_lag,
        )

    def add_pending(self, *, amount: float, trade_date: str) -> "_PortfolioSizingCashState":
        release_date = _resolve_cash_settlement_date(
            trade_date=trade_date,
            trade_dates=self.trade_dates,
            settlement_lag=self.settlement_lag,
        )
        if release_date is None:
            release_date = "9999-12-31"
        if release_date <= trade_date:
            settled_cash, margin_headroom, margin_debt = _repay_sizing_margin_debt(
                settled_cash=float(self.settled_cash + amount),
                margin_headroom=self.margin_headroom,
                margin_debt=self.margin_debt,
            )
            return _PortfolioSizingCashState(
                settled_cash=settled_cash,
                pending_proceeds=self.pending_proceeds,
                margin_headroom=margin_headroom,
                margin_debt=margin_debt,
                trade_dates=self.trade_dates,
                settlement_lag=self.settlement_lag,
            )
        return _PortfolioSizingCashState(
            settled_cash=self.settled_cash,
            pending_proceeds=add_pending_cash(
                amount=amount,
                release_date=release_date,
                buckets=self.pending_proceeds,
            ),
            margin_headroom=self.margin_headroom,
            margin_debt=self.margin_debt,
            trade_dates=self.trade_dates,
            settlement_lag=self.settlement_lag,
        )


def _make_order_id(*, trade_date: str, symbol: str, index: int) -> str:
    return f"{trade_date}:{symbol}:{index:04d}"


@dataclass(frozen=True, slots=True)
class _SignalOrderRequest:
    order_type: OrderType
    tif: TimeInForce
    limit_price: float | None
    reason: str
    metadata: Mapping[str, Any]


def _resolve_signal_order_request(*, intent: SignalIntent, default_reason: str) -> _SignalOrderRequest:
    metadata = intent.metadata if isinstance(intent.metadata, Mapping) else {}
    requested_order_type = _parse_requested_order_type(metadata.get("requested_order_type"))
    requested_tif = _parse_requested_time_in_force(metadata.get("requested_time_in_force"))
    requested_limit_price = _parse_requested_limit_price(metadata.get("requested_limit_price"))
    requested_reason = _parse_requested_reason(metadata.get("requested_reason"))

    order_type = requested_order_type or OrderType.MARKET
    tif = requested_tif or TimeInForce.DAY
    limit_price = requested_limit_price
    reason = requested_reason or default_reason

    if order_type is OrderType.LIMIT and limit_price is None:
        raise InvalidEngineRequestError(
            "SignalIntent metadata requested_order_type=limit requires requested_limit_price."
        )
    if order_type is not OrderType.LIMIT and limit_price is not None:
        raise InvalidEngineRequestError(
            "SignalIntent metadata requested_limit_price is only valid when requested_order_type=limit."
        )
    if tif is TimeInForce.GTC and order_type is not OrderType.LIMIT:
        raise InvalidEngineRequestError(
            "SignalIntent metadata requested_time_in_force=gtc requires requested_order_type=limit."
        )

    request_metadata: dict[str, Any] = {}
    for metadata_key in (
        "managed_exit_mode",
        "managed_exit_reasons",
        "hold_n_days",
        "take_profit_pct",
        "stop_loss_pct",
        "trailing_stop_pct",
        "cooldown_after_exit_days",
        "managed_exit_source",
    ):
        if metadata_key in metadata:
            request_metadata[metadata_key] = metadata[metadata_key]
    if requested_order_type is not None:
        request_metadata["requested_order_type"] = requested_order_type.value
    if requested_tif is not None:
        request_metadata["requested_time_in_force"] = requested_tif.value
    if requested_limit_price is not None:
        request_metadata["requested_limit_price"] = requested_limit_price
    if requested_reason is not None:
        request_metadata["requested_reason"] = requested_reason

    return _SignalOrderRequest(
        order_type=order_type,
        tif=tif,
        limit_price=limit_price,
        reason=reason,
        metadata=request_metadata,
    )


def _resolve_signal_execution_side(intent: SignalIntent) -> ExecutionSide:
    if intent.side.value == "long":
        return ExecutionSide.BUY
    if intent.side.value == "exit_long":
        return ExecutionSide.SELL
    if intent.side.value == "short":
        return ExecutionSide.SHORT_SELL
    if intent.side.value == "exit_short":
        return ExecutionSide.BUY_TO_COVER
    raise InvalidEngineRequestError(
        "SignalPassthroughPortfolioPolicy only supports long/exit_long/short/exit_short SignalIntent inputs."
    )


def _parse_requested_quantity(metadata: Mapping[str, Any]) -> float:
    value = metadata.get("requested_quantity")
    if value is None:
        raise InvalidEngineRequestError(
            "SignalIntent metadata requested_quantity is required for SignalPassthroughPortfolioPolicy."
        )
    try:
        quantity = float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError("SignalIntent metadata requested_quantity must be numeric.") from exc
    if pd.isna(quantity) or quantity <= 0:
        raise InvalidEngineRequestError("SignalIntent metadata requested_quantity must be positive.")
    return quantity


def _parse_requested_order_sequence(metadata: Mapping[str, Any]) -> int | None:
    value = metadata.get("requested_order_sequence")
    if value is None:
        return None
    try:
        sequence = int(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError("SignalIntent metadata requested_order_sequence must be an integer.") from exc
    if sequence <= 0:
        raise InvalidEngineRequestError("SignalIntent metadata requested_order_sequence must be positive.")
    return sequence


def _build_portfolio_rejection(
    *,
    order_id: str,
    trade_date: str,
    symbol: str,
    requested_quantity: float,
    reason_code: str,
    message: str,
    metadata: dict[str, object] | None = None,
) -> OrderRejection:
    return OrderRejection(
        rejection_id=f"{order_id}:rejected:{reason_code}",
        order_id=order_id,
        stage="portfolio",
        trade_date=trade_date,
        symbol=symbol,
        side=ExecutionSide.BUY,
        requested_quantity=requested_quantity,
        reason_code=reason_code,
        message=message,
        metadata=metadata or {},
    )


def _resolve_calendar_trade_dates(*, context: PortfolioContext) -> tuple[str, ...]:
    if not context.market_data.calendar.trade_dates:
        return ()
    dates = pd.to_datetime(list(context.market_data.calendar.trade_dates), errors="raise")
    return tuple(sorted(pd.Timestamp(value).strftime("%Y-%m-%d") for value in dates))


def _estimated_execution_date(*, trade_date: str, context: PortfolioContext, timing: str = "next_open") -> str:
    if timing == "signal_close":
        return trade_date
    if context.run_spec.execution_timing is not ExecutionTiming.NEXT_OPEN:
        return trade_date
    for candidate in _resolve_calendar_trade_dates(context=context):
        if candidate > trade_date:
            return candidate
    return trade_date


def _normalize_portfolio_execution_timing(
    value: object,
    *,
    field_name: str,
    allowed: tuple[str, ...],
) -> str:
    normalized = str(value or "").strip().lower()
    if normalized == "close":
        normalized = "signal_close"
    if normalized not in allowed:
        allowed_text = ", ".join(allowed)
        raise InvalidEngineRequestError(f"{field_name} must be one of: {allowed_text}.")
    return normalized


def _resolve_cash_settlement_date(*, trade_date: str, trade_dates: Sequence[str], settlement_lag: int) -> str | None:
    if settlement_lag <= 0:
        return trade_date
    try:
        current_index = list(trade_dates).index(trade_date)
    except ValueError:
        return None
    release_index = current_index + settlement_lag
    if release_index >= len(trade_dates):
        return None
    return trade_dates[release_index]


def _cash_state_metadata(
    *,
    prefix: str,
    before: _PortfolioSizingCashState,
    after: _PortfolioSizingCashState,
) -> dict[str, float]:
    return {
        f"{prefix}_settled_cash_before": float(before.settled_cash),
        f"{prefix}_pending_proceeds_before": float(before.pending_total),
        f"{prefix}_margin_headroom_before": float(before.margin_headroom),
        f"{prefix}_margin_debt_before": float(before.margin_debt),
        f"{prefix}_buying_power_before": float(before.buying_power),
        f"{prefix}_settled_cash_after": float(after.settled_cash),
        f"{prefix}_pending_proceeds_after": float(after.pending_total),
        f"{prefix}_margin_headroom_after": float(after.margin_headroom),
        f"{prefix}_margin_debt_after": float(after.margin_debt),
        f"{prefix}_buying_power_after": float(after.buying_power),
    }


def _repay_sizing_margin_debt(
    *,
    settled_cash: float,
    margin_headroom: float,
    margin_debt: float,
) -> tuple[float, float, float]:
    repay_amount = min(float(settled_cash), float(margin_debt))
    if repay_amount <= 0:
        return float(settled_cash), float(margin_headroom), float(margin_debt)
    return (
        float(settled_cash - repay_amount),
        float(margin_headroom + repay_amount),
        float(margin_debt - repay_amount),
    )


def _coerce_positive_price(*, price: object, symbol: str, column: str) -> float:
    try:
        numeric = float(price)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(f"Price proxy {column!r} for symbol={symbol!r} must be numeric.") from exc
    if pd.isna(numeric) or numeric <= 0:
        raise InvalidEngineRequestError(f"Price proxy {column!r} for symbol={symbol!r} must be positive.")
    return numeric


def _parse_requested_order_type(value: object) -> OrderType | None:
    text = _optional_lower_text(value)
    if text is None:
        return None
    if text == OrderType.MARKET.value:
        return OrderType.MARKET
    if text == OrderType.LIMIT.value:
        return OrderType.LIMIT
    raise InvalidEngineRequestError(
        "SignalIntent metadata requested_order_type must be one of: market, limit."
    )


def _parse_requested_time_in_force(value: object) -> TimeInForce | None:
    text = _optional_lower_text(value)
    if text is None:
        return None
    for tif in TimeInForce:
        if text == tif.value:
            return tif
    raise InvalidEngineRequestError(
        "SignalIntent metadata requested_time_in_force must be one of: day, ioc, fok, gtc."
    )


def _parse_requested_limit_price(value: object) -> float | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(
            "SignalIntent metadata requested_limit_price must be numeric."
        ) from exc
    if numeric <= 0:
        raise InvalidEngineRequestError(
            "SignalIntent metadata requested_limit_price must be positive."
        )
    return numeric


def _parse_requested_reason(value: object) -> str | None:
    text = _optional_lower_text(value, normalize_case=False)
    return text


def _optional_lower_text(value: object, *, normalize_case: bool = True) -> str | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    text = str(value).strip()
    if not text:
        return None
    return text.lower() if normalize_case else text


__all__ = [
    "GridRebalancePortfolioPolicy",
    "ManagedExitPortfolioPolicy",
    "PyramidAddPortfolioPolicy",
    "RebalanceToTargetPortfolioPolicy",
    "RiskOverlayReducePortfolioPolicy",
    "ScoreWeightedTopNPortfolioPolicy",
    "SequentialEntryPortfolioPolicy",
    "SignalPassthroughPortfolioPolicy",
    "TopNEqualWeightPortfolioPolicy",
]
