from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from web.tasks import progress as progress_state
from web.tasks import store as task_store
from web.tasks.coordinator import (
    SharedProgressState,
    SQLiteTaskStore,
    TaskOwnershipError,
    resolve_task_state_path,
    task_timing_from_environment,
)
from web.tasks.progress import finish_progress

pytestmark = pytest.mark.unit


@pytest.fixture
def lease_clock(monkeypatch: pytest.MonkeyPatch):
    """Advance lease expiry explicitly while real thread/SQLite synchronization runs."""
    now = [time.time()]
    clock = SimpleNamespace(time=lambda: now[0], sleep=time.sleep)
    for module in (progress_state, task_store):
        monkeypatch.setattr(module, "time", clock)

    def advance(seconds: float) -> None:
        now[0] += seconds

    return advance


def test_production_task_call_sites_do_not_restore_process_local_state() -> None:
    root = Path(__file__).resolve().parents[2]
    task_states = (root / "web" / "tasks" / "states.py").read_text(encoding="utf-8")
    assert "create_web_progress_state" in task_states
    for relative in ("web/library/runtime.py", "web/operations/common.py"):
        source = (root / relative).read_text(encoding="utf-8")
        assert "ProgressState(" not in source, relative
        assert "from web.tasks.progress import ProgressState" not in source, relative


def test_finish_progress_fails_when_result_count_does_not_match_total() -> None:
    progress = {
        "running": True,
        "total": 2,
        "completed": 2,
        "current": "beta",
        "results": [{"name": "alpha", "status": "completed"}],
        "elapsed_sec": 0.0,
        "start_time": 0.0,
    }

    finished = finish_progress(progress, current_key="current")

    assert finished["running"] is False
    assert finished["failed"] is True
    assert finished["error"] == ("task finished before all work completed: completed=2 results=1 total=2")


def _state(
    path: Path, state_key: str, *, lease_timeout_sec: float = 30.0, heartbeat_sec: float = 0.05
) -> SharedProgressState:
    return SharedProgressState(
        store=SQLiteTaskStore(path, lease_timeout_sec=lease_timeout_sec),
        state_key=state_key,
        current_key="current",
        include_error=True,
        heartbeat_sec=heartbeat_sec,
    )


def test_shared_progress_is_visible_across_coordinator_instances(tmp_path: Path) -> None:
    path = tmp_path / "task-state.sqlite3"
    owner = _state(path, "backtest")
    observer = _state(path, "backtest")

    owner_lease = owner.start_task(total=2, task_id="shared-task")
    assert owner_lease is not None
    owner_lease.set_current("demo")
    owner_lease.append_result({"name": "demo", "status": "completed"})

    snapshot = observer.snapshot(deep=True)
    assert snapshot["running"] is True
    assert snapshot["task_id"] == "shared-task"
    assert snapshot["current"] == "demo"
    assert snapshot["completed"] == 1
    assert observer.start_task(total=1) is None

    owner_lease.finish()
    assert observer.snapshot()["running"] is False


def test_owned_domain_mutations_are_atomic_and_rejections_roll_back(tmp_path: Path, lease_clock) -> None:
    state = _state(tmp_path / "task-state.sqlite3", "research")
    assert state.read() is None
    lease = state.start_task(total=1, task_id="research-task")
    assert lease is not None
    barrier = threading.Barrier(4)

    def reserve() -> None:
        barrier.wait(timeout=5)
        for _ in range(8):
            lease.mutate(lambda payload: payload.update(used=int(payload.get("used", 0)) + 1))

    def reject(payload) -> None:
        payload.update(used=999, tool_pending_job="rejected-job")
        raise ValueError("reservation rejected")

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: reserve(), range(4)))
        before = state.read()
        assert before["used"] == 32
        with pytest.raises(ValueError, match="reservation rejected"):
            lease.mutate(reject)
        assert state.read() == before
        lease.finish()
        with pytest.raises(TaskOwnershipError):
            lease.mutate(lambda payload: payload.update(used=1000))
        assert state.read()["used"] == 32
    finally:
        lease.stop_heartbeat()


@pytest.mark.parametrize("remove_record", [False, True])
def test_finished_lease_cannot_recreate_running_progress(tmp_path: Path, remove_record: bool) -> None:
    state = _state(tmp_path / "task-state.sqlite3", "backtest")
    lease = state.start_task(total=1)
    assert lease is not None
    lease.finish()
    if remove_record:
        with state.task_store.connection(write=True) as connection:
            connection.execute("DELETE FROM web_task_state WHERE state_key = ?", ("backtest",))

    finished = state.read()
    with pytest.raises(TaskOwnershipError):
        lease.update_metadata(running=True)
    with pytest.raises(TaskOwnershipError):
        lease.checkpoint()
    assert state.read() == finished


