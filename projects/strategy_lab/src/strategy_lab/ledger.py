from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .candidate_catalog import candidate_binding, verify_candidate_catalog
from .identity import canonical, digest, write_json


class RunLedger:
    def __init__(
        self,
        root: Path,
        *,
        identity: dict,
        candidates: Path,
        expected_count: int,
        resume: bool = False,
        candidate_manifest: dict | None = None,
        selected_candidate_id: str | None = None,
    ):
        if candidate_manifest is None:
            candidate_manifest = json.loads(Path(candidates).with_name("manifest.json").read_text(encoding="utf-8"))
        catalog = candidate_binding(candidate_manifest)
        if (
            (catalog["count"] if selected_candidate_id is None else 1) != expected_count
            or ("generation" in identity and identity["generation"] != catalog["fingerprint"])
            or ("candidate_catalog" in identity and identity["candidate_catalog"] != catalog)
        ):
            raise ValueError("candidate manifest differs from the requested run binding")
        identity = {**identity, "candidate_catalog": catalog}
        if selected_candidate_id is not None:
            identity["selected_candidate_id"] = selected_candidate_id
        self.root = Path(root).resolve()
        self.path = self.root / "run.sqlite"
        if self.path.exists() and not resume:
            raise ValueError("run exists; use --resume or a new --output")
        if resume and not self.path.is_file():
            raise ValueError("--resume requires an existing run.sqlite")
        self.root.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA synchronous=FULL")
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tasks(
                task_id TEXT PRIMARY KEY, seq INTEGER NOT NULL UNIQUE, candidate_id TEXT NOT NULL UNIQUE,
                feature_group TEXT NOT NULL, parameters_json TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, result_json TEXT
            );
            CREATE INDEX IF NOT EXISTS pending_by_feature ON tasks(state, feature_group, seq);
            CREATE TABLE IF NOT EXISTS task_attempts(
                task_id TEXT NOT NULL, attempt INTEGER NOT NULL, result_json TEXT NOT NULL,
                PRIMARY KEY(task_id, attempt)
            );
        """)
        fingerprint = digest(identity)
        previous = self.connection.execute("SELECT value FROM metadata WHERE key='identity'").fetchone()
        if previous and previous[0] != fingerprint:
            self.close()
            raise ValueError("run identity changed (source, data, config, runtime or cache policy); use a new output")
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO metadata VALUES ('identity',?)", (fingerprint,))
        initialized = self.connection.execute("SELECT value FROM metadata WHERE key='initialized'").fetchone()
        source = sqlite3.connect(Path(candidates).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            # The verification and subsequent import see one SQLite read snapshot.
            source.execute("BEGIN")
            verify_candidate_catalog(
                source,
                fingerprint=catalog["fingerprint"],
                expected_count=catalog["count"],
                expected_digest=catalog["digest"],
            )
            if not initialized:
                with self.connection:
                    self.connection.execute("DELETE FROM tasks")
                    query = "SELECT seq,candidate_id,feature_group,parameters_json FROM candidates"
                    rows = (
                        source.execute(query + " ORDER BY seq")
                        if selected_candidate_id is None
                        else source.execute(query + " WHERE candidate_id=? ORDER BY seq", (selected_candidate_id,))
                    )
                    total = 0
                    for seq, candidate_id, feature_group, parameters_json in rows:
                        task_id = digest({"run": fingerprint, "candidate": candidate_id})
                        self.connection.execute(
                            "INSERT INTO tasks(task_id,seq,candidate_id,feature_group,parameters_json) VALUES (?,?,?,?,?)",
                            (task_id, seq, candidate_id, feature_group, parameters_json),
                        )
                        total += 1
                    if total != expected_count:
                        raise ValueError("candidate count does not match completed generation manifest")
                    self.connection.execute("INSERT INTO metadata VALUES ('initialized','1')")
        except BaseException:
            self.close()
            raise
        finally:
            source.close()
        with self.connection:
            self.connection.execute("UPDATE tasks SET state='pending' WHERE state='running'")
        self.counts = {"pending": 0, "running": 0, "done": 0, "failed": 0}
        for state, count in self.connection.execute("SELECT state,COUNT(*) FROM tasks GROUP BY state"):
            self.counts[state] = count
        self.total = sum(self.counts.values())
        if self.total != expected_count:
            self.close()
            raise ValueError("execution ledger count differs from the frozen candidate count")
        write_json(self.root / "run_manifest.json", {"schema_version": 2, "identity": fingerprint, "binding": identity})

    def claim(self) -> dict | None:
        with self.connection:
            row = self.connection.execute(
                "SELECT * FROM tasks WHERE state='pending' ORDER BY feature_group,seq LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            self.connection.execute(
                "UPDATE tasks SET state='running',attempts=attempts+1 WHERE task_id=?", (row["task_id"],)
            )
        self.counts["pending"] -= 1
        self.counts["running"] += 1
        return {
            "task_id": row["task_id"],
            "candidate_id": row["candidate_id"],
            "parameters": json.loads(row["parameters_json"]),
            "feature_group": row["feature_group"],
        }

    def complete(self, task: dict, result: dict) -> None:
        if result.get("candidate_id") != task["candidate_id"]:
            raise ValueError("result candidate identity differs")
        state = "done" if result.get("status") in {"completed", "no_signal"} else "failed"
        encoded = canonical(result)
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE tasks SET state=?,result_json=? WHERE task_id=? AND state='running'",
                (state, encoded, task["task_id"]),
            )
            if cursor.rowcount != 1:
                raise ValueError("task is not running or was already committed")
            self.connection.execute(
                "INSERT INTO task_attempts(task_id,attempt,result_json) "
                "SELECT task_id,attempts,? FROM tasks WHERE task_id=?",
                (encoded, task["task_id"]),
            )
        self.counts["running"] -= 1
        self.counts[state] += 1

    def retry_failed(self) -> None:
        with self.connection:
            self.connection.execute("UPDATE tasks SET state='pending',result_json=NULL WHERE state='failed'")
        self.counts["pending"] += self.counts["failed"]
        self.counts["failed"] = 0

    def checkpoint(self, status: str, **extra) -> dict:
        payload = {"schema_version": 1, "status": status, "total": self.total, "counts": dict(self.counts), **extra}
        write_json(self.root / "progress.json", payload)
        return payload

    def close(self) -> None:
        self.connection.close()
