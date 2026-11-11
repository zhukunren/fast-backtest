from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .candidate_catalog import (
    GENERATION_SCHEMA,
    INITIAL_CANDIDATE_DIGEST,
    extend_candidate_digest,
    verify_candidate_catalog,
    verify_candidate_file,
)
from .identity import canonical, digest, file_sha256, write_json
from .program import BatchProgram


def generate(source: Path, output: Path, **options):
    from core.output_lock import output_run_lock

    output = Path(output).resolve()
    with output_run_lock(output, purpose="strategy_lab_generation"):
        return _generate(source, output, **options)


def _generate(
    source: Path,
    output: Path,
    *,
    count: int,
    seed: int = 0,
    resume: bool = False,
    max_proposals: int | None = None,
    variants_per_logic: int = 1,
):
    if type(count) is not int or count < 1:
        raise ValueError("count must be positive")
    output = Path(output).resolve()
    if (
        output.exists()
        and not resume
        and any(
            path.name != ".backtest_output.lock" for path in sorted(output.iterdir(), key=lambda p: p.name.casefold())
        )
    ):
        raise ValueError("output must be new/empty; use --resume for an existing generation")
    if resume and not (output / "candidates.sqlite").is_file():
        raise ValueError("--resume requires an existing candidates.sqlite")
    program = BatchProgram(source)
    if type(variants_per_logic) is not int or variants_per_logic < 1:
        raise ValueError("variants_per_logic must be positive")
    if max_proposals is not None and (type(max_proposals) is not int or max_proposals < 1):
        raise ValueError("max_proposals must be positive")
    if program.composition is not None:
        from .composition_generation import generate_compositions

        fingerprint = generation_fingerprint(
            program, count * variants_per_logic, seed, logic_count=count, variants_per_logic=variants_per_logic
        )
        return generate_compositions(
            program,
            output,
            count=count,
            seed=seed,
            resume=resume,
            max_proposals=max_proposals,
            variants_per_logic=variants_per_logic,
            fingerprint=fingerprint,
        )
    if variants_per_logic != 1:
        raise ValueError("variants_per_logic requires a composition source (BATCH_SPEC schema 2)")
    if count > program.capacity:
        raise ValueError(f"target {count} exceeds raw parameter capacity {program.capacity}")
    fingerprint = generation_fingerprint(program, count, seed)
    output.mkdir(parents=True, exist_ok=True)
    snapshot = output / "batch_source.py"
    if snapshot.exists():
        if file_sha256(snapshot) != program.source_sha256:
            raise ValueError("frozen batch source differs")
    else:
        snapshot.write_bytes(program.source_bytes)
    db = sqlite3.connect(output / "candidates.sqlite")
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS candidates(
                seq INTEGER PRIMARY KEY, candidate_id TEXT NOT NULL UNIQUE,
                feature_group TEXT NOT NULL, parameters_json TEXT NOT NULL,
                proposal_index INTEGER NOT NULL UNIQUE
            );
            CREATE INDEX IF NOT EXISTS candidates_by_feature ON candidates(feature_group, seq);
        """)
        previous = db.execute("SELECT value FROM metadata WHERE key='generation'").fetchone()
        state = (
            json.loads(previous[0])
            if previous
            else {
                "fingerprint": fingerprint,
                "cursor": 0,
                "accepted": 0,
                "rejected": 0,
                "duplicates": 0,
                "candidate_digest": INITIAL_CANDIDATE_DIGEST,
            }
        )
        if state["fingerprint"] != fingerprint:
            raise ValueError("source, target, seed or generation protocol changed; use a new output")
        if previous and not resume:
            raise ValueError("generation already exists; use --resume")
        if previous:
            verify_candidate_catalog(
                db,
                fingerprint=fingerprint,
                expected_count=state["accepted"],
                expected_digest=state["candidate_digest"],
            )
        inspected = 0
        while state["accepted"] < count and state["cursor"] < program.capacity:
            if max_proposals is not None and inspected >= max_proposals:
                break
            with db:
                for _ in range(1000):
                    if state["accepted"] == count or state["cursor"] == program.capacity:
                        break
                    if max_proposals is not None and inspected >= max_proposals:
                        break
                    cursor = state["cursor"]
                    parameters = program.proposal(cursor, seed)
                    state["cursor"] += 1
                    inspected += 1
                    if not program.accepts(parameters):
                        state["rejected"] += 1
                        continue
                    candidate_id = program.candidate_id(parameters)
                    feature_group = program.feature_group(parameters)
                    parameters_json = canonical(parameters)
                    inserted = db.execute(
                        "INSERT INTO candidates(candidate_id,feature_group,parameters_json,proposal_index) VALUES (?,?,?,?) "
                        "ON CONFLICT(candidate_id) DO NOTHING",
                        (
                            candidate_id,
                            feature_group,
                            parameters_json,
                            cursor,
                        ),
                    )
                    state["accepted" if inserted.rowcount else "duplicates"] += 1
                    if inserted.rowcount:
                        state["candidate_digest"] = extend_candidate_digest(
                            state["candidate_digest"],
                            (inserted.lastrowid, candidate_id, feature_group, parameters_json, cursor),
                        )
                db.execute("INSERT OR REPLACE INTO metadata VALUES ('generation',?)", (canonical(state),))
            write_json(output / "generation_progress.json", state)
        if file_sha256(program.path) != program.source_sha256:
            raise ValueError("source changed during generation")
        completed = state["accepted"] == count
        if completed:
            verify_candidate_catalog(
                db,
                fingerprint=fingerprint,
                expected_count=count,
                expected_digest=state["candidate_digest"],
            )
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
            "requested_count": count,
            "seed": seed,
            "raw_capacity": program.capacity,
            "feature_parameters": list(program.feature_names),
            "capabilities": program.spec.get("capabilities", []),
            "counts": state,
            "deduplication": "canonical_parameters_within_one_source_owner",
            "backtests_executed": 0,
        }
        write_json(output / "manifest.json", manifest)
        if status == "exhausted":
            raise ValueError(f"valid parameter space exhausted at {state['accepted']}/{count}")
        return manifest
    finally:
        db.close()


def generation_fingerprint(program, count, seed, *, logic_count=None, variants_per_logic=1):
    values = {
        "schema": GENERATION_SCHEMA,
        "program": program.identity,
        "count": count,
        "seed": seed,
        "enumerator": program.enumerator,
    }
    if program.composition is not None:
        values.update(logic_count=logic_count, variants_per_logic=variants_per_logic)
    return digest(values)


def read_batch(directory: Path) -> tuple[dict, BatchProgram]:
    directory = Path(directory).resolve()
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != GENERATION_SCHEMA or manifest.get("status") != "completed":
        raise ValueError(
            "batch generation must be complete and use schema 2; regenerate older batches in a new directory"
        )
    if manifest.get("source_file") != "batch_source.py":
        raise ValueError("unexpected batch source path")
    if file_sha256(directory / manifest["source_file"]) != manifest["source_sha256"]:
        raise ValueError("batch source identity mismatch")
    program = BatchProgram(directory / manifest["source_file"])
    if program.source_sha256 != manifest["source_sha256"] or program.identity != manifest["program"]:
        raise ValueError("batch source identity mismatch")
    expected = generation_fingerprint(
        program,
        manifest["requested_count"],
        manifest["seed"],
        logic_count=manifest.get("requested_logic_count"),
        variants_per_logic=manifest.get("variants_per_logic", 1),
    )
    if expected != manifest["fingerprint"] or manifest["counts"]["accepted"] != manifest["requested_count"]:
        raise ValueError("generation manifest identity/count mismatch")
    verify_candidate_file(directory / "candidates.sqlite", manifest)
    if program.composition is not None:
        from .composition_generation import verify_logic_catalog

        if (
            manifest.get("count_unit") != program.count_unit
            or manifest["counts"]["logic_accepted"] != manifest["requested_logic_count"]
        ):
            raise ValueError("structure count does not match completed generation manifest")
        with closing(
            sqlite3.connect((directory / "candidates.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
        ) as connection:
            connection.execute("BEGIN")
            verify_logic_catalog(connection, manifest)
    return manifest, program
