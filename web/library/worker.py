"""Resident strategy worker protocol; only the parent can start this process."""

from __future__ import annotations

import faulthandler
import gc
import os
import queue
import select
import signal
import subprocess
import sys
import threading
import time
from contextlib import closing

from web.library.worker_contract import (
    WorkerCommand,
    WorkerJob,
    WorkerProtocolError,
    WorkerResult,
    WorkerSetup,
    WorkerShutdown,
    decode_command,
    encode_message,
    parse_message,
)
from web.tasks.lease import TaskLeaseBinding


def _exit_worker(code: int) -> None:
    # Parent EOF must also stop descendants that a trusted strategy started.
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(os.getpid()), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            pass
    elif os.getpgrp() == os.getpid():
        os.killpg(os.getpid(), signal.SIGKILL)
    os._exit(code)


def _read_commands(commands: queue.Queue[WorkerCommand], *, stop_worker=None, on_command=None) -> None:
    stop_worker = stop_worker or _exit_worker
    descriptor = sys.stdin.fileno()
    pending = b""
    if os.name == "nt":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
        peek.argtypes = [
            wintypes.HANDLE,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.LPVOID,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPVOID,
        ]
        peek.restype = wintypes.BOOL
        handle = msvcrt.get_osfhandle(descriptor)
    while True:
        if os.name == "nt":
            available = wintypes.DWORD()
            if not peek(handle, None, 0, None, ctypes.byref(available), None):
                stop_worker(0 if ctypes.get_last_error() in {109, 232} else 1)
            if not available.value:
                time.sleep(0.05)
                continue
            length = min(available.value, 4096)
        else:
            if not select.select([descriptor], [], [], 0.1)[0]:
                continue
            length = 4096
        # Blocking reads in a Windows CRT stdin thread can deadlock NumPy's
        # DLL initialization. Peek first so this read never waits for input.
        try:
            chunk = os.read(descriptor, length)
        except OSError:
            stop_worker(1)
        if not chunk:
            stop_worker(0)
        pending += chunk
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            try:
                command = decode_command(parse_message(line))
                if on_command is not None:
                    on_command(command)
                commands.put(command)
            except (ValueError, TypeError):
                stop_worker(1)


def _watch_lease(binding: TaskLeaseBinding, stop: threading.Event, *, stop_worker=None) -> None:
    from web.tasks.store import SQLiteTaskStore

    stop_worker = stop_worker or _exit_worker
    try:
        store = SQLiteTaskStore(binding.state_db, lease_timeout_sec=binding.lease_timeout_sec)
    except Exception:
        stop_worker(1)
        return
    while not stop.wait(min(1.0, binding.lease_timeout_sec / 4)):
        try:
            active = store.is_active_owner(
                state_key=binding.state_key, owner_token=binding.owner_token, task_id=binding.task_id
            )
        except Exception:
            # An unreadable owner cannot authorize continued computation.
            stop_worker(1)
            return
        if not active:
            print("Web strategy worker stopped: task lease inactive", flush=True)
            stop_worker(1)
            return


