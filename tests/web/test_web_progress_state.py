from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from web.tasks import projection as progress_state
from web.tasks import store as task_store
from web.tasks.progress import SharedProgressState, SQLiteTaskStore, TaskOwnershipError
from web.tasks.projection import cancel_progress, empty_progress, finish_progress, snapshot_progress, start_progress

pytestmark = pytest.mark.unit


@pytest.fixture
def shared_state(tmp_path, monkeypatch):
    now = [100.0]
    clock = SimpleNamespace(time=lambda: now[0], sleep=time.sleep)
    for module in (progress_state, task_store):
        monkeypatch.setattr(module, "time", clock)
    state = SharedProgressState(
        store=SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=120),
        state_key="backtest",
        current_key="current",
        include_error=True,
    )
    monkeypatch.setattr(state, "_start_heartbeat", lambda lease: None)
    return state, now


def test_progress_state_helpers_keep_shape_and_elapsed(monkeypatch) -> None:
    timeline = iter([10.0, 14.2, 14.2, 17.8, 17.8])
    monkeypatch.setattr("web.tasks.projection.time.time", lambda: next(timeline))

    progress = start_progress(total=3, current_key="current_module", task_id="test", include_error=True)
    progress["current_module"] = "strategy_library.builtin.demo"
    snapshot = snapshot_progress(progress)

    assert snapshot["running"] is True
    assert snapshot["total"] == 3
    assert snapshot["current_module"] == "strategy_library.builtin.demo"
    assert snapshot["error"] == ""
    assert snapshot["elapsed_sec"] == 4.2

    finished = finish_progress(progress, current_key="current_module")

    assert finished["running"] is False
    assert finished["current_module"] == ""
    assert finished["elapsed_sec"] == 7.8


def test_empty_progress_supports_without_error_field() -> None:
    progress = empty_progress(current_key="current")

    assert progress == {
        "running": False,
        "total": 0,
        "completed": 0,
        "current": "",
        "results": [],
        "elapsed_sec": 0.0,
        "start_time": 0.0,
        "task_id": "",
        "updated_at": 0.0,
        "finished_at": 0.0,
        "task_age_sec": 0.0,
        "cancelled": False,
    }


def test_snapshot_progress_detaches_results_container_and_result_dicts() -> None:
    progress = start_progress(total=1, current_key="current", task_id="test")
    progress["results"].append({"name": "demo", "status": "completed"})

    snapshot = snapshot_progress(progress)
    snapshot["results"].append({"name": "other", "status": "failed"})
    snapshot["results"][0]["status"] = "mutated"

    assert progress["results"] == [{"name": "demo", "status": "completed"}]


def test_shared_progress_owns_start_append_and_finish(shared_state) -> None:
    state, now = shared_state
    now[0] = 20.0
    lease = state.start_task(total=2)
    assert lease is not None
    assert state.start_task(total=2) is None
    lease.set_current("demo")
    result = {"name": "demo", "status": "completed", "details": {"codes": ["AAA.SZ"]}}
    lease.append_result(result, deep=True)
    result["details"]["codes"].append("mutated")
    snapshot = state.snapshot(deep=True)
    snapshot["results"][0]["details"]["codes"].append("snapshot mutation")
    now[0] = 23.0
    finished = lease.finish(deep=True)
    finished["results"].append({"name": "mutated"})

    assert finished["running"] is False
    assert finished["current"] == ""
    assert finished["completed"] == 1
    assert finished["elapsed_sec"] == 3.0
    assert finished["failed"] is True
    assert "before all work completed" in finished["error"]
    assert state.snapshot(deep=True)["results"] == [
        {"name": "demo", "status": "completed", "details": {"codes": ["AAA.SZ"]}}
    ]


def test_shared_progress_keeps_completed_task_metadata_and_age(shared_state) -> None:
    state, now = shared_state
    lease = state.start_task(total=1, task_id="manual-task")
    assert lease is not None
    now[0] = 101.0
    lease.set_current("demo")
    now[0] = 102.0
    lease.append_result({"name": "demo"})
    now[0] = 104.0
    finished = lease.finish(deep=True)

    assert finished["task_id"] == "manual-task"
    assert finished["start_time"] == 100.0
    assert finished["updated_at"] == 104.0
    assert finished["finished_at"] == 104.0
    assert finished["task_age_sec"] == 4.0
    assert finished["elapsed_sec"] == 4.0
    now[0] = 110.0
    assert state.snapshot()["task_age_sec"] == 4.0
    assert state.snapshot()["elapsed_sec"] == 4.0


def test_shared_progress_cancels_task_and_revokes_lease(shared_state) -> None:
    state, now = shared_state
    now[0] = 200.0
    lease = state.start_task(total=1, task_id="manual-task")
    assert lease is not None
    now[0] = 201.0
    lease.set_current("demo")
    now[0] = 262.0
    cancelled = lease.cancel(reason="user_cancelled", deep=True)

    assert cancelled["running"] is False
    assert cancelled["cancelled"] is True
    assert cancelled["current"] == ""
    assert cancelled["error"] == "user_cancelled"
    assert cancelled["finished_at"] == 262.0
    assert cancelled["elapsed_sec"] == 62.0
    with pytest.raises(TaskOwnershipError):
        lease.append_result({"name": "late"})


def test_cancel_progress_helper_preserves_task_identity(monkeypatch) -> None:
    timeline = iter([10.0, 12.0, 12.0])
    monkeypatch.setattr("web.tasks.projection.time.time", lambda: next(timeline))
    progress = start_progress(total=1, current_key="current", task_id="test")

    cancelled = cancel_progress(progress, current_key="current")

    assert cancelled["running"] is False
    assert cancelled["cancelled"] is True
    assert cancelled["task_id"] == "test"
