from __future__ import annotations

import base64
import io
import json
import pickle
import queue
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from strategy_lab.cli import fixture, scaffold
from strategy_lab.executor import Worker, run_batch
from strategy_lab.generation import generate
from strategy_lab.identity import digest, file_sha256, write_json


class SuccessfulWorker:
    def __init__(self, slot, setup, output):
        self.slot, self.task, self.ready, self.jobs = slot, None, False, 0
        self.started = self.created = time.monotonic()
        self.messages = queue.Queue()
        self.runtime_id = digest(setup["runtime_snapshot"]["identity"])
        self.messages.put({"type": "ready", "runtime_identity": self.runtime_id})
        self.process = SimpleNamespace(pid=1, poll=lambda: None)

    def submit(self, task):
        self.task = task
        self.started = time.monotonic()
        self.messages.put(
            {
                "type": "result",
                "runtime_identity": self.runtime_id,
                "task_id": task["task_id"],
                "result": {"candidate_id": task["candidate_id"], "status": "completed"},
            }
        )

    def close(self):
        pass


def test_exact_task_limit_completes_and_partial_limit_resumes(tmp_path, monkeypatch):
    from strategy_lab import executor

    source = tmp_path / "source.py"
    scaffold("panel", source)
    batch = tmp_path / "batch"
    generate(source, batch, count=4)
    profile = Path(fixture(tmp_path / "fixture")["profile"])
    profile_payload = json.loads(profile.read_text(encoding="utf-8"))
    profile_payload["config_overrides"].pop("performance.kernel_threads")
    write_json(profile, profile_payload)
    monkeypatch.setattr(executor, "Worker", SuccessfulWorker)
    monkeypatch.setattr(executor, "private_bytes", lambda _pid: 0)
    monkeypatch.setattr(executor.psutil, "virtual_memory", lambda: SimpleNamespace(available=16 * 1024**3))
    first = run_batch(batch, profile, tmp_path / "run", max_tasks=2)
    assert first["status"] == "paused_limit" and first["counts"]["done"] == 2
    second = run_batch(batch, profile, tmp_path / "run", workers=2, resume=True, max_tasks=1)
    assert second["status"] == "paused_limit" and second["counts"]["done"] == 3
    third = run_batch(batch, profile, tmp_path / "run", workers=1, resume=True, max_tasks=1)
    assert third["status"] == "completed" and third["counts"]["done"] == 4
    profile_payload["config_overrides"]["performance.kernel_threads"] = 2
    write_json(profile, profile_payload)
    with pytest.raises(ValueError, match="run identity changed"):
        run_batch(batch, profile, tmp_path / "run", workers=2, resume=True)
    inner = run_batch(batch, profile, tmp_path / "inner", workers=3, max_tasks=1)
    assert inner["resource_policy"]["kernel_threads"] == 2
    assert inner["resource_policy"]["worker_limit"] == 1


def test_cold_worker_memory_rejections_stop_and_preserve_unclaimed_tasks(tmp_path, monkeypatch):
    from strategy_lab import executor

    start_count = []

    class ColdWorker(SuccessfulWorker):
        def __init__(self, slot, setup, output):
            super().__init__(slot, setup, output)
            start_count.append(slot)

        def submit(self, task):
            pytest.fail("memory-rejected worker must not claim a task")

    source = tmp_path / "source.py"
    scaffold("panel", source)
    batch = tmp_path / "batch"
    generate(source, batch, count=2)
    profile = Path(fixture(tmp_path / "fixture")["profile"])
    run = tmp_path / "run"
    # A ready handshake inside the polling interval must still be checked before claim.
    monkeypatch.setattr(executor, "time", SimpleNamespace(monotonic=lambda: 1.0, sleep=lambda _: None))
    monkeypatch.setattr(executor, "Worker", ColdWorker)
    monkeypatch.setattr(executor, "available_memory", lambda *args: 8 * 1024**3)
    monkeypatch.setattr(executor, "private_bytes", lambda pid: 600 * 1024**2)
    first = run_batch(batch, profile, run, worker_memory_mb=512)
    assert first["status"] == "blocked_memory"
    assert len(start_count) == first["startup_memory_rejections"] == executor.STARTUP_MEMORY_REJECTION_LIMIT
    assert first["counts"] == {"done": 0, "failed": 0, "pending": 2, "running": 0}
    with closing(sqlite3.connect(run / "run.sqlite")) as db:
        assert db.execute("SELECT SUM(attempts) FROM tasks").fetchone()[0] == 0
    monkeypatch.setattr(executor, "Worker", SuccessfulWorker)
    monkeypatch.setattr(executor, "time", time)
    resumed = run_batch(batch, profile, run, worker_memory_mb=768, resume=True)
    assert resumed["status"] == "completed" and resumed["counts"]["done"] == 2


def test_memory_admission_preserves_every_pending_task(tmp_path, monkeypatch):
    from strategy_lab import executor

    source = tmp_path / "source.py"
    scaffold("panel", source)
    batch = tmp_path / "batch"
    generate(source, batch, count=4)
    profile = Path(fixture(tmp_path / "fixture")["profile"])
    monkeypatch.setattr(executor.psutil, "virtual_memory", lambda: SimpleNamespace(available=0))
    result = run_batch(batch, profile, tmp_path / "run", worker_memory_mb=512, feature_cache_mb=32)
    assert result["status"] == "blocked_memory"
    assert result["counts"] == {"pending": 4, "running": 0, "done": 0, "failed": 0}
    with sqlite3.connect(tmp_path / "run" / "run.sqlite") as connection:
        assert connection.execute("SELECT SUM(attempts) FROM tasks").fetchone()[0] == 0


