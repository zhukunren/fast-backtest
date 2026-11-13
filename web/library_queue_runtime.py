"""Web task queue consuming the existing strategy runner and publication owner."""

from __future__ import annotations

import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from web.backtest_queue import BacktestQueueError, WebBacktestQueue, WebWorkerSettings, available_memory_bytes
from web.library_worker_process import LibraryWorkerFactory, LibraryWorkerHandle, LibraryWorkerProcess
from web.task_coordinator import TaskOwnershipError
from web.task_lease import TaskLease, task_lease_scope
from web.worker_memory import available_commit_bytes


def _queue_owner() -> WebBacktestQueue:
    from web.task_states import BACKTEST_PROGRESS

    return WebBacktestQueue(BACKTEST_PROGRESS.task_store)


def get_library_run_progress(task_id: str) -> dict[str, Any] | None:
    return _queue_owner().get(task_id)


def cancel_library_run(task_id: str) -> dict[str, Any] | None:
    return _queue_owner().request_cancel(task_id)


def _failure(
    name: str, error: object, dates: dict[str, str] | None, window: dict[str, str] | None, lease: TaskLease
) -> dict[str, Any]:
    from web.library_runtime import publish_library_failure

    with task_lease_scope(lease):
        message = publish_library_failure(name, error=str(error), date_overrides=dates, preflight_window=window)
    return {"name": name, "status": "failed", "error": message, "duration_sec": 0.0}


def _poll_workers(
    workers: list[LibraryWorkerHandle],
    received: dict[str, dict[str, Any]],
    owner: WebBacktestQueue,
    lease: TaskLease,
    dates: dict[str, dict[str, str]],
    windows: dict[str, dict[str, str]],
    settings: WebWorkerSettings,
    completed_jobs: dict[str, int],
) -> None:
    for worker in list(workers):
        if not worker.name:
            continue
        name = worker.name
        try:
            result = worker.poll(settings.timeout_sec)
        except Exception as exc:
            worker.close(force=True)
            owner.release_slot(worker.slot)
            workers.remove(worker)
            completed_jobs.pop(worker.slot, None)
            result = _failure(name, exc, dates.get(name), windows.get(name), lease)
        if result is not None:
            if result.pop("publication_required", False):
                result = _failure(name, result.get("error", "worker failed"), dates.get(name), windows.get(name), lease)
            received[name] = result
            worker.name = ""
            if worker not in workers:
                continue
            completed_jobs[worker.slot] = completed_jobs.get(worker.slot, 0) + 1
            if completed_jobs[worker.slot] >= settings.max_jobs_per_worker:
                # Retire only after consuming the result. The next target goes
                # through admission again after the old process tree exits.
                worker.close()
                owner.release_slot(worker.slot)
                workers.remove(worker)
                completed_jobs.pop(worker.slot, None)


def _start_worker(
    owner: WebBacktestQueue,
    lease: TaskLease,
    settings: WebWorkerSettings,
    slot: str,
    temporary: str,
    worker_factory: LibraryWorkerFactory,
    name: str,
    dates: dict[str, dict[str, str]],
    windows: dict[str, dict[str, str]],
) -> LibraryWorkerHandle:
    worker: LibraryWorkerHandle | None = None
    try:
        worker = worker_factory(
            queue_owner=owner, lease=lease, settings=settings, slot=slot, work_dir=Path(temporary) / slot
        )
        worker.submit(name, dates.get(name), windows.get(name))
        return worker
    except Exception:
        if worker is not None:
            worker.close(force=True)
        owner.release_slot(slot)
        raise


def _append_failure_results(
    names: list[str],
    received: dict[str, dict[str, Any]],
    error: object,
    dates: dict[str, dict[str, str]],
    windows: dict[str, dict[str, str]],
    lease: TaskLease,
) -> None:
    for name in names:
        # Preserve targets which finished ahead of an earlier target.
        result = (
            received.pop(name) if name in received else _failure(name, error, dates.get(name), windows.get(name), lease)
        )
        lease.append_result(result, deep=True)


def _finish_queue_task(owner: WebBacktestQueue, lease: TaskLease, *, cancelled: bool, lost: bool) -> None:
    try:
        progress = owner.get(lease.task_id) or {}
        cancelled = cancelled or bool(progress.get("running") and progress.get("cancellation_requested"))
        if cancelled:
            lease.cancel(reason="user_cancelled")
        elif not lost:
            lease.finish()
        else:
            lease.stop_heartbeat()
    except TaskOwnershipError:
        pass


def _update_worker_metadata(
    workers: list[LibraryWorkerHandle],
    lease: TaskLease,
    settings: WebWorkerSettings,
    previous: tuple[str, str, int] | None,
) -> tuple[str, str, int]:
    active_names = [worker.name for worker in workers if worker.name]
    metadata = ("running" if workers else "queued", ", ".join(active_names), len(workers))
    if metadata != previous:
        lease.update_metadata(
            status=metadata[0], current=metadata[1], active_workers=metadata[2], kernel_threads=settings.kernel_threads
        )
    return metadata


def _resource_wait_since(
    workers: list[LibraryWorkerHandle],
    owner: WebBacktestQueue,
    settings: WebWorkerSettings,
    waiting_since: float,
    admission: dict[str, Any] | None = None,
) -> float:
    if workers or owner.slot_count() >= settings.workers:
        return time.monotonic()
    if time.monotonic() - waiting_since > settings.resource_wait_sec:
        details = f"; memory_admission={admission}" if admission else ""
        raise MemoryError("Web worker admission timed out: memory unavailable or insufficient" + details)
    return waiting_since


