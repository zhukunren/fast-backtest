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
from .native_catalog import CATALOG_SCHEMA, INITIAL_DIGEST, LEGACY_CATALOG_SCHEMA, extend_digest, verify_database
from .native_module import COUNT_UNIT, LEGACY_PROGRAM_SCHEMA, NativeModuleProgram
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
    variants_per_assembly=1,
):
    from core.output_lock import output_run_lock

    if type(count) is not int or count < 1 or type(seed) is not int:
        raise ValueError("count must be positive and seed must be an integer")
    if type(variants_per_assembly) is not int or variants_per_assembly < 1:
        raise ValueError("variants_per_assembly must be positive")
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
                variants_per_assembly=variants_per_assembly,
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


def generation_fingerprint(program, count, seed, runtime, *, schema=CATALOG_SCHEMA, variants=1):
    payload = {"schema": schema, "program": program.identity, "count": count, "seed": seed, "runtime": runtime}
    if schema == CATALOG_SCHEMA:
        payload["variants_per_assembly"] = variants
    return digest(payload)


def _generate(source, output, *, count, seed, resume, max_proposals, workers, budget, variants_per_assembly):
    members = [
        path
        for path in sorted(output.iterdir(), key=lambda p: p.name.casefold())
        if path.name != ".backtest_output.lock"
    ]
    if members and not resume:
        raise ValueError("output must be new/empty; use --resume")
    if resume and not (output / "candidates.sqlite").is_file():
        raise ValueError("--resume requires an existing native candidate database")
    if resume:
        with sqlite3.connect((output / "candidates.sqlite").as_uri() + "?mode=ro", uri=True) as existing:
            checkpoint = existing.execute("SELECT value FROM metadata WHERE key='generation'").fetchone()
            if checkpoint is None or json.loads(checkpoint[0]).get("catalog_schema") != CATALOG_SCHEMA:
                raise ValueError(
                    "legacy native catalog: preserve it; resume under its original runtime or generate a new v3 batch"
                )
    if resume and (output / "manifest.json").exists():
        previous_manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
        if previous_manifest.get("schema") != CATALOG_SCHEMA:
            raise ValueError(
                "legacy native catalogs retain their original identity; resume with the original runtime or generate a new v3 directory"
            )
    program = NativeModuleProgram(source)
    budget.check(force=True)
    if count > program.capacity:
        raise ValueError(f"target {count} exceeds raw native assembly capacity {program.capacity}")
    runtime = runtime_identity()
    fingerprint = generation_fingerprint(program, count, seed, runtime, variants=variants_per_assembly)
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
                seq INTEGER PRIMARY KEY,candidate_id TEXT NOT NULL UNIQUE,assembly_id TEXT NOT NULL REFERENCES assemblies(assembly_id),
                selection_json TEXT NOT NULL,parameters_json TEXT NOT NULL,contract_hash TEXT NOT NULL,plan_hash TEXT NOT NULL,
                proposal_index INTEGER NOT NULL,variant_index INTEGER NOT NULL,description_json TEXT NOT NULL,
                UNIQUE(assembly_id,variant_index),UNIQUE(proposal_index,variant_index));
            CREATE TABLE IF NOT EXISTS rejections(proposal_index INTEGER NOT NULL,parameter_index INTEGER NOT NULL,reason TEXT NOT NULL,
                PRIMARY KEY(proposal_index,parameter_index));
            CREATE TABLE IF NOT EXISTS shortfalls(proposal_index INTEGER PRIMARY KEY,valid_instances INTEGER NOT NULL,
                requested_instances INTEGER NOT NULL,reason TEXT NOT NULL);
        """)
        previous = db.execute("SELECT value FROM metadata WHERE key='generation'").fetchone()
        if resume and previous is None:
            raise ValueError("native generation checkpoint is missing")
        state = (
            json.loads(previous[0])
            if previous
            else {
                "fingerprint": fingerprint,
                "catalog_schema": CATALOG_SCHEMA,
                "variants_per_assembly": variants_per_assembly,
                "cursor": 0,
                "accepted": 0,
                "assembly_accepted": 0,
                "rejected": 0,
                "duplicates": 0,
                "parameter_rejections": 0,
                "candidate_digest": INITIAL_DIGEST,
                "assembly_digest": INITIAL_DIGEST,
                "rejection_digest": INITIAL_DIGEST,
                "shortfall_digest": INITIAL_DIGEST,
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
        proposal_compile_sec = 0.0
        with NativeCompilationPool(frozen_program, runtime, workers) as pool:
            proposals = iter(pool.proposals(state["cursor"], stop, seed, variants_per_assembly))
            finished = False
            while state["assembly_accepted"] < count and not finished:
                budget.check()
                with db:
                    for _ in range(1000):
                        if state["assembly_accepted"] >= count:
                            break
                        item = next(proposals, None)
                        if item is None:
                            finished = True
                            break
                        cursor, candidates, rejected, compile_sec = item
                        proposal_compile_sec += compile_sec
                        if cursor != state["cursor"]:
                            raise ValueError("native worker proposal order differs")
                        state["cursor"] += 1
                        for parameter_index, reason in rejected:
                            db.execute("INSERT INTO rejections VALUES (?,?,?)", (cursor, parameter_index, reason))
                            state["parameter_rejections"] += 1
                            state["rejection_digest"] = extend_digest(
                                state["rejection_digest"], (cursor, parameter_index, reason)
                            )
                        if len(candidates) != variants_per_assembly:
                            state["rejected"] += 1
                            shortfall = (
                                cursor,
                                len(candidates),
                                variants_per_assembly,
                                "insufficient legal active parameter instances",
                            )
                            db.execute("INSERT INTO shortfalls VALUES (?,?,?,?)", shortfall)
                            state["shortfall_digest"] = extend_digest(state["shortfall_digest"], shortfall)
                            continue
                        candidate = candidates[0]
                        encoded_structure = canonical(candidate["structure"])
                        encoded_description = canonical(candidate["description"])
                        inserted = db.execute(
                            "INSERT OR IGNORE INTO assemblies VALUES (?,?,?)",
                            (candidate["assembly_id"], encoded_structure, encoded_description),
                        )
                        if not inserted.rowcount:
                            state["duplicates"] += 1
                            continue
                        for variant_index, candidate in enumerate(candidates):
                            row = (
                                state["accepted"] + 1,
                                candidate["candidate_id"],
                                candidate["assembly_id"],
                                canonical(candidate["selection"]),
                                canonical(candidate["parameters"]),
                                candidate["contract_hash"],
                                candidate["plan_hash"],
                                cursor,
                                variant_index,
                                canonical(candidate["description"]),
                            )
                            db.execute("INSERT INTO candidates VALUES (?,?,?,?,?,?,?,?,?,?)", row)
                            state["candidate_digest"] = extend_digest(state["candidate_digest"], row)
                            state["assembly_digest"] = extend_digest(
                                state["assembly_digest"], (row[0], row[2], encoded_structure, encoded_description)
                            )
                            state["accepted"] += 1
                        state["assembly_accepted"] += 1
                    db.execute("INSERT OR REPLACE INTO metadata VALUES ('generation',?)", (canonical(state),))
                write_json(output / "generation_progress.json", state)
        budget.check(force=True)
        if file_sha256(program.path) != program.source_sha256 or runtime_identity() != runtime:
            raise ValueError("source or runtime changed during native generation")
        completed = state["assembly_accepted"] == count
        status = "completed" if completed else "exhausted" if state["cursor"] == program.capacity else "interrupted"
        # Independent recompilation is also exposed as audit-module; generation verifies the stored chain here.
        verify_started = time.perf_counter()
        verify_database(db, state, program, reconstruct=False)
        verify_sec = time.perf_counter() - verify_started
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
            "requested_instance_count": count * variants_per_assembly,
            "seed": seed,
            "raw_capacity": program.capacity,
            "count_unit": COUNT_UNIT,
            "counts": state,
            "candidate_digest": state["candidate_digest"],
            "assembly_digest": state["assembly_digest"],
            "compilation_workers": workers,
            "sqlite_page_cache_mib": 64,
            "timings_sec": {
                "consumed_proposal_compile_sum": proposal_compile_sec,
                "final_catalog_identity_validation": verify_sec,
            },
            "timing_scope": "this invocation; proposal compilation includes validation and overlaps across compilation workers; not batch wall time",
            "native_compilations_accepted": state["accepted"],
            "parameter_instances_per_assembly": variants_per_assembly,
            "backtests_executed": 0,
            "batch_execution_adapter_integrated": True,
            "program_identity_protocol": program.protocol,
            "author_protocol": {"kind": "MODULE_SPEC", "schema_version": 1},
            "deduplication_scope": "source-backed declared effective function wiring + native contract shape; numeric parameters excluded; not Python equivalence proof",
        }
        write_json(output / "manifest.json", manifest)
        if status == "exhausted":
            raise ValueError(
                f"effective native assembly space exhausted at {state['assembly_accepted']}/{count}; "
                f"{state['rejected']} proposals had insufficient legal instances; parameter variants cannot pad count"
            )
        return manifest
    finally:
        db.close()


def read_native(directory, *, verify=True, require_current_runtime=True):
    """Read v2/v3 without rewriting their sources, metadata or identities."""
    directory = Path(directory).resolve()
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    schema = manifest.get("schema")
    if schema not in {LEGACY_CATALOG_SCHEMA, CATALOG_SCHEMA} or manifest.get("status") != "completed":
        raise ValueError("requires a completed native-module v2/v3 catalog")
    if manifest.get("kind") != "native_module_candidates" or manifest.get("source_file") != "module_source.py":
        raise ValueError("unexpected native catalog source/protocol")
    source = directory / "module_source.py"
    if file_sha256(source) != manifest["source_sha256"]:
        raise ValueError("frozen native source identity mismatch")
    options = {"protocol": LEGACY_PROGRAM_SCHEMA} if schema == LEGACY_CATALOG_SCHEMA else {}
    program = NativeModuleProgram(source, **options)
    expected = generation_fingerprint(
        program,
        manifest["requested_count"],
        manifest["seed"],
        manifest["runtime"],
        schema=schema,
        variants=manifest.get("parameter_instances_per_assembly", 1),
    )
    if manifest["program"] != program.identity or manifest["fingerprint"] != expected:
        raise ValueError("native program/generation identity mismatch")
    if require_current_runtime and manifest["runtime"] != runtime_identity():
        raise ValueError("native runtime changed; keep the old catalog and generate a new batch")
    if verify:
        with sqlite3.connect((directory / "candidates.sqlite").as_uri() + "?mode=ro", uri=True) as db:
            db.execute("BEGIN")
            verify_native_snapshot(db, manifest, program)
    return manifest, program


def verify_native_snapshot(db, manifest, program, *, reconstruct=False, pool=None, progress=None):
    stored = db.execute("SELECT value FROM metadata WHERE key='generation'").fetchone()
    expected_count = manifest.get("requested_instance_count", manifest["requested_count"])
    if (
        stored is None
        or json.loads(stored[0]) != manifest["counts"]
        or manifest["counts"]["accepted"] != expected_count
        or manifest["candidate_digest"] != manifest["counts"]["candidate_digest"]
        or manifest.get("assembly_digest") != manifest["counts"]["assembly_digest"]
        or manifest.get("count_unit") != COUNT_UNIT
    ):
        raise ValueError("native manifest and database checkpoint differ")
    if manifest["schema"] == CATALOG_SCHEMA and (
        manifest["counts"].get("catalog_schema") != CATALOG_SCHEMA
        or manifest["counts"].get("assembly_accepted") != manifest["requested_count"]
        or manifest["counts"].get("variants_per_assembly") != manifest["parameter_instances_per_assembly"]
        or expected_count != manifest["requested_count"] * manifest["parameter_instances_per_assembly"]
    ):
        raise ValueError("native assembly/instance manifest counts differ")
    return verify_database(db, manifest["counts"], program, reconstruct=reconstruct, pool=pool, progress=progress)


def audit_native(directory, *, workers=1, memory_budget_mb=8192, min_free_memory_mb=512):
    from core.output_lock import output_run_lock

    directory = Path(directory).resolve()
    budget = NativeMemoryBudget(memory_budget_mb, min_free_memory_mb)
    budget.check(force=True)
    with output_run_lock(directory, purpose="native_module_audit"):
        manifest, program = read_native(directory, verify=False)
        source = directory / "module_source.py"
        runtime = runtime_identity()
        started = time.perf_counter()
        db = sqlite3.connect((directory / "candidates.sqlite").as_uri() + "?mode=ro", uri=True)
        try:
            db.execute("BEGIN")

            def progress(value):
                budget.check()
                write_json(
                    directory / "audit_progress.json",
                    {
                        "reconstructed": value,
                        "total": manifest["counts"]["accepted"],
                        "wall_sec": time.perf_counter() - started,
                        "workers": workers,
                    },
                )

            with NativeCompilationPool(program, runtime, workers) as pool:
                count = verify_native_snapshot(db, manifest, program, reconstruct=True, pool=pool, progress=progress)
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
