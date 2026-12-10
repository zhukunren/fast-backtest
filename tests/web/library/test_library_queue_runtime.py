from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from web.domains.library import catalog as library_catalog
from web.library import queue_runtime as library_queue_runtime
from web.library import runtime as library_runtime
from web.tasks import states as task_states
from web.tasks.backtest_queue import RUN_PREFIX, BacktestQueueError, WebBacktestQueue, WebWorkerSettings
from web.tasks.progress import DEFAULT_EXCLUSIVE_GROUP, SharedProgressState, SQLiteTaskStore, TaskOwnershipError

pytestmark = pytest.mark.integration


@pytest.fixture
def owner(tmp_path):
    return WebBacktestQueue(SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=30))


@pytest.fixture
def simulated_worker_capacity(monkeypatch):
    """Provide both memory measurements for tests using in-process worker doubles."""
    monkeypatch.setattr(library_queue_runtime, "available_memory_bytes", lambda: 32 * 1024**3)
    monkeypatch.setattr(library_queue_runtime, "available_commit_bytes", lambda: 32 * 1024**3)


def test_submission_filters_names_and_preserves_each_preflight_window(owner, monkeypatch):
    submitted = []
    preflight_calls = []
    dates = {"beta": {"start_time": "20240201", "end_time": "20240229"}}
    windows = {name: {"start_time": "20240201", "end_time": "20240228"} for name in ("beta", "alpha")}

    def preflight(names, *, date_overrides):
        preflight_calls.append((names, date_overrides))
        return windows

    def thread(**kwargs):
        submitted.append(kwargs)
        return SimpleNamespace(start=lambda: None)

    monkeypatch.setattr(library_catalog, "list_library", lambda: [{"name": "alpha"}, {"name": "beta"}])
    monkeypatch.setattr(library_runtime, "_preflight_library_backtest_windows", preflight)
    monkeypatch.setattr(task_states, "BACKTEST_QUEUE", owner)
    monkeypatch.setattr(library_queue_runtime, "threading", SimpleNamespace(Thread=thread))
    progress = library_queue_runtime.submit_library_backtest(["beta", "missing", "alpha", "beta"], date_overrides=dates)
    lease = submitted[0]["kwargs"]["lease"]
    try:
        assert progress["names"] == ["beta", "alpha"]
        assert preflight_calls == [(["beta", "alpha"], dates)]
        assert submitted[0]["target"] is library_queue_runtime.run_queued_library_task
        assert submitted[0]["kwargs"]["names"] == ["beta", "alpha"]
        assert submitted[0]["kwargs"]["dates"] == dates
        assert submitted[0]["kwargs"]["windows"] == windows
    finally:
        lease.cancel()


def test_thread_creation_failure_finalizes_the_admitted_task(owner, monkeypatch):
    tasks = []

    def fail_thread_creation(**kwargs):
        tasks.append(kwargs["kwargs"]["lease"].task_id)
        raise OSError("cannot allocate worker thread")

    monkeypatch.setattr(library_catalog, "list_library", lambda: [{"name": "alpha"}])
    monkeypatch.setattr(library_runtime, "_preflight_library_backtest_windows", lambda *args, **kwargs: {})
    monkeypatch.setattr(task_states, "BACKTEST_QUEUE", owner)
    monkeypatch.setattr(library_queue_runtime, "threading", SimpleNamespace(Thread=fail_thread_creation))

    with pytest.raises(OSError, match="cannot allocate worker thread"):
        library_queue_runtime.submit_library_backtest(["alpha"])

    assert owner.latest_active() is None
    stored = owner.store.read(RUN_PREFIX + tasks[0])
    assert stored["status"] == "cancelled"
    assert stored["error"] == "worker_start_failed"


