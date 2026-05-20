"""Portfolio policy wrappers for position-count constraints."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Sequence

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.domain.enums import ExecutionSide, PositionSide
from engine_v2.domain.intents import IntentLike
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection

from .context import PortfolioContext
from .protocols import PortfolioBuildResult, PortfolioPolicy


@dataclass(frozen=True, slots=True)
class MaxPositionsPortfolioPolicy:
    """Wrap another portfolio policy and reject new entries beyond max_positions."""

    inner: PortfolioPolicy
    max_positions: int
    allow_position_expansion: bool = False
    entry_capacity_mode: str = "fixed_slots"
    replacement_policy: str = "exit_releases_slot"

    def __post_init__(self) -> None:
        if self.max_positions <= 0:
            raise InvalidEngineRequestError("MaxPositionsPortfolioPolicy.max_positions must be positive.")
        if self.entry_capacity_mode not in {"fixed_slots", "unbounded"}:
            raise InvalidEngineRequestError("MaxPositionsPortfolioPolicy.entry_capacity_mode is unsupported.")
        if self.replacement_policy not in {"exit_releases_slot", "none"}:
            raise InvalidEngineRequestError("MaxPositionsPortfolioPolicy.replacement_policy is unsupported.")
        if self.entry_capacity_mode == "fixed_slots" and self.replacement_policy != "exit_releases_slot":
            raise InvalidEngineRequestError(
                "MaxPositionsPortfolioPolicy.fixed_slots requires replacement_policy='exit_releases_slot'."
            )

    def build_orders(
        self,
        *,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> PortfolioBuildResult:
        if self.allow_position_expansion:
            return _normalize_portfolio_result(self.inner.build_orders(intents=intents, context=context))

        result = _normalize_portfolio_result(self.inner.build_orders(intents=intents, context=context))
        return self._filter_orders(result=result, context=context)

    def _filter_orders(
        self,
        *,
        result: PortfolioBuildResult,
        context: PortfolioContext,
    ) -> PortfolioBuildResult:
        active_symbols = _active_long_symbols(context)
        allowed_orders: list[Order] = []
        rejections: list[OrderRejection] = []
        for order in result.orders:
            if order.side is ExecutionSide.SELL:
                active_position_count_before = len(active_symbols)
                active_symbols.discard(order.symbol)
                allowed_orders.append(
                    self._with_slot_metadata(
                        order=order,
                        active_position_count=active_position_count_before,
                    )
                )
                continue
            if order.side is not ExecutionSide.BUY or order.symbol in active_symbols:
                allowed_orders.append(self._with_slot_metadata(order=order, active_position_count=len(active_symbols)))
                continue

            if len(active_symbols) >= self.max_positions:
                rejections.append(
                    OrderRejection(
                        rejection_id=f"{order.order_id}:rejected:max_positions_reached",
                        order_id=order.order_id,
                        stage="portfolio",
                        trade_date=order.trade_date,
                        symbol=order.symbol,
                        side=ExecutionSide.BUY,
                        requested_quantity=float(order.quantity),
                        reason_code="max_positions_reached",
                        message="Portfolio max_positions constraint rejected a new long entry.",
                        metadata={
                            **self._slot_metadata(active_position_count=len(active_symbols)),
                            "max_positions": self.max_positions,
                            "active_position_count": len(active_symbols),
                            "active_position_count_before": len(active_symbols),
                            "available_entry_slots_before": 0,
                            "rejected_order_quantity": float(order.quantity),
                            "source": "max_positions_portfolio_policy",
                        },
                    )
                )
                continue

            active_symbols.add(order.symbol)
            allowed_orders.append(self._with_slot_metadata(order=order, active_position_count=len(active_symbols) - 1))

        return PortfolioBuildResult(
            orders=tuple(allowed_orders),
            rejections=(*result.rejections, *rejections),
        )

    def _with_slot_metadata(self, *, order: Order, active_position_count: int) -> Order:
        metadata = {
            **dict(order.metadata),
            **self._slot_metadata(active_position_count=active_position_count),
        }
        return replace(order, metadata=metadata)

    def _slot_metadata(self, *, active_position_count: int) -> dict[str, object]:
        return {
            "slot_capacity_mode": self.entry_capacity_mode,
            "replacement_policy": self.replacement_policy,
            "max_positions": self.max_positions,
            "active_position_count_before": int(active_position_count),
            "available_entry_slots_before": max(0, int(self.max_positions - active_position_count)),
        }


def _active_long_symbols(context: PortfolioContext) -> set[str]:
    symbols: set[str] = set()
    for lot in context.existing_positions:
        if lot.side is not PositionSide.LONG:
            raise InvalidEngineRequestError("MaxPositionsPortfolioPolicy only supports long positions.")
        if lot.quantity > 0:
            symbols.add(lot.symbol)
    return symbols


def _normalize_portfolio_result(result: PortfolioBuildResult | Sequence[Order]) -> PortfolioBuildResult:
    if isinstance(result, PortfolioBuildResult):
        return result
    return PortfolioBuildResult(orders=tuple(result))


__all__ = ["MaxPositionsPortfolioPolicy"]
