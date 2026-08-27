"""Freeze and compare offline S8 strategy migration owner matrices."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

try:
    from .strategy_migration_digest import MigrationDigestError, _read_json
except ImportError:
    from strategy_migration_digest import MigrationDigestError, _read_json
try:
    from .strategy_migration_capture_support import (
        _normalize_scope,
        _validate_scope_owners,
    )
except ImportError:
    from strategy_migration_capture_support import (
        _normalize_scope,
        _validate_scope_owners,
    )
try:
    from .strategy_migration_capture_support import CUSTOM_SCOPE, WEB_SCOPE
    from .strategy_migration_inventory import DEFAULT_SOURCE_ROOTS, build_inventory
except ImportError:
    from strategy_migration_capture_support import CUSTOM_SCOPE, WEB_SCOPE
    from strategy_migration_inventory import DEFAULT_SOURCE_ROOTS, build_inventory


SCHEMA_VERSION = 1
STAGE_ORDER = ("features", "market", "raw_signal", "topn")
RUN_IDENTITY_FIELDS = (
    "data_identity",
    "window",
    "calendar_identity",
    "universe_identity",
    "sort_spec",
    "thresholds",
    "signal_timing",
    "engine",
)
MIGRATION_STATUSES = frozenset({"pending", "captured", "equivalent", "blocked"})
_HASH_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_DEFAULT_SOURCE_ROOTS = DEFAULT_SOURCE_ROOTS


def _canonical_bytes(value: Any) -> bytes:
    try:
        return json.dumps(
            value,
            ensure_ascii=True,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise MigrationDigestError(f"value is not canonical JSON: {exc}") from exc


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _require_hash(value: Any, *, name: str, allow_none: bool = False) -> str | None:
    if allow_none and value is None:
        return None
    text = str(value or "")
    if not _HASH_RE.fullmatch(text):
        raise MigrationDigestError(f"{name} must be a 64-character SHA-256 hex digest")
    return text.casefold()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=True, allow_nan=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )


def _require_non_empty(value: Any, *, name: str) -> Any:
    if value is None or value == "" or value == {} or value == []:
        raise MigrationDigestError(f"{name} must be non-empty")
    return value


def _validate_run_identity(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise MigrationDigestError("run_identity must be a JSON object")
    missing = [field for field in RUN_IDENTITY_FIELDS if field not in value]
    if missing:
        raise MigrationDigestError(f"run_identity is missing required fields: {missing}")
    for field in RUN_IDENTITY_FIELDS:
        _require_non_empty(value[field], name=f"run_identity.{field}")
    if not isinstance(value["sort_spec"], list) or not all(
        isinstance(item, str) and item for item in value["sort_spec"]
    ):
        raise MigrationDigestError("run_identity.sort_spec must be a non-empty string list")
    return value


def _missing_run_identity_fields(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return list(RUN_IDENTITY_FIELDS)
    missing = [
        field for field in RUN_IDENTITY_FIELDS if field not in value or value[field] in (None, "", {}, [])
    ]
    if "sort_spec" in value and (
        not isinstance(value["sort_spec"], list)
        or not all(isinstance(item, str) and item for item in value["sort_spec"])
    ):
        missing.append("sort_spec")
    return sorted(set(missing), key=str.casefold)


def _validate_stage_digest(value: Any, *, name: str) -> dict[str, str] | None:
    if value is None:
        return None
    if not isinstance(value, dict) or tuple(value) != STAGE_ORDER:
        raise MigrationDigestError(f"{name} must contain exactly {STAGE_ORDER} in order")
    return {
        stage: str(_require_hash(value[stage], name=f"{name}.{stage}"))
        for stage in STAGE_ORDER
    }


def _validate_owner(value: Any, *, index: int, strict: bool) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise MigrationDigestError(f"owners[{index}] must be a JSON object")
    owner = str(value.get("owner") or "").strip().replace("\\", "/")
    if not owner or owner.startswith("/") or ".." in Path(owner).parts:
        raise MigrationDigestError(f"owners[{index}].owner must be a repository-relative path")
    status = str(value.get("migration_status") or "").strip().casefold()
    if status not in MIGRATION_STATUSES:
        raise MigrationDigestError(
            f"owners[{index}].migration_status must be one of {sorted(MIGRATION_STATUSES)}"
        )
    source_sha256 = _require_hash(
        value.get("source_sha256"),
        name=f"owners[{index}].source_sha256",
        allow_none=not strict,
    )
    config_sha256 = _require_hash(
        value.get("config_sha256"),
        name=f"owners[{index}].config_sha256",
        allow_none=not strict,
    )
    run_identity = value.get("run_identity", {})
    if strict:
        run_identity = _validate_run_identity(run_identity)
    stage_digest = _validate_stage_digest(value.get("stage_digest"), name=f"owners[{index}].stage_digest")
    financial_digest = _require_hash(
        value.get("financial_digest"),
        name=f"owners[{index}].financial_digest",
        allow_none=True,
    )
    if status == "equivalent" and (stage_digest is None or financial_digest is None):
        raise MigrationDigestError(
            f"owners[{index}] marked equivalent but stage_digest/financial_digest is incomplete"
        )
    return {
        "owner": owner,
        "source_path": str(value.get("source_path") or owner).replace("\\", "/"),
        "config_path": (
            str(value["config_path"]).replace("\\", "/")
            if value.get("config_path") is not None
            else None
        ),
        "source_sha256": source_sha256,
        "config_sha256": config_sha256,
        "run_identity": run_identity,
        "migration_status": status,
        "block_reason": str(value.get("block_reason") or "") or None,
        "stage_digest": stage_digest,
        "financial_digest": financial_digest,
    }


def _normalize_matrix(payload: Any, *, strict: bool) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise MigrationDigestError("migration matrix must be a JSON object")
    if payload.get("schema_version") != SCHEMA_VERSION or payload.get("kind") != "strategy_migration_matrix":
        raise MigrationDigestError("unsupported strategy migration matrix")
    shared_run_identity = payload.get("run_identity", {})
    scope = _normalize_scope(payload.get("scope"))
    raw_owners = payload.get("owners")
    if not isinstance(raw_owners, list) or not raw_owners:
        raise MigrationDigestError("owners must be a non-empty JSON list")
    owners_input: list[Any] = []
    for owner in raw_owners:
        if not isinstance(owner, dict):
            owners_input.append(owner)
            continue
        normalized_owner = dict(owner)
        if "run_identity" not in normalized_owner and not _missing_run_identity_fields(shared_run_identity):
            normalized_owner["run_identity"] = shared_run_identity
        owners_input.append(normalized_owner)
    owners = [_validate_owner(owner, index=index, strict=strict) for index, owner in enumerate(owners_input)]
    owners.sort(key=lambda item: item["owner"].casefold())
    names = [owner["owner"] for owner in owners]
    if len(names) != len(set(names)):
        raise MigrationDigestError("owners contains duplicate owner paths")
    try:
        _validate_scope_owners(scope, names)
    except ValueError as exc:
        raise MigrationDigestError(str(exc)) from exc
    normalized = {
        "schema_version": SCHEMA_VERSION,
        "kind": "strategy_migration_matrix",
        "scope": scope,
        "status": "frozen" if strict else "inventory_only",
        "run_identity": {"scope": "per_owner"},
        "owner_count": len(owners),
        "owner_set_sha256": _sha256_json(names),
        "owners": owners,
        "evidence": payload.get("evidence", {}),
    }
    normalized["matrix_sha256"] = _sha256_json(
        {
            "scope": normalized["scope"],
            "run_identity": normalized["run_identity"],
            "owners": normalized["owners"],
        }
    )
    return normalized


def inventory_sources(
    repo_root: Path,
    *,
    source_roots: tuple[str, ...] = _DEFAULT_SOURCE_ROOTS,
    run_identity: dict[str, Any] | None = None,
    scope: str | None = None,
) -> dict[str, Any]:
    try:
        return build_inventory(
            repo_root,
            source_roots=source_roots,
            run_identity=run_identity,
            scope=scope,
            normalize_matrix=_normalize_matrix,
        )
    except ValueError as exc:
        raise MigrationDigestError(str(exc)) from exc


def bind_run_identities(inventory_path: Path, identity_map_path: Path, output_path: Path) -> dict[str, Any]:
    matrix = _normalize_matrix(_read_json(inventory_path), strict=False)
    identity_map = _read_json(identity_map_path)
    if not isinstance(identity_map, dict):
        raise MigrationDigestError("identity map must be a JSON object")
    if identity_map.get("schema_version") != SCHEMA_VERSION or identity_map.get("kind") != "strategy_run_identity_map":
        raise MigrationDigestError("unsupported strategy run identity map")
    if identity_map.get("owner_count") != matrix["owner_count"]:
        raise MigrationDigestError("identity map owner_count does not match inventory")
    if identity_map.get("owner_set_sha256") != matrix["owner_set_sha256"]:
        raise MigrationDigestError("identity map owner_set_sha256 does not match inventory")
    if not isinstance(identity_map.get("owners"), dict):
        raise MigrationDigestError("identity map must contain an owners object")
    by_owner = identity_map["owners"]
    owner_names = {owner["owner"] for owner in matrix["owners"]}
    if set(by_owner) != owner_names:
        missing = sorted(owner_names - set(by_owner), key=str.casefold)
        extra = sorted(set(by_owner) - owner_names, key=str.casefold)
        raise MigrationDigestError(f"identity map owner mismatch: missing={missing} extra={extra}")
    owners = [
        {**owner, "run_identity": by_owner[owner["owner"]]}
        for owner in matrix["owners"]
    ]
    bound = _normalize_matrix(
        {
            "schema_version": SCHEMA_VERSION,
            "kind": "strategy_migration_matrix",
            "scope": matrix.get("scope"),
            "run_identity": {"scope": "per_owner"},
            "owners": owners,
        },
        strict=True,
    )
    _write_json(output_path, bound)
    return bound


def freeze_matrix(input_path: Path, output_path: Path) -> dict[str, Any]:
    matrix = _normalize_matrix(_read_json(input_path), strict=True)
    _write_json(output_path, matrix)
    return matrix


def audit_matrix(matrix_path: Path) -> dict[str, Any]:
    matrix = _normalize_matrix(_read_json(matrix_path), strict=False)
    missing_run_identity = {
        owner["owner"]: _missing_run_identity_fields(owner["run_identity"])
        for owner in matrix["owners"]
        if _missing_run_identity_fields(owner["run_identity"])
    }
    missing_source = [owner["owner"] for owner in matrix["owners"] if owner["source_sha256"] is None]
    missing_config = [owner["owner"] for owner in matrix["owners"] if owner["config_sha256"] is None]
    missing_stage = [
        owner["owner"] for owner in matrix["owners"] if owner["stage_digest"] is None
    ]
    missing_financial = [
        owner["owner"] for owner in matrix["owners"] if owner["financial_digest"] is None
    ]
    non_equivalent = [
        owner["owner"]
        for owner in matrix["owners"]
        if owner["migration_status"] != "equivalent"
    ]
    blocked = [owner["owner"] for owner in matrix["owners"] if owner["migration_status"] == "blocked"]
    pending = [owner["owner"] for owner in matrix["owners"] if owner["migration_status"] == "pending"]
    blockers: list[dict[str, Any]] = []
    if missing_run_identity:
        blockers.append(
            {
                "kind": "run_identity",
                "owners": sorted(missing_run_identity, key=str.casefold),
            }
        )
    if missing_source:
        blockers.append({"kind": "source_identity", "owners": missing_source})
    if missing_config:
        blockers.append({"kind": "config_identity", "owners": missing_config})
    if missing_stage:
        blockers.append({"kind": "stage_digest", "owners": missing_stage})
    if missing_financial:
        blockers.append({"kind": "financial_digest", "owners": missing_financial})
    if non_equivalent:
        blockers.append({"kind": "migration_status", "owners": non_equivalent})
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "strategy_migration_matrix_audit",
        "matrix_status": matrix["status"],
        "owner_count": matrix["owner_count"],
        "owner_set_sha256": matrix["owner_set_sha256"],
        "complete": not blockers,
        "missing_run_identity_count": len(missing_run_identity),
        "missing_run_identity_owners": sorted(missing_run_identity, key=str.casefold),
        "missing_source_identity_count": len(missing_source),
        "missing_config_identity_count": len(missing_config),
        "missing_stage_digest_count": len(missing_stage),
        "missing_financial_digest_count": len(missing_financial),
        "non_equivalent_owner_count": len(non_equivalent),
        "blocked_owner_count": len(blocked),
        "pending_owner_count": len(pending),
        "blockers": blockers,
    }


def _read_frozen(path: Path) -> dict[str, Any]:
    return _normalize_matrix(_read_json(path), strict=True)


def compare_matrices(baseline_path: Path, candidate_path: Path) -> dict[str, Any]:
    baseline = _read_frozen(baseline_path)
    candidate = _read_frozen(candidate_path)
    baseline_audit = audit_matrix(baseline_path)
    candidate_audit = audit_matrix(candidate_path)
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "equal": False,
        "baseline_scope": baseline.get("scope"),
        "candidate_scope": candidate.get("scope"),
        "baseline_owner_count": baseline["owner_count"],
        "candidate_owner_count": candidate["owner_count"],
        "source_changes": [],
    }
    if baseline.get("scope") != candidate.get("scope"):
        result["first_difference"] = {
            "kind": "scope",
            "baseline": baseline.get("scope"),
            "candidate": candidate.get("scope"),
        }
        return result
    if not baseline_audit["complete"] or not candidate_audit["complete"]:
        result["first_difference"] = {
            "kind": "incomplete_matrix",
            "baseline": baseline_audit["blockers"],
            "candidate": candidate_audit["blockers"],
        }
        return result
    baseline_by_owner = {item["owner"]: item for item in baseline["owners"]}
    candidate_by_owner = {item["owner"]: item for item in candidate["owners"]}
    missing = sorted(set(baseline_by_owner) - set(candidate_by_owner), key=str.casefold)
    extra = sorted(set(candidate_by_owner) - set(baseline_by_owner), key=str.casefold)
    if missing or extra:
        result["first_difference"] = {"kind": "owner_set", "missing": missing, "extra": extra}
        return result

    for owner in sorted(baseline_by_owner, key=str.casefold):
        baseline_item = baseline_by_owner[owner]
        candidate_item = candidate_by_owner[owner]
        if baseline_item["source_sha256"] != candidate_item["source_sha256"]:
            result["source_changes"].append(owner)
        for field in ("run_identity", "config_sha256", "stage_digest", "financial_digest"):
            if baseline_item[field] != candidate_item[field]:
                result["first_difference"] = {
                    "kind": "owner_run_identity" if field == "run_identity" else "owner_evidence",
                    "owner": owner,
                    "field": field,
                    "baseline": baseline_item[field],
                    "candidate": candidate_item[field],
                }
                return result

    result["equal"] = True
    result["first_difference"] = None
    return result


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Freeze or compare offline S8 migration owner matrices.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    inventory_parser = subparsers.add_parser("inventory", help="Inventory Strategy source owners without importing them.")
    inventory_parser.add_argument("--repo-root", type=Path, default=Path("."))
    inventory_parser.add_argument("--source-root", action="append", dest="source_roots")
    inventory_parser.add_argument("--scope", choices=(WEB_SCOPE, CUSTOM_SCOPE))
    inventory_parser.add_argument("--run-identity", type=Path)
    inventory_parser.add_argument("--expected-owner-count", type=int)
    inventory_parser.add_argument("--output", required=True, type=Path)
    freeze_parser = subparsers.add_parser("freeze", help="Freeze a complete owner matrix.")
    freeze_parser.add_argument("--input", required=True, type=Path)
    freeze_parser.add_argument("--output", required=True, type=Path)
    bind_parser = subparsers.add_parser("bind", help="Bind per-owner resolved run identities.")
    bind_parser.add_argument("--inventory", required=True, type=Path)
    bind_parser.add_argument("--identity-map", required=True, type=Path)
    bind_parser.add_argument("--output", required=True, type=Path)
    audit_parser = subparsers.add_parser("audit", help="Report missing S8 matrix evidence.")
    audit_parser.add_argument("--matrix", required=True, type=Path)
    audit_parser.add_argument("--require-complete", action="store_true")
    compare_parser = subparsers.add_parser("compare", help="Compare two frozen owner matrices.")
    compare_parser.add_argument("--baseline", required=True, type=Path)
    compare_parser.add_argument("--candidate", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "inventory":
            run_identity = _read_json(args.run_identity) if args.run_identity else None
            matrix = inventory_sources(
                args.repo_root,
                source_roots=tuple(args.source_roots or _DEFAULT_SOURCE_ROOTS),
                run_identity=run_identity,
                scope=args.scope,
            )
            if args.expected_owner_count is not None and matrix["owner_count"] != args.expected_owner_count:
                raise MigrationDigestError(
                    f"owner count mismatch: expected {args.expected_owner_count}, got {matrix['owner_count']}"
                )
            _write_json(args.output, matrix)
            audit = audit_matrix(args.output)
            _print_json(
                {
                    "owner_count": matrix["owner_count"],
                    "owner_set_sha256": matrix["owner_set_sha256"],
                    "complete": audit["complete"],
                    "blocker_count": len(audit["blockers"]),
                }
            )
            return 0
        if args.command == "freeze":
            matrix = freeze_matrix(args.input, args.output)
            _print_json({"owner_count": matrix["owner_count"], "matrix_sha256": matrix["matrix_sha256"]})
            return 0
        if args.command == "bind":
            matrix = bind_run_identities(args.inventory, args.identity_map, args.output)
            _print_json({"owner_count": matrix["owner_count"], "matrix_sha256": matrix["matrix_sha256"]})
            return 0
        if args.command == "audit":
            audit = audit_matrix(args.matrix)
            _print_json(audit)
            return 0 if audit["complete"] or not args.require_complete else 1
        comparison = compare_matrices(args.baseline, args.candidate)
        _print_json(comparison)
        return 0 if comparison["equal"] else 1
    except MigrationDigestError as exc:
        _print_json({"schema_version": SCHEMA_VERSION, "ok": False, "error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["audit_matrix", "bind_run_identities", "compare_matrices", "freeze_matrix", "inventory_sources", "main"]
