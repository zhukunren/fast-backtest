from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backtest.execution_state_machine import ExecutionPhase, ExecutionStateMachine
from core.exceptions import DataValidationError

pytestmark = pytest.mark.unit


def test_execution_state_machine_submits_each_phase_in_date_order() -> None:
    events: list[tuple[str, str, str]] = []

    def record(name: str):
        def _handler(date: pd.Timestamp, date_np: np.datetime64) -> None:
            events.append((str(date.date()), name, str(date_np)))

        return _handler

    machine = ExecutionStateMachine(
        trade_days=("2024-01-03", "2024-01-04"),
        phases=(ExecutionPhase("open", record("open")), ExecutionPhase("close", record("close"))),
    )

    machine.run()

    assert [event[:2] for event in events] == [
        ("2024-01-03", "open"),
        ("2024-01-03", "close"),
        ("2024-01-04", "open"),
        ("2024-01-04", "close"),
    ]
    assert all(event[2].startswith("2024-") for event in events)


def test_execution_state_machine_rejects_non_monotonic_days() -> None:
    with pytest.raises(DataValidationError, match="sorted"):
        ExecutionStateMachine(
            trade_days=("2024-01-04", "2024-01-03"), phases=(ExecutionPhase("snapshot", lambda *_args: None),)
        )


def test_execution_state_machine_rejects_duplicate_phase_names() -> None:
    phase = ExecutionPhase("snapshot", lambda *_args: None)
    with pytest.raises(DataValidationError, match="unique"):
        ExecutionStateMachine(trade_days=("2024-01-03",), phases=(phase, phase))


def test_execution_phase_rejects_blank_name_and_non_callable_handler() -> None:
    with pytest.raises(DataValidationError, match="must not be blank"):
        ExecutionPhase("", lambda *_args: None)
    with pytest.raises(DataValidationError, match="callable handler"):
        ExecutionPhase("snapshot", None)  # type: ignore[arg-type]


def test_execution_state_machine_rejects_invalid_or_empty_inputs() -> None:
    phase = ExecutionPhase("snapshot", lambda *_args: None)
    with pytest.raises(DataValidationError, match="valid dates"):
        ExecutionStateMachine(trade_days=("not-a-date",), phases=(phase,))
    with pytest.raises(DataValidationError, match="non-empty"):
        ExecutionStateMachine(trade_days=(), phases=(phase,))
    with pytest.raises(DataValidationError, match="requires phases"):
        ExecutionStateMachine(trade_days=("2024-01-03",), phases=())


@pytest.mark.parametrize(
    "invalid",
    [None, pd.NaT, np.datetime64("NaT", "ns"), float("nan"), "NaT", "", pd.Timestamp("2024-01-03", tz="UTC"), 20240103],
)
def test_execution_state_machine_rejects_invalid_days_before_any_account_mutation(invalid) -> None:
    calls: list[object] = []
    with pytest.raises(DataValidationError):
        ExecutionStateMachine(
            trade_days=(pd.Timestamp("2024-01-02"), invalid),
            phases=(ExecutionPhase("account", lambda day, day_np: calls.append(day)),),
        )
    assert calls == []
