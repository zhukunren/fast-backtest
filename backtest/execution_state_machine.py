"""Canonical date/phase dispatcher for portfolio execution policies."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from core.exceptions import DataValidationError

from .trade_calendar import validate_explicit_trade_days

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


__all__ = ["ExecutionPhase", "ExecutionStateMachine", "ExecutionPhaseHandler"]
