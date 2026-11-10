"""Append/update task records without rewriting the batch's completed history."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Iterable


def source_path(module: str, root: Path) -> Path:
    candidate = Path(module)
    if candidate.suffix == ".py" or "/" in module or "\\" in module:
        return (candidate if candidate.is_absolute() else root / candidate).resolve()
    return (root / Path(*module.split("."))).with_suffix(".py").resolve()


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
                    attempts INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS tasks_pending ON tasks(state, id);
            """)
            previous = self.metadata("identity")
            if resume and previous is None:
                raise ValueError("--resume requires a recognized batch ledger identity")
            if previous is not None and previous != identity:
                raise ValueError("batch config, data or runtime source identity changed; use a new output directory")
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

    def claim(self) -> dict | None:
        with self.connection:
            row = self.connection.execute("SELECT * FROM tasks WHERE state='pending' ORDER BY id LIMIT 1").fetchone()
            if row is None:
                return None
            self.connection.execute("UPDATE tasks SET state='running', attempts=attempts+1 WHERE id=?", (row["id"],))
        return dict(row)

    def complete(self, task_id: int, result: dict) -> None:
        state = "done" if result.get("status") in {"completed", "no_signal"} else "failed"
        encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE tasks SET state=?, result_json=? WHERE id=? AND state='running'", (state, encoded, task_id)
            )
            if cursor.rowcount != 1:
                raise RuntimeError("batch task is not owned/running, or its result was already committed")
        if state == "done":
            self.completed += 1
        else:
            self.failed += 1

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