def test_terminal_metadata_requires_the_matching_completed_task(tmp_path: Path) -> None:
    state = _state(tmp_path / "task-state.sqlite3", "research")
    lease = state.start_task(total=0, task_id="saved-task")
    assert lease is not None
    with pytest.raises(TaskOwnershipError, match="running task"):
        state.update_terminal_metadata(task_id=lease.task_id, saved=True)

    lease.finish()
    with pytest.raises(TaskOwnershipError, match="replaced or removed"):
        state.update_terminal_metadata(task_id="older-task", saved=True)
    state.update_terminal_metadata(task_id=lease.task_id, saved=True)
    assert state.read()["task_id"] == lease.task_id
    assert state.read()["saved"] is True


def test_exclusive_group_start_is_atomic_across_task_kinds(tmp_path: Path) -> None:
    path = tmp_path / "task-state.sqlite3"
    backtest = _state(path, "backtest")
    maintenance = _state(path, "maintenance")
    backtest.snapshot()
    barrier = threading.Barrier(3)
    results: dict[str, object] = {}

    def _start(name: str, state: SharedProgressState) -> None:
        barrier.wait()
        results[name] = state.start_task(total=1, task_id=f"{name}-task")

    threads = [
        threading.Thread(target=_start, args=("backtest", backtest)),
        threading.Thread(target=_start, args=("maintenance", maintenance)),
    ]
    for thread in threads:
        thread.start()
    barrier.wait()
    for thread in threads:
        thread.join(timeout=5.0)

    assert sorted(lease is not None for lease in results.values()) == [False, True]
    loser = maintenance if results["backtest"] is not None else backtest
    winner_lease = results["backtest"] or results["maintenance"]
    assert loser.start_task(total=1) is None
    winner_lease.finish()
    loser_lease = loser.start_task(total=1)
    assert loser_lease is not None
    loser_lease.finish()


def test_exclusive_group_start_is_atomic_across_python_processes(tmp_path: Path) -> None:
    path = tmp_path / "task-state.sqlite3"
    gate = tmp_path / "start.gate"
    script = "\n".join(
        [
            "import json, sys, time",
            "from pathlib import Path",
            "from web.tasks.coordinator import SQLiteTaskStore, SharedProgressState",
            "path, gate, state_key = map(Path, sys.argv[1:4])",
            "deadline = time.time() + 20.0",
            "while not gate.exists():",
            "    if time.time() >= deadline: raise RuntimeError('start gate timeout')",
            "    time.sleep(0.005)",
            "state = SharedProgressState(",
            "    store=SQLiteTaskStore(path, lease_timeout_sec=30.0),",
            "    state_key=state_key.name, current_key='current',",
            "    include_error=True, heartbeat_sec=1.0,",
            ")",
            "lease = state.start_task(total=1, task_id=f'{state_key.name}-task')",
            "print(json.dumps({'started': lease is not None, 'state_key': state_key.name}))",
        ]
    )
    root = Path(__file__).resolve().parents[2]
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", script, str(path), str(gate), state_key],
            cwd=str(root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for state_key in ("backtest", "maintenance")
    ]
    outputs: list[tuple[str, str]] = []
    try:
        gate.write_text("start\n", encoding="ascii")
        outputs = [process.communicate(timeout=30.0) for process in processes]
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5.0)

    payloads = []
    for process, (stdout, stderr) in zip(processes, outputs):
        assert process.returncode == 0, stderr
        payloads.append(json.loads(stdout))
    assert sorted(payload["started"] for payload in payloads) == [False, True]


def test_shared_progress_is_visible_from_another_python_process(tmp_path: Path) -> None:
    path = tmp_path / "task-state.sqlite3"
    owner = _state(path, "backtest")
    owner_lease = owner.start_task(total=1, task_id="cross-process-task")
    assert owner_lease is not None
    owner_lease.set_current("strategy_library.generated.demo")

    script = "\n".join(
        [
            "import json, sys",
            "from pathlib import Path",
            "from web.tasks.coordinator import SQLiteTaskStore, SharedProgressState",
            "state = SharedProgressState(",
            "    store=SQLiteTaskStore(Path(sys.argv[1]), lease_timeout_sec=30.0),",
            "    state_key='backtest', current_key='current',",
            "    include_error=True, heartbeat_sec=1.0,",
            ")",
            "print(json.dumps(state.snapshot(), sort_keys=True))",
        ]
    )
    completed = subprocess.run(
        [sys.executable, "-c", script, str(path)],
        cwd=str(Path(__file__).resolve().parents[2]),
        capture_output=True,
        text=True,
        timeout=30.0,
        check=False,
    )

    owner_lease.finish()
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["running"] is True
    assert payload["task_id"] == "cross-process-task"
    assert payload["current"] == "strategy_library.generated.demo"