def _active_queue_progress(owner: WebBacktestQueue, lease: TaskLease) -> dict[str, Any]:
    progress = owner.get(lease.task_id)
    if progress is None or not progress.get("running"):
        raise TaskOwnershipError("Web task lease is no longer active")
    if progress.get("worker_connection_lost"):
        raise RuntimeError("Web worker control connection lost")
    return progress


def run_queued_library_task(
    *,
    owner: WebBacktestQueue,
    lease: TaskLease,
    names: list[str],
    dates: dict[str, dict[str, str]],
    windows: dict[str, dict[str, str]],
    settings: WebWorkerSettings,
    worker_factory: LibraryWorkerFactory = LibraryWorkerProcess,
) -> None:
    """Keep only admitted processes active; consume each result once in input order."""
    from web.log_service import log_event

    workers: list[LibraryWorkerHandle] = []
    received: dict[str, dict[str, Any]] = {}
    completed_jobs: dict[str, int] = {}
    next_target = 0
    next_result = 0
    waiting_since = time.monotonic()
    cancelled = False
    lost = False
    previous_metadata = None
    last_checkpoint = 0.0
    admission: dict[str, Any] | None = None
    last_admission_update = 0.0
    try:
        with tempfile.TemporaryDirectory(prefix="web-backtest-") as temporary:
            try:
                while next_result < len(names):
                    progress = _active_queue_progress(owner, lease)
                    if progress.get("cancellation_requested"):
                        cancelled = True
                        break
                    if time.monotonic() - last_checkpoint > 1.0:
                        lease.checkpoint()
                        last_checkpoint = time.monotonic()
                    _poll_workers(workers, received, owner, lease, dates, windows, settings, completed_jobs)
                    while next_result < len(names) and names[next_result] in received:
                        lease.append_result(received.pop(names[next_result]), deep=True)
                        next_result += 1
                    for worker in workers:
                        if not worker.name and next_target < len(names):
                            name = names[next_target]
                            worker.submit(name, dates.get(name), windows.get(name))
                            next_target += 1
                    if next_target < len(names) and len(workers) < settings.workers:
                        physical = available_memory_bytes()
                        commit = available_commit_bytes()
                        slot = owner.claim_slot(lease, settings, physical, available_commit=commit)
                        if slot is not None:
                            new_worker = _start_worker(
                                owner,
                                lease,
                                settings,
                                slot,
                                temporary,
                                worker_factory,
                                names[next_target],
                                dates,
                                windows,
                            )
                            workers.append(new_worker)
                            next_target += 1
                        elif time.monotonic() - last_admission_update > 2.0:
                            required_physical, required_commit = settings.required_memory(
                                owner.slot_count(), commit_aware=commit is not None
                            )
                            admission = {
                                "available_physical_bytes": physical,
                                "available_commit_bytes": commit,
                                "required_physical_bytes": required_physical,
                                "required_commit_bytes": required_commit,
                            }
                            lease.update_metadata(memory_admission=admission)
                            last_admission_update = time.monotonic()
                    previous_metadata = _update_worker_metadata(workers, lease, settings, previous_metadata)
                    waiting_since = _resource_wait_since(workers, owner, settings, waiting_since, admission)
                    if next_result < len(names):
                        time.sleep(0.1)
            finally:
                # Publication is already denied on a cancellation request.
                # Keep maintenance exclusion until every owned child is gone.
                for worker in workers:
                    worker.close(force=bool(worker.name))
                    owner.release_slot(worker.slot)
                workers.clear()
    except TaskOwnershipError:
        progress = owner.get(lease.task_id) or {}
        cancelled = bool(progress.get("running") and progress.get("cancellation_requested"))
        lost = not cancelled
    except Exception as exc:
        try:
            progress = owner.get(lease.task_id) or {}
            if progress.get("cancellation_requested"):
                cancelled = True
            else:
                _append_failure_results(names[next_result:], received, exc, dates, windows, lease)
        except TaskOwnershipError:
            lost = True
        log_event("ERROR", "backtest_batch", "Web queue worker stopped", task_id=lease.task_id, error=str(exc))
    finally:
        _finish_queue_task(owner, lease, cancelled=cancelled, lost=lost)


def submit_library_backtest(
    names: list[str], *, date_overrides: dict[str, dict[str, str]] | None = None
) -> dict[str, Any] | bool:
    from web.library_catalog import list_library
    from web.library_runtime import _preflight_library_backtest_windows

    known_names = {str(item["name"]) for item in list_library()}
    names = list(dict.fromkeys(name for name in names if name in known_names))
    if not names:
        return False
    try:
        settings = WebWorkerSettings.for_library()
    except (ValueError, OverflowError) as exc:
        raise BacktestQueueError(f"invalid_web_worker_settings: {exc}", status_code=503) from exc
    if len(names) > settings.target_capacity:
        raise BacktestQueueError("backtest_target_capacity_exceeded", status_code=429)
    dates = {name: dict(value) for name, value in (date_overrides or {}).items()}
    windows = _preflight_library_backtest_windows(names, date_overrides=dates)
    owner = _queue_owner()
    lease = owner.enqueue(names, settings)
    # Return the admitted run, independent of other users' latest task rows.
    progress = owner.get(lease.task_id)
    if progress is None:
        lease.cancel(reason="task_state_unavailable")
        raise BacktestQueueError("backtest_task_state_unavailable", status_code=503)
    thread = threading.Thread(
        target=run_queued_library_task,
        kwargs={
            "owner": owner,
            "lease": lease,
            "names": names,
            "dates": dates,
            "windows": windows,
            "settings": settings,
        },
        name=f"web-backtest-{lease.task_id}",
        daemon=True,
    )
    try:
        thread.start()
    except Exception:
        lease.cancel(reason="worker_start_failed")
        raise
    return progress
