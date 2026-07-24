from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from web.progress_state import (
    ProgressState,
    cancel_progress,
    empty_progress,
    finish_progress,
    snapshot_progress,
    start_progress,
)


pytestmark = pytest.mark.unit


def test_progress_state_helpers_keep_shape_and_elapsed(monkeypatch) -> None:
    timeline = iter([10.0, 14.2, 17.8])
    monkeypatch.setattr("web.progress_state.time.time", lambda: next(timeline))

    progress = start_progress(total=3, current_key="current_module", include_error=True)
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
    }


def test_snapshot_progress_detaches_results_container_and_result_dicts() -> None:
    progress = start_progress(total=1, current_key="current")
    progress["results"].append({"name": "demo", "status": "completed"})

    snapshot = snapshot_progress(progress)
    snapshot["results"].append({"name": "other", "status": "failed"})
    snapshot["results"][0]["status"] = "mutated"

    assert progress["results"] == [{"name": "demo", "status": "completed"}]


def test_progress_state_owns_start_append_finish_and_reset(monkeypatch) -> None:
    timeline = iter([20.0, 23.0])
    monkeypatch.setattr("web.progress_state.time.time", lambda: next(timeline))
    state = ProgressState(current_key="current")

    assert state.start(total=2) is True
    assert state.start(total=2) is False
    state.set_current("demo")
    state.append_result({"name": "demo", "status": "completed"})

    finished = state.finish(deep=True)
    finished["results"].append({"name": "mutated"})

    assert finished["running"] is False
    assert finished["current"] == ""
    assert finished["completed"] == 1
    assert finished["elapsed_sec"] == 3.0
    assert state.snapshot(deep=True)["results"] == [{"name": "demo", "status": "completed"}]
    assert state.reset() == empty_progress(current_key="current")


def test_progress_state_can_include_task_metadata(monkeypatch) -> None:
    timeline = iter([100.0, 101.0, 102.0, 103.0, 104.0])
    monkeypatch.setattr("web.progress_state.time.time", lambda: next(timeline))
    state = ProgressState(current_key="current", include_task_metadata=True)

    assert state.start(total=1, task_id="manual-task") is True
    state.set_current("demo")
    state.append_result({"name": "demo"})
    finished = state.finish(deep=True)

    assert finished["task_id"] == "manual-task"
    assert finished["start_time"] == 100.0
    assert finished["updated_at"] == 104.0
    assert finished["finished_at"] == 104.0
    assert finished["task_age_sec"] == 4.0
    assert finished["elapsed_sec"] == 3.0
    assert state.reset()["task_id"] == ""


def test_progress_state_can_cancel_and_detect_stale_task(monkeypatch) -> None:
    timeline = iter([200.0, 201.0, 260.0, 261.0, 262.0])
    monkeypatch.setattr("web.progress_state.time.time", lambda: next(timeline))
    state = ProgressState(current_key="current", include_error=True, include_task_metadata=True)

    assert state.start(total=1, task_id="manual-task") is True
    state.set_current("demo")
    assert state.is_stale(stale_after_sec=30.0) is True

    cancelled = state.cancel(reason="user_cancelled", deep=True)

    assert cancelled["running"] is False
    assert cancelled["cancelled"] is True
    assert cancelled["current"] == ""
    assert cancelled["error"] == "user_cancelled"
    assert cancelled["finished_at"] == 262.0


def test_cancel_progress_helper_preserves_plain_progress_shape(monkeypatch) -> None:
    timeline = iter([10.0, 12.0])
    monkeypatch.setattr("web.progress_state.time.time", lambda: next(timeline))
    progress = start_progress(total=1, current_key="current")

    cancelled = cancel_progress(progress, current_key="current")

    assert cancelled["running"] is False
    assert cancelled["cancelled"] is True
    assert "task_id" not in cancelled
