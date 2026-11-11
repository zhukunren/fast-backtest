"""Stream unique logic structures and their separately counted parameter instances."""

from __future__ import annotations

import hashlib
import json
import sqlite3

from .candidate_catalog import INITIAL_CANDIDATE_DIGEST, extend_candidate_digest, verify_candidate_catalog
from .expressions import expression_key
from .identity import canonical, file_sha256, write_json
from .program import _permuted


def _extend_logic(previous, row):
    return hashlib.sha256(bytes.fromhex(previous) + canonical(list(row)).encode("utf-8")).hexdigest()


def verify_logic_catalog(connection, manifest):
    # Membership checks join random SHA keys. The default 2 MiB reader cache
    # thrashes on a million-row catalog even when generation used a bounded
    # larger cache. Keep the same explicit limit for readers and writers.
    connection.execute("PRAGMA cache_size=-131072")
    state = manifest["counts"]
    content = INITIAL_CANDIDATE_DIGEST
    count = 0
    for row in connection.execute("SELECT logic_id,structure_json,proposal_index FROM logics ORDER BY proposal_index"):
        content = _extend_logic(content, row)
        count += 1
    if content != state["logic_digest"] or count != state["logic_accepted"]:
        raise ValueError("logic structure catalog digest/count mismatch")
    variants = manifest["variants_per_logic"]
    if state["accepted"] != count * variants:
        raise ValueError("logic and parameter instance counts are inconsistent")
    invalid = connection.execute(
        "SELECT 1 FROM candidates c LEFT JOIN logics l ON c.logic_id=l.logic_id "
        "WHERE l.logic_id IS NULL OR json_extract(c.parameters_json,'$.logic') != "
        "json(l.structure_json) LIMIT 1"
    ).fetchone()
    bad_count = connection.execute(
        "SELECT logic_id FROM candidates GROUP BY logic_id HAVING COUNT(*) != ? LIMIT 1", (variants,)
    ).fetchone()
    if invalid or bad_count:
        raise ValueError("logic/candidate membership or parameter variant count mismatch")


