"""Shared primitives for rewrite acceptance capture."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

WEB_CASES = ("cold", "warm", "edit")
WEB_FATAL_SAMPLE_STATUSES = frozenset({"failed", "error", "timeout", "cancelled", "canceled"})
WEB_INCOMPLETE_SAMPLE_STATUSES = frozenset({"deferred_resource", "not_configured"})


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


def _process_tree_memory_bytes(root_process: Any, known: dict[int, Any], *, metric: str) -> int:
    try:
        descendants = root_process.children(recursive=True)
    except Exception:
        descendants = []
    for process in descendants:
        known[process.pid] = process
    total = 0
    for pid, process in list(known.items()):
        try:
            if metric in {"rss", "wset"}:
                # memory_full_info() scans the working set for USS on Windows.
                # RSS and working-set bytes are already in the cheap snapshot;
                # do not repeat that scan merely to retrieve the same field.
                basic = process.memory_info()
                value = basic.rss if metric == "rss" else getattr(basic, "wset", basic.rss)
            else:
                full_info = process.memory_full_info()
                value = getattr(full_info, metric, None)
            if value is not None:
                total += int(value)
        except Exception:
            known.pop(pid, None)
    return total


def _process_tree_memory_snapshot(root_process: Any, known: dict[int, Any]) -> tuple[int, int, int]:
    """Collect the unchanged RSS/working-set/USS metrics in one tree walk.

    ``memory_full_info`` already includes the basic counters. Repeating it
    for working set performs a second full USS scan on Windows. Keep one
    original USS scan and one child enumeration per observation instead.
    """
    try:
        known.update((child.pid, child) for child in root_process.children(recursive=True))
    except Exception:
        pass
    totals = [0, 0, 0]
    for pid, process in list(known.items()):
        try:
            info = process.memory_full_info()
            values = (info.rss, getattr(info, "wset", info.rss), getattr(info, "uss", None))
            if values[2] is None:
                raise ValueError("USS probe is unavailable")
            for index, value in enumerate(values):
                totals[index] += int(value)
        except Exception:
            try:
                alive = process.is_running()
            except AttributeError:
                alive = True
            if alive:
                raise
            known.pop(pid, None)
    return totals[0], totals[1], totals[2]
