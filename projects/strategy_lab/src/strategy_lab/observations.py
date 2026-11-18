"""Opt-in compressed account evidence, separate from the candidate catalog."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import zlib
from pathlib import Path

from .identity import canonical, digest


def save_observations(root, payload, *, candidate_id, task_id, context):
    from backtest.result.observations import (
        OBSERVATION_SCHEMA,
        fill_events_available,
        iter_daily_net_returns,
        iter_fill_events,
    )

    path = Path(root) / "observations.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=120)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS observations(evidence_id TEXT PRIMARY KEY, metadata_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS chunks(evidence_id TEXT NOT NULL,kind TEXT NOT NULL,seq INTEGER NOT NULL,
                payload BLOB NOT NULL,PRIMARY KEY(evidence_id,kind,seq));
        """)
        key = digest({"schema": OBSERVATION_SCHEMA, "candidate": candidate_id, "task": task_id, "context": context})
        metadata = {
            "schema": OBSERVATION_SCHEMA,
            "candidate_id": candidate_id,
            "context": context,
            "events_available": fill_events_available(payload),
        }
        with db:
            db.execute("DELETE FROM chunks WHERE evidence_id=?", (key,))
            for kind, chunks in (("returns", iter_daily_net_returns(payload)), ("events", iter_fill_events(payload))):
                content = hashlib.sha256()
                count = 0
                for seq, chunk in enumerate(chunks):
                    raw = canonical(chunk).encode("utf-8")
                    content.update(raw)
                    count += len(chunk)
                    db.execute("INSERT INTO chunks VALUES (?,?,?,?)", (key, kind, seq, zlib.compress(raw)))
                metadata[kind + "_digest"] = content.hexdigest()
                metadata[kind + "_count"] = count
            metadata["trade_count"] = (
                payload.metrics.actual_segment_trade_count if payload.metrics is not None else None
            )
            db.execute("INSERT OR REPLACE INTO observations VALUES (?,?)", (key, canonical(metadata)))
        return {"evidence_id": key, "digest": digest(metadata), **metadata}
    finally:
        db.close()


class ObservationResourceLimit(ValueError):
    pass


def read_observations(db, reference, *, start=None, end=None, max_rows=None, validate_only=False):
    from backtest.result.observations import OBSERVATION_SCHEMA

    row = db.execute(
        "SELECT metadata_json FROM observations WHERE evidence_id=?", (reference["evidence_id"],)
    ).fetchone()
    if row is None:
        raise ValueError("account observation evidence is missing")
    metadata = json.loads(row[0])
    if digest(metadata) != reference["digest"] or {k: reference.get(k) for k in metadata} != metadata:
        raise ValueError("account observation metadata identity differs")
    if metadata.get("schema") != OBSERVATION_SCHEMA:
        raise ValueError("unsupported account observation protocol")
    if max_rows is not None and metadata["returns_count"] + metadata["events_count"] > max_rows:
        raise ObservationResourceLimit("account observation exceeds the configured per-candidate row budget")
    result = {"metadata": metadata}
    for kind in ("returns", "events"):
        content = hashlib.sha256()
        count = 0
        output = []
        for expected_seq, (seq, blob) in enumerate(
            db.execute(
                "SELECT seq,payload FROM chunks WHERE evidence_id=? AND kind=? ORDER BY seq",
                (reference["evidence_id"], kind),
            )
        ):
            if seq != expected_seq:
                raise ValueError("account observation chunk order differs")
            raw = zlib.decompress(blob)
            content.update(raw)
            chunk = json.loads(raw)
            count += len(chunk)
            if not validate_only:
                output.extend(
                    item for item in chunk if (start is None or item[0] >= start) and (end is None or item[0] <= end)
                )
        if content.hexdigest() != metadata[kind + "_digest"] or count != metadata[kind + "_count"]:
            raise ValueError("account observation content digest/count differs")
        if not validate_only:
            result[kind] = output
    return result
