from __future__ import annotations

import inspect
import os
import threading
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

from .runtime_request import ResourceRequest

_CallbackResult = TypeVar("_CallbackResult")


class RuntimeHostError(RuntimeError):
    """Base error for host lifecycle and resource failures."""


class RuntimeHostClosedError(RuntimeHostError):
    """Raised when a request is submitted after host shutdown."""


class RuntimeHostBusyError(RuntimeHostError):
    """Raised when a callback tries to start a nested account run on its host."""


class ResourceBudgetError(RuntimeHostError):
    """Raised before allocation when the unified host budget cannot fit a run."""


class RuntimeCancelledError(RuntimeHostError):
    """Raised when a request is cancelled cooperatively."""


def _available_memory_bytes() -> int | None:
    try:
        import psutil

        return max(0, int(psutil.virtual_memory().available))
    except Exception:
        return None


def _invoke(callback: Callable[..., _CallbackResult], argument: object) -> _CallbackResult:
    """Call a zero-argument or one-argument callback without masking failures."""

    try:
        signature = inspect.signature(callback)
    except (TypeError, ValueError):
        return callback(argument)
    positional = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    has_varargs = any(parameter.kind == inspect.Parameter.VAR_POSITIONAL for parameter in signature.parameters.values())
    if positional or has_varargs:
        return callback(argument)
    return callback()