def _serve(setup: WorkerSetup, commands: queue.Queue[WorkerCommand]) -> None:
    print(f"Web strategy worker initializing pid={os.getpid()}", flush=True)
    faulthandler.dump_traceback_later(30)
    from app.runtime_host import RuntimeHost
    from config import get_config
    from web.domains.codex.execution.isolation_lifecycle import library_sandbox_job
    from web.library import cache_publication as library_cache_publication
    from web.library import metadata as library_metadata
    from web.library import runtime as library_runtime
    from web.operations.stock_basic import batch_stock_basic_scope
    from web.tasks.lease import task_lease_scope
    from web.tasks.progress import SharedProgressState, TaskOwnershipError

    library_root = setup.library_root.resolve()
    for module in (library_metadata, library_runtime, library_cache_publication):
        module.LIBRARY_ROOT = library_root

    lease = SharedProgressState.attach_worker(setup.binding)
    base_cfg = get_config(reload=True)
    faulthandler.cancel_dump_traceback_later()
    print(f"Web strategy worker ready pid={os.getpid()}", flush=True)
    last_job_id = 0
    with closing(RuntimeHost(memory_budget_bytes=setup.memory_bytes, cpu_tokens=setup.kernel_threads)) as host:
        with batch_stock_basic_scope() as stock_cache:
            while True:
                job = commands.get()
                if isinstance(job, WorkerShutdown) and job.task_id == lease.task_id:
                    return
                if not isinstance(job, WorkerJob) or job.task_id != lease.task_id or job.job_id <= last_job_id:
                    raise WorkerProtocolError("unexpected or replayed worker job")
                last_job_id = job.job_id
                print(f"Web strategy worker running name={job.name}", flush=True)
                try:
                    lease.checkpoint()
                    with task_lease_scope(lease), library_sandbox_job(setup.worker_id, job.job_id):
                        result = library_runtime.run_library_strategy(
                            job.name,
                            date_overrides=job.date_overrides,
                            preflight_window=job.preflight_window,
                            base_cfg=base_cfg,
                            runtime_host=host,
                        )
                    # Session/context graphs can contain cycles. Release their
                    # arrays before reusing the resident worker for another job.
                    gc.collect()
                    result["worker"] = {
                        "pid": os.getpid(),
                        "kernel_threads": setup.kernel_threads,
                        "stock_basic_cache": stock_cache.stats().to_dict(),
                        "runtime_cache": host.execution_cache.stats(),
                    }
                except TaskOwnershipError:
                    return
                except Exception as exc:
                    result = {
                        "name": job.name,
                        "status": "failed",
                        "error": str(exc),
                        "duration_sec": 0.0,
                        "publication_required": True,
                    }
                    # Failed sessions need the same one-time reclamation as
                    # successful jobs before this resident worker is reused.
                    gc.collect()
                message = WorkerResult.from_run_result(job, result)
                path = job.result_path
                temporary = path.with_suffix(".tmp")
                temporary.write_text(encode_message(message), encoding="utf-8")
                temporary.replace(path)


def _reap_children() -> None:
    """Release inherited log handles before a graceful worker exit."""
    import psutil

    children = psutil.Process().children(recursive=True)
    for child in reversed(children):
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(children, timeout=5)
    if any(child.is_running() and child.status() != psutil.STATUS_ZOMBIE for child in alive):
        raise RuntimeError("Web strategy worker descendants could not be reaped")


def main() -> None:
    from web.domains.codex.execution.isolation_lifecycle import cleanup_library_sandboxes, library_sandbox_names

    commands: queue.Queue[WorkerCommand] = queue.Queue(maxsize=2)
    ownership = {"binding": None, "worker_id": None, "job_id": 0}

    def register(command):
        if isinstance(command, WorkerSetup):
            ownership["binding"] = command.binding
            ownership["worker_id"] = command.worker_id
        elif isinstance(command, WorkerJob):
            ownership["job_id"] = command.job_id

    def stop_worker(code):
        try:
            if ownership["binding"] is not None and ownership["job_id"]:
                binding = ownership["binding"]
                from web.tasks.store import SQLiteTaskStore

                store = SQLiteTaskStore(binding.state_db, lease_timeout_sec=binding.lease_timeout_sec)
                store.fail_worker_connection(
                    state_key=binding.state_key, task_id=binding.task_id, owner_token=binding.owner_token
                )
                cleanup_library_sandboxes(
                    binding, library_sandbox_names(binding, ownership["worker_id"], ownership["job_id"])
                )
        finally:
            _exit_worker(code)

    threading.Thread(
        target=_read_commands,
        args=(commands,),
        kwargs={"stop_worker": stop_worker, "on_command": register},
        daemon=True,
    ).start()
    setup = commands.get()
    if not isinstance(setup, WorkerSetup):
        raise WorkerProtocolError("worker setup must be the first message")
    stop = threading.Event()
    threading.Thread(
        target=_watch_lease, args=(setup.binding, stop), kwargs={"stop_worker": stop_worker}, daemon=True
    ).start()
    try:
        _serve(setup, commands)
    finally:
        stop.set()
        # Once the parent exits Windows cannot kill its former tree by PID.
        # Reap children while ownership can still be established here.
        _reap_children()


if __name__ == "__main__":
    main()