@pytest.mark.parametrize(("memory_budget_mb", "worker_limit"), [(4096, 0), (8192, 1)])
def test_whole_job_budget_does_not_treat_nine_cores_as_nine_worker_budgets(
    tmp_path, monkeypatch, memory_budget_mb, worker_limit
):
    from strategy_lab import executor

    source = tmp_path / "source.py"
    scaffold("panel", source)
    batch = tmp_path / "batch"
    generate(source, batch, count=4)
    profile = Path(fixture(tmp_path / "fixture")["profile"])
    monkeypatch.setattr(executor.psutil, "virtual_memory", lambda: SimpleNamespace(available=64 * 1024**3))
    monkeypatch.setattr(executor, "available_memory", lambda _pool, _budget: 0)
    result = run_batch(batch, profile, tmp_path / "run", workers=9, memory_budget_mb=memory_budget_mb)
    assert result["status"] == "blocked_memory"
    assert result["resource_policy"]["requested_workers"] == 9
    assert result["resource_policy"]["worker_limit"] == worker_limit
    assert result["counts"] == {"pending": 4, "running": 0, "done": 0, "failed": 0}
    with sqlite3.connect(tmp_path / "run" / "run.sqlite") as connection:
        assert connection.execute("SELECT SUM(attempts) FROM tasks").fetchone()[0] == 0


def test_whole_job_rss_accounting_bounds_shared_pages_conservatively(monkeypatch):
    from strategy_lab import executor

    class Process:
        def __init__(self, pid):
            self.pid = pid

        def children(self, recursive=True):
            return [Process(200)]

        def memory_info(self):
            return SimpleNamespace(rss=100 * 1024**2)

    monkeypatch.setattr(executor.psutil, "virtual_memory", lambda: SimpleNamespace(available=64 * 1024**3))
    monkeypatch.setattr(executor.psutil, "Process", Process)
    monkeypatch.setattr(executor.os, "getpid", lambda: 300)
    pool = [SimpleNamespace(process=SimpleNamespace(pid=100)), SimpleNamespace(process=SimpleNamespace(pid=200))]
    assert executor.available_memory(pool, 1024) == (1024 - 300) * 1024**2
    assert executor.available_memory(pool, None) == 64 * 1024**3


def test_worker_close_reaps_only_its_owned_protocol_process(tmp_path, monkeypatch):
    from strategy_lab import executor

    original = executor.subprocess.Popen
    # A tiny protocol fixture; it does not import or benchmark the financial engine.
    script = (
        "import json,sys,time;"
        "json.loads(sys.stdin.readline());"
        "print(json.dumps({'type':'ready'}),flush=True);"
        "json.loads(sys.stdin.readline());"
        "time.sleep(60)"
    )

    def spawn(_command, **kwargs):
        return original([sys.executable, "-u", "-c", script], **kwargs)

    monkeypatch.setattr(executor.subprocess, "Popen", spawn)
    worker = Worker(0, {}, tmp_path)
    try:
        deadline = time.monotonic() + 10
        while worker.messages.empty() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert worker.messages.get_nowait()["type"] == "ready"
        worker.ready = True
        worker.submit({"task_id": "task", "candidate_id": "candidate"})
    finally:
        worker.close()
    worker.close()  # Cleanup is idempotent after timeout/failure.
    assert worker.process.poll() is not None


def test_worker_rejects_a_different_frozen_input_before_executing(tmp_path, monkeypatch, capsys):
    from strategy_lab import engine, worker
    from strategy_lab.runtime_guard import RuntimeGuard

    source = tmp_path / "source.py"
    scaffold("panel", source)
    called = []

    class FakeSession:
        inputs_identity = {"version": "changed"}

        def __init__(self, *args, **kwargs):
            pass

        def execute(self, _task):
            called.append(True)
            raise AssertionError("changed data was executed")

        def close(self):
            pass

    setup = {
        "parent_pid": 1,
        "parent_created": 1,
        "config": base64.b64encode(pickle.dumps(None)).decode(),
        "data_environment": {},
        "source": str(source),
        "source_sha256": file_sha256(source),
        "output": str(tmp_path),
        "feature_cache_bytes": 0,
        "raw_cache_bytes": 1,
        "use_raw_cache": False,
        "input_identity": {"version": "original"},
        "runtime_snapshot": {},
    }
    monkeypatch.setattr(engine, "EngineSession", FakeSession)
    monkeypatch.setattr(
        RuntimeGuard,
        "verify_worker",
        classmethod(lambda cls, snapshot: SimpleNamespace(snapshot={"identity": {"fixture": 1}}, check=lambda: None)),
    )
    monkeypatch.setattr(worker, "_watch_parent", lambda *_: None)
    monkeypatch.setattr(worker, "_reap_children", lambda: None)
    monkeypatch.setattr(worker.sys, "stdin", SimpleNamespace(buffer=io.BytesIO((json.dumps(setup) + "\n").encode())))
    assert worker.main() == 2
    message = json.loads(capsys.readouterr().out)
    assert message["type"] == "fatal" and "input identity" in message["error"]
    assert not called
