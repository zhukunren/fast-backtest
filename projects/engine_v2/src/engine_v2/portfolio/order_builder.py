"""Minimal order-building policy for Phase 4 of Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import groupby
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.domain.enums import ExecutionSide, ExecutionTiming, OrderType, PositionSide, TimeInForce
from engine_v2.domain.intents import IntentLike, SignalIntent
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection
from engine_v2.execution.margin import effective_max_margin_loan, resolve_margin_buffer_ratio, resolve_max_margin_loan
from engine_v2.portfolio.context import PortfolioContext

from .normalizer import IntentNormalizer
from .protocols import PortfolioBuildResult
from .rankers import TopNRankPolicy
from .sizers import EqualWeightSizingPolicy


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
    stamp_duty_rate: float = 0.0
    slippage_bps: float = 0.0
    intent_normalizer: IntentNormalizer = field(default_factory=IntentNormalizer)
    sizing_policy: EqualWeightSizingPolicy = field(default_factory=EqualWeightSizingPolicy)
    rank_policy: TopNRankPolicy = field(init=False)

    def __post_init__(self) -> None:
        if self.lot_size <= 0:
            raise InvalidEngineRequestError("TopNEqualWeightPortfolioPolicy.lot_size must be positive.")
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
        available_cash = float(
            (context.cash if context.cash > 0 else context.run_spec.initial_cash)
            + effective_max_margin_loan(
                max_margin_loan=max_margin_loan,
                margin_buffer_ratio=margin_buffer_ratio,
            )
        )
        position_qty = _aggregate_long_positions(context)

        for trade_date, grouped in groupby(normalized, key=lambda item: item.trade_date):
            day_intents = list(grouped)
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
                    available_cash += quantity * self._estimate_sell_net_per_share(reference_price=reference_price)
                position_qty[intent.symbol] = 0.0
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
                            "price_proxy_timing": self._proxy_timing(context=context),
                            "source": "topn_equal_weight_policy",
                            **order_request.metadata,
                        },
                    )
                )
                order_index += 1

            selected = self.rank_policy.select(day_intents)
            if not selected:
                continue

            start_cash = available_cash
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
                budget = min(start_cash * target_weight, available_cash)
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
                            },
                        )
                    )
                    order_index += 1
                    continue

                estimated_cash_cost = quantity * self._estimate_buy_cost_per_share(reference_price=reference_price)
                if estimated_cash_cost > available_cash + 1e-9:
                    quantity = self._shares_from_budget(budget=available_cash, reference_price=reference_price)
                    estimated_cash_cost = quantity * self._estimate_buy_cost_per_share(reference_price=reference_price)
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
                                "available_cash": available_cash,
                                "price_proxy": reference_price,
                                "order_sequence": order_index,
                            },
                        )
                    )
                    order_index += 1
                    continue

                available_cash -= estimated_cash_cost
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
                            "price_proxy_timing": self._proxy_timing(context=context),
                            "target_weight": target_weight,
                            "reserved_cash": estimated_cash_cost,
                            "estimated_cash_cost": estimated_cash_cost,
                            "source": "topn_equal_weight_policy",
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
        normalized = frame.copy()
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
        normalized = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        timing = self._proxy_timing(context=context)

        if timing == "next_open":
            if self.next_open_proxy_col not in normalized.columns:
                raise InvalidEngineRequestError(
                    f"Price frame for symbol={symbol!r} missing {self.next_open_proxy_col!r}."
                )
            later = normalized.loc[normalized["trade_date"] > pd.Timestamp(trade_date), self.next_open_proxy_col]
            if later.empty:
                return None
            return _coerce_positive_price(price=later.iloc[0], symbol=symbol, column=self.next_open_proxy_col)

        if self.reference_price_col not in normalized.columns:
            raise InvalidEngineRequestError(
                f"Price frame for symbol={symbol!r} missing {self.reference_price_col!r}."
            )
        same_day = normalized.loc[normalized["trade_date"] == pd.Timestamp(trade_date), self.reference_price_col]
        if same_day.empty:
            return None
        return _coerce_positive_price(price=same_day.iloc[0], symbol=symbol, column=self.reference_price_col)

    def _shares_from_budget(self, *, budget: float, reference_price: float) -> float:
        estimated_per_share = self._estimate_buy_cost_per_share(reference_price=reference_price)
        if estimated_per_share <= 0:
            raise InvalidEngineRequestError("estimated_per_share must be positive.")
        if budget <= 0:
            return 0.0
        lots = int((budget / estimated_per_share) // self.lot_size)
        return float(lots * self.lot_size)

    def _estimate_buy_cost_per_share(self, *, reference_price: float) -> float:
        fill_price = reference_price * (1.0 + self.slippage_bps / 10_000.0)
        return float(fill_price * (1.0 + self.commission_rate))

    def _estimate_sell_net_per_share(self, *, reference_price: float) -> float:
        fill_price = reference_price * (1.0 - self.slippage_bps / 10_000.0)
        return float(fill_price * (1.0 - self.commission_rate - self.stamp_duty_rate))

    def _proxy_timing(self, *, context: PortfolioContext) -> str:
        if context.run_spec.execution_timing is ExecutionTiming.NEXT_OPEN:
            return "next_open"
        return "same_day"


@dataclass(slots=True)
class SignalPassthroughPortfolioPolicy:
    """
    Minimal portfolio policy that preserves exact order instructions from signal metadata.

    This policy is intentionally narrow: it only accepts ``SignalIntent`` inputs that
    already carry an explicit ``requested_quantity`` and simply materializes them into
    orders without equal-weight sizing or cash preallocation.
    """

    intent_normalizer: IntentNormalizer = field(default_factory=IntentNormalizer)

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


def _aggregate_long_positions(context: PortfolioContext) -> dict[str, float]:
    quantities: dict[str, float] = {}
    for lot in context.existing_positions:
        if lot.side is not PositionSide.LONG:
            raise InvalidEngineRequestError("Phase 4 portfolio policy only supports long existing positions.")
        quantities[lot.symbol] = quantities.get(lot.symbol, 0.0) + float(lot.quantity)
    return quantities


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
    raise InvalidEngineRequestError(
        "SignalPassthroughPortfolioPolicy only supports long/exit_long SignalIntent inputs."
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


__all__ = ["TopNEqualWeightPortfolioPolicy"]
