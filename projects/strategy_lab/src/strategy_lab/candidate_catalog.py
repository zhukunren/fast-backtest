"""Logical identity of a generated candidate catalog, independent of SQLite layout."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .identity import canonical, digest, file_sha256
from .program import BatchProgram

GENERATION_SCHEMA = 2
INITIAL_CANDIDATE_DIGEST = digest({"schema": "ordered-candidates-v1"})


def extend_candidate_digest(previous: str, row) -> str:
    seq, candidate_id, feature_group, parameters_json, proposal_index = row
    payload = {
        "seq": seq,
        "candidate_id": candidate_id,
        "feature_group": feature_group,
        "parameters": json.loads(parameters_json),
        "proposal_index": proposal_index,
    }
    # parameters came from json.loads, so no Path/Enum/numpy normalization is
    # needed here. Preserve exactly the existing canonical digest protocol.
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(bytes.fromhex(previous) + encoded.encode("utf-8")).hexdigest()


def candidate_binding(manifest: dict) -> dict:
    if manifest.get("schema_version") != GENERATION_SCHEMA or manifest.get("status") != "completed":
        raise ValueError("candidate catalog requires completed generation schema 2; regenerate into a new directory")
    count = manifest.get("requested_count")
    fingerprint = manifest.get("fingerprint")
    content = manifest.get("candidate_digest")
    if type(count) is not int or count < 1 or manifest.get("counts", {}).get("accepted") != count:
        raise ValueError("candidate manifest count is invalid")
    if any(not isinstance(value, str) or len(value) != 64 for value in (fingerprint, content)):
        raise ValueError("candidate manifest is missing its generation/content identity")
    return {"schema_version": GENERATION_SCHEMA, "fingerprint": fingerprint, "count": count, "digest": content}


def verify_candidate_catalog(connection, *, fingerprint: str, expected_count: int, expected_digest: str) -> None:
    row = connection.execute("SELECT value FROM metadata WHERE key='generation'").fetchone()
    state = json.loads(row[0]) if row is not None else {}
    if (
        not isinstance(state, dict)
        or state.get("fingerprint") != fingerprint
        or state.get("accepted") != expected_count
        or state.get("candidate_digest") != expected_digest
    ):
        raise ValueError("candidate database generation identity differs from the manifest")
    content = INITIAL_CANDIDATE_DIGEST
    count = 0
    last_proposal = -1
    for row in connection.execute(
        "SELECT seq,candidate_id,feature_group,parameters_json,proposal_index FROM candidates ORDER BY seq"
    ):
        count += 1
        if row[0] != count or type(row[4]) is not int or row[4] <= last_proposal:
            raise ValueError("candidate catalog sequence/proposal order is invalid")
        last_proposal = row[4]
        content = extend_candidate_digest(content, row)
    if count != expected_count or content != expected_digest:
        raise ValueError("candidate catalog content/order digest differs from the manifest")


def verify_candidate_file(path: Path, manifest: dict) -> dict:
    binding = candidate_binding(manifest)
    connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        connection.execute("BEGIN")
        verify_candidate_catalog(
            connection,
            fingerprint=binding["fingerprint"],
            expected_count=binding["count"],
            expected_digest=binding["digest"],
        )
    finally:
        connection.close()
    return binding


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


def _extend_logic(previous, row):
    return hashlib.sha256(bytes.fromhex(previous) + canonical(list(row)).encode("utf-8")).hexdigest()
