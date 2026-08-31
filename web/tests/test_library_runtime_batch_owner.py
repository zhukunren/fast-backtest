from __future__ import annotations

from contextlib import contextmanager
from typing import Any

import pytest

from web import library_runtime_batch


pytestmark = pytest.mark.unit


class _FakeLease:
    def __init__(self) -> None:
        self.current: str | None = None
        self.results: list[dict[str, Any]] = []
        self.checkpoints = 0
        self.reset_called = False

    def checkpoint(self) -> None:
        self.checkpoints += 1

    def set_current(self, current: str) -> None:
        self.current = current

    def append_result(self, result: dict[str, Any], *, deep: bool = False) -> None:
        self.results.append(dict(result))

    def finish(self, *, deep: bool = False) -> dict[str, Any]:
        return {
            "completed": len(self.results),
            "elapsed_sec": 0.25,
            "results": list(self.results),
        }

    def reset(self, *, deep: bool = False) -> dict[str, Any]:
        self.reset_called = True
        return {}


class _FakeProgressState:
    def __init__(self) -> None:
        self.lease = _FakeLease()
        self.total: int | None = None

    def start_task(self, *, total: int) -> _FakeLease:
        self.total = total
        return self.lease


class _ImmediateThread:
    def __init__(self, *, target, **kwargs: Any) -> None:
        self._target = target

    def start(self) -> None:
        self._target()


def _scope_without_cache():
    @contextmanager
    def scope():
        yield None

    return scope


def test_batch_owner_filters_names_and_passes_preflight_window(monkeypatch) -> None:
    progress = _FakeProgressState()
    preflight_calls: list[tuple[list[str], object]] = []
    run_calls: list[tuple[str, object, object]] = []
    logs: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def preflight(names, *, date_overrides=None):
        preflight_calls.append((list(names), date_overrides))
        return {"beta": {"start_time": "20240101", "end_time": "20240131"}}

    def run_single(name, *, date_overrides=None, preflight_window=None):
        run_calls.append((name, date_overrides, preflight_window))
        return {"name": name, "status": "completed", "duration_sec": 0.0}

    monkeypatch.setattr(library_runtime_batch.threading, "Thread", _ImmediateThread)

    started = library_runtime_batch.start_library_backtest_batch(
        ["beta", "missing", "alpha"],
        date_overrides={"beta": {"start_time": "20240101"}},
        list_library_fn=lambda: [{"name": "alpha"}, {"name": "beta"}],
        preflight_fn=preflight,
        progress_state=progress,
        batch_stock_basic_scope_fn=_scope_without_cache(),
        run_single_fn=run_single,
        publish_failure_fn=lambda *args, **kwargs: "unused",
        log_event_fn=lambda *args, **kwargs: logs.append((args, kwargs)),
    )

    assert started is True
    assert progress.total == 2
    assert preflight_calls == [
        (["beta", "alpha"], {"beta": {"start_time": "20240101"}})
    ]
    assert run_calls == [
        (
            "beta",
            {"start_time": "20240101"},
            {"start_time": "20240101", "end_time": "20240131"},
        ),
        ("alpha", None, None),
    ]
    assert [item["name"] for item in progress.lease.results] == ["beta", "alpha"]
    assert progress.lease.current == "alpha"
    assert progress.lease.checkpoints == 4
    assert logs[0][0][:3] == ("INFO", "backtest_batch", "Library backtest batch started")
    assert logs[-1][0][:3] == ("INFO", "backtest_batch", "Library backtest batch finished")


def test_batch_owner_publishes_setup_failures_for_remaining_names(monkeypatch) -> None:
    progress = _FakeProgressState()
    published: list[tuple[str, str, object]] = []

    @contextmanager
    def failing_scope():
        raise RuntimeError("scope unavailable")
        yield None

    def publish_failure(name, *, error, date_overrides=None, preflight_window=None):
        published.append((name, error, preflight_window))
        return error

    monkeypatch.setattr(library_runtime_batch.threading, "Thread", _ImmediateThread)

    started = library_runtime_batch.start_library_backtest_batch(
        ["alpha", "beta"],
        list_library_fn=lambda: [{"name": "alpha"}, {"name": "beta"}],
        preflight_fn=lambda names, **kwargs: {name: {"start_time": "20240101", "end_time": "20240131"} for name in names},
        progress_state=progress,
        batch_stock_basic_scope_fn=failing_scope,
        run_single_fn=lambda *args, **kwargs: pytest.fail("worker must not run"),
        publish_failure_fn=publish_failure,
        log_event_fn=lambda *args, **kwargs: None,
    )

    assert started is True
    assert published == [
        ("alpha", "scope unavailable", {"start_time": "20240101", "end_time": "20240131"}),
        ("beta", "scope unavailable", {"start_time": "20240101", "end_time": "20240131"}),
    ]
    assert progress.lease.results == [
        {"name": "alpha", "status": "failed", "error": "scope unavailable", "duration_sec": 0.0},
        {"name": "beta", "status": "failed", "error": "scope unavailable", "duration_sec": 0.0},
    ]
