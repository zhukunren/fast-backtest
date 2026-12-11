"""Run named cleanup callbacks in order, preserving each original failure."""

from __future__ import annotations

from collections.abc import Callable, Iterable

ResetCallback = Callable[[], object]


def run_reset_callbacks(callbacks: Iterable[tuple[str, ResetCallback]]) -> tuple[str, ...]:
    executed: list[str] = []
    errors: list[Exception] = []
    for name, callback in callbacks:
        try:
            callback()
            executed.append(name)
        except Exception as exc:
            exc.add_note(f"runtime state cleanup: {name}")
            errors.append(exc)
    if errors:
        if len(errors) == 1:
            raise errors[0]
        raise ExceptionGroup("runtime state cleanup failed", errors)
    return tuple(executed)