def test_admission_is_shared_bounded_and_preserves_older_task_ids(owner):
    settings = WebWorkerSettings(capacity=2, target_capacity=3)
    first = owner.enqueue(["alpha", "beta"], settings)
    second_owner = WebBacktestQueue(owner.store)
    second = second_owner.enqueue(["gamma"], settings)
    try:
        assert owner.get(first.task_id)["names"] == ["alpha", "beta"]
        assert owner.get(second.task_id)["status"] == "queued"
        with pytest.raises(BacktestQueueError, match="queue_full") as caught:
            second_owner.enqueue(["delta"], settings)
        assert caught.value.status_code == 429
        first.cancel()
        with pytest.raises(BacktestQueueError, match="already_queued"):
            owner.enqueue(["gamma"], settings)
        with pytest.raises(BacktestQueueError, match="target_capacity"):
            owner.enqueue(["a", "b", "c"], settings)
        assert owner.get(first.task_id)["status"] == "cancelled"
    finally:
        if owner.get(first.task_id)["running"]:
            first.cancel()
        second.cancel()


def test_queue_admission_observes_repository_restart_barrier(owner, monkeypatch):
    restarting = threading.Event()
    restarting.set()
    monkeypatch.setattr("web.tasks.store.RESTART_PENDING", restarting)

    with pytest.raises(BacktestQueueError, match="repository_restart_pending"):
        owner.enqueue(["alpha"], WebWorkerSettings())
    assert owner.latest_active() is None

    restarting.clear()
    lease = owner.enqueue(["alpha"], WebWorkerSettings())
    try:
        assert owner.get(lease.task_id)["status"] == "queued"
    finally:
        lease.cancel()


def test_active_lookup_and_slot_claim_decode_only_active_candidates(owner, monkeypatch):
    store = owner.store
    with store.connection(write=True) as connection:
        connection.executemany(
            "INSERT INTO web_task_state "
            "(state_key, exclusive_group, current_key, owner_token, task_id, payload_json, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                (
                    RUN_PREFIX + f"history-{index}",
                    DEFAULT_EXCLUSIVE_GROUP,
                    "current",
                    "finished-owner",
                    f"history-{index}",
                    '{"running":false,"status":"completed"}',
                    index,
                )
                for index in range(1000)
            ),
        )

    decoded = []
    connections = []
    get_payload = SQLiteTaskStore._row_payload
    connect = SQLiteTaskStore._connect

    def trace_payload(row):
        decoded.append(row["task_id"])
        return get_payload(row)

    def trace_connection(store):
        connection = connect(store)
        connections.append(connection)
        return connection

    monkeypatch.setattr(SQLiteTaskStore, "_row_payload", staticmethod(trace_payload))
    monkeypatch.setattr(SQLiteTaskStore, "_connect", trace_connection)
    assert owner.latest_active() is None
    assert decoded == []
    assert len(connections) == 1

    settings = WebWorkerSettings()
    lease = owner.enqueue(["alpha"], settings)
    lease.stop_heartbeat()
    slot = None
    try:
        decoded.clear()
        slot = owner.claim_slot(lease, settings, 32 * 1024**3)
        assert slot is not None
        assert decoded == [lease.task_id]
        assert owner.latest_active()["task_id"] == lease.task_id

        with store.connection(write=True) as connection:
            connection.execute(
                "UPDATE web_task_state SET updated_at = 1, payload_json = json_set(payload_json, '$.updated_at', 1) "
                "WHERE task_id = ?",
                (lease.task_id,),
            )
        assert owner.latest_active() is None
        with store.connection() as connection:
            record = store.read_record(connection, state_key=RUN_PREFIX + lease.task_id, task_id=lease.task_id)
        assert record is not None
        assert not record.payload["running"] and record.payload["failed"] and not record.payload["cancelled"]
    finally:
        if slot is not None:
            owner.release_slot(slot)
        if owner.get(lease.task_id)["running"]:
            lease.cancel()


