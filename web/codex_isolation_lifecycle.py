"""Persisted ownership prevents forgotten Docker units after control-plane loss."""

import hashlib
import re
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import uuid4

from strategies.isolation.client import IsolationExecutionError, remove_owned_container
from web.task_lease import current_task_lease

_LIBRARY_JOB: ContextVar[tuple[str, int] | None] = ContextVar("library_sandbox_job", default=None)


def library_sandbox_names(binding, worker_id: str, job_id: int) -> list[str]:
    """Both sides of the worker pipe can identify this job's two isolated units."""
    if (
        not isinstance(worker_id, str)
        or not re.fullmatch(r"[0-9a-f]{32}", worker_id)
        or type(job_id) is not int
        or job_id <= 0
    ):
        raise ValueError("invalid library sandbox job identity")
    identity = f"{binding.task_id}:{binding.owner_token}:{worker_id}:{job_id}"
    return [
        "jshs-strategy-" + hashlib.sha256(f"{identity}:{role}".encode()).hexdigest()[:32]
        for role in ("features", "decisions")
    ]


@contextmanager
def library_sandbox_job(worker_id: str, job_id: int):
    token = _LIBRARY_JOB.set((worker_id, job_id))
    try:
        yield
    finally:
        _LIBRARY_JOB.reset(token)


def cleanup_library_sandboxes(binding, names: list[str]) -> None:
    """Remove only this worker's registered units, including after its lease expires."""
    from web.task_store import SQLiteTaskStore

    store = SQLiteTaskStore(binding.state_db, lease_timeout_sec=binding.lease_timeout_sec)
    registered = store.owned_sandbox_names(
        state_key=binding.state_key,
        task_id=binding.task_id,
        owner_token=binding.owner_token,
        conflict_error=lambda: IsolationExecutionError("sandbox_owner_changed"),
    )
    owned = [name for name in names if name in registered]
    if not owned:
        return
    # Docker operations never hold the SQLite write transaction. The ack checks
    # owner identity again and preserves concurrently registered sibling units.
    for name in owned:
        if not remove_owned_container("docker", name):
            raise IsolationExecutionError("sandbox_cleanup_unconfirmed")
    store.confirm_worker_sandbox_cleanup(
        state_key=binding.state_key,
        task_id=binding.task_id,
        owner_token=binding.owner_token,
        names=owned,
        conflict_error=lambda: IsolationExecutionError("sandbox_owner_changed"),
    )


@contextmanager
def library_sandbox_ownership(count: int):
    """Record names before launch so forced worker death cannot erase ownership."""
    lease = current_task_lease()
    if lease is None:
        yield [None] * count
        return
    binding = lease.worker_binding()
    job = _LIBRARY_JOB.get()
    names = (
        library_sandbox_names(binding, *job)[:count]
        if job is not None
        else ["jshs-strategy-" + uuid4().hex for _ in range(count)]
    )

    def register(payload):
        if payload.get("cancellation_requested"):
            raise IsolationExecutionError("sandbox_task_cancelled")
        active = sorted(set(payload.get("active_sandbox_names") or []) | set(names), key=str.casefold)
        payload.update(active_sandbox_names=active, isolation_cleanup_pending=True)

    lease.mutate(register)
    try:
        yield names
    finally:
        primary = sys.exception()
        try:
            cleanup_library_sandboxes(binding, names)
        except Exception:
            if primary is None:
                raise
            primary.add_note("sandbox cleanup remains pending in the task store")


def reconcile_pending_sandboxes(store, prefix: str, *, skip_running: bool = False) -> int:
    recovered = 0
    for row in store.pending_sandbox_owners(state_key_prefix=prefix):
        payload = store.read(row["state_key"])
        if payload is not None and payload.get("running") and skip_running:
            continue
        if payload is None or payload.get("running"):
            raise IsolationExecutionError("sandbox_cleanup_pending")
        names = payload.get("active_sandbox_names") or [payload.get("active_sandbox_name")]
        if type(names) is not list or not names or not all(isinstance(name, str) for name in names):
            raise IsolationExecutionError("sandbox_cleanup_unconfirmed")
        for name in names:
            if not remove_owned_container("docker", name):
                raise IsolationExecutionError("sandbox_cleanup_unconfirmed")
        store.confirm_sandbox_cleanup(
            state_key=row["state_key"],
            owner_token=row["owner_token"],
            names=names,
            conflict_error=lambda: IsolationExecutionError("sandbox_owner_changed"),
        )
        recovered += 1
    return recovered
