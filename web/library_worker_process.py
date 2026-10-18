"""Owned subprocess handles for bounded Web strategy execution."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Protocol

from web.backtest_queue import WebBacktestQueue, WebWorkerSettings
from web.library_worker_contract import (
    WorkerCommand,
    WorkerJob,
    WorkerResult,
    WorkerSetup,
    WorkerShutdown,
    encode_message,
    parse_message,
)
from web.task_lease import TaskLease


class LibraryWorkerHandle(Protocol):
    """The queue's public contract, also implemented by deterministic test workers."""

    name: str
    slot: str

    def submit(self, name: str, dates: dict[str, str] | None, window: dict[str, str] | None) -> None: ...

    def poll(self, timeout_sec: float) -> dict[str, Any] | None: ...

    def close(self, *, force: bool = False) -> None: ...


class LibraryWorkerFactory(Protocol):
    def __call__(
        self, *, queue_owner: WebBacktestQueue, lease: TaskLease, settings: WebWorkerSettings, slot: str, work_dir: Path
    ) -> LibraryWorkerHandle: ...


def terminate_worker_tree(process: subprocess.Popen[bytes]) -> None:
    if os.name == "nt":
        if process.poll() is None:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError:
                process.kill()
    else:
        try:
            getattr(os, "killpg")(process.pid, getattr(signal, "SIGKILL"))
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


class LibraryWorkerProcess:
    """One serial resident host, reusable for this task's remaining targets."""

    worker_module = "web.library_worker"

    def __init__(
        self, *, queue_owner: WebBacktestQueue, lease: TaskLease, settings: WebWorkerSettings, slot: str, work_dir: Path
    ):
        self.binding = lease.worker_binding()
        self.slot = slot
        self.work_dir = work_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.log = (work_dir / "worker.log").open("wb")
        self.name = ""
        self.started = 0.0
        self.result_path: Path | None = None
        self.job_number = 0
        self.memory_limit = settings.memory_bytes
        self.job: WorkerJob | None = None
        self._closed = False
        env = os.environ.copy()
        for key in (
            "KERNEL_THREADS",
            "OMP_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "MKL_NUM_THREADS",
            "NUMEXPR_NUM_THREADS",
            "NUMBA_NUM_THREADS",
        ):
            env[key] = str(settings.kernel_threads)
        env["OUTER_WORKERS"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        flags = (
            {
                "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            }
            if os.name == "nt"
            else {"start_new_session": True}
        )
        try:
            from web.library_metadata import LIBRARY_ROOT

            self.process = subprocess.Popen(
                [sys.executable, "-m", self.worker_module],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                stdin=subprocess.PIPE,
                stdout=self.log,
                stderr=self.log,
                **flags,
            )
            self._send(
                WorkerSetup(
                    binding=self.binding,
                    memory_bytes=settings.memory_bytes,
                    kernel_threads=settings.kernel_threads,
                    library_root=LIBRARY_ROOT.resolve(),
                )
            )
        except Exception:
            process = getattr(self, "process", None)
            if process is not None:
                terminate_worker_tree(process)
            self.log.close()
            raise

    def _send(self, message: WorkerCommand) -> None:
        pipe = self.process.stdin
        if pipe is None:
            raise RuntimeError("strategy worker command pipe unavailable")
        pipe.write((encode_message(message) + "\n").encode("utf-8"))
        pipe.flush()

    def submit(self, name: str, dates: dict[str, str] | None, window: dict[str, str] | None) -> None:
        self.name = name
        self.started = time.monotonic()
        self.job_number += 1
        self.result_path = self.work_dir / f"result-{self.job_number}.json"
        self.job = WorkerJob(
            task_id=self.binding.task_id,
            job_id=self.job_number,
            name=name,
            date_overrides=dates,
            preflight_window=window,
            result_path=self.result_path.resolve(),
        )
        self._send(self.job)

    def poll(self, timeout_sec: float) -> dict[str, Any] | None:
        elapsed = time.monotonic() - self.started
        if elapsed > timeout_sec:
            raise TimeoutError(f"strategy worker exceeded {timeout_sec:g}s")
        if self.result_path is not None and self.result_path.is_file():
            result = WorkerResult.from_payload(parse_message(self.result_path.read_text(encoding="utf-8")))
            if self.job is None:
                raise RuntimeError("strategy worker has no active job")
            result.validate_identity(self.job)
            self.result_path.unlink()
            return result.to_run_result()
        code = self.process.poll()
        if code is not None:
            raise RuntimeError(f"strategy worker exited with code {code}")
        try:
            import psutil
        except ImportError as exc:
            raise RuntimeError("strategy worker memory monitoring unavailable") from exc
        try:
            resident = psutil.Process(self.process.pid)
            rss = resident.memory_info().rss
            for child in resident.children(recursive=True):
                try:
                    rss += child.memory_info().rss
                except psutil.NoSuchProcess:
                    continue
            if rss > self.memory_limit:
                raise MemoryError(f"strategy worker exceeded {self.memory_limit // 1024**2} MiB memory reserve")
        except psutil.Error as exc:
            raise RuntimeError("strategy worker memory monitoring failed") from exc
        return None

    def close(self, *, force: bool = False) -> None:
        if self._closed:
            return
        try:
            if not force and self.process.poll() is None:
                try:
                    self._send(WorkerShutdown(task_id=self.binding.task_id))
                    self.process.wait(timeout=3)
                except (OSError, subprocess.TimeoutExpired):
                    force = True
            # A graceful worker exit can still leave a strategy's children in
            # its process group. Reap those before returning its slot.
            terminate_worker_tree(self.process)
            self._closed = True
        finally:
            if self._closed:
                try:
                    if self.process.stdin is not None:
                        self.process.stdin.close()
                except OSError:
                    pass
                self.log.close()
