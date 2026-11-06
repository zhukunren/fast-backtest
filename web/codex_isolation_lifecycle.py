"""Persisted ownership prevents forgotten Docker units after control-plane loss."""

from strategies.isolation.client import IsolationExecutionError, remove_owned_container


def reconcile_pending_sandboxes(store, prefix: str) -> int:
    recovered = 0
    for row in store.pending_sandbox_owners(state_key_prefix=prefix):
        payload = store.read(row["state_key"])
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