def test_competing_admission_and_worker_slots_are_atomic(owner):
    settings = WebWorkerSettings(workers=2, capacity=1)
    barrier = threading.Barrier(2)

    def admit(name):
        barrier.wait()
        try:
            return WebBacktestQueue(owner.store).enqueue([name], settings)
        except BacktestQueueError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        leases = list(pool.map(admit, ["alpha", "beta"]))
    assert sum(lease is not None for lease in leases) == 1
    lease = next(lease for lease in leases if lease is not None)
    slots = []
    try:
        assert owner.claim_slot(lease, settings, None) is None
        assert owner.claim_slot(lease, settings, settings.memory_bytes) is None
        with ThreadPoolExecutor(max_workers=4) as pool:
            slots = list(pool.map(lambda _: owner.claim_slot(lease, settings, 32 * 1024**3), range(4)))
        assert sum(slot is not None for slot in slots) == 2
    finally:
        for slot in slots:
            if slot:
                owner.release_slot(slot)
        lease.cancel()


def test_commit_aware_admission_requires_both_physical_startup_and_full_commit(owner):
    gib = 1024**3
    settings = WebWorkerSettings(workers=1, memory_bytes=4 * gib)
    lease = owner.enqueue(["alpha"], settings)
    slot = None
    try:
        assert owner.claim_slot(lease, settings, gib, available_commit=16 * gib) is None
        assert owner.claim_slot(lease, settings, 2 * gib, available_commit=5 * gib - 1) is None
        slot = owner.claim_slot(lease, settings, 2 * gib, available_commit=5 * gib)
        assert slot is not None
    finally:
        if slot:
            owner.release_slot(slot)
        lease.cancel()


def test_unknown_commit_preserves_full_physical_memory_reserve(owner):
    gib = 1024**3
    settings = WebWorkerSettings(workers=1, memory_bytes=4 * gib)
    lease = owner.enqueue(["alpha"], settings)
    slot = None
    try:
        assert owner.claim_slot(lease, settings, 5 * gib - 1) is None
        slot = owner.claim_slot(lease, settings, 5 * gib)
        assert slot is not None
    finally:
        if slot:
            owner.release_slot(slot)
        lease.cancel()


def test_commit_admission_accounts_for_other_slots_atomically(owner):
    gib = 1024**3
    settings = WebWorkerSettings(workers=2, memory_bytes=4 * gib)
    lease = owner.enqueue(["alpha", "beta"], settings)
    slots = []
    try:
        first = owner.claim_slot(lease, settings, 2 * gib, available_commit=5 * gib)
        assert first is not None
        slots.append(first)
        assert owner.claim_slot(lease, settings, 3 * gib - 1, available_commit=16 * gib) is None
        assert owner.claim_slot(lease, settings, 3 * gib, available_commit=9 * gib - 1) is None
        with ThreadPoolExecutor(max_workers=2) as pool:
            claimed = list(
                pool.map(lambda _: owner.claim_slot(lease, settings, 3 * gib, available_commit=9 * gib), range(2))
            )
        slots.extend(slot for slot in claimed if slot)
        assert len(slots) == 2
    finally:
        for slot in slots:
            owner.release_slot(slot)
        lease.cancel()


def test_library_defaults_fit_measured_peaks_and_preserve_explicit_overrides(monkeypatch):
    monkeypatch.delenv("WEB_BACKTEST_WORKERS", raising=False)
    monkeypatch.delenv("WEB_BACKTEST_WORKER_RESERVE_MB", raising=False)
    assert WebWorkerSettings.for_library().workers == 1
    assert WebWorkerSettings.for_library().memory_bytes == 6 * 1024**3
    assert WebWorkerSettings.from_environment().memory_bytes == 2 * 1024**3
    monkeypatch.setenv("WEB_BACKTEST_WORKERS", "2")
    monkeypatch.setenv("WEB_BACKTEST_WORKER_RESERVE_MB", "8192")
    settings = WebWorkerSettings.for_library()
    assert settings.workers == min(2, __import__("os").cpu_count() or 1)
    assert settings.memory_bytes == 8 * 1024**3


