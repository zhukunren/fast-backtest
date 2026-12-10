"""One process-private standby worker for admitted Codex Web backtests."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from typing import BinaryIO

from web.domains.codex.execution.process_resources import ROOT, worker_tree_rss
from web.domains.codex.execution.worker_input import BACKTEST_STANDBY_READY
from web.library.worker_process import terminate_worker_tree
from web.tasks.worker_memory import available_commit_bytes, available_memory_bytes

_STARTUP_LIMIT = 256 * 1024**2
_STARTUP_TIMEOUT = 20.0
_LOG_CHUNK = 64 * 1024


def _has_memory_headroom(required: int) -> bool:
    available = available_memory_bytes()
    commit = available_commit_bytes()
    return available is not None and available >= required and (commit is None or commit >= required)


def _spawn_worker(environment: dict[str, str]) -> subprocess.Popen[bytes]:
    windows = sys.platform == "win32"
    return subprocess.Popen(
        [sys.executable, "-X", "utf8", "-m", "web.domains.codex.execution.backtest_worker", "--standby"],
        cwd=ROOT,
        env=environment,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=False,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW if windows else 0,
        start_new_session=not windows,
    )


class StandbyWorker:
    def __init__(self, process: subprocess.Popen[bytes], environment: dict[str, str]):
        self.process = process
        self.environment = environment
        self.ready = threading.Event()
        self._lock = threading.Lock()
        self._closing = False
        self._initial_output = bytearray()
        self._log: BinaryIO | None = None
        self._reader = threading.Thread(target=self._forward_output, name="codex-standby-output", daemon=True)
        self._reader.start()

    def _forward_output(self) -> None:
        stream = self.process.stdout
        if stream is None:
            return
        with stream:
            while chunk := stream.readline(_LOG_CHUNK):
                if not self.ready.is_set() and chunk.rstrip(b"\r\n") == BACKTEST_STANDBY_READY:
                    self.ready.set()
                    continue
                with self._lock:
                    if self._log is None:
                        space = _LOG_CHUNK - len(self._initial_output)
                        self._initial_output.extend(chunk[:space])
                    else:
                        try:
                            self._log.write(chunk)
                            self._log.flush()
                        except OSError:
                            # Keep draining the pipe if the disk log fails.
                            self._log = None

    def forward_to(self, log: BinaryIO) -> None:
        with self._lock:
            log.write(self._initial_output)
            log.flush()
            self._initial_output.clear()
            self._log = log

    def close(self) -> None:
        with self._lock:
            if self._closing:
                return
            self._closing = True
        try:
            terminate_worker_tree(self.process)
        finally:
            try:
                if self.process.stdin is not None:
                    self.process.stdin.close()
            except OSError:
                pass
            self._reader.join(timeout=2)
            with self._lock:
                self._log = None


class StandbyWorkerPool:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: StandbyWorker | None = None
        self._idle: StandbyWorker | None = None
        self._warming = False
        self._closed = False

    def prime(self, environment: dict[str, str], *, parent_reserve_bytes: int) -> None:
        if not _has_memory_headroom(parent_reserve_bytes + _STARTUP_LIMIT):
            return
        with self._lock:
            if self._closed or self._warming or self._idle is not None:
                return
            self._warming = True
            threading.Thread(
                target=self._launch, args=(environment, parent_reserve_bytes), name="codex-standby-startup", daemon=True
            ).start()

    def _launch(self, environment: dict[str, str], parent_reserve_bytes: int) -> None:
        worker = None
        try:
            process = _spawn_worker(environment)
            worker = StandbyWorker(process, environment)
            with self._lock:
                if self._closed:
                    return
                self._pending = worker
            deadline = time.monotonic() + _STARTUP_TIMEOUT
            while process.poll() is None and time.monotonic() < deadline:
                rss = worker_tree_rss(process)
                if rss is None or rss > _STARTUP_LIMIT:
                    return
                if worker.ready.wait(0.05):
                    rss = worker_tree_rss(process)
                    room = _has_memory_headroom(parent_reserve_bytes)
                    with self._lock:
                        if (
                            not self._closed
                            and room
                            and rss is not None
                            and rss <= _STARTUP_LIMIT
                            and process.poll() is None
                        ):
                            self._idle, worker = worker, None
                            self._pending = None
                    return
        except (OSError, RuntimeError):
            return
        finally:
            with self._lock:
                self._pending = None
                self._warming = False
            if worker is not None:
                worker.close()

    def take(self, environment: dict[str, str], *, memory_bytes: int) -> StandbyWorker | None:
        with self._lock:
            worker, self._idle = self._idle, None
        if worker is None:
            return None
        try:
            rss = worker_tree_rss(worker.process)
        except RuntimeError:
            rss = None
        if (
            worker.environment == environment
            and rss is not None
            and rss <= memory_bytes
            and worker.process.poll() is None
        ):
            return worker
        worker.close()
        return None

    def close(self) -> None:
        with self._lock:
            self._closed = True
            workers = (self._idle, self._pending)
            self._idle = None
            self._pending = None
        for worker in workers:
            if worker is not None:
                worker.close()
