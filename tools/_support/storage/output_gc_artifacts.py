"""Expire tool artifacts and orphan Web runs without touching retained results."""

from __future__ import annotations

import math
import os
import re
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any

from core.runtime.output_lock import _try_lock, _unlock
from tools._support.storage.output_gc_safety import is_inside, is_link

_RUN_NAME = re.compile(r"(?:codex-|test_)[0-9a-f]{32}\Z")
_MARKERS = {"PIN", "ACTIVE", ".PIN", ".ACTIVE"}


def _web_references(repository_root: Path) -> set[str]:
    raw = os.environ.get("WEB_TASK_STATE_DB", "").strip()
    database = Path(raw) if raw else repository_root / "web/data/task_state.sqlite3"
    if not database.is_absolute():
        database = repository_root / database
    # Missing/unreadable state is not evidence that a run is unreferenced.
    connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        return {str(row[0]) for row in connection.execute("SELECT task_id FROM web_task_state")}
    finally:
        connection.close()


def _tree_state(path: Path) -> tuple[float, int, set[str]]:
    latest = path.lstat().st_mtime
    size = 0
    reasons: set[str] = set()
    pending = [path]
    while pending:
        current = pending.pop()
        if is_link(current):
            if current == path:
                reasons.add("source_is_link")
            if current.name in _MARKERS:
                reasons.add("pin_or_active_marker")
            continue
        stat = current.stat()
        latest = max(latest, stat.st_mtime)
        if current.name in _MARKERS:
            reasons.add("pin_or_active_marker")
        if current.is_dir():
            pending.extend(reversed(sorted(current.iterdir(), key=lambda item: item.name.casefold())))
        elif current.is_file():
            size += stat.st_size
            if current.name == ".backtest_output.lock":
                with current.open("r+b") as handle:
                    if _try_lock(handle):
                        _unlock(handle)
                    else:
                        reasons.add("backtest_lock_held")
    return latest, size, reasons


def _inspect(path: Path, *, repository_root: Path, cutoff: float) -> dict[str, Any]:
    output_root = repository_root / "output"
    reasons: set[str] = set()
    for parent in (output_root, path.parent):
        if is_link(parent) or not is_inside(parent, repository_root):
            reasons.add("unsafe_root")
        if any((parent / marker).exists() for marker in _MARKERS):
            reasons.add("pin_or_active_marker")
    if path.parent.name == "codex_web_runs":
        if not _RUN_NAME.fullmatch(path.name):
            reasons.add("unknown_run_name")
        try:
            if path.name in _web_references(repository_root):
                reasons.add("web_task_reference")
        except (OSError, sqlite3.Error, ValueError):
            reasons.add("web_task_state_unavailable")
        installed = repository_root / "strategy_library/published" / path.name.replace("codex-", "codex_", 1)
        if installed.exists():
            reasons.add("installed_strategy")
    latest, size, tree_reasons = _tree_state(path)
    reasons.update(tree_reasons)
    if latest >= cutoff:
        reasons.add("within_retention")
    return {
        "path": str(path),
        "size_bytes": size,
        "latest_mtime": latest,
        "status": "protected" if reasons else "candidate",
        "reasons": sorted(reasons, key=str.casefold),
    }


def prune_output_artifacts(
    *, repository_root: Path, retention_days: float = 7, apply: bool = False, now: float | None = None
) -> dict[str, Any]:
    """Only direct children of output/tools and orphan codex_web_runs may expire.

    Age uses the newest descendant, including directories. Inspect again before
    removal so new writes, locks, task registrations and markers protect a run.
    """
    if not math.isfinite(retention_days) or retention_days <= 0:
        raise ValueError("retention_days must be finite and positive")
    root = Path(repository_root).resolve()
    output_root = root / "output"
    if is_link(output_root) or not is_inside(output_root, root):
        raise ValueError("output root must be a real directory inside repository")
    now_epoch = time.time() if now is None else now
    items: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    for name in ("tools", "codex_web_runs"):
        parent = output_root / name
        if is_link(parent):
            raise ValueError(f"refusing linked output namespace: {parent}")
        if not parent.is_dir():
            continue
        for path in sorted(parent.iterdir(), key=lambda item: item.name.casefold()):
            try:
                item = _inspect(path, repository_root=root, cutoff=now_epoch - retention_days * 86400)
                if apply and item["status"] == "candidate":
                    live_now = time.time() if now is None else now
                    item = _inspect(path, repository_root=root, cutoff=live_now - retention_days * 86400)
                    if item["status"] == "candidate":
                        if path.is_dir():
                            shutil.rmtree(path)
                        else:
                            path.unlink()
                        removed.append({**item, "status": "removed"})
            except (OSError, ValueError) as exc:
                item = {"path": str(path), "size_bytes": 0, "status": "protected", "reasons": [str(exc)]}
            items.append(item)
    return {
        "schema_version": 1,
        "dry_run": not apply,
        "retention_days": retention_days,
        "items": items,
        "removed": removed,
        "summary": {
            "candidate_count": sum(item["status"] == "candidate" for item in items),
            "candidate_size_bytes": sum(item["size_bytes"] for item in items if item["status"] == "candidate"),
            "protected_count": sum(item["status"] == "protected" for item in items),
            "removed_count": len(removed),
            "removed_size_bytes": sum(item["size_bytes"] for item in removed),
        },
    }