def test_existing_database_repairs_only_lease_expiry_and_preserves_heartbeat(tmp_path):
    path = tmp_path / "old-tasks.sqlite3"
    expired = {
        "running": False,
        "failed": True,
        "cancelled": False,
        "error": "task owner lease expired",
        "finished_at": 45.0,
        "isolation_cleanup_pending": True,
    }
    records = {
        "queued": dict(expired, status="queued"),
        "no_status": expired,
        "active": dict(expired, running=True, status="running"),
        "cancelled": dict(expired, cancelled=True, status="cancelled"),
        "other_error": dict(expired, status="custom", error="worker error"),
    }
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(
            "CREATE TABLE web_task_state (state_key TEXT PRIMARY KEY, exclusive_group TEXT, current_key TEXT, "
            "owner_token TEXT, task_id TEXT, payload_json TEXT, updated_at REAL)"
        )
        conn.executemany(
            "INSERT INTO web_task_state VALUES (?, 'test', 'current', 'old-owner', ?, ?, 45)",
            [(name, name, json.dumps(payload)) for name, payload in records.items()] + [("invalid", "invalid", "{")],
        )

    def reopen():
        with SQLiteTaskStore(path, lease_timeout_sec=30).connection() as conn:
            return conn.execute(
                "SELECT state_key, payload_json, updated_at, owner_token FROM web_task_state ORDER BY state_key"
            ).fetchall()

    with ThreadPoolExecutor(max_workers=2) as workers:
        snapshots = list(workers.map(lambda _: reopen(), range(2)))
    assert snapshots[0] == snapshots[1] == reopen()
    for name, raw, updated_at, owner_token in snapshots[0]:
        assert (updated_at, owner_token) == (45.0, "old-owner")
        if name == "invalid":
            assert raw == "{"
            continue
        expected = dict(records[name])
        if name in {"queued", "no_status"}:
            expected["status"] = "failed"
        assert json.loads(raw) == expected


def test_expired_owner_lease_is_recovered_without_stale_writes(tmp_path: Path, lease_clock) -> None:
    path = tmp_path / "task-state.sqlite3"
    stale_owner = _state(path, "backtest", lease_timeout_sec=0.2, heartbeat_sec=10.0)
    replacement = _state(path, "maintenance", lease_timeout_sec=0.2, heartbeat_sec=0.01)
    stale_lease = stale_owner.start_task(total=1, task_id="stale-task")
    assert stale_lease is not None
    lease_clock(0.25)

    replacement_lease = replacement.start_task(total=1, task_id="replacement-task")
    assert replacement_lease is not None
    expired = _state(path, "backtest", lease_timeout_sec=0.2).snapshot()
    assert expired["running"] is False
    assert expired["cancelled"] is False
    assert expired["failed"] is True
    assert expired["error"] == "task owner lease expired"
    with pytest.raises(TaskOwnershipError, match="ownership lost"):
        stale_lease.set_current("must-not-overwrite")

    replacement_lease.finish()


def test_replaced_owner_cannot_append_to_same_task_record(tmp_path: Path, lease_clock) -> None:
    path = tmp_path / "task-state.sqlite3"
    stale_owner = _state(path, "backtest", lease_timeout_sec=0.2, heartbeat_sec=10.0)
    replacement = _state(path, "backtest", lease_timeout_sec=0.2, heartbeat_sec=0.01)
    stale_lease = stale_owner.start_task(total=1, task_id="stale-task")
    assert stale_lease is not None
    lease_clock(0.25)
    replacement_lease = replacement.start_task(total=1, task_id="replacement-task")
    assert replacement_lease is not None

    with pytest.raises(TaskOwnershipError, match="ownership lost"):
        stale_lease.append_result({"name": "late result"})

    active = replacement.snapshot()
    assert active["running"] is True
    assert active["task_id"] == "replacement-task"
    assert active["results"] == []
    replacement_lease.finish()


