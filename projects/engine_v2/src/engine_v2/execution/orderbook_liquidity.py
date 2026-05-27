"""Orderbook and liquidity helpers for Engine V2 execution simulators."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.domain.enums import ExecutionSide


@dataclass(frozen=True, slots=True)
class _DepthLevel:
    level_index: int
    price: float
    quantity: float
    price_col: str
    volume_col: str | None


@dataclass(frozen=True, slots=True)
class _PricedExecution:
    quantity: float
    reference_price: float
    reference_price_source: str
    average_fill_price: float
    gross_amount: float
    fees: float
    taxes: float
    slippage: float
    consumed_levels: tuple[dict[str, object], ...]


class LongOnlyOrderbookLiquidityMixin:
    """Shared orderbook depth and liquidity helpers for next-open policies."""

    def _depth_bases_for_side(self, *, side: ExecutionSide) -> tuple[str | None, str | None, str]:
        if side in {ExecutionSide.BUY, ExecutionSide.BUY_TO_COVER}:
            return self.buy_price_col, self.buy_volume_col, "ask"
        return self.sell_price_col, self.sell_volume_col, "bid"

    def _price_column_for_side(
        self,
        *,
        side: ExecutionSide,
        bar: dict[str, object],
        remaining_liquidity: float | None = None,
    ) -> str:
        levels = self._remaining_depth_levels(side=side, bar=bar, remaining_liquidity=remaining_liquidity)
        for level in levels:
            if level.quantity > 1e-9:
                return level.price_col
        if levels:
            return levels[0].price_col
        price_base, _, _ = self._depth_bases_for_side(side=side)
        if price_base is not None and price_base in bar and bar.get(price_base) is not None:
            return price_base
        return self.open_col

    def _coerce_reference_price(self, *, symbol: str, side: ExecutionSide, bar: dict[str, object]) -> float:
        price_col = self._price_column_for_side(side=side, bar=bar, remaining_liquidity=None)
        if price_col not in bar:
            raise InvalidEngineRequestError(
                f"Price frame for symbol={symbol!r} missing {price_col!r} required for next_open execution."
            )
        return self._coerce_price_from_column(symbol=symbol, column=price_col, bar=bar)

    def _coerce_price_from_column(self, *, symbol: str, column: str, bar: dict[str, object]) -> float:
        try:
            price = float(bar[column])
        except (TypeError, ValueError) as exc:
            raise InvalidEngineRequestError(
                f"Reference price {column!r} for symbol={symbol!r} must be numeric."
            ) from exc
        if pd.isna(price) or price <= 0:
            raise InvalidEngineRequestError(f"Reference price {column!r} for symbol={symbol!r} must be positive.")
        return price

    def _coerce_liquidity_from_column(self, *, column: str, bar: dict[str, object]) -> float:
        if not self.volume_limit_enabled:
            return float("inf")
        try:
            quantity = float(bar[column]) * float(self.max_volume_fraction)
        except (TypeError, ValueError) as exc:
            raise InvalidEngineRequestError(
                f"Execution bar liquidity column {column!r} must be numeric when present."
            ) from exc
        if pd.isna(quantity) or quantity < 0:
            raise InvalidEngineRequestError(
                f"Execution bar liquidity column {column!r} must be non-negative when present."
            )
        return float(quantity)

    def _has_multi_level_depth(self, *, side: ExecutionSide, bar: dict[str, object]) -> bool:
        price_base, volume_base, _ = self._depth_bases_for_side(side=side)
        if price_base is None or volume_base is None:
            return False
        return f"{price_base}_1" in bar or f"{volume_base}_1" in bar

    def _single_level_liquidity_column_for_side(self, *, side: ExecutionSide, bar: dict[str, object]) -> str | None:
        _, preferred, _ = self._depth_bases_for_side(side=side)
        if preferred is not None and preferred in bar and bar.get(preferred) is not None:
            return preferred
        volume_col = self.tradability_guard.volume_col
        if volume_col is not None and volume_col in bar and bar.get(volume_col) is not None:
            return volume_col
        return None

    def _depth_levels_for_side(
        self,
        *,
        symbol: str,
        side: ExecutionSide,
        bar: dict[str, object],
    ) -> tuple[_DepthLevel, ...]:
        price_base, volume_base, _ = self._depth_bases_for_side(side=side)
        levels: list[_DepthLevel] = []
        if self._has_multi_level_depth(side=side, bar=bar):
            if price_base is None or volume_base is None:
                raise InvalidEngineRequestError("Multi-level depth requires side-specific price and volume columns.")
            level_index = 1
            while True:
                price_column = f"{price_base}_{level_index}"
                volume_column = f"{volume_base}_{level_index}"
                if price_column not in bar and volume_column not in bar:
                    break
                if price_column not in bar or volume_column not in bar:
                    raise InvalidEngineRequestError(
                        f"Depth columns for symbol={symbol!r} must provide both {price_column!r} and {volume_column!r}."
                    )
                levels.append(
                    _DepthLevel(
                        level_index=level_index,
                        price=self._coerce_price_from_column(symbol=symbol, column=price_column, bar=bar),
                        quantity=self._coerce_liquidity_from_column(column=volume_column, bar=bar),
                        price_col=price_column,
                        volume_col=volume_column,
                    )
                )
                level_index += 1
        if levels:
            return self._effective_depth_levels(levels=tuple(levels))

        if price_base is not None and price_base in bar and bar.get(price_base) is not None:
            price_column = price_base
        else:
            price_column = self.open_col
        liquidity_column = self._single_level_liquidity_column_for_side(side=side, bar=bar)
        if liquidity_column is None:
            return (
                _DepthLevel(
                    level_index=1,
                    price=self._coerce_price_from_column(symbol=symbol, column=price_column, bar=bar),
                    quantity=float("inf"),
                    price_col=price_column,
                    volume_col=None,
                ),
            )
        return self._effective_depth_levels(
            levels=(
                _DepthLevel(
                    level_index=1,
                    price=self._coerce_price_from_column(symbol=symbol, column=price_column, bar=bar),
                    quantity=self._coerce_liquidity_from_column(column=liquidity_column, bar=bar),
                    price_col=price_column,
                    volume_col=liquidity_column,
                ),
            ),
        )

    def _effective_depth_levels(self, *, levels: tuple[_DepthLevel, ...]) -> tuple[_DepthLevel, ...]:
        if not levels:
            return ()
        if any(level.quantity == float("inf") for level in levels):
            return levels
        executable_total = self._normalize_fill_quantity(sum(float(level.quantity) for level in levels))
        remaining = float(executable_total)
        trimmed: list[_DepthLevel] = []
        for level in levels:
            level_quantity = min(float(level.quantity), remaining)
            trimmed.append(
                _DepthLevel(
                    level_index=level.level_index,
                    price=level.price,
                    quantity=float(level_quantity),
                    price_col=level.price_col,
                    volume_col=level.volume_col,
                )
            )
            remaining = max(0.0, float(remaining - level_quantity))
        return tuple(trimmed)

    def _remaining_depth_levels(
        self,
        *,
        side: ExecutionSide,
        bar: dict[str, object],
        remaining_liquidity: float | None,
        symbol: str | None = None,
    ) -> tuple[_DepthLevel, ...]:
        symbol_name = symbol or str(bar.get("symbol") or "unknown")
        base_levels = self._depth_levels_for_side(symbol=symbol_name, side=side, bar=bar)
        if not base_levels or remaining_liquidity is None or remaining_liquidity == float("inf"):
            return base_levels
        if any(level.quantity == float("inf") for level in base_levels):
            return base_levels
        base_total = sum(float(level.quantity) for level in base_levels)
        effective_remaining = max(0.0, min(float(base_total), float(remaining_liquidity)))
        consumed = max(0.0, float(base_total - effective_remaining))
        remaining_levels: list[_DepthLevel] = []
        for level in base_levels:
            level_quantity = float(level.quantity)
            consumed_here = min(level_quantity, consumed)
            remaining_levels.append(
                _DepthLevel(
                    level_index=level.level_index,
                    price=level.price,
                    quantity=float(level_quantity - consumed_here),
                    price_col=level.price_col,
                    volume_col=level.volume_col,
                )
            )
            consumed = max(0.0, float(consumed - consumed_here))
        return tuple(remaining_levels)

    def _current_reference_price(
        self,
        *,
        symbol: str,
        side: ExecutionSide,
        bar: dict[str, object],
        remaining_liquidity: float | None,
    ) -> tuple[float, str]:
        levels = self._remaining_depth_levels(
            side=side,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            symbol=symbol,
        )
        for level in levels:
            if level.quantity > 1e-9:
                return float(level.price), level.price_col
        if levels:
            return float(levels[0].price), levels[0].price_col
        price_col = self._price_column_for_side(side=side, bar=bar, remaining_liquidity=remaining_liquidity)
        return self._coerce_price_from_column(symbol=symbol, column=price_col, bar=bar), price_col

    def _liquidity_column_for_side(self, *, side: ExecutionSide, bar: dict[str, object]) -> str | None:
        levels = self._remaining_depth_levels(side=side, bar=bar, remaining_liquidity=None)
        if len(levels) > 1:
            return None
        if levels and levels[0].volume_col is not None:
            return levels[0].volume_col
        return self._single_level_liquidity_column_for_side(side=side, bar=bar)

    def _liquidity_pool_name(self, *, side: ExecutionSide, bar: dict[str, object]) -> str:
        if not self.volume_limit_enabled:
            return "unbounded"
        if self._has_multi_level_depth(side=side, bar=bar):
            _, _, pool_side = self._depth_bases_for_side(side=side)
            return f"{pool_side}_depth"
        liquidity_column = self._liquidity_column_for_side(side=side, bar=bar)
        return liquidity_column if liquidity_column is not None else "unbounded"

    def _liquidity_key(
        self,
        *,
        symbol: str,
        trade_date: str,
        side: ExecutionSide,
        bar: dict[str, object],
    ) -> tuple[str, str, str]:
        return (symbol, trade_date, self._liquidity_pool_name(side=side, bar=bar))

    def _max_liquidity_quantity(
        self,
        *,
        side: ExecutionSide,
        bar: dict[str, object],
        requested_quantity: float,
        remaining_liquidity: float | None = None,
        limit_price: float | None = None,
    ) -> float:
        if not self.volume_limit_enabled:
            return float(requested_quantity)
        capacity = self._executable_liquidity_quantity(
            side=side,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            limit_price=limit_price,
        )
        return min(float(requested_quantity), float(capacity))

    def _bar_liquidity_capacity(self, *, side: ExecutionSide, bar: dict[str, object]) -> float:
        levels = self._remaining_depth_levels(side=side, bar=bar, remaining_liquidity=float("inf"))
        if not levels:
            return float("inf")
        if any(level.quantity == float("inf") for level in levels):
            return float("inf")
        return float(sum(float(level.quantity) for level in levels))

    def _executable_liquidity_quantity(
        self,
        *,
        side: ExecutionSide,
        bar: dict[str, object],
        remaining_liquidity: float | None,
        limit_price: float | None,
    ) -> float:
        levels = self._remaining_depth_levels(side=side, bar=bar, remaining_liquidity=remaining_liquidity)
        total = 0.0
        for level in levels:
            if level.quantity <= 1e-9:
                continue
            if limit_price is not None and not self._limit_order_is_marketable(
                side=side,
                limit_price=limit_price,
                reference_price=level.price,
            ):
                break
            if level.quantity == float("inf"):
                return float("inf")
            total += float(level.quantity)
        return self._normalize_fill_quantity(total)

    def _price_execution_from_depth(
        self,
        *,
        symbol: str,
        side: ExecutionSide,
        bar: dict[str, object],
        requested_quantity: float,
        remaining_liquidity: float | None,
        limit_price: float | None = None,
        enforce_lot_size: bool = True,
    ) -> _PricedExecution:
        levels = self._remaining_depth_levels(
            side=side,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            symbol=symbol,
        )
        reference_price, reference_source = self._current_reference_price(
            symbol=symbol,
            side=side,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
        )
        remaining_quantity = float(requested_quantity)
        filled_quantity = 0.0
        gross_amount = 0.0
        slippage_total = 0.0
        consumed_levels: list[dict[str, object]] = []
        for level in levels:
            if remaining_quantity <= 1e-9:
                break
            if level.quantity <= 1e-9:
                continue
            if limit_price is not None and not self._limit_order_is_marketable(
                side=side,
                limit_price=limit_price,
                reference_price=level.price,
            ):
                break
            take_quantity = min(float(level.quantity), remaining_quantity)
            executed_price, per_share_slippage = self.slippage_model.apply(
                side=side,
                reference_price=level.price,
                quantity=1.0,
            )
            gross_amount += float(take_quantity * executed_price)
            slippage_total += float(take_quantity * per_share_slippage)
            filled_quantity += float(take_quantity)
            consumed_levels.append(
                {
                    "level_index": int(level.level_index),
                    "price_source": level.price_col,
                    "volume_source": level.volume_col,
                    "reference_price": float(level.price),
                    "executed_price": float(executed_price),
                    "quantity": float(take_quantity),
                    "level_liquidity_before": None if level.quantity == float("inf") else float(level.quantity),
                    "level_liquidity_after": (
                        None
                        if level.quantity == float("inf")
                        else float(max(0.0, float(level.quantity - take_quantity)))
                    ),
                }
            )
            remaining_quantity = max(0.0, float(remaining_quantity - take_quantity))
        executed_quantity = (
            self._normalize_fill_quantity(filled_quantity)
            if enforce_lot_size
            else float(filled_quantity)
        )
        if executed_quantity + 1e-9 < float(requested_quantity):
            raise InvalidEngineRequestError("Depth execution could not satisfy the requested quantity.")
        if executed_quantity <= 0:
            raise InvalidEngineRequestError("Depth execution produced zero quantity.")
        average_fill_price = float(gross_amount / float(filled_quantity))
        return _PricedExecution(
            quantity=float(executed_quantity),
            reference_price=float(reference_price),
            reference_price_source=reference_source,
            average_fill_price=average_fill_price,
            gross_amount=float(gross_amount),
            fees=self.fee_model.estimate(notional=float(gross_amount)),
            taxes=self.tax_model.estimate(side=side, notional=float(gross_amount)),
            slippage=float(slippage_total),
            consumed_levels=tuple(consumed_levels),
        )

    def _max_affordable_quantity_from_depth(
        self,
        *,
        side: ExecutionSide,
        symbol: str,
        bar: dict[str, object],
        remaining_liquidity: float | None,
        buying_power: float,
        limit_price: float | None = None,
    ) -> float:
        if buying_power == float("inf"):
            return self._max_liquidity_quantity(
                side=side,
                bar=bar,
                requested_quantity=float("inf"),
                remaining_liquidity=remaining_liquidity,
                limit_price=limit_price,
            )
        levels = self._remaining_depth_levels(
            side=side,
            bar=bar,
            remaining_liquidity=remaining_liquidity,
            symbol=symbol,
        )
        remaining_power = float(max(0.0, buying_power))
        total_quantity = 0.0
        gross_amount = 0.0
        for level in levels:
            if remaining_power <= 1e-9:
                break
            if level.quantity <= 1e-9:
                continue
            if limit_price is not None and not self._limit_order_is_marketable(
                side=side,
                limit_price=limit_price,
                reference_price=level.price,
            ):
                break
            executed_price, _ = self.slippage_model.apply(
                side=side,
                reference_price=level.price,
                quantity=1.0,
            )
            if level.quantity == float("inf"):
                upper_bound = max(1.0, float(remaining_power / executed_price))
                affordable_here = self._affordable_quantity_for_gross_budget(
                    side=side,
                    gross_amount_before=gross_amount,
                    executed_price=float(executed_price),
                    max_level_quantity=upper_bound,
                    buying_power=buying_power,
                )
                total_quantity += float(affordable_here)
                break
            affordable_here = self._affordable_quantity_for_gross_budget(
                side=side,
                gross_amount_before=gross_amount,
                executed_price=float(executed_price),
                max_level_quantity=float(level.quantity),
                buying_power=buying_power,
            )
            total_quantity += float(affordable_here)
            gross_amount += float(affordable_here * executed_price)
            remaining_power = max(0.0, float(buying_power - self._order_total_cost(side=side, gross_amount=gross_amount)))
            if affordable_here + 1e-9 < float(level.quantity):
                break
        return self._normalize_fill_quantity(total_quantity)

    def _affordable_quantity_for_gross_budget(
        self,
        *,
        side: ExecutionSide,
        gross_amount_before: float,
        executed_price: float,
        max_level_quantity: float,
        buying_power: float,
    ) -> float:
        if buying_power <= 0 or executed_price <= 0:
            return 0.0
        if self._order_total_cost(side=side, gross_amount=gross_amount_before) > buying_power + 1e-9:
            return 0.0
        high = float(max_level_quantity)
        if self._order_total_cost(
            side=side,
            gross_amount=float(gross_amount_before + high * executed_price),
        ) <= buying_power + 1e-9:
            return high
        low = 0.0
        for _ in range(48):
            mid = float((low + high) / 2.0)
            required_cash = self._order_total_cost(
                side=side,
                gross_amount=float(gross_amount_before + mid * executed_price),
            )
            if required_cash <= buying_power + 1e-9:
                low = mid
            else:
                high = mid
        return float(low)

    def _order_total_cost(self, *, side: ExecutionSide, gross_amount: float) -> float:
        return float(
            gross_amount
            + self.fee_model.estimate(notional=gross_amount)
            + self.tax_model.estimate(side=side, notional=gross_amount)
        )

    def _consume_bar_liquidity(self, *, remaining_liquidity: float, consumed_quantity: float) -> float:
        if remaining_liquidity == float("inf"):
            return remaining_liquidity
        return max(0.0, float(remaining_liquidity - consumed_quantity))


__all__ = [
    "LongOnlyOrderbookLiquidityMixin",
    "_DepthLevel",
    "_PricedExecution",
]
