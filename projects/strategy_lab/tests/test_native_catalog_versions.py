"""Versioned catalogs preserve v2 bytes/identity; new generation is v3 only."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from strategy_lab.candidates import open_candidates
from strategy_lab.identity import canonical, file_sha256, write_json
from strategy_lab.native_catalog import LEGACY_CATALOG_SCHEMA, LEGACY_INITIAL_DIGEST, extend_digest
from strategy_lab.native_generation import audit_native, generate_native, generation_fingerprint, read_native
from strategy_lab.native_module import COUNT_UNIT, LEGACY_PROGRAM_SCHEMA, NativeModuleProgram
from strategy_lab.native_resources import supervise_native

PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / "proposals/native_module/reference_module.py"


def freeze_v2(directory, runtime):
    """Construct the historical format using its original identity equations."""
    directory.mkdir()
    source = directory / "module_source.py"
    source.write_bytes(SOURCE.read_bytes())
    program = NativeModuleProgram(source, protocol=LEGACY_PROGRAM_SCHEMA)
    candidate = program.compile(program.module.DEFAULT_SELECTION, {})
    row = (
        1,
        candidate["candidate_id"],
        candidate["assembly_id"],
        canonical(candidate["selection"]),
        canonical(candidate["parameters"]),
        candidate["contract_hash"],
        candidate["plan_hash"],
        0,
    )
    structure, description = canonical(candidate["structure"]), canonical(candidate["description"])
    fingerprint = generation_fingerprint(program, 1, 0, runtime, schema=LEGACY_CATALOG_SCHEMA)
    state = {
        "fingerprint": fingerprint,
        "cursor": 1,
        "accepted": 1,
        "duplicates": 0,
        "rejected": 0,
        "parameter_rejections": 0,
        "candidate_digest": extend_digest(LEGACY_INITIAL_DIGEST, row),
        "assembly_digest": extend_digest(LEGACY_INITIAL_DIGEST, (1, candidate["assembly_id"], structure, description)),
        "rejection_digest": LEGACY_INITIAL_DIGEST,
    }
    with sqlite3.connect(directory / "candidates.sqlite") as db:
        db.executescript("""
            CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE assemblies(assembly_id TEXT PRIMARY KEY,structure_json TEXT,description_json TEXT);
            CREATE TABLE candidates(seq INTEGER PRIMARY KEY,candidate_id TEXT UNIQUE,assembly_id TEXT UNIQUE,selection_json TEXT,parameters_json TEXT,contract_hash TEXT,plan_hash TEXT,proposal_index INTEGER UNIQUE);
            CREATE TABLE rejections(proposal_index INTEGER,parameter_index INTEGER,reason TEXT);
        """)
        db.execute("INSERT INTO metadata VALUES ('generation',?)", (canonical(state),))
        db.execute("INSERT INTO assemblies VALUES (?,?,?)", (candidate["assembly_id"], structure, description))
        db.execute("INSERT INTO candidates VALUES (?,?,?,?,?,?,?,?)", row)
    manifest = {
        "schema": LEGACY_CATALOG_SCHEMA,
        "kind": "native_module_candidates",
        "status": "completed",
        "source_file": "module_source.py",
        "source_sha256": program.source_sha256,
        "program": program.identity,
        "runtime": runtime,
        "fingerprint": fingerprint,
        "requested_count": 1,
        "seed": 0,
        "counts": state,
        "candidate_digest": state["candidate_digest"],
        "assembly_digest": state["assembly_digest"],
        "count_unit": COUNT_UNIT,
    }
    write_json(directory / "manifest.json", manifest)
    return candidate


def test_v2_read_audit_and_runtime_rejection_preserve_original_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr("strategy_lab.native_generation.runtime_identity", lambda: {"fixture": 1})
    batch = tmp_path / "legacy"
    original = freeze_v2(batch, {"fixture": 1})
    before = {name: file_sha256(batch / name) for name in ("module_source.py", "candidates.sqlite", "manifest.json")}
    manifest, program = read_native(batch)
    assert program.protocol == LEGACY_PROGRAM_SCHEMA and manifest["schema"] == LEGACY_CATALOG_SCHEMA
    assert audit_native(batch)["rows_reconstructed_and_compiled"] == 1
    catalog = open_candidates(batch)
    with catalog.snapshot() as db:
        record = next(catalog.records(db))
    descriptor = catalog.adapter.build(
        {"candidate_id": record.candidate_id, "parameters": record.payload},
        features=None,
        context_identity="no-native-feature-cache",
    )
    assert descriptor.plan.plan_hash == original["plan_hash"]
    with pytest.raises(ValueError, match="legacy native catalog"):
        generate_native(SOURCE, batch, count=1, resume=True)
    assert before == {name: file_sha256(batch / name) for name in before}
    monkeypatch.setattr("strategy_lab.native_generation.runtime_identity", lambda: {"fixture": 2})
    with pytest.raises(ValueError, match="runtime changed"):
        read_native(batch)
    assert read_native(batch, require_current_runtime=False)[0]["schema"] == LEGACY_CATALOG_SCHEMA


def test_parallel_multi_instance_generation_and_audit_have_identical_order(tmp_path):
    serial, parallel = tmp_path / "serial", tmp_path / "parallel"
    generate_native(SOURCE, serial, count=6, seed=42, variants_per_assembly=3)
    result = supervise_native(
        "generate", source=SOURCE, output=parallel, count=6, seed=42, variants_per_assembly=3, workers=2
    )
    if result["status"] == "blocked_memory":
        pytest.skip(f"actual compilation resource admission: {result}")
    assert result["status"] == "completed"
    with (
        sqlite3.connect(serial / "candidates.sqlite") as left,
        sqlite3.connect(parallel / "candidates.sqlite") as right,
    ):
        assert list(left.execute("SELECT * FROM candidates ORDER BY seq")) == list(
            right.execute("SELECT * FROM candidates ORDER BY seq")
        )
    assert (
        json.loads((serial / "manifest.json").read_text(encoding="utf-8"))["candidate_digest"]
        == result["candidate_digest"]
    )
    assert supervise_native("audit", output=parallel, workers=2)["rows_reconstructed_and_compiled"] == 18
