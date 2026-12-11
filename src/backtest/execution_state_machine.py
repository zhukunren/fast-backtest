"""Canonical date/phase dispatcher for portfolio execution policies."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from core.exceptions import DataValidationError

from .trade_calendar import validate_explicit_trade_days

if TYPE_CHECKING:
    import numpy as np
    import pandas as pd

ExecutionPhaseHandler = Callable[[object, object], None]


@dataclass(frozen=True, slots=True)
class ExecutionPhase:
    """One deterministic phase in a trading day."""

    name: str
    handler: ExecutionPhaseHandler

    def __post_init__(self) -> None:
        name = str(self.name or "").strip().casefold()
        if not name:
            raise DataValidationError("execution phase name must not be blank")
        if not callable(self.handler):
            raise DataValidationError(f"execution phase {name!r} requires a callable handler")
        object.__setattr__(self, "name", name)


class ExecutionStateMachine:
    """Submit policy callbacks in one date-ordered, observable state machine.

    The machine owns ordering only. A policy callback is responsible for its
    own order, fill, position, cash, and risk mutations, which keeps those
    operations serial while allowing pure work outside this boundary to scale.
    """

    def __init__(
        self,
        *,
        trade_days: Iterable[object],
        phases: Iterable[ExecutionPhase],
        check_cancelled: Callable[[], None] | None = None,
    ) -> None:
        normalized_days = tuple(validate_explicit_trade_days(trade_days, name="execution state machine trade_days"))
        normalized_phases = tuple(phases)
        if not normalized_phases:
            raise DataValidationError("execution state machine requires phases")
        names = [phase.name for phase in normalized_phases]
        if len(set(names)) != len(names):
            raise DataValidationError("execution phase names must be unique")
        self.trade_days = normalized_days
        self.phases = normalized_phases
        self.check_cancelled = check_cancelled

    def run(self) -> None:
        import numpy as np

        for date in self.trade_days:
            date_np = np.datetime64(date, "ns")
            for phase in self.phases:
                if self.check_cancelled is not None:
                    self.check_cancelled()
                phase.handler(date, date_np)
        if self.check_cancelled is not None:
            self.check_cancelled()


@dataclass(frozen=True, slots=True)
class AccountDay:
    """The account boundary captured before any order of this trading day."""

    date: pd.Timestamp
    date_np: np.datetime64
    first_fill: int


AccountPhaseHandler = Callable[[AccountDay], None]


@dataclass(frozen=True, slots=True)
class AccountPhases:
    """Canonical real-account order; policies supply work, never phase ordering."""

    snapshot: AccountPhaseHandler
    open_prepare: AccountPhaseHandler | None = None
    open_exits: AccountPhaseHandler | None = None
    open_entries: AccountPhaseHandler | None = None
    close_exits: AccountPhaseHandler | None = None
    close_entries: AccountPhaseHandler | None = None
    same_day_exits: AccountPhaseHandler | None = None
    close_decision: AccountPhaseHandler | None = None

    def __post_init__(self) -> None:
        if not callable(self.snapshot):
            raise DataValidationError("account execution requires a snapshot handler")
        for name, handler in self.handlers():
            if not callable(handler):
                raise DataValidationError(f"account phase {name!r} requires a callable handler")

    def handlers(self) -> tuple[tuple[str, AccountPhaseHandler], ...]:
        ordered = (
            ("open_prepare", self.open_prepare),
            ("open_exits", self.open_exits),
            ("open_entries", self.open_entries),
            ("close_exits", self.close_exits),
            ("close_entries", self.close_entries),
            ("same_day_exits", self.same_day_exits),
            ("snapshot", self.snapshot),
            ("close_decision", self.close_decision),
        )
        return tuple((name, handler) for name, handler in ordered if handler is not None)


class _AccountBroker(Protocol):
    @property
    def fills(self) -> Sequence[object]: ...

    def begin_trade_day(self, trade_date: str) -> None: ...


def run_account_days(
    *,
    broker: _AccountBroker,
    trade_days: Iterable[object],
    phases: AccountPhases,
    check_cancelled: Callable[[], None] | None = None,
) -> None:
    """Settle prior inventory, execute phases, value once, then decide the next target."""
    current: AccountDay | None = None

    def begin_day(date, date_np) -> None:
        nonlocal current
        broker.begin_trade_day(date.date().isoformat())
        current = AccountDay(date, date_np, len(broker.fills))

    def dispatch(handler: AccountPhaseHandler) -> ExecutionPhaseHandler:
        def execute(date, _date_np) -> None:
            if current is None or current.date != date:
                raise DataValidationError("account phase has no matching trading-day boundary")
            handler(current)

        return execute

    # Validate the entire calendar and phase contract before settlement or fills.
    ExecutionStateMachine(
        trade_days=trade_days,
        phases=(
            ExecutionPhase("settlement", begin_day),
            *(ExecutionPhase(name, dispatch(handler)) for name, handler in phases.handlers()),
        ),
        check_cancelled=check_cancelled,
    ).run()


__all__ = [
    "AccountDay",
    "AccountPhases",
    "ExecutionPhase",
    "ExecutionStateMachine",
    "ExecutionPhaseHandler",
    "run_account_days",
]
