"""Frozen candidate readers and thin adapters into the existing account runner.

Payloads and their identity protocols remain owned by their authoring programs.
Only immutable inputs/compilation templates may outlive an individual strategy.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import ContextManager, Protocol

from .execution_adapters import BatchExecutionAdapter as BatchExecutionAdapter
from .execution_adapters import NativeExecutionAdapter as NativeExecutionAdapter
from .execution_adapters import execution_adapter


@dataclass(frozen=True)
class CandidateRecord:
    seq: int
    candidate_id: str
    feature_group: str
    payload: dict
    parent_id: str | None


class CandidateSource(Protocol):
    directory: Path
    manifest: dict
    binding: dict

    def snapshot(self) -> ContextManager[sqlite3.Connection]: ...
    def records(
        self, db: sqlite3.Connection, *, candidate_id: str | None = None, selected: Collection[str] | None = None
    ) -> Iterator[CandidateRecord]: ...


def catalog_binding(manifest):
    if manifest.get("kind") != "native_module_candidates":
        from .candidate_catalog import candidate_binding

        return candidate_binding(manifest)
    from .native_catalog import CATALOG_SCHEMA, LEGACY_CATALOG_SCHEMA

    if manifest.get("schema") not in {CATALOG_SCHEMA, LEGACY_CATALOG_SCHEMA} or manifest.get("status") != "completed":
        raise ValueError("native candidates must be completed and frozen")
    count = manifest.get("requested_instance_count", manifest["requested_count"])
    if type(count) is not int or count < 1 or manifest["counts"]["accepted"] != count:
        raise ValueError("native candidate manifest count is invalid")
    return {
        "schema": manifest["schema"],
        "fingerprint": manifest["fingerprint"],
        "count": count,
        "digest": manifest["candidate_digest"],
        "assembly_digest": manifest["assembly_digest"],
        "rejection_digest": manifest["counts"]["rejection_digest"],
        "shortfall_digest": manifest["counts"].get("shortfall_digest"),
    }


class FrozenCandidates:
    def __init__(self, directory, *, require_current_runtime=True):
        self.directory = Path(directory).resolve()
        preview = json.loads((self.directory / "manifest.json").read_text(encoding="utf-8"))
        if preview.get("kind") == "native_module_candidates":
            from .native_catalog import read_native

            self.manifest, self.program = read_native(
                self.directory, verify=False, require_current_runtime=require_current_runtime
            )
        else:
            from .candidate_catalog import read_batch

            self.manifest, self.program = read_batch(self.directory)
        self.adapter = execution_adapter(self.program)
        self.binding = catalog_binding(self.manifest)

    def verify(self, connection):
        if self.adapter.kind == "native":
            from .native_catalog import verify_native_snapshot

            verify_native_snapshot(connection, self.manifest, self.program)
        else:
            from .candidate_catalog import verify_candidate_catalog

            verify_candidate_catalog(
                connection,
                fingerprint=self.binding["fingerprint"],
                expected_count=self.binding["count"],
                expected_digest=self.binding["digest"],
            )
            if self.program.composition is not None:
                from .candidate_catalog import verify_logic_catalog

                verify_logic_catalog(connection, self.manifest)

    @contextmanager
    def snapshot(self):
        db = sqlite3.connect((self.directory / "candidates.sqlite").as_uri() + "?mode=ro", uri=True)
        try:
            db.execute("BEGIN")
            self.verify(db)
            yield db
        finally:
            db.close()

    def records(self, db, *, candidate_id=None, selected=None):
        if self.adapter.kind == "batch":
            parent = "logic_id" if self.program.composition is not None else "NULL"
            query = f"SELECT seq,candidate_id,feature_group,parameters_json,{parent} FROM candidates"
        else:
            query = "SELECT seq,candidate_id,assembly_id,selection_json,parameters_json,contract_hash,plan_hash FROM candidates"
        args = ()
        if candidate_id is not None:
            query += " WHERE candidate_id=?"
            args = (candidate_id,)
        for row in db.execute(query + " ORDER BY seq", args):
            if selected is not None and row[1] not in selected:
                continue
            if self.adapter.kind == "batch":
                yield CandidateRecord(
                    row[0], row[1], row[2], json.loads(row[3]), row[4] or self.program.formula_shape_id
                )
            else:
                payload = {
                    "assembly_id": row[2],
                    "selection": json.loads(row[3]),
                    "values": json.loads(row[4]),
                    "contract_hash": row[5],
                    "plan_hash": row[6],
                }
                yield CandidateRecord(row[0], row[1], self.program.feature_group(payload), payload, row[2])


def open_candidates(directory, *, require_current_runtime=True):
    return FrozenCandidates(directory, require_current_runtime=require_current_runtime)
