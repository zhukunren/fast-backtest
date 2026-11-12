"""Frozen native assembly catalogs with deterministic resume and full reconstruction."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

import psutil

from .engine import runtime_identity
from .identity import canonical, digest, file_sha256, write_json
from .native_catalog import CATALOG_SCHEMA, INITIAL_DIGEST, extend_digest, verify_database
from .native_module import COUNT_UNIT, NativeModuleProgram
from .native_pool import NativeCompilationPool
from .native_resources import NativeMemoryBudget


def generate_native(
    source,
    output,
    *,
    count,
    seed=0,
    resume=False,
    max_proposals=None,
    workers=1,
    memory_budget_mb=8192,
    min_free_memory_mb=512,
):
    from core.output_lock import output_run_lock

    if type(count) is not int or count < 1 or type(seed) is not int:
        raise ValueError("count must be positive and seed must be an integer")
    if type(workers) is not int or not 1 <= workers <= 64:
        raise ValueError("native workers must be between 1 and 64")
    if max_proposals is not None and (type(max_proposals) is not int or max_proposals < 1):
        raise ValueError("max_proposals must be positive")
    output = Path(output).resolve()
    budget = NativeMemoryBudget(memory_budget_mb, min_free_memory_mb)
    budget.check(force=True)
    process = psutil.Process()
    peak = [process.memory_info().rss]
    stopped = threading.Event()

    def sample():
        while not stopped.wait(0.02):
            peak[0] = max(peak[0], process.memory_info().rss)

    with output_run_lock(output, purpose="native_module_generation"):
        started = time.perf_counter()
        monitor = threading.Thread(target=sample, daemon=True)
        monitor.start()
        try:
            result = _generate(
                source,
                output,
                count=count,
                seed=seed,
                resume=resume,
                max_proposals=max_proposals,
                workers=workers,
                budget=budget,
            )
        finally:
            stopped.set()
            monitor.join()
            peak[0] = max(peak[0], process.memory_info().rss)
        measurement = {
            "wall_sec": time.perf_counter() - started,
            "sampled_peak_rss_bytes": peak[0],
            "sampling_interval_sec": 0.02,
            "scope": "this generation invocation; no market backtests",
            "rss_scope": "generator process only; CLI resource policy reports the whole process tree",
        }
        result["measurement"] = measurement
        write_json(output / "measurement.json", measurement)
        write_json(output / "manifest.json", result)
        return result


def _generate(source, output, *, count, seed, resume, max_proposals, workers, budget):
    members = [
        path
        for path in sorted(output.iterdir(), key=lambda p: p.name.casefold())
        if path.name != ".backtest_output.lock"
    ]
    if members and not resume:
        raise ValueError("output must be new/empty; use --resume")
    if resume and not (output / "candidates.sqlite").is_file():
        raise ValueError("--resume requires an existing native candidate database")
    program = NativeModuleProgram(source)
    budget.check(force=True)
    if count > program.capacity:
        raise ValueError(f"target {count} exceeds raw native assembly capacity {program.capacity}")
    runtime = runtime_identity()
    fingerprint = digest(
        {"schema": CATALOG_SCHEMA, "program": program.identity, "count": count, "seed": seed, "runtime": runtime}
    )
    snapshot = output / "module_source.py"
    if snapshot.exists():
        if file_sha256(snapshot) != program.source_sha256:
            raise ValueError("frozen native source identity differs")
    else:
        snapshot.write_bytes(program.source_bytes)
    db = sqlite3.connect(output / "candidates.sqlite")
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA cache_size=-65536")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS assemblies(assembly_id TEXT PRIMARY KEY,structure_json TEXT NOT NULL,description_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS candidates(
                seq INTEGER PRIMARY KEY,candidate_id TEXT NOT NULL UNIQUE,assembly_id TEXT NOT NULL UNIQUE REFERENCES assemblies(assembly_id),
                selection_json TEXT NOT NULL,parameters_json TEXT NOT NULL,contract_hash TEXT NOT NULL,plan_hash TEXT NOT NULL,
                proposal_index INTEGER NOT NULL UNIQUE);
            CREATE TABLE IF NOT EXISTS rejections(proposal_index INTEGER NOT NULL,parameter_index INTEGER NOT NULL,reason TEXT NOT NULL,
                PRIMARY KEY(proposal_index,parameter_index));
        """)
        previous = db.execute("SELECT value FROM metadata WHERE key='generation'").fetchone()
        if resume and previous is None:
            raise ValueError("native generation checkpoint is missing")
        state = (
            json.loads(previous[0])
            if previous
            else {
                "fingerprint": fingerprint,
                "cursor": 0,
                "accepted": 0,
                "rejected": 0,
                "duplicates": 0,
                "parameter_rejections": 0,
                "candidate_digest": INITIAL_DIGEST,
                "assembly_digest": INITIAL_DIGEST,
                "rejection_digest": INITIAL_DIGEST,
            }
        )
        if state["fingerprint"] != fingerprint:
            raise ValueError("native source, target, seed, runtime or protocol changed; use a new output")
        if previous:
            recovery_started = time.perf_counter()
            verify_database(db, state, program, reconstruct=False, progress=lambda _: budget.check())
            write_json(
                output / "recovery_verification.json",
                {
                    "verified_content_rows": state["accepted"],
                    "recompiled_prefix_rows": 0,
                    "source_runtime_fingerprint_checked": True,
                    "assembly_payload_digest_checked": True,
                    "wall_sec": time.perf_counter() - recovery_started,
                },
            )
        else:
            with db:
                db.execute("INSERT INTO metadata VALUES ('generation',?)", (canonical(state),))
        stop = min(program.capacity, state["cursor"] + max_proposals) if max_proposals is not None else program.capacity
        # All workers read the exact frozen snapshot, not a mutable author path.
        frozen_program = NativeModuleProgram(snapshot)
        with NativeCompilationPool(frozen_program, runtime, workers) as pool:
            proposals = iter(pool.proposals(state["cursor"], stop, seed))
            finished = False
            while state["accepted"] < count and not finished:
                budget.check()
                with db:
                    for _ in range(1000):
                        if state["accepted"] >= count:
                            break
                        item = next(proposals, None)
                        if item is None:
                            finished = True
                            break
                        cursor, candidate, rejected = item
                        if cursor != state["cursor"]:
                            raise ValueError("native worker proposal order differs")
                        state["cursor"] += 1
                        for parameter_index, reason in rejected:
                            db.execute("INSERT INTO rejections VALUES (?,?,?)", (cursor, parameter_index, reason))
                            state["parameter_rejections"] += 1
                            state["rejection_digest"] = extend_digest(
                                state["rejection_digest"], (cursor, parameter_index, reason)
                            )
                        if candidate is None:
                            state["rejected"] += 1
                            continue
                        encoded_structure = canonical(candidate["structure"])
                        encoded_description = canonical(candidate["description"])
                        inserted = db.execute(
                            "INSERT OR IGNORE INTO assemblies VALUES (?,?,?)",
                            (candidate["assembly_id"], encoded_structure, encoded_description),
                        )
                        if not inserted.rowcount:
                            state["duplicates"] += 1
                            continue
                        row = (
                            state["accepted"] + 1,
                            candidate["candidate_id"],
                            candidate["assembly_id"],
                            canonical(candidate["selection"]),
                            canonical(candidate["parameters"]),
                            candidate["contract_hash"],
                            candidate["plan_hash"],
                            cursor,
                        )
                        db.execute("INSERT INTO candidates VALUES (?,?,?,?,?,?,?,?)", row)
                        state["candidate_digest"] = extend_digest(state["candidate_digest"], row)
                        state["assembly_digest"] = extend_digest(
                            state["assembly_digest"], (row[0], row[2], encoded_structure, encoded_description)
                        )
                        state["accepted"] += 1
                    db.execute("INSERT OR REPLACE INTO metadata VALUES ('generation',?)", (canonical(state),))
                write_json(output / "generation_progress.json", state)
        budget.check(force=True)
        if file_sha256(program.path) != program.source_sha256 or runtime_identity() != runtime:
            raise ValueError("source or runtime changed during native generation")
        completed = state["accepted"] == count
        status = "completed" if completed else "exhausted" if state["cursor"] == program.capacity else "interrupted"
        # Independent recompilation is also exposed as audit-module; generation verifies the stored chain here.
        verify_database(db, state, program, reconstruct=False)
        manifest = {
            "schema": CATALOG_SCHEMA,
            "kind": "native_module_candidates",
            "status": status,
            "fingerprint": fingerprint,
            "program": program.identity,
            "source_sha256": program.source_sha256,
            "source_file": snapshot.name,
            "runtime": runtime,
            "name": program.name,
            "requested_count": count,
            "seed": seed,
            "raw_capacity": program.capacity,
            "count_unit": COUNT_UNIT,
            "counts": state,
            "candidate_digest": state["candidate_digest"],
            "assembly_digest": state["assembly_digest"],
            "compilation_workers": workers,
            "sqlite_page_cache_mib": 64,
            "native_compilations_accepted": state["accepted"],
            "parameter_instances_per_assembly": 1,
            "backtests_executed": 0,
            "batch_execution_adapter_integrated": False,
            "deduplication_scope": "source-backed declared effective function wiring + native contract shape; numeric parameters excluded; not Python equivalence proof",
        }
        write_json(output / "manifest.json", manifest)
        if status == "exhausted":
            raise ValueError(
                f"effective native assembly space exhausted at {state['accepted']}/{count}; parameter variants cannot pad count"
            )
        return manifest
    finally:
        db.close()