@pytest.mark.parametrize("action", ("finish", "cancel"))
def test_stale_lease_cannot_terminate_replacement_started_by_same_instance(
    tmp_path: Path, action: str, lease_clock
) -> None:
    path = tmp_path / "task-state.sqlite3"
    state = _state(path, "backtest", lease_timeout_sec=0.2, heartbeat_sec=0.01)

    old_lease = state.start_task(total=1, task_id="old-task")
    assert old_lease is not None
    old_lease._heartbeat_stop.set()
    lease_clock(0.25)

    new_lease = state.start_task(total=1, task_id="new-task")
    assert new_lease is not None
    assert state.snapshot()["task_id"] == "new-task"

    with pytest.raises(TaskOwnershipError, match="ownership lost"):
        getattr(old_lease, action)(deep=True)

    active = state.snapshot()
    assert active["running"] is True
    assert active["task_id"] == "new-task"

    new_lease.finish()


def test_stale_lease_checkpoint_stops_worker_before_next_step(tmp_path: Path, lease_clock) -> None:
    path = tmp_path / "task-state.sqlite3"
    state = _state(path, "backtest", lease_timeout_sec=0.2, heartbeat_sec=0.01)
    old_lease = state.start_task(total=1, task_id="old-task")
    assert old_lease is not None
    old_lease._heartbeat_stop.set()
    lease_clock(0.25)
    replacement = state.start_task(total=1, task_id="replacement-task")
    assert replacement is not None

    with pytest.raises(TaskOwnershipError, match="ownership lost"):
        old_lease.checkpoint()

    active = state.snapshot()
    assert active["running"] is True
    assert active["task_id"] == "replacement-task"
    replacement.finish()


def test_task_state_environment_contract(tmp_path: Path) -> None:
    path = resolve_task_state_path({"WEB_TASK_STATE_DB": str(tmp_path / "shared.sqlite3")})
    assert path == (tmp_path / "shared.sqlite3").resolve()
    assert task_timing_from_environment({"WEB_TASK_LEASE_TIMEOUT_SEC": "60", "WEB_TASK_HEARTBEAT_SEC": "5"}) == (
        60.0,
        5.0,
    )

    with pytest.raises(RuntimeError, match="less than half"):
        task_timing_from_environment({"WEB_TASK_LEASE_TIMEOUT_SEC": "10", "WEB_TASK_HEARTBEAT_SEC": "5"})


def test_publication_and_task_takeover_share_atomic_ownership(tmp_path: Path, lease_clock) -> None:
    path = tmp_path / "task-state.sqlite3"
    owner = _state(path, "backtest", lease_timeout_sec=0.2, heartbeat_sec=10.0)
    replacement = _state(path, "maintenance", lease_timeout_sec=0.2)
    lease = owner.start_task(total=1)
    assert lease is not None
    entered = threading.Event()
    release = threading.Event()
    claimed = threading.Event()
    results: list[object] = []
    errors: list[BaseException] = []

    def publish() -> None:
        entered.set()
        assert release.wait(3.0)

    def worker() -> None:
        try:
            lease.publish(publish)
        except BaseException as exc:
            errors.append(exc)

    def takeover() -> None:
        results.append(replacement.start_task(total=1))
        claimed.set()

    worker_thread = threading.Thread(target=worker)
    takeover_thread = threading.Thread(target=takeover)
    worker_thread.start()
    try:
        assert entered.wait(2.0), errors
        lease_clock(0.25)
        takeover_thread.start()
        assert not claimed.wait(0.1)
    finally:
        release.set()
        worker_thread.join(3.0)
        if takeover_thread.ident is not None:
            takeover_thread.join(3.0)
        lease._heartbeat_stop.set()
    assert not errors
    assert results == [None]
    lease.finish()


def test_expired_lease_cannot_publish_after_replacement(tmp_path: Path, lease_clock) -> None:
    path = tmp_path / "task-state.sqlite3"
    owner = _state(path, "backtest", lease_timeout_sec=0.2, heartbeat_sec=10.0)
    lease = owner.start_task(total=1)
    assert lease is not None
    lease_clock(0.25)
    replacement = _state(path, "backtest", lease_timeout_sec=0.2)
    replacement_lease = replacement.start_task(total=1)
    assert replacement_lease is not None
    published: list[str] = []
    try:
        with pytest.raises(TaskOwnershipError, match="ownership lost"):
            lease.publish(lambda: published.append("stale"))
        assert published == []
    finally:
        lease._heartbeat_stop.set()
        replacement_lease.finish()
