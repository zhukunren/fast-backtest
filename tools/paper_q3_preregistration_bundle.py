"""Build and verify deterministic Q3 preregistration evidence bundles.

The bundle input specification is an explicit allowlist.  It deliberately has
no include, directory, or glob facility.  Provider catalogs and excluded-pilot
summaries are transformed into narrow public projections before they enter the
archive; their complete source files remain bound by SHA-256.

An archive cannot contain its own byte hash without a cycle.  Consequently the
ZIP contains a self-hashed manifest, while a self-hashed sidecar record binds
the final ZIP bytes.  A later external-registration receipt binds both layers.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
SPEC_ARTIFACT_TYPE = "q3_preregistration_bundle_input_spec"
FINGERPRINT_ARTIFACT_TYPE = "q3_preregistration_design_fingerprint"
MANIFEST_ARTIFACT_TYPE = "q3_preregistration_bundle_manifest"
BUNDLE_RECORD_ARTIFACT_TYPE = "q3_official_api_preregistration_bundle"
RECEIPT_ARTIFACT_TYPE = "q3_external_preregistration_receipt"
SCHEMA_VERSION = 1
MANIFEST_ENTRY = "preregistration_manifest.json"
FIXED_ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
FIXED_FILE_MODE = 0o100644
MAX_SOURCE_BYTES = 64 * 1024 * 1024
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
ALLOWED_TRANSFORMS = frozenset(
    {"raw", "provider_catalog_public", "pilot_summary_public"}
)
HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$")
SAFE_ARCHIVE_PATH = re.compile(r"^[A-Za-z0-9._/-]+$")
WINDOWS_ABSOLUTE_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")
SECRET_PATTERNS = (
    re.compile(rb"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(rb"(?i)\b(?:api[_-]?key|secret|password)\s*[:=]\s*['\"]?[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(rb"\bsk-[A-Za-z0-9]{16,}\b"),
)


class PreregistrationBundleError(ValueError):
    """Raised when a bundle or registration violates the frozen contract."""


@dataclass(frozen=True)
class EntrySpec:
    entry_id: str
    source_path: str
    archive_path: str
    transform: str


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant is forbidden: {value}")


def _parse_finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"non-finite JSON number is forbidden: {value}")
    return parsed


def strict_json_loads(text: str) -> Any:
    """Decode standards-compliant JSON while rejecting duplicate object keys."""

    return json.loads(
        text,
        object_pairs_hook=_strict_object,
        parse_constant=_reject_constant,
        parse_float=_parse_finite_float,
    )


def _read_json(path: Path, *, label: str) -> dict[str, Any]:
    try:
        value = strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise PreregistrationBundleError(f"invalid {label} JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise PreregistrationBundleError(f"{label} JSON must be an object: {path}")
    return value


def _canonical_bytes(value: Any) -> bytes:
    try:
        return json.dumps(
            value,
            allow_nan=False,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise PreregistrationBundleError(f"value is not canonical JSON: {exc}") from exc


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _json_bytes(value: Any) -> bytes:
    try:
        return (
            json.dumps(
                value,
                allow_nan=False,
                ensure_ascii=True,
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise PreregistrationBundleError(f"value is not finite JSON: {exc}") from exc


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _self_hashed(value: Mapping[str, Any], field: str) -> dict[str, Any]:
    result = dict(value)
    if field in result:
        raise PreregistrationBundleError(f"self-hash field already exists: {field}")
    result[field] = canonical_sha256(result)
    return result


def _validate_self_hash(value: Mapping[str, Any], field: str, label: str) -> str:
    claimed = value.get(field)
    if not isinstance(claimed, str) or not HEX_SHA256.fullmatch(claimed):
        raise PreregistrationBundleError(f"{label} {field} is not a lowercase SHA-256")
    projection = {key: item for key, item in value.items() if key != field}
    if canonical_sha256(projection) != claimed:
        raise PreregistrationBundleError(f"{label} self-hash is invalid")
    return claimed


def _validate_relative_path(value: object, *, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise PreregistrationBundleError(f"{label} must be a nonempty relative path")
    if "\\" in value:
        raise PreregistrationBundleError(f"{label} must use forward slashes")
    if not SAFE_ARCHIVE_PATH.fullmatch(value):
        raise PreregistrationBundleError(f"{label} contains forbidden or glob characters: {value}")
    path = PurePosixPath(value)
    if path.is_absolute() or value.startswith("/"):
        raise PreregistrationBundleError(f"{label} must be relative: {value}")
    if any(part in {"", ".", ".."} for part in path.parts):
        raise PreregistrationBundleError(f"{label} contains path traversal: {value}")
    if ":" in path.parts[0]:
        raise PreregistrationBundleError(f"{label} must not contain a drive prefix: {value}")
    return path.as_posix()


def load_manifest_spec(path: str | Path) -> tuple[EntrySpec, ...]:
    """Load an explicit input allowlist; no implicit files can be selected."""

    spec_path = Path(path)
    payload = _read_json(spec_path, label="manifest specification")
    allowed_top = {"artifact_type", "schema_version", "entries"}
    if set(payload) != allowed_top:
        raise PreregistrationBundleError(
            "manifest specification fields differ from the fixed schema"
        )
    if payload.get("artifact_type") != SPEC_ARTIFACT_TYPE or payload.get("schema_version") != 1:
        raise PreregistrationBundleError("manifest specification identity is invalid")
    rows = payload.get("entries")
    if not isinstance(rows, list) or not rows:
        raise PreregistrationBundleError("manifest specification entries must be a nonempty list")

    entries: list[EntrySpec] = []
    ids: set[str] = set()
    source_transform_pairs: set[tuple[str, str]] = set()
    archive_paths: set[str] = set()
    archive_paths_casefold: set[str] = set()
    required_fields = {"entry_id", "source_path", "archive_path", "transform"}
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != required_fields:
            raise PreregistrationBundleError(
                f"manifest specification entry {index} fields differ from the fixed schema"
            )
        entry_id = row.get("entry_id")
        if (
            not isinstance(entry_id, str)
            or not re.fullmatch(r"[a-z][a-z0-9_]{1,79}", entry_id)
        ):
            raise PreregistrationBundleError(f"invalid entry_id at index {index}")
        source_path = _validate_relative_path(
            row.get("source_path"), label=f"entry {entry_id} source_path"
        )
        archive_path = _validate_relative_path(
            row.get("archive_path"), label=f"entry {entry_id} archive_path"
        )
        transform = row.get("transform")
        if transform not in ALLOWED_TRANSFORMS:
            raise PreregistrationBundleError(
                f"entry {entry_id} transform is not allowlisted: {transform}"
            )
        if archive_path == MANIFEST_ENTRY:
            raise PreregistrationBundleError(
                f"entry {entry_id} collides with the reserved manifest entry"
            )
        source_pair = (source_path.casefold(), str(transform))
        if entry_id in ids:
            raise PreregistrationBundleError(f"duplicate entry_id: {entry_id}")
        if source_pair in source_transform_pairs:
            raise PreregistrationBundleError(
                f"duplicate source/transform pair: {source_path} ({transform})"
            )
        if archive_path in archive_paths or archive_path.casefold() in archive_paths_casefold:
            raise PreregistrationBundleError(f"duplicate archive path: {archive_path}")
        ids.add(entry_id)
        source_transform_pairs.add(source_pair)
        archive_paths.add(archive_path)
        archive_paths_casefold.add(archive_path.casefold())
        entries.append(
            EntrySpec(
                entry_id=entry_id,
                source_path=source_path,
                archive_path=archive_path,
                transform=str(transform),
            )
        )
    return tuple(sorted(entries, key=lambda item: item.archive_path.casefold()))


def _normalized_spec(entries: Sequence[EntrySpec]) -> dict[str, Any]:
    return {
        "artifact_type": SPEC_ARTIFACT_TYPE,
        "schema_version": SCHEMA_VERSION,
        "entries": [
            {
                "entry_id": entry.entry_id,
                "source_path": entry.source_path,
                "archive_path": entry.archive_path,
                "transform": entry.transform,
            }
            for entry in sorted(entries, key=lambda item: item.archive_path.casefold())
        ],
    }


def _resolve_source(source_root: Path, relative: str) -> Path:
    if source_root.is_symlink():
        raise PreregistrationBundleError("source root must not be a symbolic link")
    try:
        root = source_root.resolve(strict=True)
    except OSError as exc:
        raise PreregistrationBundleError(f"source root is unavailable: {source_root}: {exc}") from exc
    if not root.is_dir():
        raise PreregistrationBundleError(f"source root is not a directory: {source_root}")
    relative_path = PurePosixPath(relative)
    candidate = root.joinpath(*relative_path.parts)
    current = root
    for part in relative_path.parts:
        current = current / part
        if current.is_symlink():
            raise PreregistrationBundleError(f"symbolic-link source is forbidden: {relative}")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise PreregistrationBundleError(f"source escapes or is unavailable: {relative}") from exc
    if not resolved.is_file():
        raise PreregistrationBundleError(f"source is not a regular file: {relative}")
    return resolved


def _read_source(path: Path, relative: str) -> bytes:
    try:
        size = path.stat().st_size
        if size > MAX_SOURCE_BYTES:
            raise PreregistrationBundleError(
                f"source exceeds {MAX_SOURCE_BYTES} bytes: {relative}"
            )
        value = path.read_bytes()
    except OSError as exc:
        raise PreregistrationBundleError(f"cannot read source {relative}: {exc}") from exc
    if len(value) != size:
        raise PreregistrationBundleError(f"source changed while being read: {relative}")
    if path.suffix.casefold() == ".json":
        try:
            strict_json_loads(value.decode("utf-8"))
        except (UnicodeError, ValueError) as exc:
            raise PreregistrationBundleError(f"source JSON is not strict: {relative}: {exc}") from exc
    return value


def _validate_source_self_hash(payload: Mapping[str, Any], field: str, label: str) -> None:
    if field not in payload:
        raise PreregistrationBundleError(f"{label} is missing {field}")
    _validate_self_hash(payload, field, label)


def _selected(value: Mapping[str, Any], fields: Iterable[str]) -> dict[str, Any]:
    return {field: value[field] for field in fields if field in value}


def _project_catalog_observation(payload: Mapping[str, Any]) -> dict[str, Any]:
    selected_model = payload.get("selected_request_model")
    if not isinstance(selected_model, str) or not selected_model:
        raise PreregistrationBundleError("provider catalog selected model is invalid")
    has_qwen_schema = "code_model_ids_observed" in payload
    has_deepseek_schema = "models_observed" in payload
    if has_qwen_schema == has_deepseek_schema:
        raise PreregistrationBundleError(
            "provider catalog must use exactly one supported model-list schema"
        )

    if has_qwen_schema:
        model_ids = payload.get("code_model_ids_observed")
        if (
            not isinstance(model_ids, list)
            or not model_ids
            or any(not isinstance(item, str) or not item for item in model_ids)
            or len(set(model_ids)) != len(model_ids)
        ):
            raise PreregistrationBundleError("Qwen catalog model identifiers are invalid")
        if selected_model not in model_ids:
            raise PreregistrationBundleError("Qwen catalog does not contain the selected model")
        observed_at = payload.get("observed_at_utc")
        _parse_utc(observed_at, "Qwen catalog observed_at_utc")
        if payload.get("selection_made_before_generation_pilot") is not True:
            raise PreregistrationBundleError(
                "Qwen catalog selection was not frozen before the generation pilot"
            )
        return {
            "observed_at_utc": observed_at,
            "code_model_ids_observed": list(model_ids),
            "selection_made_before_generation_pilot": True,
        }

    raw_models = payload.get("models_observed")
    if not isinstance(raw_models, list) or not raw_models:
        raise PreregistrationBundleError("DeepSeek catalog models_observed is invalid")
    public_models: list[dict[str, Any]] = []
    model_ids = []
    for index, row in enumerate(raw_models):
        if not isinstance(row, Mapping) or not isinstance(row.get("id"), str) or not row["id"]:
            raise PreregistrationBundleError(f"DeepSeek catalog model row {index} is invalid")
        for field in ("object", "owned_by"):
            if field in row and not isinstance(row[field], str):
                raise PreregistrationBundleError(
                    f"DeepSeek catalog model row {index} {field} is invalid"
                )
        model_ids.append(row["id"])
        public_models.append(_selected(row, ("id", "object", "owned_by")))
    if len(set(model_ids)) != len(model_ids):
        raise PreregistrationBundleError("DeepSeek catalog model identifiers are duplicated")
    if selected_model not in model_ids:
        raise PreregistrationBundleError("DeepSeek catalog does not contain the selected model")
    request_finished_at = payload.get("request_finished_at_utc")
    _parse_utc(request_finished_at, "DeepSeek catalog request_finished_at_utc")
    request_started_at = payload.get("request_started_at_utc")
    if request_started_at is not None:
        _parse_utc(request_started_at, "DeepSeek catalog request_started_at_utc")
    if payload.get("selection_made_before_any_deepseek_generation") is not True:
        raise PreregistrationBundleError(
            "DeepSeek catalog selection was not frozen before generation"
        )
    result = {
        "request_finished_at_utc": request_finished_at,
        "models_observed": public_models,
        "selection_made_before_any_deepseek_generation": True,
    }
    if request_started_at is not None:
        result["request_started_at_utc"] = request_started_at
    return result


def _project_provider_catalog(payload: Mapping[str, Any], source_sha256: str) -> dict[str, Any]:
    if payload.get("artifact_type") != "q3_official_provider_catalog_manifest":
        raise PreregistrationBundleError("provider catalog artifact_type is invalid")
    _validate_source_self_hash(payload, "manifest_sha256", "provider catalog")
    projected = _selected(
        payload,
        (
            "artifact_type",
            "schema_version",
            "manifest_sha256",
            "provider_id",
            "provider_organization",
            "official_endpoint",
            "observed_at_utc",
            "http_status",
            "decoded_response_body_sha256",
            "generation_performed_by_catalog_request",
            "code_model_ids_observed",
            "selected_request_model",
            "selection_made_before_generation_pilot",
            "selection_rule",
            "rejected_aliases",
            "rejection_reason",
            "formal_identity_limit",
        ),
    )
    projected.update(_project_catalog_observation(payload))
    return {
        "artifact_type": "q3_official_provider_catalog_public_projection",
        "schema_version": SCHEMA_VERSION,
        "source_artifact_sha256": source_sha256,
        "catalog": projected,
    }


def _project_usage(value: object) -> dict[str, Any] | None:
    if not isinstance(value, Mapping):
        return None
    return _selected(value, ("prompt_tokens", "completion_tokens", "total_tokens"))


def _project_pilot_summary(payload: Mapping[str, Any], source_sha256: str) -> dict[str, Any]:
    if payload.get("artifact_type") != "q3_official_api_excluded_pilot_summary":
        raise PreregistrationBundleError("pilot summary artifact_type is invalid")
    _validate_source_self_hash(payload, "summary_sha256", "pilot summary")

    provider = payload.get("provider_configuration")
    provider_public = (
        _selected(
            provider,
            (
                "provider_id",
                "model",
                "temperature",
                "top_p",
                "max_tokens",
                "timeout_sec",
                "seed_sent_to_provider",
            ),
        )
        if isinstance(provider, Mapping)
        else {}
    )
    task = payload.get("pilot_task")
    task_public = (
        _selected(task, ("id", "category", "oracle_family"))
        if isinstance(task, Mapping)
        else {}
    )
    ledger = payload.get("http_attempt_ledger")
    ledger_public: dict[str, Any] = {}
    if isinstance(ledger, Mapping):
        attempts_public: list[dict[str, Any]] = []
        attempts = ledger.get("attempts")
        if isinstance(attempts, list):
            for row in attempts:
                if not isinstance(row, Mapping):
                    raise PreregistrationBundleError("pilot attempt row must be an object")
                item = _selected(
                    row,
                    (
                        "http_status",
                        "requested_model",
                        "response_model",
                        "transport_failure",
                    ),
                )
                usage = _project_usage(row.get("usage"))
                if usage is not None:
                    item["usage"] = usage
                errors = row.get("usage_binding_errors")
                item["usage_binding_error_count"] = len(errors) if isinstance(errors, list) else None
                attempts_public.append(item)
        ledger_public = _selected(
            ledger,
            ("physical_http_attempt_count", "token_totals", "usage_complete"),
        )
        ledger_public["attempts"] = attempts_public

    evidence = payload.get("evidence_manifest")
    if evidence is not None and not isinstance(evidence, list):
        raise PreregistrationBundleError("pilot evidence_manifest must be a list")
    evidence_rows = evidence if isinstance(evidence, list) else []
    evidence_size = 0
    for row in evidence_rows:
        if not isinstance(row, Mapping):
            raise PreregistrationBundleError("pilot evidence manifest row must be an object")
        size = row.get("size_bytes")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise PreregistrationBundleError("pilot evidence size is invalid")
        evidence_size += size

    row_fields = (
        "arm",
        "block_id",
        "task_id",
        "replicate",
        "usable",
        "diagnostic_passed",
        "repairs_used",
        "pilot_generic_evidence_valid",
        "pilot_generic_confirmation_passed",
        "pilot_generic_chain_passed",
    )

    def project_rows(field: str) -> list[dict[str, Any]]:
        raw = payload.get(field)
        if raw is None:
            return []
        if not isinstance(raw, list) or any(not isinstance(row, Mapping) for row in raw):
            raise PreregistrationBundleError(f"pilot {field} must be an object list")
        return [_selected(row, row_fields) for row in raw]

    return {
        "artifact_type": "q3_official_api_excluded_pilot_public_projection",
        "schema_version": SCHEMA_VERSION,
        "source_artifact_sha256": source_sha256,
        "summary": _selected(
            payload,
            (
                "summary_sha256",
                "artifact_type",
                "schema_version",
                "status",
                "execution_completed",
                "formal_unlock_allowed",
                "included_in_confirmatory_denominator",
                "pilot_readiness_passed",
                "pilot_generic_confirmation_scope",
                "amendment_file_sha256_at_pilot",
                "provider_configuration_sha256",
                "runner_file_sha256",
            ),
        ),
        "pilot_readiness_error_count": len(payload.get("pilot_readiness_errors", []))
        if isinstance(payload.get("pilot_readiness_errors", []), list)
        else None,
        "pilot_task": task_public,
        "provider_configuration": provider_public,
        "http_attempt_ledger": ledger_public,
        "one_shot_rows": project_rows("one_shot_rows"),
        "repair_rows": project_rows("repair_rows"),
        "pilot_generic_confirmation_rows": project_rows("pilot_generic_confirmation_rows"),
        "evidence_closure": {
            "evidence_file_count": len(evidence_rows),
            "evidence_total_size_bytes": evidence_size,
            "evidence_manifest_sha256": canonical_sha256(evidence_rows),
        },
    }


def _walk_json(value: Any, path: tuple[str, ...] = ()) -> Iterable[tuple[tuple[str, ...], Any]]:
    yield path, value
    if isinstance(value, Mapping):
        for key, item in value.items():
            yield from _walk_json(item, path + (str(key),))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _walk_json(item, path + (str(index),))


def _validate_public_projection(value: Mapping[str, Any]) -> None:
    forbidden_keys = {
        "api_key",
        "api_key_env",
        "authorization",
        "credential_environment_variable",
        "headers",
        "request_headers",
        "response_headers",
        "response_body",
        "secret",
    }
    for path, item in _walk_json(value):
        if path and path[-1].casefold() in forbidden_keys:
            raise PreregistrationBundleError(
                f"public projection contains forbidden field: {'.'.join(path)}"
            )
        if isinstance(item, str) and WINDOWS_ABSOLUTE_PATH.match(item):
            raise PreregistrationBundleError(
                f"public projection contains an absolute filesystem path: {'.'.join(path)}"
            )
        if (
            isinstance(item, str)
            and path
            and path[-1].casefold().endswith(("path", "root", "directory"))
            and item.startswith("/")
        ):
            raise PreregistrationBundleError(
                f"public projection contains an absolute filesystem path: {'.'.join(path)}"
            )
    encoded = _json_bytes(value)
    for pattern in SECRET_PATTERNS:
        if pattern.search(encoded):
            raise PreregistrationBundleError("public projection matches a credential pattern")


def _entry_content(entry: EntrySpec, source_root: Path) -> tuple[bytes, dict[str, Any]]:
    source = _resolve_source(source_root, entry.source_path)
    raw = _read_source(source, entry.source_path)
    source_sha256 = _sha256_bytes(raw)
    if entry.transform == "raw":
        content = raw
    else:
        try:
            payload = strict_json_loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError) as exc:
            raise PreregistrationBundleError(
                f"projection source is not strict UTF-8 JSON: {entry.source_path}: {exc}"
            ) from exc
        if not isinstance(payload, dict):
            raise PreregistrationBundleError(
                f"projection source must be a JSON object: {entry.source_path}"
            )
        if entry.transform == "provider_catalog_public":
            projection = _project_provider_catalog(payload, source_sha256)
        elif entry.transform == "pilot_summary_public":
            projection = _project_pilot_summary(payload, source_sha256)
        else:
            raise AssertionError(f"unhandled transform: {entry.transform}")
        _validate_public_projection(projection)
        content = _json_bytes(projection)
    metadata = {
        "entry_id": entry.entry_id,
        "source_path": entry.source_path,
        "archive_path": entry.archive_path,
        "transform": entry.transform,
        "source_sha256": source_sha256,
        "content_sha256": _sha256_bytes(content),
        "size_bytes": len(content),
    }
    return content, metadata


def _collect_entries(
    source_root: str | Path,
    entries: Sequence[EntrySpec],
) -> tuple[dict[str, bytes], list[dict[str, Any]], str]:
    if not entries:
        raise PreregistrationBundleError("bundle allowlist must not be empty")
    normalized = _normalized_spec(entries)
    spec_sha256 = canonical_sha256(normalized)
    contents: dict[str, bytes] = {}
    metadata: list[dict[str, Any]] = []
    for entry in sorted(entries, key=lambda item: item.archive_path.casefold()):
        content, row = _entry_content(entry, Path(source_root))
        contents[entry.archive_path] = content
        metadata.append(row)
    return contents, metadata, spec_sha256


def _fingerprint_from_metadata(
    metadata: Sequence[Mapping[str, Any]], spec_sha256: str
) -> dict[str, Any]:
    payload = {
        "artifact_type": FINGERPRINT_ARTIFACT_TYPE,
        "schema_version": SCHEMA_VERSION,
        "input_spec_sha256": spec_sha256,
        "entries": [dict(row) for row in metadata],
    }
    return _self_hashed(payload, "design_fingerprint_sha256")


def create_design_fingerprint(
    source_root: str | Path,
    entries: Sequence[EntrySpec],
) -> dict[str, Any]:
    """Hash the exact allowlisted sources after their declared transformations."""

    _, metadata, spec_sha256 = _collect_entries(source_root, entries)
    return _fingerprint_from_metadata(metadata, spec_sha256)


def _manifest_from_fingerprint(fingerprint: Mapping[str, Any]) -> dict[str, Any]:
    _validate_self_hash(fingerprint, "design_fingerprint_sha256", "design fingerprint")
    entries = fingerprint.get("entries")
    if not isinstance(entries, list):
        raise PreregistrationBundleError("design fingerprint entries are invalid")
    payload = {
        "artifact_type": MANIFEST_ARTIFACT_TYPE,
        "schema_version": SCHEMA_VERSION,
        "archive_contract": {
            "compression": "ZIP_STORED",
            "entry_order": "casefolded archive_path ascending",
            "file_mode_octal": "100644",
            "timestamp": "1980-01-01T00:00:00",
            "zip_comment": "",
        },
        "input_spec_sha256": fingerprint["input_spec_sha256"],
        "design_fingerprint_sha256": fingerprint["design_fingerprint_sha256"],
        "content_entry_count": len(entries),
        "entries": entries,
    }
    return _self_hashed(payload, "manifest_sha256")


def _zip_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIMESTAMP)
    info.compress_type = zipfile.ZIP_STORED
    info.create_system = 3
    info.external_attr = FIXED_FILE_MODE << 16
    info.internal_attr = 0
    info.comment = b""
    info.extra = b""
    return info


def _build_archive_bytes(manifest: Mapping[str, Any], contents: Mapping[str, bytes]) -> bytes:
    entries = dict(contents)
    entries[MANIFEST_ENTRY] = _json_bytes(manifest)
    buffer = io.BytesIO()
    with zipfile.ZipFile(
        buffer,
        mode="w",
        compression=zipfile.ZIP_STORED,
        allowZip64=True,
        strict_timestamps=True,
    ) as archive:
        archive.comment = b""
        for name in sorted(entries, key=str.casefold):
            archive.writestr(_zip_info(name), entries[name])
    value = buffer.getvalue()
    if len(value) > MAX_ARCHIVE_BYTES:
        raise PreregistrationBundleError(
            f"archive exceeds {MAX_ARCHIVE_BYTES} bytes"
        )
    return value


def _write_immutable(path: Path, value: bytes) -> None:
    destination = Path(path)
    if destination.is_symlink():
        raise PreregistrationBundleError(f"output must not be a symbolic link: {destination}")
    if destination.is_file():
        if destination.read_bytes() != value:
            raise PreregistrationBundleError(f"immutable output differs: {destination}")
        return
    if destination.exists():
        raise PreregistrationBundleError(f"output is not a regular file: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.tmp")
    if temporary.exists():
        raise PreregistrationBundleError(f"stale temporary output requires audit: {temporary}")
    try:
        with temporary.open("xb") as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
    except BaseException:
        if temporary.exists():
            temporary.unlink()
        raise


def build_bundle(
    *,
    source_root: str | Path,
    entries: Sequence[EntrySpec],
    archive_path: str | Path,
    record_path: str | Path,
) -> dict[str, Any]:
    """Build an immutable deterministic ZIP and its byte-binding sidecar."""

    archive_destination = Path(archive_path)
    if archive_destination.resolve() == Path(record_path).resolve():
        raise PreregistrationBundleError("archive and bundle record paths must differ")
    contents, metadata, spec_sha256 = _collect_entries(source_root, entries)
    fingerprint = _fingerprint_from_metadata(metadata, spec_sha256)
    manifest = _manifest_from_fingerprint(fingerprint)
    archive_bytes = _build_archive_bytes(manifest, contents)
    record = _self_hashed(
        {
            "artifact_type": BUNDLE_RECORD_ARTIFACT_TYPE,
            "schema_version": SCHEMA_VERSION,
            "status": "deterministic_preregistration_bundle_built_not_externally_registered",
            "archive_filename": archive_destination.name,
            "archive_sha256": _sha256_bytes(archive_bytes),
            "archive_size_bytes": len(archive_bytes),
            "manifest_entry": MANIFEST_ENTRY,
            "manifest_sha256": manifest["manifest_sha256"],
            "manifest_entry_sha256": _sha256_bytes(_json_bytes(manifest)),
            "design_fingerprint_sha256": fingerprint["design_fingerprint_sha256"],
            "input_spec_sha256": spec_sha256,
            "content_entry_count": len(metadata),
        },
        "bundle_record_sha256",
    )
    _write_immutable(archive_destination, archive_bytes)
    _write_immutable(Path(record_path), _json_bytes(record))
    verify_bundle(
        archive_path=archive_destination,
        record_path=record_path,
        source_root=source_root,
        entries=entries,
    )
    return record


def _require_sha(value: object, *, label: str) -> str:
    if not isinstance(value, str) or not HEX_SHA256.fullmatch(value):
        raise PreregistrationBundleError(f"{label} is not a lowercase SHA-256")
    return value


def _validate_manifest(manifest: Mapping[str, Any]) -> list[dict[str, Any]]:
    required = {
        "artifact_type",
        "schema_version",
        "archive_contract",
        "input_spec_sha256",
        "design_fingerprint_sha256",
        "content_entry_count",
        "entries",
        "manifest_sha256",
    }
    if set(manifest) != required:
        raise PreregistrationBundleError("archive manifest fields differ from the fixed schema")
    if manifest.get("artifact_type") != MANIFEST_ARTIFACT_TYPE or manifest.get("schema_version") != 1:
        raise PreregistrationBundleError("archive manifest identity is invalid")
    _validate_self_hash(manifest, "manifest_sha256", "archive manifest")
    _require_sha(manifest.get("input_spec_sha256"), label="manifest input_spec_sha256")
    _require_sha(
        manifest.get("design_fingerprint_sha256"),
        label="manifest design_fingerprint_sha256",
    )
    expected_contract = {
        "compression": "ZIP_STORED",
        "entry_order": "casefolded archive_path ascending",
        "file_mode_octal": "100644",
        "timestamp": "1980-01-01T00:00:00",
        "zip_comment": "",
    }
    if manifest.get("archive_contract") != expected_contract:
        raise PreregistrationBundleError("archive contract differs")
    rows = manifest.get("entries")
    if not isinstance(rows, list) or not rows:
        raise PreregistrationBundleError("archive manifest entries must be a nonempty list")
    if manifest.get("content_entry_count") != len(rows):
        raise PreregistrationBundleError("archive manifest entry count differs")
    row_fields = {
        "entry_id",
        "source_path",
        "archive_path",
        "transform",
        "source_sha256",
        "content_sha256",
        "size_bytes",
    }
    observed_paths: set[str] = set()
    observed_paths_casefold: set[str] = set()
    observed_ids: set[str] = set()
    normalized_rows: list[dict[str, Any]] = []
    for index, raw in enumerate(rows):
        if not isinstance(raw, dict) or set(raw) != row_fields:
            raise PreregistrationBundleError(f"archive manifest entry {index} is invalid")
        row = dict(raw)
        source_path = _validate_relative_path(
            row.get("source_path"), label=f"manifest entry {index} source_path"
        )
        archive_path = _validate_relative_path(
            row.get("archive_path"), label=f"manifest entry {index} archive_path"
        )
        entry_id = row.get("entry_id")
        if (
            not isinstance(entry_id, str)
            or not re.fullmatch(r"[a-z][a-z0-9_]{1,79}", entry_id)
            or entry_id in observed_ids
        ):
            raise PreregistrationBundleError(f"manifest entry_id is invalid: {entry_id}")
        if (
            archive_path in observed_paths
            or archive_path.casefold() in observed_paths_casefold
            or archive_path == MANIFEST_ENTRY
        ):
            raise PreregistrationBundleError(f"duplicate or reserved archive path: {archive_path}")
        observed_ids.add(entry_id)
        observed_paths.add(archive_path)
        observed_paths_casefold.add(archive_path.casefold())
        if row.get("transform") not in ALLOWED_TRANSFORMS:
            raise PreregistrationBundleError(f"manifest entry transform is invalid: {archive_path}")
        _require_sha(row.get("source_sha256"), label=f"{archive_path} source_sha256")
        _require_sha(row.get("content_sha256"), label=f"{archive_path} content_sha256")
        size = row.get("size_bytes")
        if not isinstance(size, int) or isinstance(size, bool) or not 0 <= size <= MAX_SOURCE_BYTES:
            raise PreregistrationBundleError(f"manifest entry size is invalid: {archive_path}")
        row["source_path"] = source_path
        row["archive_path"] = archive_path
        normalized_rows.append(row)
    if [row["archive_path"] for row in normalized_rows] != sorted(
        observed_paths, key=str.casefold
    ):
        raise PreregistrationBundleError("archive manifest entries are not sorted")
    fingerprint = {
        "artifact_type": FINGERPRINT_ARTIFACT_TYPE,
        "schema_version": SCHEMA_VERSION,
        "input_spec_sha256": manifest["input_spec_sha256"],
        "entries": normalized_rows,
    }
    if canonical_sha256(fingerprint) != manifest["design_fingerprint_sha256"]:
        raise PreregistrationBundleError("archive design fingerprint is invalid")
    return normalized_rows


def _inspect_archive_bytes(value: bytes) -> dict[str, Any]:
    if len(value) > MAX_ARCHIVE_BYTES:
        raise PreregistrationBundleError("archive exceeds the verification size limit")
    try:
        with zipfile.ZipFile(io.BytesIO(value), mode="r") as archive:
            if archive.comment != b"":
                raise PreregistrationBundleError("ZIP comment must be empty")
            infos = archive.infolist()
            names = [info.filename for info in infos]
            if names != sorted(names, key=str.casefold):
                raise PreregistrationBundleError("ZIP entries are not sorted")
            if len(names) != len(set(names)):
                raise PreregistrationBundleError("ZIP contains duplicate entries")
            if MANIFEST_ENTRY not in names:
                raise PreregistrationBundleError("ZIP manifest entry is missing")
            for info in infos:
                _validate_relative_path(info.filename, label="ZIP entry")
                if (
                    info.date_time != FIXED_ZIP_TIMESTAMP
                    or info.compress_type != zipfile.ZIP_STORED
                    or info.create_system != 3
                    or info.external_attr != FIXED_FILE_MODE << 16
                    or info.internal_attr != 0
                    or info.comment != b""
                    or info.extra != b""
                    or info.flag_bits & 0x1
                    or info.is_dir()
                ):
                    raise PreregistrationBundleError(
                        f"ZIP entry metadata differs from the fixed contract: {info.filename}"
                    )
                if info.file_size > MAX_SOURCE_BYTES:
                    raise PreregistrationBundleError(
                        f"ZIP entry exceeds the verification size limit: {info.filename}"
                    )
            raw_manifest = archive.read(MANIFEST_ENTRY)
            try:
                manifest_value = strict_json_loads(raw_manifest.decode("utf-8"))
            except (UnicodeError, ValueError) as exc:
                raise PreregistrationBundleError(f"ZIP manifest JSON is invalid: {exc}") from exc
            if not isinstance(manifest_value, dict):
                raise PreregistrationBundleError("ZIP manifest must be an object")
            rows = _validate_manifest(manifest_value)
            if raw_manifest != _json_bytes(manifest_value):
                raise PreregistrationBundleError("ZIP manifest serialization is not canonical")
            expected_names = sorted(
                [row["archive_path"] for row in rows] + [MANIFEST_ENTRY], key=str.casefold
            )
            if names != expected_names:
                raise PreregistrationBundleError("ZIP contents differ from the manifest")
            for row in rows:
                content = archive.read(row["archive_path"])
                if len(content) != row["size_bytes"]:
                    raise PreregistrationBundleError(
                        f"ZIP entry size differs: {row['archive_path']}"
                    )
                if _sha256_bytes(content) != row["content_sha256"]:
                    raise PreregistrationBundleError(
                        f"ZIP entry hash differs: {row['archive_path']}"
                    )
                if row["transform"] == "raw" and row["source_path"].casefold().endswith(
                    ".json"
                ):
                    try:
                        strict_json_loads(content.decode("utf-8"))
                    except (UnicodeError, ValueError) as exc:
                        raise PreregistrationBundleError(
                            f"archived raw JSON is not strict: {row['archive_path']}: {exc}"
                        ) from exc
                elif row["transform"] != "raw":
                    try:
                        projection = strict_json_loads(content.decode("utf-8"))
                    except (UnicodeError, ValueError) as exc:
                        raise PreregistrationBundleError(
                            f"archived public projection is invalid: {row['archive_path']}: {exc}"
                        ) from exc
                    if not isinstance(projection, dict) or content != _json_bytes(projection):
                        raise PreregistrationBundleError(
                            f"archived public projection is not canonical: {row['archive_path']}"
                        )
                    expected_type = {
                        "provider_catalog_public": "q3_official_provider_catalog_public_projection",
                        "pilot_summary_public": "q3_official_api_excluded_pilot_public_projection",
                    }[row["transform"]]
                    if (
                        projection.get("artifact_type") != expected_type
                        or projection.get("schema_version") != SCHEMA_VERSION
                        or projection.get("source_artifact_sha256") != row["source_sha256"]
                    ):
                        raise PreregistrationBundleError(
                            f"archived public projection binding differs: {row['archive_path']}"
                        )
                    _validate_public_projection(projection)
    except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
        raise PreregistrationBundleError(f"invalid deterministic ZIP: {exc}") from exc
    return {
        "manifest": manifest_value,
        "manifest_entry_sha256": _sha256_bytes(raw_manifest),
        "archive_sha256": _sha256_bytes(value),
        "archive_size_bytes": len(value),
    }


def _read_bounded(path: Path, limit: int, label: str) -> bytes:
    try:
        size = path.stat().st_size
        if size > limit:
            raise PreregistrationBundleError(f"{label} exceeds {limit} bytes")
        value = path.read_bytes()
    except OSError as exc:
        raise PreregistrationBundleError(f"cannot read {label} {path}: {exc}") from exc
    if len(value) != size:
        raise PreregistrationBundleError(f"{label} changed while being read: {path}")
    return value


def _validate_bundle_record(record: Mapping[str, Any], observed: Mapping[str, Any]) -> None:
    required = {
        "artifact_type",
        "schema_version",
        "status",
        "archive_filename",
        "archive_sha256",
        "archive_size_bytes",
        "manifest_entry",
        "manifest_sha256",
        "manifest_entry_sha256",
        "design_fingerprint_sha256",
        "input_spec_sha256",
        "content_entry_count",
        "bundle_record_sha256",
    }
    if set(record) != required:
        raise PreregistrationBundleError("bundle record fields differ from the fixed schema")
    if record.get("artifact_type") != BUNDLE_RECORD_ARTIFACT_TYPE or record.get("schema_version") != 1:
        raise PreregistrationBundleError("bundle record identity is invalid")
    if record.get("status") != "deterministic_preregistration_bundle_built_not_externally_registered":
        raise PreregistrationBundleError("bundle record status is invalid")
    _validate_self_hash(record, "bundle_record_sha256", "bundle record")
    manifest = observed["manifest"]
    comparisons = {
        "archive_sha256": observed["archive_sha256"],
        "archive_size_bytes": observed["archive_size_bytes"],
        "manifest_entry": MANIFEST_ENTRY,
        "manifest_sha256": manifest["manifest_sha256"],
        "manifest_entry_sha256": observed["manifest_entry_sha256"],
        "design_fingerprint_sha256": manifest["design_fingerprint_sha256"],
        "input_spec_sha256": manifest["input_spec_sha256"],
        "content_entry_count": manifest["content_entry_count"],
    }
    failed = [key for key, expected in comparisons.items() if record.get(key) != expected]
    if failed:
        raise PreregistrationBundleError(
            "bundle record binding differs: " + ", ".join(sorted(failed, key=str.casefold))
        )


def verify_bundle(
    *,
    archive_path: str | Path,
    record_path: str | Path | None = None,
    source_root: str | Path | None = None,
    entries: Sequence[EntrySpec] | None = None,
) -> dict[str, Any]:
    """Fail closed on archive, sidecar, or optional source reconstruction drift."""

    archive = Path(archive_path)
    value = _read_bounded(archive, MAX_ARCHIVE_BYTES, "bundle archive")
    observed = _inspect_archive_bytes(value)
    if record_path is not None:
        record = _read_json(Path(record_path), label="bundle record")
        _validate_bundle_record(record, observed)
        if record.get("archive_filename") != archive.name:
            raise PreregistrationBundleError("bundle record archive_filename differs")
    if (source_root is None) != (entries is None):
        raise PreregistrationBundleError(
            "source_root and entries must be supplied together for source verification"
        )
    if source_root is not None and entries is not None:
        contents, metadata, spec_sha256 = _collect_entries(source_root, entries)
        fingerprint = _fingerprint_from_metadata(metadata, spec_sha256)
        expected_manifest = _manifest_from_fingerprint(fingerprint)
        if observed["manifest"] != expected_manifest:
            raise PreregistrationBundleError("bundle manifest differs from the allowlisted sources")
        expected_archive = _build_archive_bytes(expected_manifest, contents)
        if expected_archive != value:
            raise PreregistrationBundleError("bundle bytes are not the deterministic source rebuild")
    manifest = observed["manifest"]
    return {
        "artifact_type": "q3_preregistration_bundle_verification",
        "schema_version": SCHEMA_VERSION,
        "verified": True,
        "archive_sha256": observed["archive_sha256"],
        "archive_size_bytes": observed["archive_size_bytes"],
        "manifest_sha256": manifest["manifest_sha256"],
        "manifest_entry_sha256": observed["manifest_entry_sha256"],
        "design_fingerprint_sha256": manifest["design_fingerprint_sha256"],
        "content_entry_count": manifest["content_entry_count"],
        "source_rebuild_verified": source_root is not None,
    }


def _parse_utc(value: object, label: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise PreregistrationBundleError(f"{label} must be a UTC timestamp")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise PreregistrationBundleError(f"{label} is not ISO-8601: {value}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise PreregistrationBundleError(f"{label} must have an explicit UTC offset")
    return parsed.astimezone(timezone.utc)


def _validate_https_url(value: object, *, label: str, allowed_hosts: set[str]) -> str:
    if not isinstance(value, str):
        raise PreregistrationBundleError(f"{label} must be an HTTPS URL")
    parsed = urllib.parse.urlparse(value)
    host = (parsed.hostname or "").casefold()
    allowed = host in allowed_hosts or any(host.endswith("." + item) for item in allowed_hosts)
    if parsed.scheme.casefold() != "https" or not allowed or parsed.username or parsed.password:
        raise PreregistrationBundleError(f"{label} is not on the official HTTPS allowlist")
    if parsed.fragment:
        raise PreregistrationBundleError(f"{label} must not contain a fragment")
    return value


def _fetch(url: str, *, limit: int, timeout: float, label: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json, application/zip", "User-Agent": "q3-preregistration-verifier/1"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise PreregistrationBundleError(f"{label} returned HTTP {response.status}")
            value = response.read(limit + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise PreregistrationBundleError(f"cannot download {label}: {exc}") from exc
    if len(value) > limit:
        raise PreregistrationBundleError(f"downloaded {label} exceeds {limit} bytes")
    return value


def _validate_remote_metadata(receipt: Mapping[str, Any], metadata: Mapping[str, Any]) -> None:
    service = receipt["service"]
    record_id = str(receipt["record_id"])
    registered_at = _parse_utc(receipt["registered_at_utc"], "receipt registered_at_utc")
    if service == "osf":
        data = metadata.get("data")
        if not isinstance(data, Mapping) or data.get("type") != "registrations":
            raise PreregistrationBundleError("OSF resource is a project, not a Registration")
        if str(data.get("id")) != record_id:
            raise PreregistrationBundleError("OSF Registration id differs")
        attributes = data.get("attributes")
        if not isinstance(attributes, Mapping) or attributes.get("withdrawn") is True:
            raise PreregistrationBundleError("OSF Registration is missing or withdrawn")
        observed_time = _parse_utc(attributes.get("date_registered"), "OSF date_registered")
        if observed_time != registered_at:
            raise PreregistrationBundleError("OSF Registration timestamp differs from receipt")
    elif service == "zenodo":
        if str(metadata.get("id")) != record_id:
            raise PreregistrationBundleError("Zenodo record id differs")
        if metadata.get("is_draft") is True or metadata.get("submitted") is False:
            raise PreregistrationBundleError("Zenodo draft/deposition is not a published record")
        if metadata.get("status") not in {None, "published"}:
            raise PreregistrationBundleError("Zenodo record status is not published")
        record_metadata = metadata.get("metadata")
        publication_date = (
            record_metadata.get("publication_date")
            if isinstance(record_metadata, Mapping)
            else None
        )
        if not isinstance(publication_date, str) or not publication_date:
            raise PreregistrationBundleError("Zenodo record lacks a publication date")
        if publication_date != registered_at.date().isoformat():
            raise PreregistrationBundleError("Zenodo publication date differs from receipt")
    else:
        raise AssertionError(f"unhandled registration service: {service}")


def verify_registration(
    *,
    archive_path: str | Path,
    record_path: str | Path,
    receipt_path: str | Path,
    downloaded_archive_path: str | Path | None = None,
    metadata_response_path: str | Path | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Verify a real OSF Registration or published Zenodo record and re-download.

    For an offline audit, ``downloaded_archive_path`` must be an independently
    saved download and ``metadata_response_path`` the captured official API
    response.  Omitting either path performs the corresponding HTTPS request.
    """

    local = verify_bundle(archive_path=archive_path, record_path=record_path)
    record = _read_json(Path(record_path), label="bundle record")
    receipt = _read_json(Path(receipt_path), label="external registration receipt")
    required = {
        "artifact_type",
        "schema_version",
        "service",
        "record_kind",
        "record_status",
        "record_id",
        "registered_at_utc",
        "public_record_url",
        "metadata_url",
        "archive_download_url",
        "registration_metadata_sha256",
        "bundle_binding",
        "receipt_sha256",
    }
    if set(receipt) != required:
        raise PreregistrationBundleError("registration receipt fields differ from the fixed schema")
    if receipt.get("artifact_type") != RECEIPT_ARTIFACT_TYPE or receipt.get("schema_version") != 1:
        raise PreregistrationBundleError("registration receipt identity is invalid")
    _validate_self_hash(receipt, "receipt_sha256", "registration receipt")
    service = receipt.get("service")
    expected_identity = {
        "osf": ("osf_registration", "registered"),
        "zenodo": ("zenodo_published_record", "published"),
    }
    if service not in expected_identity or (
        receipt.get("record_kind"), receipt.get("record_status")
    ) != expected_identity[service]:
        raise PreregistrationBundleError(
            "receipt must identify an OSF Registration or a published Zenodo record"
        )
    record_id = receipt.get("record_id")
    if not isinstance(record_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{3,80}", record_id):
        raise PreregistrationBundleError("registration receipt record_id is invalid")
    _parse_utc(receipt.get("registered_at_utc"), "receipt registered_at_utc")
    hosts = {"osf.io", "api.osf.io"} if service == "osf" else {"zenodo.org", "www.zenodo.org"}
    public_url = _validate_https_url(
        receipt.get("public_record_url"), label="public_record_url", allowed_hosts=hosts
    )
    metadata_url = _validate_https_url(
        receipt.get("metadata_url"), label="metadata_url", allowed_hosts=hosts
    )
    download_url = _validate_https_url(
        receipt.get("archive_download_url"), label="archive_download_url", allowed_hosts=hosts
    )
    if record_id.casefold() not in urllib.parse.urlparse(public_url).path.casefold():
        raise PreregistrationBundleError("public record URL does not contain record_id")
    metadata_path = urllib.parse.urlparse(metadata_url).path.rstrip("/")
    if service == "osf" and f"/registrations/{record_id}" not in metadata_path:
        raise PreregistrationBundleError("OSF metadata URL is not a Registration endpoint")
    if service == "zenodo" and not metadata_path.endswith(f"/api/records/{record_id}"):
        raise PreregistrationBundleError("Zenodo metadata URL is not a published-record endpoint")

    binding = receipt.get("bundle_binding")
    binding_fields = {
        "archive_sha256",
        "archive_size_bytes",
        "manifest_sha256",
        "manifest_entry_sha256",
        "design_fingerprint_sha256",
        "bundle_record_sha256",
    }
    if not isinstance(binding, dict) or set(binding) != binding_fields:
        raise PreregistrationBundleError("registration receipt bundle binding is invalid")
    expected_binding = {
        "archive_sha256": local["archive_sha256"],
        "archive_size_bytes": local["archive_size_bytes"],
        "manifest_sha256": local["manifest_sha256"],
        "manifest_entry_sha256": local["manifest_entry_sha256"],
        "design_fingerprint_sha256": local["design_fingerprint_sha256"],
        "bundle_record_sha256": record["bundle_record_sha256"],
    }
    if binding != expected_binding:
        raise PreregistrationBundleError("registration receipt does not bind the local bundle")

    if metadata_response_path is None:
        metadata_bytes = _fetch(
            metadata_url, limit=8 * 1024 * 1024, timeout=timeout, label="registration metadata"
        )
    else:
        metadata_bytes = _read_bounded(
            Path(metadata_response_path), 8 * 1024 * 1024, "registration metadata response"
        )
    if _sha256_bytes(metadata_bytes) != _require_sha(
        receipt.get("registration_metadata_sha256"),
        label="receipt registration_metadata_sha256",
    ):
        raise PreregistrationBundleError("registration metadata hash differs from receipt")
    try:
        metadata = strict_json_loads(metadata_bytes.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise PreregistrationBundleError(f"registration metadata JSON is invalid: {exc}") from exc
    if not isinstance(metadata, dict):
        raise PreregistrationBundleError("registration metadata must be an object")
    _validate_remote_metadata(receipt, metadata)

    if downloaded_archive_path is None:
        remote_archive = _fetch(
            download_url,
            limit=MAX_ARCHIVE_BYTES,
            timeout=timeout,
            label="registered bundle archive",
        )
    else:
        downloaded = Path(downloaded_archive_path)
        if downloaded.resolve() == Path(archive_path).resolve():
            raise PreregistrationBundleError(
                "downloaded archive must be an independent re-download, not the local source"
            )
        remote_archive = _read_bounded(
            downloaded, MAX_ARCHIVE_BYTES, "downloaded registered bundle archive"
        )
    remote = _inspect_archive_bytes(remote_archive)
    if (
        remote["archive_sha256"] != expected_binding["archive_sha256"]
        or remote["archive_size_bytes"] != expected_binding["archive_size_bytes"]
        or remote["manifest"]["manifest_sha256"] != expected_binding["manifest_sha256"]
        or remote["manifest_entry_sha256"] != expected_binding["manifest_entry_sha256"]
        or remote["manifest"]["design_fingerprint_sha256"]
        != expected_binding["design_fingerprint_sha256"]
    ):
        raise PreregistrationBundleError("re-downloaded registration bundle differs")
    return {
        "artifact_type": "q3_external_preregistration_verification",
        "schema_version": SCHEMA_VERSION,
        "verified": True,
        "service": service,
        "record_id": record_id,
        "record_kind": receipt["record_kind"],
        "archive_sha256": remote["archive_sha256"],
        "manifest_sha256": remote["manifest"]["manifest_sha256"],
        "design_fingerprint_sha256": remote["manifest"]["design_fingerprint_sha256"],
        "metadata_verified": True,
        "independent_archive_redownload_verified": True,
    }


def _write_json_result(path: Path | None, payload: Mapping[str, Any]) -> None:
    if path is None:
        print(json.dumps(payload, allow_nan=False, ensure_ascii=True, sort_keys=True))
    else:
        _write_immutable(path, _json_bytes(payload))


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    fingerprint = subparsers.add_parser("fingerprint", help="hash the explicit input allowlist")
    fingerprint.add_argument("--source-root", type=Path, default=ROOT)
    fingerprint.add_argument("--spec", type=Path, required=True)
    fingerprint.add_argument("--output", type=Path)

    build = subparsers.add_parser("build", help="build the deterministic archive and sidecar")
    build.add_argument("--source-root", type=Path, default=ROOT)
    build.add_argument("--spec", type=Path, required=True)
    build.add_argument("--archive", type=Path, required=True)
    build.add_argument("--record", type=Path, required=True)

    verify = subparsers.add_parser("verify", help="verify archive metadata, content, and bindings")
    verify.add_argument("--archive", type=Path, required=True)
    verify.add_argument("--record", type=Path)
    verify.add_argument("--source-root", type=Path)
    verify.add_argument("--spec", type=Path)

    registration = subparsers.add_parser(
        "verify-registration",
        help="verify external registration metadata and an independent archive download",
    )
    registration.add_argument("--archive", type=Path, required=True)
    registration.add_argument("--record", type=Path, required=True)
    registration.add_argument("--receipt", type=Path, required=True)
    registration.add_argument("--downloaded-archive", type=Path)
    registration.add_argument("--metadata-response", type=Path)
    registration.add_argument("--timeout", type=float, default=30.0)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.command == "fingerprint":
        result = create_design_fingerprint(
            args.source_root, load_manifest_spec(args.spec)
        )
        _write_json_result(args.output, result)
    elif args.command == "build":
        result = build_bundle(
            source_root=args.source_root,
            entries=load_manifest_spec(args.spec),
            archive_path=args.archive,
            record_path=args.record,
        )
        print(json.dumps(result, allow_nan=False, ensure_ascii=True, sort_keys=True))
    elif args.command == "verify":
        if (args.source_root is None) != (args.spec is None):
            raise PreregistrationBundleError(
                "--source-root and --spec must be supplied together"
            )
        result = verify_bundle(
            archive_path=args.archive,
            record_path=args.record,
            source_root=args.source_root,
            entries=load_manifest_spec(args.spec) if args.spec is not None else None,
        )
        print(json.dumps(result, allow_nan=False, ensure_ascii=True, sort_keys=True))
    elif args.command == "verify-registration":
        result = verify_registration(
            archive_path=args.archive,
            record_path=args.record,
            receipt_path=args.receipt,
            downloaded_archive_path=args.downloaded_archive,
            metadata_response_path=args.metadata_response,
            timeout=args.timeout,
        )
        print(json.dumps(result, allow_nan=False, ensure_ascii=True, sort_keys=True))
    else:
        raise AssertionError(f"unhandled command: {args.command}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
