"""Single-process resident runtime host.

The synchronous host owns the execution cache and resource budget.
The runner supplied by a caller owns the account and strategy state for one
request.  No module reload or mutable strategy singleton is performed here.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, TypeVar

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
)

if TYPE_CHECKING:
    from config.models import AppConfig
    from data.batch_panel_inputs import BatchPanelInputs
    from data.panel_hot_store import PanelHotStore

_RunResult = TypeVar("_RunResult")


@dataclass(frozen=True, slots=True)
class RuntimeResources:
    """Run-scoped request, execution cache, and resource controls."""

    request: RuntimeRequest
    execution_cache: ExecutionCache
    reservation: ResourceReservation
    cancellation: CancellationToken
    host: "RuntimeHost"

    def check_cancelled(self) -> None:
        self.cancellation.raise_if_cancelled()

    def begin_completion(self) -> None:
        self.cancellation.begin_completion()


@dataclass(slots=True)
class _ActiveRun:
    request: RuntimeRequest
    cancellation: CancellationToken
    reservation: ResourceReservation | None = None
    input_key: str | None = None
    cache_reservation_bytes: int = 0


class RuntimeHost:
    """Serial resident runtime owner for Web, CLI, and embedded callers."""

    def __init__(
        self,
        *,
        execution_cache: ExecutionCache | None = None,
        budget: ResourceBudget | None = None,
        memory_budget_bytes: int | None = None,
        cpu_tokens: int | None = None,
        market_cache_dir: str | Path | None = None,
        build_market_cache: bool = False,
    ) -> None:
        if budget is not None and memory_budget_bytes is not None:
            raise ValueError("pass budget or memory_budget_bytes, not both")
        if budget is not None and cpu_tokens is not None:
            raise ValueError("pass cpu_tokens through budget when a budget is provided")
        self.execution_cache = execution_cache or ExecutionCache()
        if budget is not None:
            self.budget = budget
        elif memory_budget_bytes is None and cpu_tokens is None:
            self.budget = ResourceBudget.from_available_memory()
        else:
            self.budget = ResourceBudget(memory_bytes=memory_budget_bytes, cpu_tokens=cpu_tokens)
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
        cache_root = market_cache_dir or os.environ.get("PRICE_PANEL_MARKET_CACHE_DIR")
        self._market_cache_dir = Path(cache_root).expanduser().resolve() if cache_root else None
        self._build_market_cache = build_market_cache or os.environ.get("PRICE_PANEL_MARKET_CACHE_BUILD") == "1"
        self._trust_readonly_cache = os.environ.get("PRICE_PANEL_TRUST_READONLY_CACHE") == "1"
        self._market_cache_store: PanelHotStore | None = None
        self._market_input_stats: dict[str, int | float] = {}
        self.execution_cache.bind_memory_accountant(self._account_cache_memory)

    @property
    def resource_budget(self) -> ResourceBudget:
        return self.budget

    @property
    def closed(self) -> bool:
        with self._state_lock:
            return self._closed

    @contextmanager
    def borrow_market_inputs(self, cfg: AppConfig, output_root: Path) -> Iterator[BatchPanelInputs | None]:
        """Borrow a published market view for one serial session."""
        root = self._market_cache_dir
        headroom = self.budget.snapshot().available_memory_bytes
        if (
            root is None
            or (not self._build_market_cache and not root.is_dir())
            or cfg.panel.source != "parquet"
            or headroom == 0
        ):
            yield None
            return

        from data.batch_panel_inputs import BatchPanelInputs, market_input_files, resolve_batch_market_root
        from data.panel_hot_store import PanelHotStore

        resolve_batch_market_root(root, root, output_root.resolve(), *market_input_files(cfg))
        max_bytes = min(512 * 1024**2, headroom) if headroom is not None else 512 * 1024**2
        if self._market_cache_store is None:
            self._market_cache_store = PanelHotStore(root, trust_readonly_publication=self._trust_readonly_cache)
        market_inputs = BatchPanelInputs(
            root,
            cfg=cfg,
            max_bytes=max_bytes,
            build_missing=self._build_market_cache,
            cache_projected_views=True,
            store=self._market_cache_store,
        )
        try:
            with market_inputs.run_scope():
                yield market_inputs
        finally:
            stats = market_inputs.stats()
            market_inputs.close()
            with self._state_lock:
                self._market_input_stats = stats

    def run(self, request: RuntimeRequest, runner: Callable[[RuntimeResources], _RunResult]) -> _RunResult:
        if not isinstance(request, RuntimeRequest):
            raise TypeError("RuntimeHost.run expects a RuntimeRequest")
        if not callable(runner):
            raise TypeError("RuntimeHost.run requires a callable runner")

        # The host is deliberately serial.  A second synchronous caller waits
        # for the current account execution and receives its own resources.
        with self._serial_lock:
            active = _ActiveRun(request=request, cancellation=CancellationToken())
            with self._state_lock:
                if self._closed:
                    raise RuntimeHostClosedError("runtime host is closed")
                if self._active is not None:
                    raise RuntimeHostBusyError("nested runs require a separate runtime host")
                self._active = active
                self._runs += 1
            try:
                active.cancellation.raise_if_cancelled()
                reservation = self._reserve_for_request(active)
                active.reservation = reservation
                resources = RuntimeResources(
                    request=request,
                    execution_cache=self.execution_cache,
                    reservation=reservation,
                    cancellation=active.cancellation,
                    host=self,
                )
                active.cancellation.raise_if_cancelled()
                result = runner(resources)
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
                "input_holds": len(self._input_holds),
                "cache_holds": int(self._cache_hold is not None),
                "market_inputs": dict(self._market_input_stats),
            }
        stats["budget"] = self.budget.stats()
        stats["execution_cache"] = self.execution_cache.stats()
        return stats

    def close(self) -> None:
        """Close the host and release its reservations and execution cache."""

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
        reusable_input = 0
        if request.memory_bytes:
            active.input_key = stable_hash(
                {
                    "schema_version": active.request.schema_version,
                    "snapshot_lease_identity": active.request.snapshot_lease_identity,
                }
            )
            hold = self._input_holds.get(active.input_key)
            if hold is not None:
                reusable_input = hold.memory_bytes
        with self._cache_account_lock:
            reusable_cache = self._cache_hold.memory_bytes if self._cache_hold is not None else 0
            active.cache_reservation_bytes = max(0, request.cache_bytes - reusable_cache)
            requested_memory = max(0, request.memory_bytes - reusable_input)
            requested_memory += request.scratch_bytes + active.cache_reservation_bytes
            return self.budget.reserve(request, run_id=active.request.run_id, memory_bytes=requested_memory)

    def _account_cache_memory(self, memory_bytes: int) -> bool:
        with self._cache_account_lock:
            active = self._active
            reservation = active.reservation if active is not None else None
            if reservation is not None and reservation.released:
                reservation = None
            previous = reservation.memory_bytes if reservation is not None else 0
            try:
                self._cache_hold = self.budget.resize_resident(
                    self._cache_hold,
                    key="execution_cache",
                    memory_bytes=memory_bytes,
                    reservation=reservation,
                    transferable_bytes=active.cache_reservation_bytes if active is not None else 0,
                )
            except ResourceBudgetError:
                return False
            if active is not None and reservation is not None:
                active.cache_reservation_bytes -= previous - reservation.memory_bytes
            return True

    def _retain_success_resources(self, active: _ActiveRun) -> None:
        reservation = active.reservation
        input_key = active.input_key
        if reservation is None or input_key is None or input_key in self._input_holds:
            return
        hold = reservation.promote(
            key=f"input:{input_key}",
            memory_bytes=min(active.request.resource_request.memory_bytes, reservation.memory_bytes),
        )
        if hold is not None:
            self._input_holds[input_key] = hold

    def _release_all_owned_resources(self) -> None:
        market_store, self._market_cache_store = self._market_cache_store, None
        if market_store is not None:
            market_store.close()
        try:
            self.execution_cache.clear()
        except Exception:
            try:
                logging.getLogger(__name__).warning("runtime_execution_cache_cleanup_failed", exc_info=True)
            except Exception:
                pass
        else:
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
    "RuntimeResources",
]