def generate_compositions(program, output, *, count, seed, resume, max_proposals, variants_per_logic, fingerprint):
    from .candidate_catalog import GENERATION_SCHEMA

    if count > program.capacity:
        raise ValueError(f"target {count} exceeds raw structure capacity {program.capacity}")
    output.mkdir(parents=True, exist_ok=True)
    snapshot = output / "batch_source.py"
    if snapshot.exists() and file_sha256(snapshot) != program.source_sha256:
        raise ValueError("frozen batch source differs")
    if not snapshot.exists():
        snapshot.write_bytes(program.source_bytes)
    db = sqlite3.connect(output / "candidates.sqlite")
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA cache_size=-131072")  # Bounded writer page cache; independent of candidate count.
        db.execute("PRAGMA temp_store=FILE")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS logics(
                logic_id TEXT PRIMARY KEY, structure_json TEXT NOT NULL, proposal_index INTEGER NOT NULL UNIQUE);
            CREATE TABLE IF NOT EXISTS candidates(
                seq INTEGER PRIMARY KEY, candidate_id TEXT NOT NULL UNIQUE,
                feature_group TEXT NOT NULL, parameters_json TEXT NOT NULL,
                proposal_index INTEGER NOT NULL UNIQUE, logic_id TEXT NOT NULL);
        """)
        previous = db.execute("SELECT value FROM metadata WHERE key='generation'").fetchone()
        state = (
            json.loads(previous[0])
            if previous
            else {
                "fingerprint": fingerprint,
                "cursor": 0,
                "accepted": 0,
                "logic_accepted": 0,
                "rejected": 0,
                "duplicates": 0,
                "candidate_digest": INITIAL_CANDIDATE_DIGEST,
                "logic_digest": INITIAL_CANDIDATE_DIGEST,
            }
        )
        if state["fingerprint"] != fingerprint:
            raise ValueError("source, target, seed, variant count or generation protocol changed; use a new output")
        if previous and not resume:
            raise ValueError("generation already exists; use --resume")
        if previous:
            verify_candidate_catalog(
                db, fingerprint=fingerprint, expected_count=state["accepted"], expected_digest=state["candidate_digest"]
            )
            verify_logic_catalog(db, {"counts": state, "variants_per_logic": variants_per_logic})
        if state["logic_accepted"] < count:
            # These are derived query indexes, not uniqueness constraints.
            # Bulk-build once at completion instead of random updates per row.
            db.execute("DROP INDEX IF EXISTS candidates_by_feature")
            db.execute("DROP INDEX IF EXISTS candidates_by_logic")
        inspected = 0
        while state["logic_accepted"] < count and state["cursor"] < program.capacity:
            if max_proposals is not None and inspected >= max_proposals:
                break
            with db:
                # SAVEPOINT must be nested in an actual outer transaction:
                # otherwise RELEASE commits candidates before the cursor/state.
                db.execute("BEGIN IMMEDIATE")
                for _ in range(10000):
                    if state["logic_accepted"] >= count or state["cursor"] >= program.capacity:
                        break
                    if max_proposals is not None and inspected >= max_proposals:
                        break
                    cursor = state["cursor"]
                    state["cursor"] += 1
                    inspected += 1
                    logic = program.composition.space.unrank(_permuted(cursor, program.capacity, f"{seed}:structure"))
                    logic_id = program.composition.space.logic_id(logic)
                    if logic["buy"] == {"constant": False}:
                        state["rejected"] += 1
                        continue
                    if db.execute("SELECT 1 FROM logics WHERE logic_id=?", (logic_id,)).fetchone():
                        state["duplicates"] += 1
                        continue
                    # A single accepted instance needs no partial rollback.
                    # Per-logic savepoints otherwise journal the same index
                    # pages millions of times inside the outer transaction.
                    if variants_per_logic > 1:
                        db.execute("SAVEPOINT one_logic")
                    accepted = 0
                    candidate_digest = state["candidate_digest"]
                    for payload in program.composition.variants(logic, seed=seed, logic_id=logic_id):
                        if not program.accepts(payload):
                            continue
                        candidate_id = program.candidate_id(payload)
                        group = program.feature_group(payload)
                        encoded = expression_key(payload)
                        proposal = cursor * variants_per_logic + accepted
                        inserted = db.execute(
                            "INSERT INTO candidates(candidate_id,feature_group,parameters_json,proposal_index,logic_id) "
                            "VALUES (?,?,?,?,?)",
                            (candidate_id, group, encoded, proposal, logic_id),
                        )
                        candidate_digest = extend_candidate_digest(
                            candidate_digest, (inserted.lastrowid, candidate_id, group, encoded, proposal)
                        )
                        accepted += 1
                        if accepted == variants_per_logic:
                            break
                    if accepted != variants_per_logic:
                        if variants_per_logic > 1:
                            db.execute("ROLLBACK TO one_logic")
                        state["rejected"] += 1
                    else:
                        structure_json = expression_key(logic)
                        db.execute("INSERT INTO logics VALUES (?,?,?)", (logic_id, structure_json, cursor))
                        state["logic_digest"] = _extend_logic(state["logic_digest"], (logic_id, structure_json, cursor))
                        state["logic_accepted"] += 1
                        state["accepted"] += accepted
                        state["candidate_digest"] = candidate_digest
                    if variants_per_logic > 1:
                        db.execute("RELEASE one_logic")
                db.execute("INSERT OR REPLACE INTO metadata VALUES ('generation',?)", (canonical(state),))
            write_json(output / "generation_progress.json", state)
        if file_sha256(program.path) != program.source_sha256:
            raise ValueError("source changed during generation")
        completed = state["logic_accepted"] == count
        status = "completed" if completed else "exhausted" if state["cursor"] == program.capacity else "interrupted"
        manifest = {
            "schema_version": GENERATION_SCHEMA,
            "status": status,
            "fingerprint": fingerprint,
            "candidate_digest": state["candidate_digest"],
            "program": program.identity,
            "source_sha256": program.source_sha256,
            "source_file": snapshot.name,
            "name": program.name,
            "requested_count": count * variants_per_logic,
            "requested_logic_count": count,
            "variants_per_logic": variants_per_logic,
            "count_unit": program.count_unit,
            "seed": seed,
            "raw_capacity": program.capacity,
            "feature_parameters": list(program.feature_names),
            "capabilities": program.spec.get("capabilities", []),
            "counts": state,
            "deduplication": "normalized_typed_structure_within_frozen_source_owner",
            "backtests_executed": 0,
        }
        if completed:
            db.execute("CREATE INDEX IF NOT EXISTS candidates_by_feature ON candidates(feature_group, seq)")
            db.execute("CREATE INDEX IF NOT EXISTS candidates_by_logic ON candidates(logic_id, seq)")
            verify_candidate_catalog(
                db, fingerprint=fingerprint, expected_count=state["accepted"], expected_digest=state["candidate_digest"]
            )
            verify_logic_catalog(db, manifest)
        write_json(output / "manifest.json", manifest)
        if status == "exhausted":
            raise ValueError(
                f"valid structure space exhausted at {state['logic_accepted']}/{count}; parameter variants do not pad the target"
            )
        return manifest
    finally:
        db.close()
