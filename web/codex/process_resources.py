"""Shared process-tree accounting for native and project SDK transports."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def worker_tree_rss(process: subprocess.Popen) -> int | None:
    """Measure live workers; normal exits during inspection are not failures."""
    import psutil

    try:
        cgroup = getattr(process, "codex_cgroup", None)
        if cgroup is not None and cgroup.is_file():
            rss = 0
            for pid in cgroup.read_text().split():
                try:
                    rss += psutil.Process(int(pid)).memory_info().rss
                except psutil.NoSuchProcess:
                    continue
            return rss
        resident = psutil.Process(process.pid)
        rss = resident.memory_info().rss
        for child in resident.children(recursive=True):
            try:
                rss += child.memory_info().rss
            except psutil.NoSuchProcess:
                continue
        return rss
    except psutil.NoSuchProcess:
        if process.poll() is not None:
            return None
        raise RuntimeError("worker memory monitoring failed")


def codex_worker_memory_bytes() -> int:
    try:
        reserve_mb = int(str(os.environ.get("WEB_CODEX_WORKER_RESERVE_MB") or "512"))
    except ValueError as exc:
        raise ValueError("WEB_CODEX_WORKER_RESERVE_MB must be an integer of at least 256") from exc
    if reserve_mb < 256:
        raise ValueError("WEB_CODEX_WORKER_RESERVE_MB must be an integer of at least 256")
    return reserve_mb * 1024**2
