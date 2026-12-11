"""Owned subprocess handles for bounded Web strategy execution."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from web.domains.codex.execution.process_environment import backtest_process_environment
from web.library.worker_contract import (
    WorkerCommand,
    WorkerJob,
    WorkerResult,
    WorkerSetup,
    WorkerShutdown,
    encode_message,
    parse_message,
)
from web.tasks.backtest_queue import WebBacktestQueue, WebWorkerSettings, available_memory_bytes
from web.tasks.lease import TaskLease
from web.tasks.worker_memory import available_commit_bytes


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

    worker_module = "web.library.worker"

    def __init__(
        self, *, queue_owner: WebBacktestQueue, lease: TaskLease, settings: WebWorkerSettings, slot: str, work_dir: Path
    ):
        self.binding = lease.worker_binding()
        self.worker_id = uuid4().hex
        self.slot = slot
        self.work_dir = work_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.log = (work_dir / "worker.log").open("wb")
        self.name = ""
        self.started = 0.0
        self.result_path: Path | None = None
        self.job_number = 0
        self.memory_limit = settings.memory_bytes
        self.peak_rss = 0
        self.peak_private = 0
        self.memory_pressure_since: float | None = None
        self.minimum_physical_bytes = min(settings.parent_reserve_bytes // 4, 256 * 1024**2)
        self.minimum_commit_bytes = settings.parent_reserve_bytes
        self.job: WorkerJob | None = None
        self._closed = False
        env = backtest_process_environment()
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
            from web.library.metadata import LIBRARY_ROOT

            self.process = subprocess.Popen(
                [sys.executable, "-m", self.worker_module],
                cwd=Path(__file__).resolve().parents[2],
                env=self._worker_environment(env),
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
                    worker_id=self.worker_id,
                )
            )
        except Exception:
            process = getattr(self, "process", None)
            if process is not None:
                terminate_worker_tree(process)
            self.log.close()
            raise

    def _worker_environment(self, environment: dict[str, str]) -> dict[str, str]:
        return environment

    def _send(self, message: WorkerCommand) -> None:
        pipe = self.process.stdin
        if pipe is None:
            raise RuntimeError("strategy worker command pipe unavailable")
        pipe.write((encode_message(message) + "\n").encode("utf-8"))
        pipe.flush()

    def submit(self, name: str, dates: dict[str, str] | None, window: dict[str, str] | None) -> None:
        self.name = name
        self.started = time.monotonic()
        self.peak_rss = 0
        self.peak_private = 0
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
            payload = result.to_run_result()
            if getattr(self, "process", None) is not None and self.process.poll() is None:
                payload.setdefault("worker", {})["memory"] = self._check_memory()
            return payload
        code = self.process.poll()
        if code is not None:
            raise RuntimeError(f"strategy worker exited with code {code}")
        self._check_memory()
        return None

    def _check_memory(self) -> dict[str, int]:
        try:
            import psutil
        except ImportError as exc:
            raise RuntimeError("strategy worker memory monitoring unavailable") from exc
        try:
            resident = psutil.Process(self.process.pid)
            info = resident.memory_info()
            rss = info.rss
            private = getattr(info, "private", 0)
            process_peak_rss = getattr(info, "peak_wset", rss)
            process_peak_private = getattr(info, "peak_pagefile", private)
            for child in resident.children(recursive=True):
                try:
                    info = child.memory_info()
                    rss += info.rss
                    private += getattr(info, "private", 0)
                    process_peak_rss += getattr(info, "peak_wset", info.rss)
                    process_peak_private += getattr(info, "peak_pagefile", getattr(info, "private", 0))
                except psutil.NoSuchProcess:
                    continue
            self.peak_rss = max(getattr(self, "peak_rss", 0), rss)
            self.peak_private = max(getattr(self, "peak_private", 0), private)
            # Private commit includes paged-out allocations on Windows. Paging
            # must not let a process escape its allocation budget.
            if max(rss, private, process_peak_rss, process_peak_private) > self.memory_limit:
                raise MemoryError(
                    f"strategy worker exceeded {self.memory_limit // 1024**2} MiB memory reserve; "
                    f"rss={rss} private_commit={private} "
                    f"process_peak_rss={process_peak_rss} process_peak_private_commit={process_peak_private}"
                )
            if getattr(self, "minimum_physical_bytes", 0):
                self._check_system_pressure()
            return {
                "limit_bytes": self.memory_limit,
                "rss_bytes": rss,
                "private_commit_bytes": private,
                "sampled_peak_rss_bytes": self.peak_rss,
                "sampled_peak_private_commit_bytes": self.peak_private,
                "process_peak_rss_bytes": process_peak_rss,
                "process_peak_private_commit_bytes": process_peak_private,
            }
        except psutil.Error as exc:
            raise RuntimeError("strategy worker memory monitoring failed") from exc

    def _check_system_pressure(self) -> None:
        physical = available_memory_bytes()
        commit = available_commit_bytes()
        pressure = physical is None or physical < self.minimum_physical_bytes
        pressure = pressure or (commit is not None and commit < self.minimum_commit_bytes)
        if not pressure:
            self.memory_pressure_since = None
        elif self.memory_pressure_since is None:
            self.memory_pressure_since = time.monotonic()
        elif time.monotonic() - self.memory_pressure_since > 5.0:
            raise MemoryError(
                "strategy worker stopped after sustained system memory pressure: "
                f"available_physical={physical} available_commit={commit}"
            )

    def close(self, *, force: bool = False) -> None:
        if self._closed:
            return
        stopped = False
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
            stopped = True
            if self.job_number:
                from web.domains.codex.execution.isolation_lifecycle import (
                    cleanup_library_sandboxes,
                    library_sandbox_names,
                )

                cleanup_library_sandboxes(
                    self.binding, library_sandbox_names(self.binding, self.worker_id, self.job_number)
                )
            self._closed = True
        finally:
            if stopped:
                try:
                    if self.process.stdin is not None:
                        self.process.stdin.close()
                except OSError:
                    pass
                self.log.close()
