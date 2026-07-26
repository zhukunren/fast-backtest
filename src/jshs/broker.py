"""Broker cost and execution settings for the public backtest API."""

from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(slots=True)
class Broker:
    """Simple long-only broker profile.

    The public alpha API models T+1 signal execution at next open, lot-size
    rounding, basic slippage, commission, stamp duty, and a max-position cap.
    """

    cash: float = 100_000.0
    commission_rate: float = 0.001
    stamp_duty_rate: float = 0.001
    slippage_bps: float = 0.0
    lot_size: int = 100
    max_positions: int = 10

    def __post_init__(self) -> None:
        for name in ("cash", "commission_rate", "stamp_duty_rate", "slippage_bps"):
            value = getattr(self, name)
            try:
                finite = math.isfinite(value)
            except TypeError as exc:
                raise ValueError(f"{name} must be finite") from exc
            if not finite:
                raise ValueError(f"{name} must be finite")
        if self.cash <= 0:
            raise ValueError("cash must be positive")
        if self.commission_rate < 0 or self.stamp_duty_rate < 0:
            raise ValueError("cost rates must be non-negative")
        if self.lot_size < 1:
            raise ValueError("lot_size must be at least 1")
        if self.max_positions < 1:
            raise ValueError("max_positions must be at least 1")

    def buy_price(self, open_price: float) -> float:
        return float(open_price) * (1.0 + self.slippage_bps / 10_000.0)

    def sell_price(self, open_price: float) -> float:
        return float(open_price) * (1.0 - self.slippage_bps / 10_000.0)

    def buy_cost(self, price: float, quantity: int) -> tuple[float, float]:
        value = float(price) * int(quantity)
        fee = value * self.commission_rate
        return value + fee, fee

    def sell_proceeds(self, price: float, quantity: int) -> tuple[float, float]:
        value = float(price) * int(quantity)
        fee = value * (self.commission_rate + self.stamp_duty_rate)
        return value - fee, fee

    def round_buy_quantity(self, budget: float, price: float) -> int:
        if budget <= 0 or price <= 0:
            return 0
        per_share_cost = float(price) * (1.0 + self.commission_rate)
        raw_quantity = int(float(budget) // per_share_cost)
        return (raw_quantity // self.lot_size) * self.lot_size
