"""Frozen candidate readers and thin adapters into the existing account runner.

Payloads and their identity protocols remain owned by their authoring programs.
Only immutable inputs/compilation templates may outlive an individual strategy.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .identity import canonical


@dataclass(frozen=True)
class CandidateRecord:
    seq: int
    candidate_id: str
    feature_group: str
    payload: dict
    parent_id: str | None


class BatchExecutionAdapter:
    kind = "batch"
    feature_reuse = True

    def __init__(self, program):
        self.program = program
        self.path, self.source_sha256, self.module = program.path, program.source_sha256, program.module
        self.metadata, self.spec = program.metadata, program.spec

    def build(self, candidate, *, features, context_identity):
        from strategies.api import LoadedStrategyDescriptor

        payload = candidate["parameters"]
        if self.program.candidate_id(payload) != candidate["candidate_id"]:
            raise ValueError("candidate identity does not match its parameter payload")
        if not self.program.accepts(payload):
            raise ValueError("frozen candidate no longer satisfies parameter constraints")
        strategy = self.program.make_strategy(payload)
        strategy.bind_feature_bank(features, context_identity=context_identity)
        return LoadedStrategyDescriptor.build(module_path=str(self.path), strategy=strategy, module=self.module)

    def evidence(self, payload):
        return {
            "source_owner": self.source_sha256,
            "formula_shape_id": self.program.formula_shape_id,
            "logic_id": self.program.logic_id(payload),
            "count_unit": self.program.count_unit,
        }


class NativeExecutionAdapter:
    kind = "native"
    # Compilation reuse is deliberately separate from market feature reuse.
    feature_reuse = False

    def __init__(self, program):
        self.program = program
        self.path, self.source_sha256, self.module = program.path, program.source_sha256, program.module
        self.metadata, self.spec = program.metadata, program.spec

    def build(self, candidate, *, features, context_identity):
        payload = candidate["parameters"]
        if not isinstance(payload, dict) or set(payload) != {
            "selection",
            "values",
            "assembly_id",
            "contract_hash",
            "plan_hash",
        }:
            raise ValueError("native candidate requires selection, values and full compiled identity")
        compiled = self.program.compile(payload["selection"], payload["values"])
        for name in ("assembly_id", "contract_hash", "plan_hash"):
            if compiled[name] != payload[name]:
                raise ValueError(f"native candidate {name} differs on reconstruction")
        if compiled["candidate_id"] != candidate["candidate_id"] or canonical(compiled["parameters"]) != canonical(
            payload["values"]
        ):
            raise ValueError("native candidate identity/parameters differ on reconstruction")
        return compiled["descriptor"]

    def evidence(self, payload):
        from .native_module import COUNT_UNIT

        return {
            "source_owner": self.source_sha256,
            "formula_shape_id": self.program.identity,
            "logic_id": payload["assembly_id"],
            "assembly_id": payload["assembly_id"],
            "count_unit": COUNT_UNIT,
        }


def execution_adapter(program):
    from .native_module import NativeModuleProgram
    from .program import BatchProgram

    if isinstance(program, (BatchExecutionAdapter, NativeExecutionAdapter)):
        return program
    if isinstance(program, BatchProgram):
        return BatchExecutionAdapter(program)
    if isinstance(program, NativeModuleProgram):
        return NativeExecutionAdapter(program)
    raise TypeError("no candidate execution adapter for this authoring protocol")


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
            from .native_generation import read_native

            self.manifest, self.program = read_native(
                self.directory, verify=False, require_current_runtime=require_current_runtime
            )
        else:
            from .generation import read_batch

            self.manifest, self.program = read_batch(self.directory)
        self.adapter = execution_adapter(self.program)
        self.binding = catalog_binding(self.manifest)

    def verify(self, connection):
        if self.adapter.kind == "native":
            from .native_generation import verify_native_snapshot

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
                from .composition_generation import verify_logic_catalog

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