def test_queue_keeps_maintenance_excluded_until_cancellation_cleanup(owner):
    maintenance = SharedProgressState(store=owner.store, state_key="maintenance", current_key="current")
    lease = owner.enqueue(["alpha"], WebWorkerSettings())
    try:
        assert maintenance.start_task(total=1) is None
        owner.request_cancel(lease.task_id)
        assert maintenance.start_task(total=1) is None
        writes = []
        attached = owner._state(lease.task_id).attach_task_lease(task_id=lease.task_id, owner_token=lease._owner_token)
        with pytest.raises(TaskOwnershipError, match="cancellation"):
            attached.publish(lambda: writes.append("stale"))
        assert writes == []
        lease.cancel()
        next_task = maintenance.start_task(total=1)
        assert next_task is not None
        with pytest.raises(BacktestQueueError, match="maintenance"):
            owner.enqueue(["beta"], WebWorkerSettings())
        next_task.finish()
    finally:
        if owner.get(lease.task_id)["running"]:
            lease.cancel()


def test_stale_worker_cannot_publish_after_lease_expiry(owner):
    lease = owner.enqueue(["alpha"], WebWorkerSettings())
    attached = owner._state(lease.task_id).attach_task_lease(task_id=lease.task_id, owner_token=lease._owner_token)
    lease.stop_heartbeat()
    connection = owner.store._connect()
    try:
        connection.execute(
            "UPDATE web_task_state SET updated_at = 1, payload_json = json_set(payload_json, '$.updated_at', 1)"
        )
    finally:
        connection.close()
    replacement = owner.enqueue(["alpha"], WebWorkerSettings())
    try:
        with pytest.raises(TaskOwnershipError):
            attached.publish(lambda: pytest.fail("stale owner published"))
        assert owner.get(lease.task_id)["failed"] is True
        assert owner.get(replacement.task_id)["running"] is True
    finally:
        replacement.cancel()


def test_expired_slot_is_pruned_and_cancellation_cannot_revive_the_lease(owner):
    settings = WebWorkerSettings(workers=1)
    lease = owner.enqueue(["alpha"], settings)
    slot = owner.claim_slot(lease, settings, 32 * 1024**3)
    assert slot is not None
    lease.stop_heartbeat()
    connection = owner.store._connect()
    try:
        connection.execute(
            "UPDATE web_task_state SET updated_at = 1, payload_json = json_set(payload_json, '$.updated_at', 1)"
        )
    finally:
        connection.close()
    assert owner.request_cancel(lease.task_id)["status"] == "failed"
    assert not owner.get(lease.task_id)["running"]
    assert owner.slot_count() == 0
    replacement = owner.enqueue(["alpha"], settings)
    try:
        replacement.finish()
        assert owner.request_cancel(replacement.task_id)["status"] == "failed"
    finally:
        if owner.get(replacement.task_id)["running"]:
            replacement.cancel()


@pytest.mark.parametrize("first_observer", ["get", "slots", "cancel", "worker", "admission"])
def test_expiry_persists_the_same_terminal_status_from_every_entry(owner, monkeypatch, first_observer):
    now = 100.0
    monkeypatch.setattr("web.tasks.store.time", SimpleNamespace(time=lambda: now, sleep=time.sleep))
    task_id = "web-run-expiring"
    key = RUN_PREFIX + task_id
    assert owner.store.try_start(
        state_key=key,
        exclusive_group=DEFAULT_EXCLUSIVE_GROUP,
        current_key="current",
        owner_token="worker",
        task_id=task_id,
        payload={"running": True, "status": "queued", "start_time": now, "finished_at": 0, "active_workers": 1},
    )
    now += 31
    if first_observer == "get":
        owner.get(task_id)
    elif first_observer == "slots":
        owner.slot_count()
    elif first_observer == "cancel":
        owner.request_cancel(task_id)
    elif first_observer == "worker":
        assert owner.store.mutate(state_key=key, owner_token="worker", task_id=task_id, transform=dict.clear) is None
    else:
        assert owner.store.try_start(
            state_key="maintenance",
            exclusive_group=DEFAULT_EXCLUSIVE_GROUP,
            current_key="current",
            owner_token="other",
            task_id="maintenance",
            payload={"running": True},
        )
    with owner.store.connection() as connection:
        row = connection.execute(
            "SELECT json_extract(payload_json, '$.status'), json_extract(payload_json, '$.running'), "
            "json_extract(payload_json, '$.failed'), json_extract(payload_json, '$.cancelled'), "
            "json_extract(payload_json, '$.finished_at'), json_extract(payload_json, '$.active_workers'), "
            "updated_at FROM web_task_state WHERE state_key = ?",
            (key,),
        ).fetchone()
    assert tuple(row) == ("failed", 0, 1, 0, now, 0, now)
    assert owner.get(task_id)["status"] == "failed"


