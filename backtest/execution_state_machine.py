"""Canonical date/phase dispatcher for portfolio execution policies."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from core.exceptions import DataValidationError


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
    ) -> None:
        import pandas as pd

        try:
            normalized_days = tuple(
                pd.Timestamp(day).normalize()
                for day in trade_days
            )
        except (TypeError, ValueError, OverflowError) as exc:
            raise DataValidationError(
                "execution state machine trade_days must contain valid dates"
            ) from exc
        if not normalized_days:
            raise DataValidationError("execution state machine requires trade_days")
        if any(
            current <= previous
            for previous, current in zip(normalized_days, normalized_days[1:])
        ):
            raise DataValidationError("execution trade_days must be strictly increasing")
        normalized_phases = tuple(phases)
        if not normalized_phases:
            raise DataValidationError("execution state machine requires phases")
        names = [phase.name for phase in normalized_phases]
        if len(set(names)) != len(names):
            raise DataValidationError("execution phase names must be unique")
        self.trade_days = normalized_days
        self.phases = normalized_phases

    def run(self) -> None:
        import numpy as np

        for date in self.trade_days:
            date_np = np.datetime64(date, "ns")
            for phase in self.phases:
                phase.handler(date, date_np)


__all__ = ["ExecutionPhase", "ExecutionStateMachine", "ExecutionPhaseHandler"]
