"""Attach explicit offline S8 evidence to one migration-matrix owner."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

try:
    from .strategy_migration_digest import MigrationDigestError, _read_json
    from .strategy_migration_matrix import (
        STAGE_ORDER,
        _missing_run_identity_fields,
        _normalize_matrix,
        _write_json,
    )
except ImportError:
    from strategy_migration_digest import MigrationDigestError, _read_json
    from strategy_migration_matrix import (
        STAGE_ORDER,
        _missing_run_identity_fields,
        _normalize_matrix,
        _write_json,
    )


_HASH_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _require_hash(value: Any, *, name: str) -> str:
    text = str(value or "")
    if not _HASH_RE.fullmatch(text):
        raise MigrationDigestError(f"{name} must be a 64-character SHA-256 hex digest")
    return text.casefold()


def _stage_manifest(
    manifest_path: Path,
    owner: dict[str, Any],
) -> tuple[dict[str, str], str, dict[str, Any]]:
    manifest = _read_json(manifest_path)
    if manifest.get("schema_version") != 1 or manifest.get("kind") != "strategy_migration_digest":
        raise MigrationDigestError("unsupported strategy migration digest manifest")
    identity = manifest.get("identity")
    if not isinstance(identity, dict):
        raise MigrationDigestError("stage manifest identity is missing")
    for field in ("source_sha256", "config_sha256"):
        declared = _require_hash(identity.get(field), name=f"stage identity.{field}")
        if declared != owner.get(field):
            raise MigrationDigestError(f"stage {field} does not match matrix owner")
    stages = manifest.get("stages")
    if not isinstance(stages, dict) or tuple(stages) != STAGE_ORDER:
        raise MigrationDigestError(f"stage manifest must contain exactly {STAGE_ORDER}")
    stage_digest = {
        stage: _require_hash(stages[stage].get("sha256"), name=f"stage {stage}.sha256")
        for stage in STAGE_ORDER
        if isinstance(stages[stage], dict)
    }
    if len(stage_digest) != len(STAGE_ORDER):
        raise MigrationDigestError("stage manifest contains an invalid stage record")
    overall_digest = _require_hash(manifest.get("overall_digest"), name="stage overall_digest")
    return stage_digest, overall_digest, identity


def _financial_digest(manifest_path: Path) -> str:
    manifest = _read_json(manifest_path)
    if manifest.get("schema") != "canonical_financial_digest" or manifest.get("schema_version") != 1:
        raise MigrationDigestError("unsupported canonical financial digest manifest")
    if not isinstance(manifest.get("stages"), list) or not manifest["stages"]:
        raise MigrationDigestError("financial digest manifest must contain stages")
    return _require_hash(manifest.get("digest"), name="financial digest")


def record_evidence(
    matrix_path: Path,
    *,
    owner_name: str,
    stage_manifest_path: Path,
    output_path: Path,
    financial_manifest_path: Path | None = None,
) -> dict[str, Any]:
    matrix = _normalize_matrix(_read_json(matrix_path), strict=False)
    owners = {owner["owner"]: owner for owner in matrix["owners"]}
    owner = owners.get(owner_name.replace("\\", "/"))
    if owner is None:
        raise MigrationDigestError(f"unknown matrix owner: {owner_name}")
    if owner["source_sha256"] is None or owner["config_sha256"] is None:
        raise MigrationDigestError("matrix owner source/config identity is incomplete")
    stage_digest, stage_overall_digest, run_identity = _stage_manifest(stage_manifest_path, owner)
    financial_digest = _financial_digest(financial_manifest_path) if financial_manifest_path else None
    owner["stage_digest"] = stage_digest
    owner["financial_digest"] = financial_digest
    owner["run_identity"] = run_identity
    owner["migration_status"] = "captured"
    raw = {
        "schema_version": 1,
        "kind": "strategy_migration_matrix",
        "scope": matrix.get("scope"),
        "run_identity": {"scope": "per_owner"},
        "owners": list(owners.values()),
    }
    strict = all(not _missing_run_identity_fields(item.get("run_identity")) for item in raw["owners"])
    normalized = _normalize_matrix(raw, strict=strict)
    normalized["evidence"] = {
        owner_name.replace("\\", "/"): {
            "stage_manifest_sha256": _hash_file(stage_manifest_path),
            "stage_overall_digest": stage_overall_digest,
            "financial_manifest_sha256": (
                _hash_file(financial_manifest_path) if financial_manifest_path else None
            ),
        }
    }
    _write_json(output_path, normalized)
    return normalized


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record one explicit offline S8 owner evidence bundle.")
    parser.add_argument("record", nargs="?", default="record")
    parser.add_argument("--matrix", required=True, type=Path)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--stage-manifest", required=True, type=Path)
    parser.add_argument("--financial-manifest", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        matrix = record_evidence(
            args.matrix,
            owner_name=args.owner,
            stage_manifest_path=args.stage_manifest,
            financial_manifest_path=args.financial_manifest,
            output_path=args.output,
        )
        owner = next(item for item in matrix["owners"] if item["owner"] == args.owner.replace("\\", "/"))
        print(json.dumps({"owner": args.owner, "status": owner["migration_status"]}, sort_keys=True))
        return 0
    except (MigrationDigestError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["main", "record_evidence"]
