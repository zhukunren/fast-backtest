"""Append/update task records without rewriting the batch's completed history."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from statistics import median
from typing import Iterable

SUCCESSFUL_BATCH_STATUSES = frozenset({"completed", "no_signal"})


def source_path(module: str, root: Path) -> Path:
    from core.strategy_catalog import generated_source_path

    candidate = Path(module)
    if candidate.suffix == ".py" or "/" in module or "\\" in module:
        path = candidate if candidate.is_absolute() else root / candidate
    else:
        path = (root / Path(*module.split("."))).with_suffix(".py")
    return generated_source_path(path.resolve(), root)


def source_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class BatchLedger:
    """One supervisor owns writes; workers never open the result database."""

    def __init__(self, path: Path, *, identity: str, resume: bool):
        existed = path.exists()
        if existed and not resume:
            raise ValueError("batch.sqlite already exists; use --resume or a new --output-dir")
        if resume and not existed:
            raise ValueError("--resume requires an existing batch.sqlite")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        try:
            self.connection.execute("PRAGMA journal_mode=WAL")
            self.connection.execute("PRAGMA synchronous=FULL")
            self.connection.executescript("""
                CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY, module TEXT NOT NULL UNIQUE,
                    source_path TEXT NOT NULL, source_sha256 TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'pending', result_json TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    priority_seconds REAL NOT NULL DEFAULT 0.0
                );
            """)
            previous = self.metadata("identity")
            if resume and previous is None:
                raise ValueError("--resume requires a recognized batch ledger identity")
            if previous is not None and previous != identity:
                raise ValueError("batch config, data or runtime source identity changed; use a new output directory")
            columns = {row[1] for row in self.connection.execute("PRAGMA table_info(tasks)")}
            if "priority_seconds" not in columns:
                self.connection.execute("ALTER TABLE tasks ADD COLUMN priority_seconds REAL NOT NULL DEFAULT 0.0")
            self.connection.execute(
                "CREATE INDEX IF NOT EXISTS tasks_pending_priority ON tasks(state, priority_seconds DESC, id)"
            )
            self.connection.execute("INSERT OR IGNORE INTO metadata VALUES ('identity', ?)", (identity,))
            self.connection.commit()
            self.total = self.connection.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            self.completed = self.connection.execute("SELECT COUNT(*) FROM tasks WHERE state='done'").fetchone()[0]
            self.failed = self.connection.execute("SELECT COUNT(*) FROM tasks WHERE state='failed'").fetchone()[0]
        except BaseException:
            self.connection.close()
            raise

    def metadata(self, key: str) -> str | None:
        row = self.connection.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return row[0] if row is not None else None

    def seed(self, modules: Iterable[str], *, root: Path, resume: bool) -> None:
        """Bind the source manifest once; verify source identities on resume."""
        initialized = self.metadata("initialized") == "1"
        if not initialized:
            self.connection.execute("DELETE FROM tasks")
        count = 0
        try:
            for count, module in enumerate(modules, 1):
                path = source_path(module, root)
                digest = source_hash(path)
                if initialized:
                    row = self.connection.execute("SELECT * FROM tasks WHERE id=?", (count,)).fetchone()
                    if row is None or row["module"] != module or row["source_sha256"] != digest:
                        raise ValueError(f"batch strategy manifest changed at {module}; use a new output directory")
                else:
                    self.connection.execute(
                        "INSERT INTO tasks(id,module,source_path,source_sha256) VALUES (?,?,?,?)",
                        (count, module, str(path), digest),
                    )
                if count % 1000 == 0:
                    self.connection.commit()
            if initialized and count != self.total:
                raise ValueError("batch strategy target set changed; use a new output directory")
            self.connection.execute("INSERT OR REPLACE INTO metadata VALUES ('initialized','1')")
            if resume:
                self.connection.execute("UPDATE tasks SET state='pending' WHERE state='running'")
            self.connection.commit()
            self.total = count
        except BaseException:
            self.connection.rollback()
            raise

    def retry_failed(self) -> None:
        self.connection.execute("UPDATE tasks SET state='pending', result_json=NULL WHERE state='failed'")
        self.connection.commit()
        self.failed = 0

    def schedule_from_history(self) -> int:
        """Order pending work by compatible per-strategy elapsed observations."""
        pending = {
            row["module"]: row["source_sha256"]
            for row in self.connection.execute("SELECT module, source_sha256 FROM tasks WHERE state='pending'")
        }
        if len(pending) < 2:
            return 0
        identity = self.metadata("identity")
        history: dict[str, list[float]] = {}
        compatible = 0
        for path in _recent_batch_ledgers(self.path):
            timings = _read_batch_costs(path, identity, pending)
            if not timings:
                continue
            for module, seconds in timings.items():
                history.setdefault(module, []).append(seconds)
            compatible += 1
            if compatible >= 4:
                break
        estimates = {module: median(seconds) for module, seconds in history.items()}
        if not estimates:
            return 0
        fallback = median(estimates.values())
        with self.connection:
            self.connection.executemany(
                "UPDATE tasks SET priority_seconds=? WHERE module=? AND state='pending'",
                ((estimates.get(module, fallback), module) for module in pending),
            )
        return len(estimates)

    def claim(self) -> dict | None:
        return next(iter(self.claim_many(1)), None)

    def claim_many(self, limit: int) -> list[dict]:
        if limit < 1:
            return []
        with self.connection:
            rows = self.connection.execute(
                "SELECT * FROM tasks WHERE state='pending' ORDER BY priority_seconds DESC, id LIMIT ?", (limit,)
            ).fetchall()
            self.connection.executemany(
                "UPDATE tasks SET state='running', attempts=attempts+1 WHERE id=?", ((row["id"],) for row in rows)
            )
        return [dict(row) for row in rows]

    def complete(self, task_id: int, result: dict) -> None:
        self.complete_many(((task_id, result),))

    def complete_many(self, results: Iterable[tuple[int, dict]]) -> None:
        completed = failed = 0
        with self.connection:
            for task_id, result in results:
                success = result.get("status") in SUCCESSFUL_BATCH_STATUSES
                encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                cursor = self.connection.execute(
                    "UPDATE tasks SET state=?, result_json=? WHERE id=? AND state='running'",
                    ("done" if success else "failed", encoded, task_id),
                )
                if cursor.rowcount != 1:
                    raise RuntimeError("batch task is not owned/running, or its result was already committed")
                completed += int(success)
                failed += int(not success)
        self.completed += completed
        self.failed += failed

    @property
    def finished(self) -> int:
        return self.completed + self.failed

    def results(self):
        cursor = self.connection.execute("SELECT result_json FROM tasks WHERE result_json IS NOT NULL ORDER BY id")
        for row in cursor:
            yield json.loads(row[0])

    def checkpoint(self, *, status: str, **extra) -> None:
        payload = {
            "schema_version": 2,
            "status": status,
            "total_count": self.total,
            "completed_count": self.finished,
            "succeeded_count": self.completed,
            "failed_count": self.failed,
            "ledger": self.path.name,
            "identity": self.metadata("identity"),
            "updated_at": time.time(),
            **extra,
        }
        target = self.path.with_name("checkpoint.json")
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(target)

    def close(self) -> None:
        self.connection.close()


def _recent_batch_ledgers(current: Path) -> list[Path]:
    candidates = []
    try:
        siblings = sorted(current.parent.parent.iterdir(), key=lambda path: path.name.casefold())
    except OSError:
        return []
    for directory in siblings:
        path = directory / current.name
        if path == current:
            continue
        try:
            if path.is_file():
                candidates.append((path.stat().st_mtime_ns, path))
        except OSError:
            continue
    candidates.sort(key=lambda entry: -entry[0])
    return [path for _, path in candidates[:16]]


def _read_batch_costs(path: Path, identity: str | None, pending: dict[str, str]) -> dict[str, float]:
    costs = {}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.05)) as history:
            stored = history.execute("SELECT value FROM metadata WHERE key='identity'").fetchone()
            if stored is None or stored[0] != identity:
                return costs
            for module, source, result in history.execute(
                "SELECT module, source_sha256, result_json FROM tasks WHERE state='done'"
            ):
                if source != pending.get(module):
                    continue
                payload = json.loads(result)
                duration = payload.get("worker_duration_sec")
                if type(duration) in (float, int) and math.isfinite(duration) and duration > 0:
                    costs[module] = float(duration)
    except (OSError, sqlite3.Error, ValueError, TypeError, AttributeError, OverflowError):
        # History is advisory. A corrupt or concurrently removed ledger cannot
        # prevent another batch from running.
        return {}
    return costs
