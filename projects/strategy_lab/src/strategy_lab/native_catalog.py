"""Ordered native catalog integrity, including assembly payloads and recovery."""

from __future__ import annotations

import hashlib

from .identity import canonical, digest
from .native_pool import audit_candidate

LEGACY_CATALOG_SCHEMA = "native-module-catalog-v2"
CATALOG_SCHEMA = "native-module-catalog-v3"
INITIAL_DIGEST = digest({"schema": CATALOG_SCHEMA, "rows": []})
LEGACY_INITIAL_DIGEST = digest({"schema": LEGACY_CATALOG_SCHEMA, "rows": []})
ROW_COLUMNS = "seq,candidate_id,assembly_id,selection_json,parameters_json,contract_hash,plan_hash,proposal_index"


def extend_digest(previous, row):
    return hashlib.sha256(bytes.fromhex(previous) + canonical(list(row)).encode("utf-8")).hexdigest()


def verify_database(db, state, program, *, reconstruct=True, pool=None, progress=None):
    modern = state.get("catalog_schema") == CATALOG_SCHEMA
    initial = INITIAL_DIGEST if modern else LEGACY_INITIAL_DIGEST
    if not isinstance(state.get("assembly_digest"), str):
        raise ValueError("native catalog lacks v2 assembly-content binding; use its original runtime or regenerate")
    for field in ("cursor", "accepted", "duplicates", "rejected", "parameter_rejections"):
        if type(state.get(field)) is not int or state[field] < 0:
            raise ValueError("native checkpoint counters are invalid")
    if (
        state["cursor"] > program.capacity
        or state["cursor"]
        != state.get("assembly_accepted", state["accepted"]) + state["duplicates"] + state["rejected"]
    ):
        raise ValueError("native checkpoint proposal counts are inconsistent")
    query = (
        "SELECT c.seq,c.candidate_id,c.assembly_id,c.selection_json,c.parameters_json,c.contract_hash,c.plan_hash,c.proposal_index,"
        "a.structure_json,a.description_json FROM candidates c JOIN assemblies a ON c.assembly_id=a.assembly_id ORDER BY c.seq"
    )
    if modern:
        query = (
            "SELECT c.seq,c.candidate_id,c.assembly_id,c.selection_json,c.parameters_json,c.contract_hash,c.plan_hash,c.proposal_index,"
            "a.structure_json,c.description_json,c.variant_index,a.description_json "
            "FROM candidates c JOIN assemblies a ON c.assembly_id=a.assembly_id ORDER BY c.seq"
        )
    rows = db.execute(query)
    if reconstruct and pool is not None:
        inspected = pool.audit_rows(rows)
    else:
        inspected = ((row, audit_candidate(program, row) if reconstruct else None) for row in rows)
    content = assemblies = initial
    count, last_proposal = 0, -1
    last_variant = -1
    for row, actual in inspected:
        count += 1
        if modern:
            variant = row[10]
            ordered = (
                type(variant) is int
                and 0 <= variant < state["variants_per_assembly"]
                and (
                    (row[7] == last_proposal and variant == last_variant + 1)
                    or (row[7] > last_proposal and variant == 0)
                )
            )
            last_variant = variant
        else:
            ordered = row[7] > last_proposal
        if row[0] != count or type(row[7]) is not int or not ordered or row[7] >= state["cursor"]:
            raise ValueError("native candidate sequence/proposal order mismatch")
        last_proposal = row[7]
        content = extend_digest(content, (*row[:8], row[10], row[9]) if modern else row[:8])
        assemblies = extend_digest(assemblies, (row[0], row[2], row[8], row[11] if modern else row[9]))
        if reconstruct:
            expected = (
                row[1],
                row[2],
                row[5],
                row[6],
                hashlib.sha256(row[8].encode("utf-8")).hexdigest(),
                hashlib.sha256(row[9].encode("utf-8")).hexdigest(),
            )
            if actual != expected:
                raise ValueError("native candidate identity/compiled plan/assembly differs on reconstruction")
        if progress is not None and count % 1000 == 0:
            progress(count)
    assembly_count = db.execute("SELECT COUNT(*) FROM assemblies").fetchone()[0]
    rejected_digest = initial
    rejected_count = 0
    for row in db.execute(
        "SELECT proposal_index,parameter_index,reason FROM rejections ORDER BY proposal_index,parameter_index"
    ):
        rejected_digest = extend_digest(rejected_digest, row)
        rejected_count += 1
    if (
        count != state["accepted"]
        or assembly_count != state.get("assembly_accepted", count)
        or content != state["candidate_digest"]
        or assemblies != state["assembly_digest"]
        or rejected_count != state["parameter_rejections"]
        or rejected_digest != state.get("rejection_digest")
    ):
        raise ValueError("native catalog content/order/count digest mismatch")
    if modern:
        variants = state.get("variants_per_assembly")
        if type(variants) is not int or variants < 1 or count != assembly_count * variants:
            raise ValueError("native assembly/instance counts are inconsistent")
        if db.execute(
            "SELECT assembly_id FROM candidates GROUP BY assembly_id HAVING COUNT(*) != ? "
            "OR MIN(variant_index) != 0 OR MAX(variant_index) != ? OR COUNT(DISTINCT proposal_index) != 1 LIMIT 1",
            (variants, variants - 1),
        ).fetchone():
            raise ValueError("native assembly membership/variant count mismatch")
        shortfalls = initial
        shortfall_count = 0
        for row in db.execute(
            "SELECT proposal_index,valid_instances,requested_instances,reason FROM shortfalls ORDER BY proposal_index"
        ):
            if not 0 <= row[0] < state["cursor"] or row[1] >= variants or row[2] != variants:
                raise ValueError("native instance shortfall record is invalid")
            shortfalls = extend_digest(shortfalls, row)
            shortfall_count += 1
        if shortfalls != state.get("shortfall_digest") or shortfall_count != state["rejected"]:
            raise ValueError("native instance shortfall digest/count mismatch")
    if progress is not None:
        progress(count)
    return count
