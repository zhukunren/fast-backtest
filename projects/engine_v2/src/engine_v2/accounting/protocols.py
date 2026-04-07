"""Accounting policy protocol for Engine V2."""
from __future__ import annotations

from typing import Protocol, Sequence, TYPE_CHECKING

from engine_v2.domain.fills import Fill
from engine_v2.domain.orders import Order
from engine_v2.domain.positions import PositionLot
from engine_v2.domain.rejections import OrderRejection
from engine_v2.domain.snapshots import DailyLedgerSnapshot

if TYPE_CHECKING:
    from engine_v2.api.models import RunSpec
    from engine_v2.data.bundle import MarketDataBundle


class AccountingPolicy(Protocol):
    """Build daily ledger snapshots and terminal positions from fills."""

    def build_ledger(
        self,
        *,
        orders: Sequence[Order] = (),
        fills: Sequence[Fill],
        rejections: Sequence[OrderRejection] = (),
        market_data: "MarketDataBundle",
        run_spec: "RunSpec",
    ) -> tuple[tuple[DailyLedgerSnapshot, ...], tuple[PositionLot, ...]]: ...