def test_queue_cancel_does_not_renew_a_legacy_row_heartbeat(owner, monkeypatch):
    now = 100.0
    clock = SimpleNamespace(time=lambda: now, sleep=time.sleep)
    monkeypatch.setattr("web.tasks.store.time", clock)
    monkeypatch.setattr("web.tasks.backtest_queue.time", clock)
    task_id = "web-run-legacy"
    assert owner.store.try_start(
        state_key=RUN_PREFIX + task_id,
        exclusive_group=DEFAULT_EXCLUSIVE_GROUP,
        current_key="current",
        owner_token="worker",
        task_id=task_id,
        payload={"running": True, "status": "queued", "start_time": now},
    )

    now += 20
    assert owner.request_cancel(task_id)["status"] == "cancelling"
    now += 11
    expired = owner.get(task_id)
    assert expired["status"] == "failed"
    assert expired["error"] == "task owner lease expired"
    assert expired["cancelled"] is False


def test_heartbeat_start_failure_releases_admission(owner, monkeypatch):
    tasks = []

    def fail_heartbeat(state, lease):
        tasks.append(lease.task_id)
        raise OSError("thread start failed")

    monkeypatch.setattr(SharedProgressState, "_start_heartbeat", fail_heartbeat)
    with pytest.raises(OSError, match="thread start failed"):
        owner.enqueue(["alpha"], WebWorkerSettings())
    assert owner.get(tasks[0])["status"] == "cancelled"
    assert owner.latest_active() is None


@pytest.mark.parametrize("cancel_at_finish", [False, True])
def test_resident_workers_reuse_slots_and_emit_input_order(
    owner, monkeypatch, simulated_worker_capacity, cancel_at_finish
):
    created = []

    class Worker:
        def __init__(self, *, slot, **kwargs):
            self.slot = slot
            self.name = ""
            self.jobs = []
            self.closed = False
            created.append(self)

        def submit(self, name, dates, window):
            self.name = name
            self.jobs.append(name)
            self.ticks = 0

        def poll(self, timeout):
            self.ticks += 1
            if self.name == "alpha" and self.ticks < 5:
                return None
            return {"name": self.name, "status": "completed", "duration_sec": 0.01}

        def close(self, *, force=False):
            self.closed = True

    lease = owner.enqueue(["alpha", "beta", "gamma"], WebWorkerSettings())
    lease.stop_heartbeat()
    mutate = owner.store.mutate
    cancelled = False

    def request_cancel_before_finish(**kwargs):
        nonlocal cancelled
        if cancel_at_finish and not cancelled and created and all(worker.closed for worker in created):
            cancelled = True
            assert owner.request_cancel(lease.task_id)["status"] == "cancelling"
        return mutate(**kwargs)

    monkeypatch.setattr(owner.store, "mutate", request_cancel_before_finish)
    library_queue_runtime.run_queued_library_task(
        owner=owner,
        lease=lease,
        names=["alpha", "beta", "gamma"],
        dates={},
        windows={},
        settings=WebWorkerSettings(),
        worker_factory=Worker,
    )
    progress = owner.get(lease.task_id)
    expected_status = "cancelled" if cancel_at_finish else "completed"
    assert cancelled == cancel_at_finish
    assert progress["status"] == expected_status
    stored = owner.store.read(RUN_PREFIX + lease.task_id)
    assert stored["status"] == expected_status
    assert stored["active_workers"] == 0
    assert [item["name"] for item in progress["results"]] == ["alpha", "beta", "gamma"]
    assert len(created) == 2
    assert created[1].jobs == ["beta", "gamma"]
    assert all(worker.closed for worker in created)
    assert owner.slot_count() == 0


