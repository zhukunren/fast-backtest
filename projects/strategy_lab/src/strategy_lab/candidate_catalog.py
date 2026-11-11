"""Logical identity of a generated candidate catalog, independent of SQLite layout."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from .identity import digest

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
