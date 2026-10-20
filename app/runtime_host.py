"""Single-process resident runtime host.

The synchronous host owns one execution cache, one compiled-plan cache,
the leases it opened, and one resource budget.
The runner supplied by a caller owns the account and strategy state for one
request.  No module reload or mutable strategy singleton is performed here.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, TypeVar, overload

from core.caching.plan_cache import ExecutionCache
from core.research_identity import stable_hash

from .runtime_request import RuntimeRequest
from .runtime_resources import (
    CancellationToken,
    ResourceBudget,
    ResourceBudgetError,
    ResourceBudgetSnapshot,
    ResourceHold,
    ResourceReservation,
    RuntimeCancelledError,
    RuntimeHostBusyError,
    RuntimeHostClosedError,
    RuntimeHostError,
    _invoke,
)

_RunResult = TypeVar("_RunResult")


class RuntimePlanCache:
    """Small LRU cache owned by one host for immutable compiled plans."""

    def __init__(self, *, max_entries: int = 32) -> None:
        if int(max_entries) < 1:
            raise ValueError("max_entries must be >= 1")
        self.max_entries = int(max_entries)
        self._values: OrderedDict[str, object] = OrderedDict()
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> object | None:
        normalized = str(key).strip()
        if not normalized:
            raise ValueError("plan cache key must not be blank")
        value = self._values.get(normalized)
        if value is None:
            self._misses += 1
            return None
        self._hits += 1
        self._values.move_to_end(normalized)
        return value

    def put(self, key: str, value: object) -> None:
        normalized = str(key).strip()
        if not normalized:
            raise ValueError("plan cache key must not be blank")
        self._values[normalized] = value
        self._values.move_to_end(normalized)
        while len(self._values) > self.max_entries:
            self._values.popitem(last=False)

    def remove(self, key: str) -> object | None:
        """Remove one plan without disturbing plans owned by other requests."""

        normalized = str(key).strip()
        if not normalized:
            raise ValueError("plan cache key must not be blank")
        return self._values.pop(normalized, None)

    def get_or_compute(self, key: str, factory: Callable[[], object | None]) -> object | None:
        value = self.get(key)
        if value is not None:
            return value
        value = factory()
        if value is not None:
            self.put(key, value)
        return value

    def clear(self) -> None:
        self._values.clear()
        self._hits = 0
        self._misses = 0

    def stats(self) -> dict[str, int]:
        return {"entries": len(self._values), "hits": self._hits, "misses": self._misses}


@dataclass(frozen=True, slots=True)
class RuntimeResources:
    """Run-scoped handles; the host owns lifetime, consumers own plan/panel semantics."""

    request: RuntimeRequest
    execution_cache: ExecutionCache
    plan_cache: RuntimePlanCache
    compiled_plan: object | None
    snapshot_lease: object | None
    reservation: ResourceReservation
    cancellation: CancellationToken
    host: "RuntimeHost"

    @property
    def snapshot(self) -> object | None:
        lease = self.snapshot_lease
        if lease is None:
            return None
        return getattr(lease, "panel", lease)

    def check_cancelled(self) -> None:
        self.cancellation.raise_if_cancelled()

    def begin_completion(self) -> None:
        self.cancellation.begin_completion()


@dataclass(slots=True)
class _ActiveRun:
    request: RuntimeRequest
    cancellation: CancellationToken
    reservation: ResourceReservation | None = None
    snapshot_key: str = ""
    cache_reservation_bytes: int = 0
    snapshot_created: bool = False
    plan_was_cached: bool = False


class RuntimeHost:
    """Serial resident runtime owner for Web, CLI, and embedded callers."""

    def __init__(
        self,
        *,
        execution_cache: ExecutionCache | None = None,
        plan_cache: RuntimePlanCache | None = None,
        budget: ResourceBudget | None = None,
        memory_budget_bytes: int | None = None,
        cpu_tokens: int | None = None,
        plan_cache_entries: int = 32,
        snapshot_provider: Callable[..., object | None] | None = None,
    ) -> None:
        if budget is not None and memory_budget_bytes is not None:
            raise ValueError("pass budget or memory_budget_bytes, not both")
        if budget is not None and cpu_tokens is not None:
            raise ValueError("pass cpu_tokens through budget when a budget is provided")
        self.execution_cache = execution_cache or ExecutionCache()
        self.plan_cache = plan_cache or RuntimePlanCache(max_entries=plan_cache_entries)
        if budget is not None:
            self.budget = budget
        elif memory_budget_bytes is None and cpu_tokens is None:
            self.budget = ResourceBudget.from_available_memory()
        else:
            self.budget = ResourceBudget(memory_bytes=memory_budget_bytes, cpu_tokens=cpu_tokens)
        if snapshot_provider is not None and not callable(snapshot_provider):
            raise TypeError("snapshot_provider must be callable")
        self.snapshot_provider = snapshot_provider
        self._snapshots: dict[str, object] = {}
        self._input_holds: dict[str, ResourceHold] = {}
        self._cache_hold: ResourceHold | None = None
        self._cache_account_lock = threading.RLock()
        self._serial_lock = threading.RLock()
        self._state_lock = threading.RLock()
        self._closed = False
        self._active: _ActiveRun | None = None
        self._runs = 0
        self._completed = 0
        self._failed = 0
        self._cancelled = 0
        self.execution_cache.bind_memory_accountant(self._account_cache_memory)

    @property
    def resource_budget(self) -> ResourceBudget:
        return self.budget

    @property
    def compiled_plan_cache(self) -> RuntimePlanCache:
        return self.plan_cache

    @property
    def closed(self) -> bool:
        with self._state_lock:
            return self._closed

    @overload
    def run(
        self, request: RuntimeRequest, runner: Callable[[RuntimeResources], _RunResult] | Callable[[], _RunResult]
    ) -> _RunResult: ...

    @overload
    def run(self, request: RuntimeRequest, runner: None = None) -> Any: ...

    def run(self, request: RuntimeRequest, runner: Callable[..., Any] | None = None) -> Any:
        if not isinstance(request, RuntimeRequest):
            raise TypeError("RuntimeHost.run expects a RuntimeRequest")
        callback = runner or request.runner or request.execute
        if callback is None:
            raise TypeError("RuntimeRequest must provide runner/execute or pass runner")

        # The host is deliberately serial.  A second synchronous caller waits
        # for the current account execution and receives its own resources.
        with self._serial_lock:
            active = _ActiveRun(
                request=request, cancellation=CancellationToken(), snapshot_key=self._snapshot_key(request)
            )
            with self._state_lock:
                if self._closed:
                    raise RuntimeHostClosedError("runtime host is closed")
                if self._active is not None:
                    raise RuntimeHostBusyError("nested runs require a separate runtime host")
                self._active = active
                self._runs += 1
            resources: RuntimeResources | None = None
            try:
                active.plan_was_cached = self.plan_cache.get(request.plan_identity) is not None
                active.cancellation.raise_if_cancelled()
                reservation = self._reserve_for_request(active)
                active.reservation = reservation
                active.cancellation.raise_if_cancelled()
                snapshot_lease = self._acquire_snapshot(request, active.snapshot_key)
                active.snapshot_created = snapshot_lease is not None and active.snapshot_key not in self._snapshots
                if active.snapshot_created:
                    self._snapshots[active.snapshot_key] = snapshot_lease
                active.cancellation.raise_if_cancelled()
                compiled_plan = self._resolve_plan(request)
                resources = RuntimeResources(
                    request=request,
                    execution_cache=self.execution_cache,
                    plan_cache=self.plan_cache,
                    compiled_plan=compiled_plan,
                    snapshot_lease=snapshot_lease,
                    reservation=reservation,
                    cancellation=active.cancellation,
                    host=self,
                )
                active.cancellation.raise_if_cancelled()
                result = _invoke(callback, resources)
                active.cancellation.begin_completion()
                self._retain_success_resources(active)
                with self._state_lock:
                    self._completed += 1
                return result
            except BaseException as exc:
                with self._state_lock:
                    if isinstance(exc, RuntimeCancelledError):
                        self._cancelled += 1
                    else:
                        self._failed += 1
                self._discard_failed_resources(active, error=exc)
                raise
            finally:
                if active.reservation is not None:
                    active.reservation.release()
                release_owned = False
                with self._state_lock:
                    if self._active is active:
                        self._active = None
                        release_owned = self._closed
                if release_owned:
                    self._release_all_owned_resources()

    def cancel(self, run_id: str | None = None) -> bool:
        """Request cooperative cancellation of the active serial run."""

        with self._state_lock:
            active = self._active
            if active is None:
                return False
            if run_id is not None and str(run_id) != active.request.run_id:
                return False
            return active.cancellation.cancel()

    def get_or_compile_plan(
        self, request: RuntimeRequest, factory: Callable[..., object | None] | None = None
    ) -> object | None:
        """Use the same plan resolution and session isolation rules as execution."""

        if not isinstance(request, RuntimeRequest):
            raise TypeError("get_or_compile_plan expects a RuntimeRequest")
        with self._serial_lock:
            if self.closed:
                raise RuntimeHostClosedError("runtime host is closed")
            value = self._resolve_plan(request, factory=factory)
            if self.closed:
                raise RuntimeHostClosedError("runtime host was closed during plan compilation")
            return value

    def stats(self) -> dict[str, Any]:
        with self._state_lock:
            active = self._active
            stats: dict[str, Any] = {
                "closed": self._closed,
                "active": active is not None,
                "active_run_id": active.request.run_id if active is not None else None,
                "runs": self._runs,
                "completed": self._completed,
                "failed": self._failed,
                "cancelled": self._cancelled,
                "snapshot_leases": len(self._snapshots),
                "input_holds": len(self._input_holds),
                "cache_holds": int(self._cache_hold is not None),
            }
        stats["budget"] = self.budget.stats()
        stats["execution_cache"] = self.execution_cache.stats()
        stats["plan_cache"] = self.plan_cache.stats()
        return stats

    def close(self) -> None:
        """Close the host and release all owned leases, reservations, and caches."""

        with self._state_lock:
            if self._closed:
                return
            self._closed = True
            active = self._active
            if active is not None:
                active.cancellation.cancel()
                return
        with self._serial_lock:
            self._release_all_owned_resources()

    def _reserve_for_request(self, active: _ActiveRun) -> ResourceReservation:
        request = active.request.resource_request
        snapshot_resident = self._input_holds.get(active.snapshot_key)
        reusable_input = snapshot_resident.memory_bytes if snapshot_resident is not None else 0
        with self._cache_account_lock:
            reusable_cache = self._cache_hold.memory_bytes if self._cache_hold is not None else 0
            active.cache_reservation_bytes = max(0, request.cache_bytes - reusable_cache)
            requested_memory = max(0, request.memory_bytes - reusable_input)
            requested_memory += request.scratch_bytes + active.cache_reservation_bytes
            return self.budget.reserve(request, run_id=active.request.run_id, memory_bytes=requested_memory)

    def _account_cache_memory(self, memory_bytes: int) -> None:
        with self._cache_account_lock:
            active = self._active
            reservation = active.reservation if active is not None else None
            if reservation is not None and reservation.released:
                reservation = None
            previous = reservation.memory_bytes if reservation is not None else 0
            self._cache_hold = self.budget.resize_resident(
                self._cache_hold,
                key="execution_cache",
                memory_bytes=memory_bytes,
                reservation=reservation,
                transferable_bytes=active.cache_reservation_bytes if active is not None else 0,
            )
            if active is not None and reservation is not None:
                active.cache_reservation_bytes -= previous - reservation.memory_bytes

    def _acquire_snapshot(self, request: RuntimeRequest, key: str) -> object | None:
        existing = self._snapshots.get(key)
        if existing is not None:
            return existing
        lease: object | None = request.snapshot_lease
        if lease is None and request.snapshot_lease_factory is not None:
            lease = _invoke(request.snapshot_lease_factory, request)
        if lease is None and self.snapshot_provider is not None:
            lease = _invoke(self.snapshot_provider, request)
        return lease

    def _resolve_plan(
        self, request: RuntimeRequest, *, factory: Callable[..., object | None] | None = None
    ) -> object | None:
        """Resolve a live bound plan first; cache only reusable, non-null plans."""

        descriptor_plan = getattr(request.descriptor, "plan", None)
        shared = getattr(descriptor_plan, "shared_plan", None)
        if getattr(shared, "transition", {}).get("sandbox_session_bound") is True:
            # RPC callbacks belong to this live sandbox session. They cannot
            # survive in a resident cache after its container has closed.
            return descriptor_plan
        existing = self.plan_cache.get(request.plan_identity)
        if existing is not None:
            return existing
        if factory is not None:
            value = _invoke(factory, request)
        elif request.compiled_plan is not None:
            value = request.compiled_plan
        elif request.plan_factory is not None:
            value = _invoke(request.plan_factory, request)
        else:
            value = descriptor_plan
        if value is not None and not self.closed:
            self.plan_cache.put(request.plan_identity, value)
        return value

    @staticmethod
    def _snapshot_key(request: RuntimeRequest) -> str:
        return stable_hash(
            {"schema_version": request.schema_version, "snapshot_lease_identity": request.snapshot_lease_identity}
        )

    def _retain_success_resources(self, active: _ActiveRun) -> None:
        reservation = active.reservation
        if reservation is None:
            return
        request = active.request.resource_request
        snapshot_key = active.snapshot_key
        if snapshot_key not in self._input_holds and request.memory_bytes:
            hold = reservation.promote(
                key=f"input:{snapshot_key}", memory_bytes=min(request.memory_bytes, reservation.memory_bytes)
            )
            if hold is not None:
                self._input_holds[snapshot_key] = hold

    def _discard_failed_resources(self, active: _ActiveRun, *, error: BaseException) -> None:
        if active.snapshot_created:
            lease = self._snapshots.pop(active.snapshot_key, None)
            try:
                close = getattr(lease, "close", None)
                if callable(close):
                    close()
            except Exception as cleanup_error:
                error.add_note(f"snapshot lease cleanup failed: {cleanup_error}")
        if not active.plan_was_cached:
            try:
                self.plan_cache.remove(active.request.plan_identity)
            except Exception as cleanup_error:
                error.add_note(f"compiled plan cleanup failed: {cleanup_error}")
        owner = active.request.runtime_state_owner
        if owner is not None:
            try:
                from runtime_lifecycle.reset import reset_runtime_state

                reset_runtime_state(strategy=owner, clear_strategy_cache=False)
            except Exception as cleanup_error:
                error.add_note(f"runtime state cleanup failed: {cleanup_error}")

    def _release_all_owned_resources(self) -> None:
        from runtime_lifecycle.reset import reset_runtime_resources

        executed = reset_runtime_resources(
            execution_cache=self.execution_cache,
            plan_cache=self.plan_cache,
            leases=tuple(self._snapshots.values()),
            raise_on_error=False,
        )
        self._snapshots.clear()
        if "execution_cache.clear" in executed:
            self.execution_cache.bind_memory_accountant(None)
        for hold in self._input_holds.values():
            hold.release()
        self._input_holds.clear()


__all__ = [
    "CancellationToken",
    "ResourceBudget",
    "ResourceBudgetError",
    "ResourceBudgetSnapshot",
    "ResourceHold",
    "ResourceReservation",
    "RuntimeCancelledError",
    "RuntimeHost",
    "RuntimeHostBusyError",
    "RuntimeHostClosedError",
    "RuntimeHostError",
    "RuntimePlanCache",
    "RuntimeResources",
]
