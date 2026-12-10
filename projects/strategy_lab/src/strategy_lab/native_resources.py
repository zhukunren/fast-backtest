"""Admission and process-tree memory supervision for trusted native compiler jobs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import psutil

from .identity import write_json

MIB = 1024**2


def available_commit():
    if os.name != "nt":
        return None
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_uint32),
            ("load", ctypes.c_uint32),
            *(
                (name, ctypes.c_uint64)
                for name in (
                    "total_physical",
                    "available_physical",
                    "commit_limit",
                    "available_commit",
                    "total_virtual",
                    "available_virtual",
                    "available_extended",
                )
            ),
        ]

    status = Status()
    status.length = ctypes.sizeof(status)
    query = ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx
    query.argtypes = [ctypes.POINTER(Status)]
    query.restype = ctypes.c_int
    return int(status.available_commit) if query(ctypes.byref(status)) else None


def tree_rss(pid):
    try:
        parent = psutil.Process(pid)
        processes = [parent, *parent.children(recursive=True)]
    except psutil.NoSuchProcess:
        return 0
    total = 0
    for process in processes:
        try:
            total += process.memory_info().rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return total


def memory_snapshot(root_pid):
    return {
        "job_rss_bytes": tree_rss(root_pid),
        "host_available_bytes": psutil.virtual_memory().available,
        "host_commit_available_bytes": available_commit(),
    }


def violation(snapshot, budget_mb, reserve_mb):
    if snapshot["job_rss_bytes"] > budget_mb * MIB:
        return "native process-tree RSS exceeded the job memory budget"
    if snapshot["host_available_bytes"] < reserve_mb * MIB:
        return "native compilation stopped for host physical-memory headroom"
    commit = snapshot["host_commit_available_bytes"]
    if commit is not None and commit < reserve_mb * MIB:
        return "native compilation stopped for host commit headroom"
    return None


class NativeMemoryLimit(MemoryError):
    pass


class NativeMemoryBudget:
    def __init__(self, budget_mb=8192, reserve_mb=512):
        if type(budget_mb) is not int or budget_mb < 64 or type(reserve_mb) is not int or reserve_mb < 128:
            raise ValueError("native memory budget >=64 MiB and host reserve >=128 MiB are required")
        self.budget_mb, self.reserve_mb = budget_mb, reserve_mb
        self.last_check = 0.0

    def check(self, force=False):
        now = time.monotonic()
        if not force and now - self.last_check < 0.2:
            return
        self.last_check = now
        snapshot = memory_snapshot(os.getpid())
        reason = violation(snapshot, self.budget_mb, self.reserve_mb)
        if reason:
            raise NativeMemoryLimit(reason)


def checkpoint_counts(output):
    import sqlite3

    path = Path(output) / "candidates.sqlite"
    if not path.is_file():
        return {}, False
    try:
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2) as db:
            row = db.execute("SELECT value FROM metadata WHERE key='generation'").fetchone()
            state = json.loads(row[0]) if row else {}
            return state, bool(state.get("fingerprint"))
    except sqlite3.Error:
        return {}, False


def stop_owned_tree(process):
    # Only operate on the subprocess handle created by this controller.
    try:
        children = psutil.Process(process.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        children = []
    for child in reversed(children):
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    if process.poll() is None:
        process.kill()
    process.wait(timeout=10)
    psutil.wait_procs(children, timeout=5)


def supervise_native(
    operation,
    *,
    source=None,
    output,
    count=None,
    seed=0,
    resume=False,
    max_proposals=None,
    workers=1,
    memory_budget_mb=8192,
    min_free_memory_mb=512,
    variants_per_assembly=1,
):
    from core.runtime.output_lock import output_run_lock

    NativeMemoryBudget(memory_budget_mb, min_free_memory_mb)
    if type(workers) is not int or not 1 <= workers <= 64:
        raise ValueError("native workers must be between 1 and 64")
    output = Path(output).resolve()
    controller = output.parent / ".native-control" / output.name
    with (
        output_run_lock(controller, purpose="native_compile_controller"),
        tempfile.TemporaryDirectory(prefix="compile-spool-", dir=controller) as scratch,
    ):
        attempt = uuid.uuid4().hex
        snapshot = memory_snapshot(os.getpid())
        headroom = min(
            snapshot["host_available_bytes"],
            snapshot["host_commit_available_bytes"]
            if snapshot["host_commit_available_bytes"] is not None
            else snapshot["host_available_bytes"],
        )
        budget_workers = int((memory_budget_mb * MIB - snapshot["job_rss_bytes"]) / (192 * MIB)) - 1
        host_workers = int((headroom - min_free_memory_mb * MIB) / (192 * MIB)) - 1
        admitted = min(workers, budget_workers, host_workers)
        policy = {
            "memory_budget_mb": memory_budget_mb,
            "host_reserve_mb": min_free_memory_mb,
            "requested_workers": workers,
            "admitted_workers": max(0, admitted),
            "monitor_interval_sec": 0.1,
            "rss_accounting": "process-tree sum; conservative shared-page upper bound, not PSS",
            "enforcement": "admission plus periodic monitoring and termination; not kernel hard isolation",
            "admission_snapshot": snapshot,
            "worker_numeric_threads": 1,
            "startup_estimate_per_process_mb": 192,
        }

        def blocked(reason, peak):
            counts, has_checkpoint = checkpoint_counts(output)
            result = {
                "status": "blocked_memory",
                "reason": reason,
                "counts": counts,
                "resumable_checkpoint": has_checkpoint,
                "resource_policy": {**policy, "sampled_peak_job_rss_bytes": peak},
                "requested_count": count,
            }
            write_json(controller / f"{attempt}.resource.json", result)
            return result

        if admitted < 1:
            return blocked(
                "native worker startup admission lacks budget, physical memory or commit headroom",
                snapshot["job_rss_bytes"],
            )
        request = {
            "operation": operation,
            "source": str(Path(source).resolve()) if source is not None else None,
            "output": str(output),
            "count": count,
            "seed": seed,
            "resume": resume,
            "max_proposals": max_proposals,
            "variants_per_assembly": variants_per_assembly,
            "workers": admitted,
            "memory_budget_mb": memory_budget_mb,
            "min_free_memory_mb": min_free_memory_mb,
            "compile_scratch": scratch,
        }
        request_path, result_path = controller / f"{attempt}.request.json", controller / f"{attempt}.result.json"
        write_json(request_path, request)
        peak = snapshot["job_rss_bytes"]
        with (controller / f"{attempt}.worker.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    "-m",
                    "strategy_lab.native_worker",
                    "--request",
                    str(request_path),
                    "--result",
                    str(result_path),
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            try:
                while process.poll() is None:
                    current = memory_snapshot(os.getpid())
                    peak = max(peak, current["job_rss_bytes"])
                    reason = violation(current, memory_budget_mb, min_free_memory_mb)
                    if reason:
                        stop_owned_tree(process)
                        return blocked(reason, peak)
                    time.sleep(0.1)
            except BaseException:
                stop_owned_tree(process)
                raise
        if not result_path.is_file():
            raise RuntimeError(
                f"native compiler worker exited without a result; see {controller / (attempt + '.worker.log')}"
            )
        result = json.loads(result_path.read_text(encoding="utf-8"))
        result["resource_policy"] = {**policy, "sampled_peak_job_rss_bytes": peak}
        write_json(controller / f"{attempt}.resource.json", result)
        return result