@pytest.mark.parametrize("max_jobs", [1, 2])
def test_worker_recycling_releases_process_before_readmission_and_keeps_all_results(
    owner, simulated_worker_capacity, max_jobs
):
    created = []
    settings = WebWorkerSettings(workers=1, max_jobs_per_worker=max_jobs)

    class Worker:
        def __init__(self, *, slot, **kwargs):
            assert all(worker.closed for worker in created)
            self.slot = slot
            self.name = ""
            self.jobs = []
            self.closed = False
            created.append(self)

        def submit(self, name, *_args):
            self.name = name
            self.jobs.append(name)

        def poll(self, _timeout):
            return {"name": self.name, "status": "completed", "duration_sec": 0.01}

        def close(self, *, force=False):
            self.closed = True

    names = ["alpha", "beta", "gamma", "delta", "epsilon"]
    lease = owner.enqueue(names, settings)
    library_queue_runtime.run_queued_library_task(
        owner=owner, lease=lease, names=names, dates={}, windows={}, settings=settings, worker_factory=Worker
    )
    progress = owner.get(lease.task_id)
    assert progress["status"] == "completed"
    assert [item["name"] for item in progress["results"]] == names
    assert len(created) == (len(names) + max_jobs - 1) // max_jobs
    assert all(len(worker.jobs) <= max_jobs and worker.closed for worker in created)
    assert owner.slot_count() == 0


def test_cancellation_stops_owned_workers_before_releasing_exclusion(owner, simulated_worker_capacity):
    entered = threading.Event()
    resume_submit = threading.Event()
    cleaned = threading.Event()
    maintenance = SharedProgressState(store=owner.store, state_key="maintenance", current_key="current")

    class Worker:
        def __init__(self, *, slot, **kwargs):
            self.slot = slot
            self.name = ""

        def submit(self, name, *args):
            self.name = name
            entered.set()
            assert resume_submit.wait(5)

        def poll(self, *args):
            return None

        def close(self, *, force=False):
            assert force
            assert owner.get(lease.task_id)["status"] == "cancelling"
            assert maintenance.start_task(total=1) is None
            cleaned.set()

    lease = owner.enqueue(["alpha"], WebWorkerSettings())
    thread = threading.Thread(
        target=library_queue_runtime.run_queued_library_task,
        kwargs={
            "owner": owner,
            "lease": lease,
            "names": ["alpha"],
            "dates": {},
            "windows": {},
            "settings": WebWorkerSettings(),
            "worker_factory": Worker,
        },
    )
    thread.start()
    try:
        assert entered.wait(5)
        owner.request_cancel(lease.task_id)
        resume_submit.set()
        thread.join(5)
        assert not thread.is_alive()
        assert cleaned.is_set()
        assert owner.get(lease.task_id)["status"] == "cancelled"
        assert owner.slot_count() == 0
    finally:
        resume_submit.set()
        owner.request_cancel(lease.task_id)
        thread.join(5)


