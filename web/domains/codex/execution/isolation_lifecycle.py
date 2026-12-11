"""Persisted ownership prevents forgotten Docker units after control-plane loss."""

import hashlib
import re
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from sqlite3 import Connection
from uuid import uuid4

from strategies.isolation.client import IsolationExecutionError, remove_owned_container
from web.tasks.lease import current_task_lease
from web.tasks.store import SQLiteTaskStore, TaskRecord

_LIBRARY_JOB: ContextVar[tuple[str, int] | None] = ContextVar("library_sandbox_job", default=None)


def cleanup_codex_sandboxes(lease, names: list[str]) -> None:
    """Confirm removal of every sandbox registered to this Codex operation."""
    removals = [remove_owned_container("docker", name) for name in names]
    cleaned = all(removals)
    lease.update_metadata(
        isolation_cleanup_pending=not cleaned,
        active_sandbox_name=None if cleaned else names[0],
        active_sandbox_names=[] if cleaned else names,
    )
    if not cleaned:
        raise IsolationExecutionError("sandbox_cleanup_unconfirmed")


@contextmanager
def codex_sandbox_ownership(lease, names: list[str]):
    if not names:
        yield
        return
    lease.update_metadata(active_sandbox_name=names[0], active_sandbox_names=names, isolation_cleanup_pending=True)
    try:
        yield
    finally:
        cleanup_codex_sandboxes(lease, names)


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


def _sandbox_record(
    store: SQLiteTaskStore,
    connection: Connection,
    *,
    state_key: str,
    task_id: str,
    owner_token: str,
    expire_stale: bool = False,
) -> TaskRecord:
    record = store.read_record(
        connection, state_key=state_key, task_id=task_id, owner_token=owner_token, expire_stale=expire_stale
    )
    if record is None:
        raise IsolationExecutionError("sandbox_owner_changed")
    return record


def _worker_names(payload: dict) -> list[str]:
    names = payload.get("active_sandbox_names") or []
    if type(names) is not list or not all(isinstance(name, str) for name in names):
        raise IsolationExecutionError("sandbox_owner_changed")
    return names


def cleanup_library_sandboxes(binding, names: list[str]) -> None:
    """Remove this job's registered units, retaining sibling registrations and the parent's heartbeat."""
    store = SQLiteTaskStore(binding.state_db, lease_timeout_sec=binding.lease_timeout_sec)
    identity = dict(state_key=binding.state_key, task_id=binding.task_id, owner_token=binding.owner_token)
    with store.connection() as connection:
        record = _sandbox_record(store, connection, **identity)
        registered = _worker_names(record.payload)
    owned = [name for name in names if name in registered]
    if not owned:
        return
    for name in owned:
        if not remove_owned_container("docker", name):
            raise IsolationExecutionError("sandbox_cleanup_unconfirmed")
    # Docker ran outside the writer lock. Recheck ownership and read the latest sibling list under that lock.
    with store.connection(write=True) as connection:
        record = _sandbox_record(store, connection, **identity)
        remaining = [name for name in _worker_names(record.payload) if name not in owned]
        record.payload.update(active_sandbox_names=remaining, isolation_cleanup_pending=bool(remaining))
        store.write_record(connection, record, preserve_heartbeat=True)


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


def _registered_recovery_names(payload: dict):
    # Older Codex tasks recorded a single name.
    return payload.get("active_sandbox_names") or [payload.get("active_sandbox_name")]


def _recovery_names(payload: dict) -> list[str]:
    names = _registered_recovery_names(payload)
    if type(names) is not list or not names or not all(isinstance(name, str) for name in names):
        raise IsolationExecutionError("sandbox_cleanup_unconfirmed")
    return names


def reconcile_pending_sandboxes(store, prefix: str, *, skip_running: bool = False) -> int:
    recovered = 0
    for identity in store.flagged_owners(state_key_prefix=prefix, flag="isolation_cleanup_pending"):
        # The lease may expire or the row may be replaced after the listing.
        with store.connection(write=True) as connection:
            record = _sandbox_record(store, connection, **identity, expire_stale=True)
            if record.payload.get("running"):
                if skip_running:
                    continue
                raise IsolationExecutionError("sandbox_cleanup_pending")
            if not record.payload.get("isolation_cleanup_pending"):
                continue
            names = _recovery_names(record.payload)
        for name in names:
            if not remove_owned_container("docker", name):
                raise IsolationExecutionError("sandbox_cleanup_unconfirmed")
        with store.connection(write=True) as connection:
            record = _sandbox_record(store, connection, **identity)
            current = _registered_recovery_names(record.payload)
            if record.payload.get("running") or current != names:
                raise IsolationExecutionError("sandbox_owner_changed")
            record.payload.update(isolation_cleanup_pending=False, active_sandbox_name=None, active_sandbox_names=[])
            store.write_record(connection, record)
        recovered += 1
    return recovered


def reconcile_web_sandboxes(store: SQLiteTaskStore) -> int:
    """Recover stopped Web task owners before attempting shared admission."""
    return reconcile_pending_sandboxes(store, "", skip_running=True)
