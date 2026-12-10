from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from web.domains.codex.execution import worker_process as codex_worker_process
from web.domains.codex.execution import worker_standby as codex_worker_standby
from web.domains.codex.execution.worker_input import BACKTEST_STANDBY_READY


def _wait_until_ready(pool):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        with pool._lock:
            if pool._idle is not None:
                return
        time.sleep(0.025)
    raise AssertionError("the standby child did not become ready")


def test_standby_backtest_worker_dispatches_once_and_keeps_log(tmp_path: Path, monkeypatch) -> None:
    pool = codex_worker_standby.StandbyWorkerPool()
    children = []
    code = (
        "import json,sys\n"
        "print('warm output', flush=True)\n"
        f"print({BACKTEST_STANDBY_READY.decode('ascii')!r}, flush=True)\n"
        "print('handled ' + json.loads(sys.stdin.readline())['task'], flush=True)\n"
    )

    def spawn(env):
        process = subprocess.Popen(
            [sys.executable, "-u", "-c", code],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=os.name != "nt",
        )
        children.append(process)
        return process

    monkeypatch.setenv("WEB_CODEX_BACKTEST_STANDBY", "1")
    monkeypatch.setattr(codex_worker_process, "_standby_workers", pool)
    monkeypatch.setattr(codex_worker_standby, "_spawn_worker", spawn)
    monkeypatch.setattr(codex_worker_standby, "available_memory_bytes", lambda: 2 * 1024**3)
    settings = SimpleNamespace(
        execution_plan=SimpleNamespace(isolated=True), parent_reserve_bytes=1, memory_bytes=512 * 1024**2
    )
    try:
        environment = codex_worker_process._backtest_environment()
        pool.prime(environment, parent_reserve_bytes=1)
        pool.prime(environment, parent_reserve_bytes=1)
        _wait_until_ready(pool)
        assert len(children) == 1
        log = tmp_path / "first.log"
        with codex_worker_process._backtest_process(log, {"task": "first"}, settings) as (process, source):
            assert process is children[0] and source == "standby"
            assert process.wait(timeout=8) == 0
        assert log.read_text(encoding="utf-8").splitlines() == ["warm output", "handled first"]

        _wait_until_ready(pool)
        log = tmp_path / "second.log"
        with codex_worker_process._backtest_process(log, {"task": "second"}, settings) as (process, source):
            assert process is children[1] and source == "standby"
            assert process.wait(timeout=8) == 0
        assert log.read_text(encoding="utf-8").splitlines() == ["warm output", "handled second"]
    finally:
        pool.close()


def test_standby_pool_does_not_start_without_memory_headroom(monkeypatch) -> None:
    pool = codex_worker_standby.StandbyWorkerPool()
    monkeypatch.setattr(codex_worker_standby, "available_memory_bytes", lambda: 64 * 1024**2)
    pool.prime({}, parent_reserve_bytes=1)
    assert not pool._warming
    assert pool.take({}, memory_bytes=512 * 1024**2) is None
    pool.close()