@pytest.mark.parametrize("failure", ["memory", "startup", "timeout"])
def test_failed_admission_or_process_does_not_leave_a_live_task(owner, monkeypatch, simulated_worker_capacity, failure):
    class Worker:
        def __init__(self, *, slot, **kwargs):
            if failure == "startup":
                raise OSError("cannot start")
            self.slot = slot
            self.name = ""

        def submit(self, name, *args):
            self.name = name

        def poll(self, *args):
            raise TimeoutError("worker timeout")

        def close(self, **kwargs):
            pass

    published = []
    if failure == "memory":
        monkeypatch.setattr(library_queue_runtime, "available_memory_bytes", lambda: None)
    monkeypatch.setattr(
        library_runtime,
        "publish_library_failure",
        lambda name, **kwargs: published.append((name, kwargs)) or str(kwargs["error"]),
    )
    settings = WebWorkerSettings(resource_wait_sec=0.01)
    dates = {"alpha": {"start_time": "20240102"}}
    windows = {name: {"start_time": "20240101", "end_time": "20240131"} for name in ("alpha", "beta")}
    lease = owner.enqueue(["alpha", "beta"], settings)
    library_queue_runtime.run_queued_library_task(
        owner=owner,
        lease=lease,
        names=["alpha", "beta"],
        dates=dates,
        windows=windows,
        settings=settings,
        worker_factory=Worker,
    )
    assert owner.get(lease.task_id)["status"] == "failed"
    assert [name for name, _ in published] == ["alpha", "beta"]
    for name, payload in published:
        assert payload["date_overrides"] == dates.get(name)
        assert payload["preflight_window"] == windows[name]
        assert payload["error"]
    results = owner.get(lease.task_id)["results"]
    assert [(item["name"], item["status"]) for item in results] == [("alpha", "failed"), ("beta", "failed")]
    assert [item["error"] for item in results] == [payload["error"] for _, payload in published]
    assert owner.slot_count() == 0


def test_internal_parallelism_requires_an_explicit_single_outer_worker(monkeypatch):
    monkeypatch.setenv("WEB_BACKTEST_WORKERS", "2")
    monkeypatch.setenv("WEB_BACKTEST_KERNEL_THREADS", "4")
    assert WebWorkerSettings.from_environment().kernel_threads == 1
    monkeypatch.setenv("WEB_BACKTEST_WORKERS", "1")
    assert WebWorkerSettings.from_environment().kernel_threads == min(4, __import__("os").cpu_count() or 1)
    monkeypatch.setenv("WEB_BACKTEST_TIMEOUT_SEC", "nan")
    with pytest.raises(ValueError, match="finite"):
        WebWorkerSettings.from_environment()


@pytest.mark.parametrize(
    "name",
    [
        "WEB_BACKTEST_WORKERS",
        "WEB_BACKTEST_QUEUE_CAPACITY",
        "WEB_BACKTEST_KERNEL_THREADS",
        "WEB_BACKTEST_MAX_JOBS_PER_WORKER",
    ],
)
def test_fractional_worker_limits_are_rejected(monkeypatch, name):
    monkeypatch.setenv(name, "1.5")
    with pytest.raises(ValueError, match="integer"):
        WebWorkerSettings.from_environment()


def test_swap_workers_default_to_one_job_and_allow_explicit_reuse(monkeypatch):
    monkeypatch.delenv("WEB_BACKTEST_MAX_JOBS_PER_WORKER", raising=False)
    monkeypatch.setenv("WEB_BACKTEST_SWAP_BUDGET_MB", "0")
    assert WebWorkerSettings.from_environment().max_jobs_per_worker == 32
    monkeypatch.setenv("WEB_BACKTEST_SWAP_BUDGET_MB", "1536")
    settings = WebWorkerSettings.from_environment()
    assert settings.max_jobs_per_worker == 1
    assert settings.workers == 1
    monkeypatch.setenv("WEB_BACKTEST_MAX_JOBS_PER_WORKER", "2")
    assert WebWorkerSettings.from_environment().max_jobs_per_worker == 2
    monkeypatch.setenv("WEB_BACKTEST_MAX_JOBS_PER_WORKER", "0")
    with pytest.raises(ValueError, match="positive"):
        WebWorkerSettings.from_environment()


