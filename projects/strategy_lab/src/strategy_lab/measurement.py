"""Small, explicit measurement helpers; measurements never alter admission."""

from __future__ import annotations

import os
import threading
import time
from contextlib import contextmanager

import psutil


@contextmanager
def resource_measurement():
    started = time.perf_counter()
    result = {
        "sampled_peak_tree_rss_bytes": 0,
        "sampling_interval_sec": 0.1,
        "rss_scope": "owned process tree RSS sum, shared pages may be counted repeatedly; not PSS",
    }
    stopped = threading.Event()

    def sample():
        try:
            parent = psutil.Process(os.getpid())
            processes = [parent, *parent.children(recursive=True)]
            rss = 0
            for process in processes:
                try:
                    rss += process.memory_info().rss
                except psutil.Error:
                    continue
            result["sampled_peak_tree_rss_bytes"] = max(result["sampled_peak_tree_rss_bytes"], rss)
        except (psutil.Error, AttributeError):
            pass

    def monitor():
        while not stopped.wait(0.1):
            sample()

    sample()
    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    try:
        yield result
    finally:
        stopped.set()
        thread.join()
        sample()
        result["wall_sec"] = time.perf_counter() - started


def directory_bytes(root):
    return sum(
        path.stat().st_size
        for path in sorted(root.rglob("*"), key=lambda path: path.as_posix().casefold())
        if path.is_file()
    )