class CancellationToken:
    """Cooperative cancellation token exposed to a request runner."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._completion_lock = threading.Lock()
        self._completing = False

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    @property
    def cancelled(self) -> bool:
        return self.is_cancelled

    def cancel(self) -> bool:
        """Accept cancellation until the owner enters its final commit."""
        with self._completion_lock:
            if self._completing:
                return False
            self._event.set()
            return True

    def begin_completion(self) -> None:
        """Atomically end cancellation before publishing the completed result."""
        with self._completion_lock:
            self.raise_if_cancelled()
            self._completing = True

    def raise_if_cancelled(self) -> None:
        if self.is_cancelled:
            raise RuntimeCancelledError("runtime request was cancelled")


@dataclass(frozen=True, slots=True)
class ResourceBudgetSnapshot:
    capacity_memory_bytes: int | None
    capacity_cpu_tokens: int
    active_memory_bytes: int
    resident_memory_bytes: int
    active_cpu_tokens: int
    reservations: int
    rejected_reservations: int

    @property
    def used_memory_bytes(self) -> int:
        return self.active_memory_bytes + self.resident_memory_bytes

    @property
    def available_memory_bytes(self) -> int | None:
        if self.capacity_memory_bytes is None:
            return None
        return max(0, self.capacity_memory_bytes - self.used_memory_bytes)


class ResourceHold:
    """Host-owned resident memory accounting released on close or reset."""

    def __init__(self, budget: "ResourceBudget", *, key: str, memory_bytes: int) -> None:
        self._budget = budget
        self.key = str(key)
        self.memory_bytes = int(memory_bytes)
        self._released = False

    @property
    def released(self) -> bool:
        return self._released

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        self._budget._release_resident(self)

    close = release


class ResourceReservation:
    """Active reservation handle returned by :class:`ResourceBudget`."""

    def __init__(self, budget: "ResourceBudget", *, run_id: str, memory_bytes: int, cpu_tokens: int) -> None:
        self._budget = budget
        self.run_id = str(run_id)
        self.memory_bytes = int(memory_bytes)
        self.cpu_tokens = int(cpu_tokens)
        self._released = False

    @property
    def released(self) -> bool:
        return self._released

    def promote(self, *, key: str, memory_bytes: int) -> ResourceHold | None:
        amount = int(memory_bytes)
        if amount < 0 or amount > self.memory_bytes:
            raise ValueError("resident promotion exceeds active reservation")
        if amount == 0:
            return None
        self._budget._promote(self, amount)
        self.memory_bytes -= amount
        return ResourceHold(self._budget, key=key, memory_bytes=amount)

    def expand(self, *, memory_bytes: int = 0, cpu_tokens: int = 0) -> None:
        """Extend this request after the execution shape is known.

        Panel execution discovers its sealed row space before it can estimate
        worker scratch. The host reserves the request's known minimum first
        and lets the executor claim the additional bounded working set through
        the same reservation. The extra units are released with this handle.
        """

        memory = int(memory_bytes)
        cpu = int(cpu_tokens)
        if memory < 0 or cpu < 0:
            raise ValueError("reservation expansion values must be >= 0")
        if self._released:
            raise RuntimeHostError("cannot expand a released reservation")
        if memory == 0 and cpu == 0:
            return
        self._budget._expand(self, memory, cpu)
        self.memory_bytes += memory
        self.cpu_tokens += cpu

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        self._budget._release(self)

    close = release

    def __enter__(self) -> "ResourceReservation":
        if self._released:
            raise RuntimeHostError("resource reservation is already released")
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.release()


class ResourceBudget:
    """One thread-safe owner for active and resident host resources."""

    def __init__(self, *, memory_bytes: int | None = None, cpu_tokens: int | None = None) -> None:
        if memory_bytes is not None and int(memory_bytes) < 0:
            raise ValueError("memory_bytes must be >= 0 or None")
        if cpu_tokens is not None and int(cpu_tokens) < 1:
            raise ValueError("cpu_tokens must be >= 1 or None")
        self.capacity_memory_bytes = None if memory_bytes is None else int(memory_bytes)
        default_cpu_tokens = os.cpu_count() or 1
        self.capacity_cpu_tokens = max(1, int(default_cpu_tokens if cpu_tokens is None else cpu_tokens))
        self._active_memory_bytes = 0
        self._resident_memory_bytes = 0
        self._active_cpu_tokens = 0
        self._reservations = 0
        self._rejected_reservations = 0
        self._lock = threading.RLock()

    @classmethod
    def from_available_memory(cls, *, reserve_fraction: float = 0.8, cpu_tokens: int | None = None) -> "ResourceBudget":
        available = _available_memory_bytes()
        if available is None:
            return cls(memory_bytes=None, cpu_tokens=cpu_tokens)
        fraction = float(reserve_fraction)
        if not 0.0 < fraction <= 1.0:
            raise ValueError("reserve_fraction must be in (0, 1]")
        return cls(memory_bytes=max(0, int(available * fraction)), cpu_tokens=cpu_tokens)

    def reserve(
        self, request: ResourceRequest | dict[str, Any], *, run_id: str, memory_bytes: int | None = None
    ) -> ResourceReservation:
        normalized = ResourceRequest.coerce(request)
        requested_memory = normalized.total_memory_bytes if memory_bytes is None else int(memory_bytes)
        if requested_memory < 0:
            raise ValueError("reserved memory_bytes must be >= 0")
        with self._lock:
            memory_limit = self.capacity_memory_bytes
            cpu_limit = self.capacity_cpu_tokens
            memory_after = self._active_memory_bytes + self._resident_memory_bytes + requested_memory
            cpu_after = self._active_cpu_tokens + normalized.cpu_tokens
            if (memory_limit is not None and memory_after > memory_limit) or cpu_after > cpu_limit:
                self._rejected_reservations += 1
                available_memory = (
                    "unlimited"
                    if memory_limit is None
                    else str(max(0, memory_limit - self._active_memory_bytes - self._resident_memory_bytes))
                )
                raise ResourceBudgetError(
                    "runtime resource budget is insufficient: "
                    f"run_id={run_id!r} requested_memory={requested_memory} "
                    f"available_memory={available_memory} "
                    f"requested_cpu={normalized.cpu_tokens} available_cpu="
                    f"{max(0, cpu_limit - self._active_cpu_tokens)}"
                )
            self._active_memory_bytes += requested_memory
            self._active_cpu_tokens += normalized.cpu_tokens
            self._reservations += 1
            return ResourceReservation(
                self, run_id=run_id, memory_bytes=requested_memory, cpu_tokens=normalized.cpu_tokens
            )

    def snapshot(self) -> ResourceBudgetSnapshot:
        with self._lock:
            return ResourceBudgetSnapshot(
                capacity_memory_bytes=self.capacity_memory_bytes,
                capacity_cpu_tokens=self.capacity_cpu_tokens,
                active_memory_bytes=self._active_memory_bytes,
                resident_memory_bytes=self._resident_memory_bytes,
                active_cpu_tokens=self._active_cpu_tokens,
                reservations=self._reservations,
                rejected_reservations=self._rejected_reservations,
            )

    def resize_resident(
        self,
        hold: ResourceHold | None,
        *,
        key: str,
        memory_bytes: int,
        reservation: ResourceReservation | None = None,
        transferable_bytes: int = 0,
    ) -> ResourceHold | None:
        amount = int(memory_bytes)
        if amount < 0 or transferable_bytes < 0:
            raise ValueError("resident memory values must be non-negative")
        with self._lock:
            if hold is not None and (hold._budget is not self or hold.released):
                raise RuntimeHostError("resident hold is not active in this budget")
            if reservation is not None and (reservation._budget is not self or reservation.released):
                raise RuntimeHostError("reservation is not active in this budget")
            previous = hold.memory_bytes if hold is not None else 0
            delta = amount - previous
            transferred = (
                min(max(0, delta), int(transferable_bytes), reservation.memory_bytes) if reservation is not None else 0
            )
            used = self._active_memory_bytes + self._resident_memory_bytes + delta - transferred
            if self.capacity_memory_bytes is not None and used > self.capacity_memory_bytes:
                raise ResourceBudgetError("runtime resource budget cannot retain execution cache")
            self._resident_memory_bytes += delta
            self._active_memory_bytes -= transferred
            if reservation is not None:
                reservation.memory_bytes -= transferred
            if amount == 0:
                if hold is not None:
                    hold._released = True
                return None
            if hold is None:
                return ResourceHold(self, key=key, memory_bytes=amount)
            hold.memory_bytes = amount
            return hold

    def stats(self) -> dict[str, int | None]:
        snapshot = self.snapshot()
        return {
            "capacity_memory_bytes": snapshot.capacity_memory_bytes,
            "capacity_cpu_tokens": snapshot.capacity_cpu_tokens,
            "active_memory_bytes": snapshot.active_memory_bytes,
            "resident_memory_bytes": snapshot.resident_memory_bytes,
            "used_memory_bytes": snapshot.used_memory_bytes,
            "available_memory_bytes": snapshot.available_memory_bytes,
            "active_cpu_tokens": snapshot.active_cpu_tokens,
            "reservations": snapshot.reservations,
            "rejected_reservations": snapshot.rejected_reservations,
        }

    def _promote(self, reservation: ResourceReservation, memory_bytes: int) -> None:
        with self._lock:
            if reservation._released:
                raise RuntimeHostError("cannot promote a released reservation")
            if memory_bytes > reservation.memory_bytes:
                raise ValueError("resident promotion exceeds active reservation")
            self._active_memory_bytes -= memory_bytes
            self._resident_memory_bytes += memory_bytes

    def _expand(self, reservation: ResourceReservation, memory_bytes: int, cpu_tokens: int) -> None:
        with self._lock:
            if reservation._released:
                raise RuntimeHostError("cannot expand a released reservation")
            active_memory_after = self._active_memory_bytes + int(memory_bytes)
            memory_after = active_memory_after + self._resident_memory_bytes
            cpu_after = self._active_cpu_tokens + int(cpu_tokens)
            memory_limit = self.capacity_memory_bytes
            if (memory_limit is not None and memory_after > memory_limit) or (cpu_after > self.capacity_cpu_tokens):
                available_memory = (
                    "unlimited"
                    if memory_limit is None
                    else str(max(0, memory_limit - self._active_memory_bytes - self._resident_memory_bytes))
                )
                raise ResourceBudgetError(
                    "runtime resource budget cannot expand reservation: "
                    f"run_id={reservation.run_id!r} requested_memory={memory_bytes} "
                    f"available_memory={available_memory} requested_cpu={cpu_tokens} "
                    f"available_cpu={max(0, self.capacity_cpu_tokens - self._active_cpu_tokens)}"
                )
            self._active_memory_bytes = active_memory_after
            self._active_cpu_tokens = cpu_after

    def _release(self, reservation: ResourceReservation) -> None:
        with self._lock:
            self._active_memory_bytes = max(0, self._active_memory_bytes - reservation.memory_bytes)
            self._active_cpu_tokens = max(0, self._active_cpu_tokens - reservation.cpu_tokens)

    def _release_resident(self, hold: ResourceHold) -> None:
        with self._lock:
            self._resident_memory_bytes = max(0, self._resident_memory_bytes - hold.memory_bytes)


__all__ = [
    "CancellationToken",
    "ResourceBudget",
    "ResourceBudgetError",
    "ResourceBudgetSnapshot",
    "ResourceHold",
    "ResourceReservation",
    "RuntimeCancelledError",
    "RuntimeHostBusyError",
    "RuntimeHostClosedError",
    "RuntimeHostError",
]