def test_time_with_all_slots_occupied_does_not_consume_resource_wait(owner, monkeypatch):
    settings = WebWorkerSettings(workers=1, resource_wait_sec=0.2)
    holder = owner.enqueue(["alpha"], settings)
    slot = owner.claim_slot(holder, settings, 32 * 1024**3)
    assert slot is not None
    waiting = owner.enqueue(["beta"], settings)
    monkeypatch.setattr(library_queue_runtime, "available_memory_bytes", lambda: None)
    monkeypatch.setattr(
        library_queue_runtime,
        "_failure",
        lambda name, exc, *args: {"name": name, "status": "failed", "error": str(exc)},
    )
    now = 0.0
    pauses = 0

    def advance_poll(seconds):
        nonlocal now, pauses
        assert seconds == 0.1
        pauses += 1
        assert owner.get(waiting.task_id)["running"]
        if pauses <= 2:
            # Many resource budgets pass while another task owns the only slot.
            assert owner.slot_count() == 1
            now += 10.0
        elif pauses == 3:
            owner.release_slot(slot)
            holder.cancel()
            now += 0.1
        elif pauses == 4:
            # The first free-slot poll remains inside the unchanged 0.2s budget.
            assert owner.slot_count() == 0
            now += 0.11
        else:
            pytest.fail("resource admission did not time out after its budget")

    # Replace only this module's clock, not lease/heartbeat clocks or real sleeps.
    monkeypatch.setattr(library_queue_runtime, "time", SimpleNamespace(monotonic=lambda: now, sleep=advance_poll))
    try:
        library_queue_runtime.run_queued_library_task(
            owner=owner, lease=waiting, names=["beta"], dates={}, windows={}, settings=settings
        )
        assert pauses == 4
        progress = owner.get(waiting.task_id)
        assert not progress["running"]
        assert progress["status"] == "failed"
        assert "memory unavailable or insufficient" in progress["results"][0]["error"]
    finally:
        owner.release_slot(slot)
        if owner.get(holder.task_id)["running"]:
            holder.cancel()
        owner.request_cancel(waiting.task_id)


def test_routes_return_the_submitted_task_and_authenticate_cancellation(owner, monkeypatch):
    from web import server

    leases = []
    settings = WebWorkerSettings(capacity=2)

    def submit(names, **kwargs):
        lease = owner.enqueue(names, settings)
        leases.append(lease)
        return owner.get(lease.task_id)

    monkeypatch.setenv("WEB_ADMIN_TOKEN", "queue-test-token")
    monkeypatch.setattr(server, "start_library_backtest", submit)
    monkeypatch.setattr(server, "get_library_run_progress", owner.get)
    monkeypatch.setattr(server, "cancel_library_run", owner.request_cancel)
    monkeypatch.setattr(
        server, "get_library_catalog", lambda: {"items": [{"name": name} for name in ("alpha", "beta", "gamma")]}
    )
    headers = {"X-Web-Admin-Token": "queue-test-token"}
    try:
        with server.app.test_client() as client:
            first = client.post("/api/strategy-runs", json={"names": ["alpha"]}, headers=headers)
            second = client.post("/api/strategy-runs", json={"names": ["beta"]}, headers=headers)
            assert first.status_code == second.status_code == 202
            task_id = first.get_json()["progress"]["task_id"]
            assert task_id == leases[0].task_id
            assert client.get(f"/api/strategy-runs/{task_id}", headers=headers).get_json()["names"] == ["alpha"]
            assert client.get("/api/strategy-runs/missing", headers=headers).status_code == 404
            full = client.post("/api/strategy-runs", json={"names": ["gamma"]}, headers=headers)
            assert full.status_code == 429
            assert client.post(f"/api/strategy-runs/{task_id}/cancel").status_code == 401
            cancel = client.post(f"/api/strategy-runs/{task_id}/cancel", headers=headers)
            assert cancel.status_code == 202
            assert cancel.get_json()["cancellation_requested"] is True
            assert "no-store" in cancel.headers["Cache-Control"]
            assert client.post("/api/strategy-runs/missing/cancel", headers=headers).status_code == 404
    finally:
        for lease in leases:
            lease.cancel()
