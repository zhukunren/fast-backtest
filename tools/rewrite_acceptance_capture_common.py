"""Shared primitives for rewrite acceptance capture."""
from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
from typing import Any


WEB_CASES = ("cold", "warm", "edit")
WEB_FATAL_SAMPLE_STATUSES = frozenset(
    {"failed", "error", "timeout", "cancelled", "canceled"}
)
WEB_INCOMPLETE_SAMPLE_STATUSES = frozenset({"deferred_resource", "not_configured"})


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _process_tree_memory_bytes(
    root_process: Any,
    known: dict[int, Any],
    *,
    metric: str,
) -> int:
    try:
        descendants = root_process.children(recursive=True)
    except Exception:
        descendants = []
    for process in descendants:
        known[process.pid] = process
    total = 0
    for pid, process in list(known.items()):
        try:
            if metric == "rss":
                value = process.memory_info().rss
            else:
                full_info = process.memory_full_info()
                value = getattr(full_info, metric, None)
                if value is None and metric == "wset":
                    value = process.memory_info().rss
            if value is not None:
                total += int(value)
        except Exception:
            known.pop(pid, None)
    return total
