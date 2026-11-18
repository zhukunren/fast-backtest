"""Process-tree measurements shared by local supervisors; no admission policy."""

from __future__ import annotations

import psutil


def private_tree_bytes(pid: int) -> int:
    """Windows private commitments; otherwise USS when available, else RSS.

    QueryWorkingSetEx scans are deliberately avoided on Windows. Missing
    processes are ignored; permission errors propagate so callers fail closed.
    """
    try:
        parent = psutil.Process(pid)
        processes = [parent, *parent.children(recursive=True)]
    except psutil.NoSuchProcess:
        return 0
    amount = 0
    for process in processes:
        try:
            memory = process.memory_info()
            committed = getattr(memory, "private", None)
            if committed is not None:
                amount += int(committed)
            else:
                full = process.memory_full_info()
                amount += int(getattr(full, "uss", full.rss))
        except psutil.NoSuchProcess:
            continue
    return amount
