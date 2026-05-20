"""Top-level request and result models for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from engine_v2.accounting.protocols import AccountingPolicy
from engine_v2.analytics.protocols import AnalyticsPolicy
from engine_v2.data.bundle import MarketDataBundle
from engine_v2.domain.enums import ExecutionTiming, Frequency
from engine_v2.domain.events import OrderEvent
from engine_v2.domain.fills import Fill
from engine_v2.domain.intents import IntentLike
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot
from engine_v2.domain.rejections import OrderRejection
from engine_v2.domain.snapshots import DailyLedgerSnapshot
from engine_v2.execution.protocols import ExecutionPolicy
from engine_v2.portfolio.protocols import PortfolioPolicy
from engine_v2.strategy.protocol import Strategy

from .errors import InvalidEngineRequestError


@dataclass(frozen=True, slots=True)
class ShortBorrowRateTier:
    up_to_quantity: float
    daily_rate: float

    def __post_init__(self) -> None:
        if self.up_to_quantity <= 0:
            raise InvalidEngineRequestError("ShortBorrowRateTier.up_to_quantity must be positive.")
        if self.daily_rate < 0:
            raise InvalidEngineRequestError("ShortBorrowRateTier.daily_rate must be non-negative.")


@dataclass(frozen=True, slots=True)
class RunSpec:
    start_date: str
    end_date: str
    universe: tuple[str, ...]
    benchmark: str | None
    frequency: Frequency
    execution_timing: ExecutionTiming
    initial_cash: float
    sell_cash_settlement_lag: int = 1
    max_margin_loan: float = 0.0
    margin_interest_daily_rate: float = 0.0
    intraday_credit_limit: float = 0.0
    margin_buffer_ratio: float = 0.0
    long_maintenance_margin_ratio: float = 0.0
    short_maintenance_margin_ratio: float = 0.0
    house_maintenance_margin_buffer_ratio: float = 0.0
    short_borrow_daily_rate: float = 0.0
    short_borrow_rate_tiers: tuple[ShortBorrowRateTier, ...] = ()
    base_currency: str = "CNY"

    def __post_init__(self) -> None:
        if not self.start_date.strip() or not self.end_date.strip():
            raise InvalidEngineRequestError("RunSpec dates must be non-empty.")
        if self.initial_cash <= 0:
            raise InvalidEngineRequestError("RunSpec.initial_cash must be positive.")
        if self.sell_cash_settlement_lag < 0:
            raise InvalidEngineRequestError("RunSpec.sell_cash_settlement_lag must be non-negative.")
        if self.max_margin_loan < 0:
            raise InvalidEngineRequestError("RunSpec.max_margin_loan must be non-negative.")
        if self.margin_interest_daily_rate < 0:
            raise InvalidEngineRequestError("RunSpec.margin_interest_daily_rate must be non-negative.")
        if self.intraday_credit_limit < 0:
            raise InvalidEngineRequestError("RunSpec.intraday_credit_limit must be non-negative.")
        if not 0 <= self.margin_buffer_ratio <= 1:
            raise InvalidEngineRequestError("RunSpec.margin_buffer_ratio must be between 0 and 1.")
        if self.long_maintenance_margin_ratio < 0:
            raise InvalidEngineRequestError("RunSpec.long_maintenance_margin_ratio must be non-negative.")
        if self.short_maintenance_margin_ratio < 0:
            raise InvalidEngineRequestError("RunSpec.short_maintenance_margin_ratio must be non-negative.")
        if self.house_maintenance_margin_buffer_ratio < 0:
            raise InvalidEngineRequestError("RunSpec.house_maintenance_margin_buffer_ratio must be non-negative.")
        if self.short_borrow_daily_rate < 0:
            raise InvalidEngineRequestError("RunSpec.short_borrow_daily_rate must be non-negative.")
        previous_up_to_quantity = 0.0
        for index, tier in enumerate(self.short_borrow_rate_tiers, start=1):
            try:
                up_to_quantity = float(tier.up_to_quantity)
                daily_rate = float(tier.daily_rate)
            except AttributeError as exc:
                raise InvalidEngineRequestError(
                    "RunSpec.short_borrow_rate_tiers entries must expose up_to_quantity and daily_rate."
                ) from exc
            if up_to_quantity <= 0:
                raise InvalidEngineRequestError(
                    f"RunSpec.short_borrow_rate_tiers[{index}] up_to_quantity must be positive."
                )
            if daily_rate < 0:
                raise InvalidEngineRequestError(
                    f"RunSpec.short_borrow_rate_tiers[{index}] daily_rate must be non-negative."
                )
            if up_to_quantity <= previous_up_to_quantity:
                raise InvalidEngineRequestError(
                    "RunSpec.short_borrow_rate_tiers must use strictly increasing up_to_quantity values."
                )
            previous_up_to_quantity = up_to_quantity
        if not self.base_currency.strip():
            raise InvalidEngineRequestError("RunSpec.base_currency must be non-empty.")


@dataclass(frozen=True, slots=True)
class EngineRequest:
    run_spec: RunSpec
    strategy: Strategy
    market_data: MarketDataBundle
    portfolio_policy: PortfolioPolicy
    execution_policy: ExecutionPolicy
    accounting_policy: AccountingPolicy
    analytics_policy: AnalyticsPolicy | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for field_name in (
            "strategy",
            "market_data",
            "portfolio_policy",
            "execution_policy",
            "accounting_policy",
        ):
            if getattr(self, field_name) is None:
                raise InvalidEngineRequestError(f"EngineRequest.{field_name} must be provided.")


@dataclass(frozen=True, slots=True)
class RunResult:
    run_id: str
    request: EngineRequest
    intents: tuple[IntentLike, ...] = ()
    orders: tuple[Order, ...] = ()
    fills: tuple[Fill, ...] = ()
    events: tuple[OrderEvent, ...] = ()
    ledger: tuple[DailyLedgerSnapshot, ...] = ()
    positions_end: tuple[PositionLot, ...] = ()
    rejections: tuple[OrderRejection, ...] = ()
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.run_id.strip():
            raise InvalidEngineRequestError("RunResult.run_id must be non-empty.")

    @classmethod
    def empty(
        cls,
        request: EngineRequest,
        *,
        run_id: str = "engine_v2_draft",
        diagnostics: Mapping[str, Any] | None = None,
    ) -> "RunResult":
        payload = dict(diagnostics or {})
        if "status" not in payload:
            payload["status"] = "empty"
        return cls(run_id=run_id, request=request, diagnostics=payload)

    def has_activity(self) -> bool:
        return bool(
            self.intents
            or self.orders
            or self.fills
            or self.events
            or self.ledger
            or self.positions_end
            or self.rejections
        )