def audit_native(directory, *, workers=1, memory_budget_mb=8192, min_free_memory_mb=512):
    from core.output_lock import output_run_lock

    directory = Path(directory).resolve()
    budget = NativeMemoryBudget(memory_budget_mb, min_free_memory_mb)
    budget.check(force=True)
    with output_run_lock(directory, purpose="native_module_audit"):
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        if (
            manifest.get("schema") != CATALOG_SCHEMA
            or manifest.get("status") != "completed"
            or manifest.get("source_file") != "module_source.py"
        ):
            raise ValueError("audit requires a completed native-module catalog")
        source = directory / "module_source.py"
        if file_sha256(source) != manifest["source_sha256"]:
            raise ValueError("frozen native source identity mismatch")
        program = NativeModuleProgram(source)
        runtime = runtime_identity()
        expected = digest(
            {
                "schema": CATALOG_SCHEMA,
                "program": program.identity,
                "count": manifest["requested_count"],
                "seed": manifest["seed"],
                "runtime": runtime,
            }
        )
        if (
            manifest["program"] != program.identity
            or manifest["runtime"] != runtime
            or manifest["fingerprint"] != expected
        ):
            raise ValueError("native program/runtime/generation identity mismatch")
        started = time.perf_counter()
        db = sqlite3.connect((directory / "candidates.sqlite").as_uri() + "?mode=ro", uri=True)
        try:
            db.execute("BEGIN")
            stored = db.execute("SELECT value FROM metadata WHERE key='generation'").fetchone()
            if (
                stored is None
                or json.loads(stored[0]) != manifest["counts"]
                or manifest["counts"]["accepted"] != manifest["requested_count"]
                or manifest["candidate_digest"] != manifest["counts"]["candidate_digest"]
                or manifest.get("assembly_digest") != manifest["counts"]["assembly_digest"]
                or manifest.get("count_unit") != COUNT_UNIT
            ):
                raise ValueError("native manifest and database checkpoint differ")

            def progress(value):
                budget.check()
                write_json(
                    directory / "audit_progress.json",
                    {
                        "reconstructed": value,
                        "total": manifest["requested_count"],
                        "wall_sec": time.perf_counter() - started,
                        "workers": workers,
                    },
                )

            with NativeCompilationPool(program, runtime, workers) as pool:
                count = verify_database(db, manifest["counts"], program, pool=pool, progress=progress)
            unique = db.execute(
                "SELECT COUNT(DISTINCT assembly_id),COUNT(DISTINCT candidate_id) FROM candidates"
            ).fetchone()
        finally:
            db.close()
        if file_sha256(source) != program.source_sha256 or runtime_identity() != runtime:
            raise ValueError("source or runtime changed during native audit")
        result = {
            "ok": True,
            "status": "passed",
            "rows_reconstructed_and_compiled": count,
            "unique_assemblies": unique[0],
            "unique_parameter_instances": unique[1],
            "count_unit": COUNT_UNIT,
            "source_sha256": program.source_sha256,
            "wall_sec": time.perf_counter() - started,
            "backtests_executed": 0,
            "compilation_workers": workers,
            "assembly_payload_digest_checked": True,
        }
        write_json(directory / "native_audit.json", result)
        return result
