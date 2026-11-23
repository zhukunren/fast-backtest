from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from .candidates import CandidateSource, open_candidates
from .identity import canonical, digest, write_json
from .selection_source import SelectionSource

TASK_SET = "task-set-v1"
RUN_MANIFEST_SCHEMA = 3


def expected_task_count(binding: dict) -> int:
    if "selected_candidate_id" in binding:
        count = 1
    elif "selected_source" in binding:
        count = binding["selected_source"]["count"]
    elif "selected_candidates" in binding:
        count = len(binding["selected_candidates"])
    else:
        count = binding["candidate_catalog"]["count"]
    if type(count) is not int or count < 0:
        raise ValueError("invalid run task selection count")
    return count


def hash_task(hasher, row) -> None:
    hasher.update(canonical(tuple(row)).encode("utf-8") + b"\n")


def task_set_record(count: int, hasher) -> dict:
    return {"schema": TASK_SET, "count": count, "digest": hasher.hexdigest()}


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
        catalog_source: CandidateSource | None = None,
        selected_candidates=None,
        feature_affinity: bool = False,
    ):
        catalog_source = catalog_source or open_candidates(Path(candidates).parent)
        if candidate_manifest is not None and candidate_manifest != catalog_source.manifest:
            raise ValueError("candidate manifest differs from the frozen source")
        catalog = catalog_source.binding
        selected_count = (
            1
            if selected_candidate_id is not None
            else len(selected_candidates)
            if selected_candidates is not None
            else catalog["count"]
        )
        if (
            selected_count != expected_count
            or ("generation" in identity and identity["generation"] != catalog["fingerprint"])
            or ("candidate_catalog" in identity and identity["candidate_catalog"] != catalog)
        ):
            raise ValueError("candidate manifest differs from the requested run binding")
        identity = {**identity, "candidate_catalog": catalog}
        if selected_candidate_id is not None:
            identity["selected_candidate_id"] = selected_candidate_id
        if selected_candidates is not None:
            if isinstance(selected_candidates, SelectionSource):
                identity["selected_source"] = selected_candidates.binding
            else:
                # Preserve the public in-memory selection API; new screening
                # imports always use a digest-bound read-only snapshot.
                identity["selected_candidates"] = sorted(selected_candidates)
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
        try:
            with catalog_source.snapshot() as source, self.connection:
                if initialized:
                    existing = iter(
                        self.connection.execute(
                            "SELECT task_id,seq,candidate_id,feature_group,parameters_json FROM tasks ORDER BY seq"
                        )
                    )
                else:
                    self.connection.execute("DELETE FROM tasks")
                    existing = None
                content = hashlib.sha256()
                total = 0
                for record in catalog_source.records(
                    source, candidate_id=selected_candidate_id, selected=selected_candidates
                ):
                    row = (
                        digest({"run": fingerprint, "candidate": record.candidate_id}),
                        record.seq,
                        record.candidate_id,
                        record.feature_group,
                        canonical(record.payload),
                    )
                    if existing is None:
                        self.connection.execute(
                            "INSERT INTO tasks(task_id,seq,candidate_id,feature_group,parameters_json) VALUES (?,?,?,?,?)",
                            row,
                        )
                    elif tuple(next(existing, ())) != row:
                        raise ValueError("execution ledger task differs from the frozen candidate")
                    hash_task(content, row)
                    total += 1
                if existing is not None and next(existing, None) is not None:
                    raise ValueError("execution ledger contains an unknown candidate")
                if total != expected_count:
                    raise ValueError("candidate count does not match completed generation manifest")
                task_set = task_set_record(total, content)
                stored_set = self.connection.execute("SELECT value FROM metadata WHERE key='task_set'").fetchone()
                if stored_set and json.loads(stored_set[0]) != task_set:
                    raise ValueError("execution ledger task set differs from the frozen candidates")
                self.connection.execute("INSERT OR IGNORE INTO metadata VALUES ('task_set',?)", (canonical(task_set),))
                self.connection.execute("INSERT OR IGNORE INTO metadata VALUES ('initialized','1')")
                if feature_affinity:
                    self.connection.execute("""
                        CREATE INDEX IF NOT EXISTS pending_by_assembly
                        ON tasks(json_extract(parameters_json,'$.assembly_id'), seq) WHERE state='pending'
                    """)
        except BaseException:
            self.close()
            raise
        with self.connection:
            self.connection.execute("UPDATE tasks SET state='pending' WHERE state='running'")
        self.counts = {"pending": 0, "running": 0, "done": 0, "failed": 0}
        for state, count in self.connection.execute("SELECT state,COUNT(*) FROM tasks GROUP BY state"):
            self.counts[state] = count
        self.total = sum(self.counts.values())
        if self.total != expected_count:
            self.close()
            raise ValueError("execution ledger count differs from the frozen candidate count")
        write_json(
            self.root / "run_manifest.json",
            {
                "schema_version": RUN_MANIFEST_SCHEMA,
                "identity": fingerprint,
                "binding": identity,
                "candidate_directory": str(catalog_source.directory),
                "task_set": task_set,
            },
        )

    def claim(self) -> dict | None:
        return next(iter(self.claim_many((None,))), None)

    def claim_many(self, affinities) -> list[dict]:
        """Claim one task per idle worker, preferring its warm feature group."""
        tasks = []
        with self.connection:
            for affinity in affinities:
                task = self._pending_task(affinity)
                if task is None:
                    break
                self.connection.execute(
                    "UPDATE tasks SET state='running',attempts=attempts+1 WHERE task_id=?", (task["task_id"],)
                )
                tasks.append(task)
        self.counts["pending"] -= len(tasks)
        self.counts["running"] += len(tasks)
        return tasks

    def _pending_task(self, affinity) -> dict | None:
        row = None
        if affinity is not None:
            assembly_id, bindings = affinity
            row = self.connection.execute(
                """
                SELECT * FROM (
                    SELECT * FROM tasks
                    WHERE state='pending' AND json_extract(parameters_json,'$.assembly_id')=?
                    ORDER BY seq LIMIT 64
                ) AS pending
                WHERE NOT EXISTS (
                    SELECT 1 FROM json_each(?) AS required
                    WHERE NOT EXISTS (
                        SELECT 1 FROM json_each(pending.parameters_json,'$.values') AS bound
                        WHERE bound.key=required.key AND bound.type=required.type AND bound.value IS required.value
                    )
                  )
                ORDER BY seq LIMIT 1
                """,
                (assembly_id, canonical(bindings)),
            ).fetchone()
        matched = row is not None
        if row is None:
            row = self.connection.execute(
                "SELECT * FROM tasks WHERE state='pending' ORDER BY feature_group,seq LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return {
            "task_id": row["task_id"],
            "candidate_id": row["candidate_id"],
            "parameters": json.loads(row["parameters_json"]),
            "feature_group": row["feature_group"],
            "matched_feature_affinity": matched,
        }

    def complete(self, task: dict, result: dict) -> None:
        self.complete_many(((task, result),))

    def complete_many(self, results) -> None:
        done = failed = 0
        with self.connection:
            for task, result in results:
                if result.get("candidate_id") != task["candidate_id"]:
                    raise ValueError("result candidate identity differs")
                success = result.get("status") in {"completed", "no_signal"}
                encoded = canonical(result)
                cursor = self.connection.execute(
                    "UPDATE tasks SET state=?,result_json=? WHERE task_id=? AND state='running'",
                    ("done" if success else "failed", encoded, task["task_id"]),
                )
                if cursor.rowcount != 1:
                    raise ValueError("task is not running or was already committed")
                self.connection.execute(
                    "INSERT INTO task_attempts(task_id,attempt,result_json) "
                    "SELECT task_id,attempts,? FROM tasks WHERE task_id=?",
                    (encoded, task["task_id"]),
                )
                done += int(success)
                failed += int(not success)
        self.counts["running"] -= done + failed
        self.counts["done"] += done
        self.counts["failed"] += failed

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
