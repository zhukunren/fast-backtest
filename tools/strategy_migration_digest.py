"""Freeze and compare offline S8 strategy migration stage snapshots.

This tool is an evidence utility. It is deliberately not imported by the
backtest composition root and does not execute a strategy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 1
STAGE_ORDER = ("features", "market", "raw_signal", "topn")
_HASH_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_IDENTITY_FIELDS = (
    "strategy_name",
    "config_sha256",
    "data_identity",
    "window",
    "engine",
    "sort_spec",
    "signal_timing",
)


class MigrationDigestError(ValueError):
    """Raised when a snapshot or evidence manifest violates its contract."""


def _reject_constant(value: str) -> None:
    raise MigrationDigestError(f"non-finite JSON number is not allowed: {value}")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise MigrationDigestError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _read_json(path: Path) -> Any:
    try:
        return json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
    except OSError as exc:
        raise MigrationDigestError(f"cannot read JSON: {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise MigrationDigestError(f"invalid JSON: {path}: {exc}") from exc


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


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_json(value: Any) -> str:
    return _sha256_bytes(_canonical_bytes(value))


def _validate_json_value(value: Any, *, path: str) -> None:
    if isinstance(value, bool) or value is None or isinstance(value, str) or isinstance(value, int):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise MigrationDigestError(f"{path} contains a non-finite number")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_value(item, path=f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise MigrationDigestError(f"{path} has a non-string key")
            _validate_json_value(item, path=f"{path}.{key}")
        return
    raise MigrationDigestError(f"{path} has unsupported JSON type: {type(value).__name__}")


def _require_hash(value: Any, *, name: str) -> str:
    text = str(value or "")
    if not _HASH_RE.fullmatch(text):
        raise MigrationDigestError(f"{name} must be a 64-character SHA-256 hex digest")
    return text.casefold()


def _validate_identity(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise MigrationDigestError("identity must be a JSON object")
    missing = [name for name in _IDENTITY_FIELDS if name not in value]
    if missing:
        raise MigrationDigestError(f"identity is missing required fields: {missing}")
    _validate_json_value(value, path="identity")
    strategy_name = str(value["strategy_name"]).strip()
    engine = str(value["engine"]).strip()
    signal_timing = str(value["signal_timing"]).strip()
    if not strategy_name or not engine or not signal_timing:
        raise MigrationDigestError("identity strategy_name, engine, and signal_timing must be non-empty")
    if not isinstance(value["window"], dict) or not value["window"]:
        raise MigrationDigestError("identity.window must be a non-empty JSON object")
    if not isinstance(value["sort_spec"], list):
        raise MigrationDigestError("identity.sort_spec must be a JSON list")
    if not value["sort_spec"] or not all(isinstance(item, str) and item for item in value["sort_spec"]):
        raise MigrationDigestError("identity.sort_spec must contain non-empty strings")
    if value["data_identity"] in (None, "", {}, []):
        raise MigrationDigestError("identity.data_identity must be non-empty")
    return {
        **value,
        "strategy_name": strategy_name,
        "source_sha256": _require_hash(value.get("source_sha256"), name="identity.source_sha256"),
        "config_sha256": _require_hash(value["config_sha256"], name="identity.config_sha256"),
        "engine": engine,
        "signal_timing": signal_timing,
    }


def _validate_stage_rows(value: Any, *, stage: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise MigrationDigestError(f"stage {stage!r} must be a JSON list")
    rows: list[dict[str, Any]] = []
    for index, row in enumerate(value):
        if not isinstance(row, dict):
            raise MigrationDigestError(f"stage {stage!r} row {index} must be a JSON object")
        _validate_json_value(row, path=f"stages.{stage}[{index}]")
        has_key = {"trade_date", "stock_code"}.issubset(row) or "row_position" in row
        if not has_key:
            raise MigrationDigestError(
                f"stage {stage!r} row {index} must contain trade_date/stock_code or row_position"
            )
        rows.append(row)
    return rows


def _stage_columns(rows: list[dict[str, Any]]) -> list[str]:
    return sorted({key for row in rows for key in row}, key=str.casefold)


def _artifact_path(manifest_path: Path, relative: Any) -> Path:
    if not isinstance(relative, str) or not relative:
        raise MigrationDigestError("stage artifact path must be a non-empty string")
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts:
        raise MigrationDigestError(f"stage artifact path escapes manifest directory: {relative}")
    resolved = (manifest_path.parent / path).resolve()
    try:
        resolved.relative_to(manifest_path.parent.resolve())
    except ValueError as exc:
        raise MigrationDigestError(f"stage artifact path escapes manifest directory: {relative}") from exc
    return resolved


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )


def freeze_snapshot(snapshot_path: Path, output_dir: Path) -> dict[str, Any]:
    snapshot = _read_json(snapshot_path)
    if not isinstance(snapshot, dict) or snapshot.get("schema_version") != SCHEMA_VERSION:
        raise MigrationDigestError(f"snapshot schema_version must be {SCHEMA_VERSION}")
    identity = _validate_identity(snapshot.get("identity"))
    raw_stages = snapshot.get("stages")
    if not isinstance(raw_stages, dict) or tuple(raw_stages) != STAGE_ORDER:
        raise MigrationDigestError(f"stages must contain exactly this ordered set: {STAGE_ORDER}")

    output_dir = output_dir.resolve()
    stage_specs: dict[str, dict[str, Any]] = {}
    for stage in STAGE_ORDER:
        rows = _validate_stage_rows(raw_stages[stage], stage=stage)
        relative_path = Path("stages") / f"{stage}.json"
        artifact_path = output_dir / relative_path
        artifact_bytes = _canonical_bytes(rows)
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_bytes(artifact_bytes)
        stage_specs[stage] = {
            "path": relative_path.as_posix(),
            "sha256": _sha256_bytes(artifact_bytes),
            "rows": len(rows),
            "columns": _stage_columns(rows),
        }

    stage_digest_payload = {
        "schema_version": SCHEMA_VERSION,
        "stages": {stage: stage_specs[stage]["sha256"] for stage in STAGE_ORDER},
    }
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "kind": "strategy_migration_digest",
        "identity": identity,
        "stages": stage_specs,
        "overall_digest": _sha256_json(stage_digest_payload),
    }
    _write_json(output_dir / "manifest.json", manifest)
    return manifest


def _read_manifest(path: Path) -> dict[str, Any]:
    manifest = _read_json(path)
    if not isinstance(manifest, dict):
        raise MigrationDigestError("manifest must be a JSON object")
    if manifest.get("schema_version") != SCHEMA_VERSION or manifest.get("kind") != "strategy_migration_digest":
        raise MigrationDigestError("unsupported strategy migration manifest")
    _validate_identity(manifest.get("identity"))
    stages = manifest.get("stages")
    if not isinstance(stages, dict) or tuple(stages) != STAGE_ORDER:
        raise MigrationDigestError(f"manifest stages must contain exactly this ordered set: {STAGE_ORDER}")
    for stage in STAGE_ORDER:
        spec = stages[stage]
        if not isinstance(spec, dict):
            raise MigrationDigestError(f"manifest stage {stage!r} must be an object")
        if not isinstance(spec.get("path"), str) or not spec["path"]:
            raise MigrationDigestError(f"manifest stages.{stage}.path must be a non-empty string")
        _require_hash(spec.get("sha256"), name=f"manifest stages.{stage}.sha256")
        if type(spec.get("rows")) is not int or spec["rows"] < 0:
            raise MigrationDigestError(f"manifest stages.{stage}.rows must be a non-negative integer")
        columns = spec.get("columns")
        if not isinstance(columns, list) or not all(isinstance(item, str) for item in columns):
            raise MigrationDigestError(f"manifest stages.{stage}.columns must be a string list")
    overall_digest = _require_hash(manifest.get("overall_digest"), name="manifest.overall_digest")
    expected_digest = _sha256_json(
        {
            "schema_version": SCHEMA_VERSION,
            "stages": {stage: manifest["stages"][stage]["sha256"] for stage in STAGE_ORDER},
        }
    )
    if overall_digest != expected_digest:
        raise MigrationDigestError("manifest overall_digest does not match stage digests")
    return manifest


def _load_manifest_rows(manifest_path: Path, manifest: dict[str, Any], stage: str) -> list[dict[str, Any]]:
    spec = manifest["stages"][stage]
    artifact_path = _artifact_path(manifest_path, spec["path"])
    rows = _validate_stage_rows(_read_json(artifact_path), stage=stage)
    artifact_bytes = artifact_path.read_bytes()
    if _sha256_bytes(artifact_bytes) != str(spec["sha256"]).casefold():
        raise MigrationDigestError(f"stage artifact hash mismatch: {stage}")
    if len(rows) != spec["rows"] or _stage_columns(rows) != spec["columns"]:
        raise MigrationDigestError(f"stage artifact metadata mismatch: {stage}")
    return rows


def _first_value_difference(left: Any, right: Any, *, path: str = "") -> dict[str, Any] | None:
    if type(left) is not type(right):
        return {"kind": "type", "path": path, "baseline": left, "candidate": right}
    if isinstance(left, dict):
        keys = sorted(set(left) | set(right), key=str.casefold)
        for key in keys:
            child_path = f"{path}.{key}" if path else str(key)
            if key not in left or key not in right:
                return {
                    "kind": "key",
                    "path": child_path,
                    "baseline": left.get(key),
                    "candidate": right.get(key),
                }
            difference = _first_value_difference(left[key], right[key], path=child_path)
            if difference is not None:
                return difference
        return None
    if isinstance(left, list):
        for index, (left_item, right_item) in enumerate(zip(left, right)):
            difference = _first_value_difference(left_item, right_item, path=f"{path}[{index}]")
            if difference is not None:
                return difference
        if len(left) != len(right):
            return {
                "kind": "length",
                "path": path,
                "baseline": len(left),
                "candidate": len(right),
            }
        return None
    if left != right:
        return {"kind": "value", "path": path, "baseline": left, "candidate": right}
    return None


def compare_manifests(baseline_path: Path, candidate_path: Path) -> dict[str, Any]:
    baseline = _read_manifest(baseline_path)
    candidate = _read_manifest(candidate_path)
    baseline_identity = baseline["identity"]
    candidate_identity = candidate["identity"]
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "equal": False,
        "baseline_overall_digest": baseline["overall_digest"],
        "candidate_overall_digest": candidate["overall_digest"],
        "source_identity": {
            "baseline": baseline_identity["source_sha256"],
            "candidate": candidate_identity["source_sha256"],
        },
    }
    for field in _IDENTITY_FIELDS:
        if baseline_identity[field] != candidate_identity[field]:
            result["first_difference"] = {
                "kind": "identity",
                "field": field,
                "baseline": baseline_identity[field],
                "candidate": candidate_identity[field],
            }
            return result

    for stage in STAGE_ORDER:
        baseline_rows = _load_manifest_rows(baseline_path, baseline, stage)
        candidate_rows = _load_manifest_rows(candidate_path, candidate, stage)
        if baseline["stages"][stage]["sha256"] == candidate["stages"][stage]["sha256"]:
            continue
        if len(baseline_rows) != len(candidate_rows):
            difference = {
                "kind": "row_count",
                "stage": stage,
                "baseline": len(baseline_rows),
                "candidate": len(candidate_rows),
            }
        else:
            difference = _first_value_difference(baseline_rows, candidate_rows)
            if difference is None:
                difference = {"kind": "digest", "stage": stage}
            else:
                difference["stage"] = stage
                difference["row"] = _row_for_path(difference.get("path"))
        result["first_difference"] = difference
        return result

    result["equal"] = True
    result["first_difference"] = None
    return result


def _row_for_path(path: Any) -> int | None:
    if not isinstance(path, str) or not path.startswith("["):
        return None
    end = path.find("]")
    if end <= 1:
        return None
    try:
        return int(path[1:end])
    except ValueError:
        return None


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Freeze or compare offline S8 migration stage digests.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    freeze_parser = subparsers.add_parser("freeze", help="Freeze a JSON stage snapshot into evidence artifacts.")
    freeze_parser.add_argument("--snapshot", required=True, type=Path)
    freeze_parser.add_argument("--output-dir", required=True, type=Path)
    compare_parser = subparsers.add_parser("compare", help="Compare two frozen migration manifests.")
    compare_parser.add_argument("--baseline", required=True, type=Path)
    compare_parser.add_argument("--candidate", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            _print_json(freeze_snapshot(args.snapshot, args.output_dir))
            return 0
        comparison = compare_manifests(args.baseline, args.candidate)
        _print_json(comparison)
        return 0 if comparison["equal"] else 1
    except MigrationDigestError as exc:
        _print_json({"schema_version": SCHEMA_VERSION, "ok": False, "error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["MigrationDigestError", "compare_manifests", "freeze_snapshot", "main"]
