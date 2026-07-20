"""Build and validate the frozen Q3 two-reviewer semantic-review evidence chain.

The public packet contains only opaque item identifiers, task text, terminal
source, and the frozen rubric.  Cell identities and source hashes remain in a
separate private mapping.  All artifacts are strict JSON, self-hashed, and
immutable once written.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import paper_q3_official_analysis as official_analysis


DEFAULT_TASKS = official_analysis.DEFAULT_TASKS
DEFAULT_RUBRIC = official_analysis.DEFAULT_SEMANTIC_RUBRIC
FORMAL_CELL_COUNT = 720
PACKET_HASH_FIELD = "packet_sha256"
MAPPING_HASH_FIELD = "mapping_sha256"
COMMITMENT_HASH_FIELD = "commitment_sha256"
FORM_HASH_FIELD = "form_sha256"
ADJUDICATION_HASH_FIELD = "adjudication_sha256"
EVIDENCE_HASH_FIELD = "semantic_review_sha256"

_HEX_64 = re.compile(r"[0-9a-f]{64}\Z")
_OPAQUE_ITEM_ID = re.compile(r"item-[0-9]{4}\Z")
_REVIEWER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
_SIGNED_AT_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z")
_REVIEWER_COMMITMENT_KEYS = {
    "artifact_type",
    "schema_version",
    "status",
    "reviewer_id",
    "identity_commitment_sha256",
    "public_key_fingerprint_sha256",
    "python_qualification",
    "quantitative_strategy_qualification",
    "not_manuscript_author",
    "no_study_development_contribution",
    "no_conflict_of_interest",
    "design_fingerprint_sha256",
    "task_corpus_file_sha256",
    "semantic_rubric_file_sha256",
    "blinded_review_runner_file_sha256",
    "review_packet_not_accessed_before_commitment",
    "independent_first_pass",
    "discussion_before_first_pass_prohibited",
    "signed_at_utc",
    COMMITMENT_HASH_FIELD,
}
_PUBLIC_PACKET_KEYS = {
    "artifact_type",
    "schema_version",
    "rubric_binding",
    "rubric",
    "items",
    PACKET_HASH_FIELD,
}
_PUBLIC_ITEM_KEYS = {"item_id", "task_text", "source"}
_PUBLIC_FILENAME_FORBIDDEN = (
    "qwen",
    "deepseek",
    "provider",
    "interface_one_shot",
    "contract_one_shot",
    "contract_bounded_repair",
    "replicate",
    "diagnostic",
    "confirmation",
    "repair",
    "source_hash",
    "source_sha256",
)


class BlindedReviewError(ValueError):
    """Raised when review material violates the frozen evidence contract."""


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise BlindedReviewError(f"duplicate JSON object key: {key}")
        result[key] = value
    return result


def _reject_nonfinite_json(value: str) -> None:
    raise BlindedReviewError(f"non-finite JSON number is prohibited: {value}")


def read_strict_json(path: Path) -> dict[str, Any]:
    """Read a UTF-8 JSON object while rejecting duplicate keys and NaN/Infinity."""

    candidate = Path(path)
    try:
        text = candidate.read_text(encoding="utf-8")
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_nonfinite_json,
        )
    except BlindedReviewError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BlindedReviewError(f"invalid JSON artifact {candidate}: {exc}") from exc
    if not isinstance(value, dict):
        raise BlindedReviewError(f"JSON artifact must be an object: {candidate}")
    _assert_finite(value, label=str(candidate))
    return value


def _assert_finite(value: Any, *, label: str) -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise BlindedReviewError(f"{label} contains a non-finite number")
    if isinstance(value, Mapping):
        for child in value.values():
            _assert_finite(child, label=label)
    elif isinstance(value, list):
        for child in value:
            _assert_finite(child, label=label)


def _json_bytes(value: Mapping[str, Any]) -> bytes:
    _assert_finite(value, label="JSON artifact")
    try:
        encoded = json.dumps(
            dict(value),
            ensure_ascii=True,
            allow_nan=False,
            indent=2,
            sort_keys=True,
        )
    except (TypeError, ValueError) as exc:
        raise BlindedReviewError(f"artifact is not strict JSON: {exc}") from exc
    return (encoded + "\n").encode("utf-8")


def _stable_hash(value: Mapping[str, Any]) -> str:
    _assert_finite(value, label="self-hash projection")
    try:
        encoded = json.dumps(
            dict(value),
            ensure_ascii=True,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise BlindedReviewError(f"self-hash projection is not strict JSON: {exc}") from exc
    return hashlib.sha256(encoded).hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    try:
        return _sha256_bytes(Path(path).read_bytes())
    except OSError as exc:
        raise BlindedReviewError(f"cannot hash artifact {path}: {exc}") from exc


def _with_self_hash(payload: Mapping[str, Any], field: str) -> dict[str, Any]:
    if field in payload:
        raise BlindedReviewError(f"self-hash field already exists: {field}")
    result = copy.deepcopy(dict(payload))
    result[field] = _stable_hash(result)
    return result


def _validate_self_hash(
    payload: Mapping[str, Any], field: str, *, artifact_label: str
) -> str:
    claimed = payload.get(field)
    projection = {key: value for key, value in payload.items() if key != field}
    if not isinstance(claimed, str) or not _HEX_64.fullmatch(claimed):
        raise BlindedReviewError(f"{artifact_label} has an invalid {field}")
    if claimed != _stable_hash(projection):
        raise BlindedReviewError(f"{artifact_label} self-hash is invalid")
    return claimed


def _immutable_write(path: Path, payload: Mapping[str, Any]) -> None:
    destination = Path(path)
    encoded = _json_bytes(payload)
    if destination.exists():
        if destination.is_symlink() or not destination.is_file():
            raise BlindedReviewError(f"immutable destination is not a regular file: {destination}")
        try:
            existing = destination.read_bytes()
        except OSError as exc:
            raise BlindedReviewError(f"cannot read immutable destination {destination}: {exc}") from exc
        if existing != encoded:
            raise BlindedReviewError(f"refusing to overwrite immutable artifact: {destination}")
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError as exc:
        raise BlindedReviewError(f"immutable destination appeared concurrently: {destination}") from exc
    except OSError as exc:
        try:
            if destination.is_file() and destination.stat().st_size != len(encoded):
                destination.unlink()
        except OSError:
            pass
        raise BlindedReviewError(f"cannot write immutable artifact {destination}: {exc}") from exc


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and _HEX_64.fullmatch(value) is not None


def _is_signed_at_utc(value: Any) -> bool:
    if not isinstance(value, str) or _SIGNED_AT_UTC.fullmatch(value) is None:
        return False
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def _safe_basename(value: str, *, label: str) -> str:
    if not value or Path(value).name != value or "/" in value or "\\" in value:
        raise BlindedReviewError(f"{label} must be a path-free filename")
    if value in {".", ".."}:
        raise BlindedReviewError(f"{label} is unsafe")
    return value


def _validate_public_packet_filename(path: Path) -> None:
    name = _safe_basename(Path(path).name, label="review packet filename").casefold()
    if any(token in name for token in _PUBLIC_FILENAME_FORBIDDEN):
        raise BlindedReviewError("review packet filename leaks a blinded experimental attribute")
    if re.search(r"(?:^|[^a-z0-9])r(?:ep)?0?[12](?:[^a-z0-9]|$)", name):
        raise BlindedReviewError("review packet filename leaks a replicate label")


def _safe_file_under(root: Path, path: Path, *, label: str) -> Path:
    campaign_root = Path(root).resolve()
    candidate = Path(path)
    if candidate.is_symlink():
        raise BlindedReviewError(f"{label} may not be a symbolic link: {candidate}")
    resolved = candidate.resolve()
    try:
        resolved.relative_to(campaign_root)
    except ValueError as exc:
        raise BlindedReviewError(f"{label} escapes the formal campaign root: {candidate}") from exc
    if not resolved.is_file():
        raise BlindedReviewError(f"{label} is not a regular file: {candidate}")
    return resolved


def _ensure_output_outside_campaign(root: Path, path: Path) -> None:
    campaign_root = Path(root).resolve()
    destination = Path(path).resolve(strict=False)
    try:
        destination.relative_to(campaign_root)
    except ValueError:
        return
    raise BlindedReviewError(
        "review artifacts must remain outside the closed formal campaign evidence root"
    )


def _dimension_specs(rubric: Mapping[str, Any]) -> tuple[tuple[str, bool], ...]:
    raw = rubric.get("dimensions")
    if not isinstance(raw, list) or not raw:
        raise BlindedReviewError("semantic rubric has no frozen dimensions")
    result: list[tuple[str, bool]] = []
    observed: set[str] = set()
    for index, row in enumerate(raw, start=1):
        if not isinstance(row, Mapping):
            raise BlindedReviewError(f"semantic rubric dimension {index} is not an object")
        dimension_id = row.get("id")
        if (
            not isinstance(dimension_id, str)
            or not dimension_id
            or dimension_id in observed
            or type(row.get("essential")) is not bool
            or any(not isinstance(row.get(f"score_{score}"), str) for score in range(3))
        ):
            raise BlindedReviewError(f"semantic rubric dimension {index} is invalid")
        observed.add(dimension_id)
        result.append((dimension_id, bool(row["essential"])))
    return tuple(result)


def _validate_packet(
    packet: Mapping[str, Any], *, expected_rubric_file_sha256: str | None = None
) -> tuple[str, ...]:
    if set(packet) != _PUBLIC_PACKET_KEYS:
        unexpected = sorted(set(packet) - _PUBLIC_PACKET_KEYS, key=str.casefold)
        missing = sorted(_PUBLIC_PACKET_KEYS - set(packet), key=str.casefold)
        raise BlindedReviewError(
            f"public packet fields differ; missing={missing!r}, unexpected={unexpected!r}"
        )
    if (
        packet.get("artifact_type") != "q3_semantic_blind_review_packet"
        or packet.get("schema_version") != 1
    ):
        raise BlindedReviewError("public packet type or schema differs")
    packet_hash = _validate_self_hash(packet, PACKET_HASH_FIELD, artifact_label="review packet")
    binding = packet.get("rubric_binding")
    if not isinstance(binding, Mapping) or set(binding) != {"file_sha256"}:
        raise BlindedReviewError("public packet rubric binding differs")
    rubric_hash = binding.get("file_sha256")
    if not _is_sha256(rubric_hash):
        raise BlindedReviewError("public packet rubric file hash is invalid")
    if expected_rubric_file_sha256 is not None and rubric_hash != expected_rubric_file_sha256:
        raise BlindedReviewError("public packet does not bind the frozen semantic rubric")
    rubric = packet.get("rubric")
    if not isinstance(rubric, Mapping):
        raise BlindedReviewError("public packet rubric content is missing")
    dimensions = tuple(dimension_id for dimension_id, _ in _dimension_specs(rubric))
    raw_items = packet.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise BlindedReviewError("public packet contains no blind items")
    for index, raw in enumerate(raw_items, start=1):
        expected_id = f"item-{index:04d}"
        if not isinstance(raw, Mapping) or set(raw) != _PUBLIC_ITEM_KEYS:
            raise BlindedReviewError(f"public packet item {index} fields differ")
        if raw.get("item_id") != expected_id or not _OPAQUE_ITEM_ID.fullmatch(expected_id):
            raise BlindedReviewError(f"public packet item {index} is not opaque and ordered")
        if not isinstance(raw.get("task_text"), str) or not isinstance(raw.get("source"), str):
            raise BlindedReviewError(f"public packet item {index} text/source is invalid")
    if packet_hash != packet[PACKET_HASH_FIELD]:
        raise BlindedReviewError("public packet hash differs")
    return dimensions


def _cell_sort_key(row: Mapping[str, Any]) -> tuple[str, str, int, str]:
    return (
        str(row["task_id"]).casefold(),
        str(row["provider_id"]).casefold(),
        int(row["replicate"]),
        str(row["arm"]).casefold(),
    )


def _validate_source_cells(
    cells: Sequence[Mapping[str, Any]],
    tasks: Mapping[str, str],
    *,
    expected_cell_count: int,
    enforce_formal_design: bool,
) -> list[dict[str, Any]]:
    if len(cells) != expected_cell_count:
        raise BlindedReviewError(
            f"terminal source table must contain {expected_cell_count} cells, observed {len(cells)}"
        )
    normalized: list[dict[str, Any]] = []
    identities: set[tuple[str, str, int, str]] = set()
    for index, raw in enumerate(cells, start=1):
        if not isinstance(raw, Mapping):
            raise BlindedReviewError(f"terminal source cell {index} is not an object")
        task_id = raw.get("task_id")
        provider_id = raw.get("provider_id")
        replicate = raw.get("replicate")
        arm = raw.get("arm")
        source = raw.get("source")
        source_hash = raw.get("source_sha256")
        if not isinstance(task_id, str) or task_id not in tasks:
            raise BlindedReviewError(f"terminal source cell {index} has an invalid task_id")
        if not isinstance(provider_id, str) or not provider_id:
            raise BlindedReviewError(f"terminal source cell {index} has an invalid provider_id")
        if isinstance(replicate, bool) or not isinstance(replicate, int) or replicate < 1:
            raise BlindedReviewError(f"terminal source cell {index} has an invalid replicate")
        if not isinstance(arm, str) or not arm:
            raise BlindedReviewError(f"terminal source cell {index} has an invalid arm")
        if not isinstance(source, str) or not _is_sha256(source_hash):
            raise BlindedReviewError(f"terminal source cell {index} source binding is invalid")
        if _sha256_bytes(source.encode("utf-8")) != source_hash:
            raise BlindedReviewError(f"terminal source cell {index} source hash differs")
        identity = (task_id, provider_id, replicate, arm)
        if identity in identities:
            raise BlindedReviewError(f"duplicate formal cell identity: {identity!r}")
        identities.add(identity)
        normalized.append(
            {
                "task_id": task_id,
                "provider_id": provider_id,
                "replicate": replicate,
                "arm": arm,
                "source": source,
                "source_sha256": source_hash,
            }
        )
    if enforce_formal_design:
        expected = {
            (task_id, provider_id, replicate, arm)
            for task_id in sorted(tasks, key=str.casefold)
            for provider_id in official_analysis.PROVIDERS
            for replicate in official_analysis.REPLICATES
            for arm in official_analysis.ARMS
        }
        if identities != expected or len(expected) != FORMAL_CELL_COUNT:
            raise BlindedReviewError("terminal sources do not enumerate the exact frozen 720-cell design")
    return sorted(normalized, key=_cell_sort_key)


def build_review_materials(
    cells: Sequence[Mapping[str, Any]],
    *,
    tasks: Mapping[str, str],
    rubric: Mapping[str, Any],
    rubric_file_sha256: str,
    task_corpus_file_sha256: str,
    campaign_bindings: Mapping[str, Any],
    expected_cell_count: int = FORMAL_CELL_COUNT,
    enforce_formal_design: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Create a public packet and a separate private 720-cell mapping."""

    if not _is_sha256(rubric_file_sha256) or not _is_sha256(task_corpus_file_sha256):
        raise BlindedReviewError("frozen task/rubric file binding is invalid")
    _dimension_specs(rubric)
    normalized = _validate_source_cells(
        cells,
        tasks,
        expected_cell_count=expected_cell_count,
        enforce_formal_design=enforce_formal_design,
    )
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for row in normalized:
        key = (row["task_id"], row["source_sha256"])
        unique.setdefault(
            key,
            {
                "task_id": row["task_id"],
                "source_sha256": row["source_sha256"],
                "source": row["source"],
            },
        )
    canonical_pairs = sorted(unique, key=lambda key: (key[0].casefold(), key[1]))
    order_seed = _stable_hash(
        {
            "domain": "q3-semantic-review-order-v1",
            "rubric_file_sha256": rubric_file_sha256,
            "pairs": [[task_id, source_hash] for task_id, source_hash in canonical_pairs],
        }
    )

    def permutation_key(key: tuple[str, str]) -> tuple[str, str, str]:
        task_id, source_hash = key
        digest = _sha256_bytes(f"{order_seed}\0{task_id}\0{source_hash}".encode("utf-8"))
        return digest, task_id.casefold(), source_hash

    ordered_pairs = sorted(canonical_pairs, key=permutation_key)
    pair_to_item: dict[tuple[str, str], str] = {}
    public_items: list[dict[str, Any]] = []
    private_items: list[dict[str, Any]] = []
    for index, key in enumerate(ordered_pairs, start=1):
        task_id, source_hash = key
        item_id = f"item-{index:04d}"
        pair_to_item[key] = item_id
        row = unique[key]
        public_items.append(
            {
                "item_id": item_id,
                "task_text": tasks[task_id],
                "source": row["source"],
            }
        )
        private_items.append(
            {
                "item_id": item_id,
                "task_id": task_id,
                "source_sha256": source_hash,
            }
        )
    packet = _with_self_hash(
        {
            "artifact_type": "q3_semantic_blind_review_packet",
            "schema_version": 1,
            "rubric_binding": {"file_sha256": rubric_file_sha256},
            "rubric": copy.deepcopy(dict(rubric)),
            "items": public_items,
        },
        PACKET_HASH_FIELD,
    )
    _validate_packet(packet, expected_rubric_file_sha256=rubric_file_sha256)
    packet_file_hash = _sha256_bytes(_json_bytes(packet))
    private_cells = [
        {
            "task_id": row["task_id"],
            "provider_id": row["provider_id"],
            "replicate": row["replicate"],
            "arm": row["arm"],
            "source_sha256": row["source_sha256"],
            "item_id": pair_to_item[(row["task_id"], row["source_sha256"])],
        }
        for row in normalized
    ]
    mapping = _with_self_hash(
        {
            "artifact_type": "q3_semantic_blind_private_mapping",
            "schema_version": 1,
            "packet_file_sha256": packet_file_hash,
            "packet_sha256": packet[PACKET_HASH_FIELD],
            "semantic_rubric_file_sha256": rubric_file_sha256,
            "task_corpus_file_sha256": task_corpus_file_sha256,
            "review_order_seed_sha256": order_seed,
            "formal_campaign_bindings": copy.deepcopy(dict(campaign_bindings)),
            "blind_item_count": len(private_items),
            "formal_cell_count": len(private_cells),
            "items": private_items,
            "cells": private_cells,
        },
        MAPPING_HASH_FIELD,
    )
    _validate_mapping(
        mapping,
        packet,
        packet_file_sha256=packet_file_hash,
        expected_cell_count=expected_cell_count,
    )
    return packet, mapping


def _validate_mapping(
    mapping: Mapping[str, Any],
    packet: Mapping[str, Any],
    *,
    packet_file_sha256: str,
    expected_cell_count: int,
) -> None:
    _validate_self_hash(mapping, MAPPING_HASH_FIELD, artifact_label="private mapping")
    if (
        mapping.get("artifact_type") != "q3_semantic_blind_private_mapping"
        or mapping.get("schema_version") != 1
        or mapping.get("packet_file_sha256") != packet_file_sha256
        or mapping.get("packet_sha256") != packet.get(PACKET_HASH_FIELD)
        or mapping.get("semantic_rubric_file_sha256")
        != (packet.get("rubric_binding") or {}).get("file_sha256")
        or not _is_sha256(mapping.get("task_corpus_file_sha256"))
        or not _is_sha256(mapping.get("review_order_seed_sha256"))
    ):
        raise BlindedReviewError("private mapping packet/design binding differs")
    raw_items = mapping.get("items")
    raw_cells = mapping.get("cells")
    packet_items = packet.get("items")
    if not isinstance(raw_items, list) or not isinstance(raw_cells, list) or not isinstance(
        packet_items, list
    ):
        raise BlindedReviewError("private mapping items/cells are missing")
    if (
        mapping.get("blind_item_count") != len(raw_items)
        or len(raw_items) != len(packet_items)
        or mapping.get("formal_cell_count") != expected_cell_count
        or len(raw_cells) != expected_cell_count
    ):
        raise BlindedReviewError("private mapping coverage differs")
    item_by_id: dict[str, Mapping[str, Any]] = {}
    pairs: set[tuple[str, str]] = set()
    for index, (private, public) in enumerate(zip(raw_items, packet_items), start=1):
        if not isinstance(private, Mapping) or set(private) != {
            "item_id",
            "task_id",
            "source_sha256",
        }:
            raise BlindedReviewError(f"private mapping item {index} fields differ")
        item_id = private.get("item_id")
        task_id = private.get("task_id")
        source_hash = private.get("source_sha256")
        if (
            item_id != public.get("item_id")
            or not isinstance(task_id, str)
            or not task_id
            or not _is_sha256(source_hash)
            or source_hash != _sha256_bytes(str(public.get("source")).encode("utf-8"))
        ):
            raise BlindedReviewError(f"private mapping item {index} binding differs")
        pair = (task_id, str(source_hash))
        if item_id in item_by_id or pair in pairs:
            raise BlindedReviewError("private mapping contains duplicate blind items")
        item_by_id[str(item_id)] = private
        pairs.add(pair)
    identities: set[tuple[str, str, int, str]] = set()
    referenced: set[str] = set()
    expected_sorted = sorted(raw_cells, key=_cell_sort_key)
    if list(raw_cells) != expected_sorted:
        raise BlindedReviewError("private mapping cells are not deterministically sorted")
    for index, row in enumerate(raw_cells, start=1):
        if not isinstance(row, Mapping) or set(row) != {
            "task_id",
            "provider_id",
            "replicate",
            "arm",
            "source_sha256",
            "item_id",
        }:
            raise BlindedReviewError(f"private mapping cell {index} fields differ")
        replicate = row.get("replicate")
        identity = (
            str(row.get("task_id")),
            str(row.get("provider_id")),
            int(replicate) if isinstance(replicate, int) and not isinstance(replicate, bool) else -1,
            str(row.get("arm")),
        )
        item = item_by_id.get(str(row.get("item_id")))
        if (
            identity in identities
            or not identity[0]
            or not identity[1]
            or identity[2] < 1
            or not identity[3]
            or item is None
            or row.get("task_id") != item.get("task_id")
            or row.get("source_sha256") != item.get("source_sha256")
        ):
            raise BlindedReviewError(f"private mapping cell {index} binding differs")
        identities.add(identity)
        referenced.add(str(row["item_id"]))
    if referenced != set(item_by_id):
        raise BlindedReviewError("private mapping contains unreferenced or missing blind items")


def _load_frozen_tasks_and_rubric() -> tuple[dict[str, str], dict[str, Any]]:
    if _sha256_file(DEFAULT_TASKS) != official_analysis.FROZEN_TASKS_FILE_SHA256:
        raise BlindedReviewError("frozen task corpus file hash differs")
    if _sha256_file(DEFAULT_RUBRIC) != official_analysis.FROZEN_SEMANTIC_RUBRIC_FILE_SHA256:
        raise BlindedReviewError("frozen semantic rubric file hash differs")
    tasks_payload = read_strict_json(DEFAULT_TASKS)
    rubric = read_strict_json(DEFAULT_RUBRIC)
    raw_tasks = tasks_payload.get("tasks")
    if not isinstance(raw_tasks, list):
        raise BlindedReviewError("frozen task corpus contains no tasks")
    tasks: dict[str, str] = {}
    for row in raw_tasks:
        if not isinstance(row, Mapping):
            raise BlindedReviewError("frozen task row is not an object")
        task_id = row.get("id")
        request = row.get("request")
        if not isinstance(task_id, str) or not task_id or task_id in tasks or not isinstance(
            request, str
        ):
            raise BlindedReviewError("frozen task id/request is invalid")
        tasks[task_id] = request
    _dimension_specs(rubric)
    return tasks, rubric


def extract_formal_campaign_sources(
    campaign_root: Path,
    *,
    analysis_builder: Callable[..., dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Strictly validate a completed formal campaign and extract its terminal sources."""

    root = Path(campaign_root).resolve()
    if not root.is_dir():
        raise BlindedReviewError(f"formal campaign root is not a directory: {root}")
    json_paths = sorted(root.rglob("*.json"), key=lambda value: value.as_posix().casefold())
    if not json_paths:
        raise BlindedReviewError("formal campaign contains no JSON evidence")
    for path in json_paths:
        safe = _safe_file_under(root, path, label="formal JSON evidence")
        read_strict_json(safe)
    try:
        contract = official_analysis.load_frozen_contract()
        builder = analysis_builder or official_analysis.build_analysis_input_from_campaign
        normalized = builder(root, contract=contract)
    except (official_analysis.OfficialAnalysisContractError, OSError) as exc:
        raise BlindedReviewError(f"formal campaign validation failed: {exc}") from exc
    raw_cells = normalized.get("cells")
    if not isinstance(raw_cells, list) or len(raw_cells) != FORMAL_CELL_COUNT:
        raise BlindedReviewError("validated campaign did not yield the exact 720-cell table")
    normalized_by_key: dict[tuple[str, str, int, str], Mapping[str, Any]] = {}
    for row in raw_cells:
        if not isinstance(row, Mapping):
            raise BlindedReviewError("normalized campaign contains a non-object cell")
        key = (
            str(row.get("task_id")),
            str(row.get("provider_id")),
            int(row.get("replicate")) if type(row.get("replicate")) is int else -1,
            str(row.get("arm")),
        )
        if key in normalized_by_key:
            raise BlindedReviewError(f"normalized campaign contains a duplicate cell: {key!r}")
        normalized_by_key[key] = row
    confirmations = sorted(
        root.rglob("confirmation.json"), key=lambda value: value.as_posix().casefold()
    )
    if len(confirmations) != FORMAL_CELL_COUNT:
        raise BlindedReviewError("formal campaign does not retain exactly 720 confirmation records")
    cells: list[dict[str, Any]] = []
    observed: set[tuple[str, str, int, str]] = set()
    for confirmation_path in confirmations:
        safe_confirmation = _safe_file_under(
            root, confirmation_path, label="candidate confirmation"
        )
        confirmation = read_strict_json(safe_confirmation)
        replicate = confirmation.get("replicate")
        key = (
            str(confirmation.get("task_id")),
            str(confirmation.get("provider_id")),
            int(replicate) if type(replicate) is int else -1,
            str(confirmation.get("arm")),
        )
        normalized_row = normalized_by_key.get(key)
        if key in observed or normalized_row is None:
            raise BlindedReviewError(f"confirmation cell identity differs: {key!r}")
        observed.add(key)
        terminal_path = _safe_file_under(root, safe_confirmation.parent / "cell.json", label="terminal cell")
        terminal = read_strict_json(terminal_path)
        if key[3] == official_analysis.ARMS[2]:
            source = terminal.get("final_source")
            source_hash = terminal.get("final_source_sha256")
        else:
            response = terminal.get("response")
            source = response.get("code") if isinstance(response, Mapping) else None
            source_hash = terminal.get("source_sha256")
        if (
            not isinstance(source, str)
            or not _is_sha256(source_hash)
            or _sha256_bytes(source.encode("utf-8")) != source_hash
            or normalized_row.get("terminal_source_sha256") != source_hash
            or confirmation.get("source_sha256") != source_hash
        ):
            raise BlindedReviewError(f"terminal source binding differs: {terminal_path}")
        cells.append(
            {
                "task_id": key[0],
                "provider_id": key[1],
                "replicate": key[2],
                "arm": key[3],
                "source": source,
                "source_sha256": source_hash,
            }
        )
    if set(normalized_by_key) != observed:
        raise BlindedReviewError("terminal source extraction coverage differs from normalized cells")
    campaign_evidence = normalized.get("campaign_evidence")
    if not isinstance(campaign_evidence, Mapping):
        raise BlindedReviewError("validated campaign evidence bindings are missing")
    bindings = {
        key: copy.deepcopy(value)
        for key, value in sorted(campaign_evidence.items(), key=lambda item: item[0].casefold())
        if key not in {"provider_identity", "request_accounting", "formal_provenance"}
    }
    formal_provenance = campaign_evidence.get("formal_provenance")
    if not isinstance(formal_provenance, Mapping):
        raise BlindedReviewError("validated campaign formal provenance is missing")
    bindings["formal_provenance_sha256"] = _stable_hash(formal_provenance)
    bindings["analysis_input_sha256"] = normalized.get("analysis_input_sha256")
    if any(not _is_sha256(value) for value in bindings.values()):
        raise BlindedReviewError("validated campaign file/self-hash bindings are incomplete")
    return sorted(cells, key=_cell_sort_key), bindings


def export_formal_campaign_review(
    campaign_root: Path,
    packet_path: Path,
    mapping_path: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    root = Path(campaign_root).resolve()
    packet_destination = Path(packet_path).resolve(strict=False)
    mapping_destination = Path(mapping_path).resolve(strict=False)
    if packet_destination == mapping_destination:
        raise BlindedReviewError("public packet and private mapping must be separate files")
    _validate_public_packet_filename(packet_destination)
    _ensure_output_outside_campaign(root, packet_destination)
    _ensure_output_outside_campaign(root, mapping_destination)
    cells, campaign_bindings = extract_formal_campaign_sources(root)
    tasks, rubric = _load_frozen_tasks_and_rubric()
    packet, mapping = build_review_materials(
        cells,
        tasks=tasks,
        rubric=rubric,
        rubric_file_sha256=official_analysis.FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
        task_corpus_file_sha256=official_analysis.FROZEN_TASKS_FILE_SHA256,
        campaign_bindings=campaign_bindings,
    )
    _immutable_write(packet_destination, packet)
    if _sha256_file(packet_destination) != mapping["packet_file_sha256"]:
        raise BlindedReviewError("written public packet file hash differs before mapping freeze")
    _immutable_write(mapping_destination, mapping)
    return packet, mapping


def build_reviewer_commitment(
    reviewer_id: str,
    *,
    identity_commitment_sha256: str,
    public_key_fingerprint_sha256: str,
    python_qualification: str,
    quantitative_strategy_qualification: str,
    not_manuscript_author: bool,
    no_study_development_contribution: bool,
    no_conflict_of_interest: bool,
    design_fingerprint_sha256: str,
    task_corpus_file_sha256: str,
    rubric_file_sha256: str,
    blinded_review_runner_file_sha256: str,
    review_packet_not_accessed_before_commitment: bool,
    independent_first_pass: bool,
    discussion_before_first_pass_prohibited: bool,
    signed_at_utc: str,
) -> dict[str, Any]:
    """Create an opaque-identity commitment frozen before packet access.

    Identity material and signing keys remain outside this artifact.  Callers
    supply only their salted identity commitment and public-key fingerprint;
    this function never invents or records a real-world reviewer identity.
    """

    if not isinstance(reviewer_id, str) or not _REVIEWER_ID.fullmatch(reviewer_id):
        raise BlindedReviewError("reviewer_id must be a stable opaque identifier")
    qualifications = {
        "python_qualification": python_qualification,
        "quantitative_strategy_qualification": quantitative_strategy_qualification,
    }
    for field, value in qualifications.items():
        if not isinstance(value, str) or not value.strip():
            raise BlindedReviewError(f"reviewer commitment {field} must be recorded")
    hash_bindings = {
        "identity_commitment_sha256": identity_commitment_sha256,
        "public_key_fingerprint_sha256": public_key_fingerprint_sha256,
        "design_fingerprint_sha256": design_fingerprint_sha256,
        "task_corpus_file_sha256": task_corpus_file_sha256,
        "semantic_rubric_file_sha256": rubric_file_sha256,
        "blinded_review_runner_file_sha256": blinded_review_runner_file_sha256,
    }
    invalid_hashes = [field for field, value in hash_bindings.items() if not _is_sha256(value)]
    if invalid_hashes:
        raise BlindedReviewError(
            f"reviewer commitment hash binding is invalid: {invalid_hashes[0]}"
        )
    attestations = {
        "not_manuscript_author": not_manuscript_author,
        "no_study_development_contribution": no_study_development_contribution,
        "no_conflict_of_interest": no_conflict_of_interest,
        "review_packet_not_accessed_before_commitment": (
            review_packet_not_accessed_before_commitment
        ),
        "independent_first_pass": independent_first_pass,
        "discussion_before_first_pass_prohibited": (
            discussion_before_first_pass_prohibited
        ),
    }
    invalid_attestations = [
        field for field, value in attestations.items() if value is not True
    ]
    if invalid_attestations:
        raise BlindedReviewError(
            f"reviewer commitment attestation must be explicitly true: "
            f"{invalid_attestations[0]}"
        )
    if not _is_signed_at_utc(signed_at_utc):
        raise BlindedReviewError(
            "reviewer commitment signed_at_utc must be a valid YYYY-MM-DDTHH:MM:SSZ timestamp"
        )
    result = _with_self_hash(
        {
            "artifact_type": "q3_semantic_reviewer_commitment",
            "schema_version": 2,
            "status": "frozen_before_review_packet_access",
            "reviewer_id": reviewer_id,
            "identity_commitment_sha256": identity_commitment_sha256,
            "public_key_fingerprint_sha256": public_key_fingerprint_sha256,
            "python_qualification": python_qualification.strip(),
            "quantitative_strategy_qualification": (
                quantitative_strategy_qualification.strip()
            ),
            "not_manuscript_author": not_manuscript_author,
            "no_study_development_contribution": no_study_development_contribution,
            "no_conflict_of_interest": no_conflict_of_interest,
            "design_fingerprint_sha256": design_fingerprint_sha256,
            "task_corpus_file_sha256": task_corpus_file_sha256,
            "semantic_rubric_file_sha256": rubric_file_sha256,
            "blinded_review_runner_file_sha256": blinded_review_runner_file_sha256,
            "review_packet_not_accessed_before_commitment": (
                review_packet_not_accessed_before_commitment
            ),
            "independent_first_pass": independent_first_pass,
            "discussion_before_first_pass_prohibited": (
                discussion_before_first_pass_prohibited
            ),
            "signed_at_utc": signed_at_utc,
        },
        COMMITMENT_HASH_FIELD,
    )
    _validate_commitment(result, rubric_file_sha256=rubric_file_sha256)
    return result


def _validate_commitment(
    commitment: Mapping[str, Any], *, rubric_file_sha256: str
) -> str:
    claimed = _validate_self_hash(
        commitment, COMMITMENT_HASH_FIELD, artifact_label="reviewer commitment"
    )
    reviewer_id = commitment.get("reviewer_id")
    if (
        set(commitment) != _REVIEWER_COMMITMENT_KEYS
        or commitment.get("artifact_type") != "q3_semantic_reviewer_commitment"
        or commitment.get("schema_version") != 2
        or commitment.get("status") != "frozen_before_review_packet_access"
        or not isinstance(reviewer_id, str)
        or not _REVIEWER_ID.fullmatch(reviewer_id)
        or not isinstance(commitment.get("python_qualification"), str)
        or not str(commitment.get("python_qualification")).strip()
        or not isinstance(commitment.get("quantitative_strategy_qualification"), str)
        or not str(commitment.get("quantitative_strategy_qualification")).strip()
        or not _is_sha256(commitment.get("identity_commitment_sha256"))
        or not _is_sha256(commitment.get("public_key_fingerprint_sha256"))
        or not _is_sha256(commitment.get("design_fingerprint_sha256"))
        or not _is_sha256(commitment.get("task_corpus_file_sha256"))
        or commitment.get("semantic_rubric_file_sha256") != rubric_file_sha256
        or not _is_sha256(commitment.get("blinded_review_runner_file_sha256"))
        or commitment.get("not_manuscript_author") is not True
        or commitment.get("no_study_development_contribution") is not True
        or commitment.get("no_conflict_of_interest") is not True
        or commitment.get("review_packet_not_accessed_before_commitment") is not True
        or commitment.get("independent_first_pass") is not True
        or commitment.get("discussion_before_first_pass_prohibited") is not True
        or not _is_signed_at_utc(commitment.get("signed_at_utc"))
    ):
        raise BlindedReviewError("reviewer commitment contract differs")
    return claimed


def _validate_distinct_reviewer_commitments(
    commitment_1: Mapping[str, Any], commitment_2: Mapping[str, Any]
) -> None:
    distinct_fields = (
        "reviewer_id",
        "identity_commitment_sha256",
        "public_key_fingerprint_sha256",
    )
    duplicates = [
        field
        for field in distinct_fields
        if commitment_1.get(field) == commitment_2.get(field)
    ]
    if duplicates:
        raise BlindedReviewError(
            "two independent reviewers must have distinct reviewer_id, "
            "identity commitment, and public-key fingerprint; duplicate="
            f"{duplicates[0]}"
        )


def _validate_ratings(
    ratings: Any,
    *,
    item_ids: Sequence[str],
    dimensions: Sequence[str],
    label: str,
) -> list[dict[str, Any]]:
    if not isinstance(ratings, list) or len(ratings) != len(item_ids):
        raise BlindedReviewError(f"{label} must cover every blind item exactly once")
    normalized: list[dict[str, Any]] = []
    dimension_set = set(dimensions)
    for index, (raw, expected_item_id) in enumerate(zip(ratings, item_ids), start=1):
        if not isinstance(raw, Mapping) or set(raw) != {"item_id", "scores"}:
            raise BlindedReviewError(f"{label} row {index} fields differ")
        if raw.get("item_id") != expected_item_id:
            raise BlindedReviewError(f"{label} rows must follow the frozen packet order")
        scores = raw.get("scores")
        if not isinstance(scores, Mapping) or set(scores) != dimension_set:
            raise BlindedReviewError(f"{label} row {index} does not score every frozen dimension")
        normalized_scores: dict[str, int] = {}
        for dimension in dimensions:
            score = scores.get(dimension)
            if type(score) is not int or score not in (0, 1, 2):
                raise BlindedReviewError(
                    f"{label} row {index} score for {dimension} must be 0, 1, or 2"
                )
            normalized_scores[dimension] = score
        normalized.append({"item_id": expected_item_id, "scores": normalized_scores})
    return normalized


def build_first_pass_form(
    packet: Mapping[str, Any],
    commitment: Mapping[str, Any],
    ratings: Any,
    *,
    packet_file_sha256: str,
    commitment_file_sha256: str,
    expected_rubric_file_sha256: str = official_analysis.FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
) -> dict[str, Any]:
    dimensions = _validate_packet(
        packet, expected_rubric_file_sha256=expected_rubric_file_sha256
    )
    if not _is_sha256(packet_file_sha256) or not _is_sha256(commitment_file_sha256):
        raise BlindedReviewError("first-pass actual file binding is invalid")
    commitment_hash = _validate_commitment(
        commitment, rubric_file_sha256=expected_rubric_file_sha256
    )
    item_ids = [str(row["item_id"]) for row in packet["items"]]
    normalized = _validate_ratings(
        ratings,
        item_ids=item_ids,
        dimensions=dimensions,
        label="first-pass ratings",
    )
    return _with_self_hash(
        {
            "artifact_type": "q3_semantic_first_pass_review",
            "schema_version": 1,
            "status": "frozen_first_pass",
            "reviewer_id": commitment["reviewer_id"],
            "packet_file_sha256": packet_file_sha256,
            "packet_sha256": packet[PACKET_HASH_FIELD],
            "reviewer_commitment_file_sha256": commitment_file_sha256,
            "reviewer_commitment_sha256": commitment_hash,
            "semantic_rubric_file_sha256": expected_rubric_file_sha256,
            "dimension_ids": list(dimensions),
            "ratings": normalized,
        },
        FORM_HASH_FIELD,
    )


def _validate_first_pass_form(
    form: Mapping[str, Any],
    *,
    packet: Mapping[str, Any],
    commitment: Mapping[str, Any],
    packet_file_sha256: str,
    commitment_file_sha256: str,
    expected_rubric_file_sha256: str,
) -> list[dict[str, Any]]:
    _validate_self_hash(form, FORM_HASH_FIELD, artifact_label="first-pass form")
    dimensions = _validate_packet(
        packet, expected_rubric_file_sha256=expected_rubric_file_sha256
    )
    commitment_hash = _validate_commitment(
        commitment, rubric_file_sha256=expected_rubric_file_sha256
    )
    if (
        form.get("artifact_type") != "q3_semantic_first_pass_review"
        or form.get("schema_version") != 1
        or form.get("status") != "frozen_first_pass"
        or form.get("reviewer_id") != commitment.get("reviewer_id")
        or form.get("packet_file_sha256") != packet_file_sha256
        or form.get("packet_sha256") != packet.get(PACKET_HASH_FIELD)
        or form.get("reviewer_commitment_file_sha256") != commitment_file_sha256
        or form.get("reviewer_commitment_sha256") != commitment_hash
        or form.get("semantic_rubric_file_sha256") != expected_rubric_file_sha256
        or form.get("dimension_ids") != list(dimensions)
    ):
        raise BlindedReviewError("first-pass form frozen binding differs")
    item_ids = [str(row["item_id"]) for row in packet["items"]]
    return _validate_ratings(
        form.get("ratings"),
        item_ids=item_ids,
        dimensions=dimensions,
        label="first-pass form",
    )


def _disagreements(
    ratings_1: Sequence[Mapping[str, Any]],
    ratings_2: Sequence[Mapping[str, Any]],
    dimensions: Sequence[str],
) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    for row_1, row_2 in zip(ratings_1, ratings_2):
        if row_1["item_id"] != row_2["item_id"]:
            raise BlindedReviewError("first-pass item order differs")
        for dimension in dimensions:
            if row_1["scores"][dimension] != row_2["scores"][dimension]:
                result.append((str(row_1["item_id"]), dimension))
    return result


def _validate_decisions(
    decisions: Any,
    disagreements: Sequence[tuple[str, str]],
) -> list[dict[str, Any]]:
    if not isinstance(decisions, list) or len(decisions) != len(disagreements):
        raise BlindedReviewError("adjudication must decide every and only first-pass disagreement")
    normalized: list[dict[str, Any]] = []
    for index, (raw, expected) in enumerate(zip(decisions, disagreements), start=1):
        if not isinstance(raw, Mapping) or set(raw) != {"item_id", "dimension_id", "score"}:
            raise BlindedReviewError(f"adjudication decision {index} fields differ")
        observed = (raw.get("item_id"), raw.get("dimension_id"))
        if observed != expected:
            raise BlindedReviewError("adjudication decisions must follow frozen item/dimension order")
        score = raw.get("score")
        if type(score) is not int or score not in (0, 1, 2):
            raise BlindedReviewError("adjudication score must be 0, 1, or 2")
        normalized.append(
            {"item_id": expected[0], "dimension_id": expected[1], "score": score}
        )
    return normalized


def build_adjudication(
    packet: Mapping[str, Any],
    commitment_1: Mapping[str, Any],
    commitment_2: Mapping[str, Any],
    form_1: Mapping[str, Any],
    form_2: Mapping[str, Any],
    decisions: Any,
    *,
    packet_file_sha256: str,
    commitment_file_sha256s: tuple[str, str],
    form_file_sha256s: tuple[str, str],
    expected_rubric_file_sha256: str = official_analysis.FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
) -> dict[str, Any]:
    """Freeze adjudication only after both complete first-pass forms exist."""

    dimensions = _validate_packet(
        packet, expected_rubric_file_sha256=expected_rubric_file_sha256
    )
    if any(not _is_sha256(value) for value in (*commitment_file_sha256s, *form_file_sha256s)):
        raise BlindedReviewError("adjudication actual file binding is invalid")
    ratings_1 = _validate_first_pass_form(
        form_1,
        packet=packet,
        commitment=commitment_1,
        packet_file_sha256=packet_file_sha256,
        commitment_file_sha256=commitment_file_sha256s[0],
        expected_rubric_file_sha256=expected_rubric_file_sha256,
    )
    ratings_2 = _validate_first_pass_form(
        form_2,
        packet=packet,
        commitment=commitment_2,
        packet_file_sha256=packet_file_sha256,
        commitment_file_sha256=commitment_file_sha256s[1],
        expected_rubric_file_sha256=expected_rubric_file_sha256,
    )
    _validate_distinct_reviewer_commitments(commitment_1, commitment_2)
    reviewer_ids = (str(form_1.get("reviewer_id")), str(form_2.get("reviewer_id")))
    commitment_hashes = (
        str(form_1.get("reviewer_commitment_sha256")),
        str(form_2.get("reviewer_commitment_sha256")),
    )
    if (
        reviewer_ids[0] == reviewer_ids[1]
        or commitment_hashes[0] == commitment_hashes[1]
        or commitment_file_sha256s[0] == commitment_file_sha256s[1]
        or form_file_sha256s[0] == form_file_sha256s[1]
    ):
        raise BlindedReviewError("two independent reviewers/forms are required")
    disagreements = _disagreements(ratings_1, ratings_2, dimensions)
    normalized_decisions = _validate_decisions(decisions, disagreements)
    decision_map = {
        (row["item_id"], row["dimension_id"]): row["score"]
        for row in normalized_decisions
    }
    adjudicated: list[dict[str, Any]] = []
    for row_1, row_2 in zip(ratings_1, ratings_2):
        item_id = str(row_1["item_id"])
        scores: dict[str, int] = {}
        for dimension in dimensions:
            score_1 = int(row_1["scores"][dimension])
            score_2 = int(row_2["scores"][dimension])
            scores[dimension] = (
                score_1
                if score_1 == score_2
                else int(decision_map[(item_id, dimension)])
            )
        adjudicated.append({"item_id": item_id, "scores": scores})
    form_bindings = [
        {
            "reviewer_id": reviewer_ids[index],
            "form_file_sha256": form_file_sha256s[index],
            "form_sha256": (form_1, form_2)[index][FORM_HASH_FIELD],
            "reviewer_commitment_file_sha256": commitment_file_sha256s[index],
            "reviewer_commitment_sha256": commitment_hashes[index],
        }
        for index in range(2)
    ]
    return _with_self_hash(
        {
            "artifact_type": "q3_semantic_review_adjudication",
            "schema_version": 1,
            "status": "frozen_after_two_first_pass_forms",
            "packet_file_sha256": packet_file_sha256,
            "packet_sha256": packet[PACKET_HASH_FIELD],
            "semantic_rubric_file_sha256": expected_rubric_file_sha256,
            "first_pass_forms": form_bindings,
            "disagreement_count": len(disagreements),
            "decisions": normalized_decisions,
            "adjudicated_ratings": adjudicated,
        },
        ADJUDICATION_HASH_FIELD,
    )


def _validate_adjudication(
    adjudication: Mapping[str, Any],
    *,
    packet: Mapping[str, Any],
    commitment_1: Mapping[str, Any],
    commitment_2: Mapping[str, Any],
    form_1: Mapping[str, Any],
    form_2: Mapping[str, Any],
    packet_file_sha256: str,
    commitment_file_sha256s: tuple[str, str],
    form_file_sha256s: tuple[str, str],
    expected_rubric_file_sha256: str,
) -> list[dict[str, Any]]:
    _validate_self_hash(
        adjudication, ADJUDICATION_HASH_FIELD, artifact_label="adjudication"
    )
    rebuilt = build_adjudication(
        packet,
        commitment_1,
        commitment_2,
        form_1,
        form_2,
        adjudication.get("decisions"),
        packet_file_sha256=packet_file_sha256,
        commitment_file_sha256s=commitment_file_sha256s,
        form_file_sha256s=form_file_sha256s,
        expected_rubric_file_sha256=expected_rubric_file_sha256,
    )
    if dict(adjudication) != rebuilt:
        raise BlindedReviewError("adjudication derivation or frozen file order differs")
    return copy.deepcopy(list(rebuilt["adjudicated_ratings"]))


def _derived_scores(
    scores: Mapping[str, int], dimension_specs: Sequence[tuple[str, bool]]
) -> tuple[bool, float]:
    essential = [dimension for dimension, is_essential in dimension_specs if is_essential]
    nonessential = [dimension for dimension, is_essential in dimension_specs if not is_essential]
    full_match = all(scores[dimension] == 2 for dimension in essential) and all(
        scores[dimension] >= 1 for dimension in nonessential
    )
    dimension_mean = sum(scores[dimension] for dimension, _ in dimension_specs) / (
        2.0 * len(dimension_specs)
    )
    return full_match, dimension_mean


def _linear_weighted_kappa(pairs: Sequence[tuple[int, int]]) -> float | None:
    if not pairs:
        return None
    total = len(pairs)
    observed = sum(abs(left - right) / 2.0 for left, right in pairs) / total
    left_counts = [sum(left == score for left, _ in pairs) for score in range(3)]
    right_counts = [sum(right == score for _, right in pairs) for score in range(3)]
    expected = sum(
        (abs(left - right) / 2.0)
        * (left_counts[left] / total)
        * (right_counts[right] / total)
        for left in range(3)
        for right in range(3)
    )
    if expected == 0:
        return None
    value = 1.0 - observed / expected
    return 0.0 if value == 0 else value


def _agreement_summary(
    ratings_1: Sequence[Mapping[str, Any]],
    ratings_2: Sequence[Mapping[str, Any]],
    dimension_specs: Sequence[tuple[str, bool]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    dimensions = [dimension for dimension, _ in dimension_specs]
    raw: list[dict[str, Any]] = []
    full_match_equal = 0
    full_match_both = 0
    for row_1, row_2 in zip(ratings_1, ratings_2):
        match_1, _ = _derived_scores(row_1["scores"], dimension_specs)
        match_2, _ = _derived_scores(row_2["scores"], dimension_specs)
        full_match_equal += match_1 == match_2
        full_match_both += match_1 and match_2
        raw.append(
            {
                "item_id": row_1["item_id"],
                "reviewer_1_scores": copy.deepcopy(dict(row_1["scores"])),
                "reviewer_2_scores": copy.deepcopy(dict(row_2["scores"])),
                "reviewer_1_semantic_full_match": match_1,
                "reviewer_2_semantic_full_match": match_2,
            }
        )
    by_dimension: list[dict[str, Any]] = []
    for dimension in dimensions:
        pairs = [
            (int(row_1["scores"][dimension]), int(row_2["scores"][dimension]))
            for row_1, row_2 in zip(ratings_1, ratings_2)
        ]
        exact = sum(left == right for left, right in pairs)
        by_dimension.append(
            {
                "dimension_id": dimension,
                "item_count": len(pairs),
                "exact_agreement_count": exact,
                "exact_agreement_rate": exact / len(pairs),
                "linear_weighted_kappa": _linear_weighted_kappa(pairs),
                "reviewer_1_score_counts": {
                    str(score): sum(left == score for left, _ in pairs) for score in range(3)
                },
                "reviewer_2_score_counts": {
                    str(score): sum(right == score for _, right in pairs) for score in range(3)
                },
            }
        )
    summary = {
        "blind_item_count": len(ratings_1),
        "semantic_full_match_exact_agreement_count": full_match_equal,
        "semantic_full_match_exact_agreement_rate": full_match_equal / len(ratings_1),
        "semantic_full_match_both_positive_count": full_match_both,
        "dimensions": by_dimension,
    }
    return summary, raw


def build_semantic_review_evidence(
    *,
    packet: Mapping[str, Any],
    mapping: Mapping[str, Any],
    commitment_1: Mapping[str, Any],
    commitment_2: Mapping[str, Any],
    form_1: Mapping[str, Any],
    form_2: Mapping[str, Any],
    adjudication: Mapping[str, Any],
    packet_file_sha256: str,
    mapping_file_sha256: str,
    commitment_file_sha256s: tuple[str, str],
    form_file_sha256s: tuple[str, str],
    adjudication_file_sha256: str,
    expected_cell_count: int = FORMAL_CELL_COUNT,
    expected_rubric_file_sha256: str = official_analysis.FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
) -> dict[str, Any]:
    """Derive agreement, adjudicated scores, and exact cell-level semantic outcomes."""

    _validate_packet(
        packet, expected_rubric_file_sha256=expected_rubric_file_sha256
    )
    actual_hashes = (
        packet_file_sha256,
        mapping_file_sha256,
        *commitment_file_sha256s,
        *form_file_sha256s,
        adjudication_file_sha256,
    )
    if any(not _is_sha256(value) for value in actual_hashes):
        raise BlindedReviewError("semantic evidence actual file hash is invalid")
    _validate_mapping(
        mapping,
        packet,
        packet_file_sha256=packet_file_sha256,
        expected_cell_count=expected_cell_count,
    )
    if mapping_file_sha256 != _sha256_bytes(_json_bytes(mapping)):
        raise BlindedReviewError("private mapping actual file hash differs")
    ratings_1 = _validate_first_pass_form(
        form_1,
        packet=packet,
        commitment=commitment_1,
        packet_file_sha256=packet_file_sha256,
        commitment_file_sha256=commitment_file_sha256s[0],
        expected_rubric_file_sha256=expected_rubric_file_sha256,
    )
    ratings_2 = _validate_first_pass_form(
        form_2,
        packet=packet,
        commitment=commitment_2,
        packet_file_sha256=packet_file_sha256,
        commitment_file_sha256=commitment_file_sha256s[1],
        expected_rubric_file_sha256=expected_rubric_file_sha256,
    )
    if form_file_sha256s[0] != _sha256_bytes(_json_bytes(form_1)) or form_file_sha256s[
        1
    ] != _sha256_bytes(_json_bytes(form_2)):
        raise BlindedReviewError("first-pass actual file hash differs")
    adjudicated = _validate_adjudication(
        adjudication,
        packet=packet,
        commitment_1=commitment_1,
        commitment_2=commitment_2,
        form_1=form_1,
        form_2=form_2,
        packet_file_sha256=packet_file_sha256,
        commitment_file_sha256s=commitment_file_sha256s,
        form_file_sha256s=form_file_sha256s,
        expected_rubric_file_sha256=expected_rubric_file_sha256,
    )
    if adjudication_file_sha256 != _sha256_bytes(_json_bytes(adjudication)):
        raise BlindedReviewError("adjudication actual file hash differs")
    if commitment_file_sha256s[0] != _sha256_bytes(
        _json_bytes(commitment_1)
    ) or commitment_file_sha256s[1] != _sha256_bytes(_json_bytes(commitment_2)):
        raise BlindedReviewError("reviewer commitment actual file hash differs")
    dimension_specs = _dimension_specs(packet["rubric"])
    agreement, raw_scores = _agreement_summary(ratings_1, ratings_2, dimension_specs)
    outcome_by_item: dict[str, dict[str, Any]] = {}
    adjudicated_items: list[dict[str, Any]] = []
    for row in adjudicated:
        full_match, dimension_mean = _derived_scores(row["scores"], dimension_specs)
        outcome = {
            "item_id": row["item_id"],
            "scores": copy.deepcopy(dict(row["scores"])),
            "semantic_full_match": full_match,
            "semantic_dimension_mean": dimension_mean,
        }
        outcome_by_item[str(row["item_id"])] = outcome
        adjudicated_items.append(outcome)
    cell_outcomes: list[dict[str, Any]] = []
    for row in mapping["cells"]:
        outcome = outcome_by_item.get(str(row["item_id"]))
        if outcome is None:
            raise BlindedReviewError("adjudicated item coverage cannot map every formal cell")
        cell_outcomes.append(
            {
                "task_id": row["task_id"],
                "provider_id": row["provider_id"],
                "replicate": row["replicate"],
                "arm": row["arm"],
                "terminal_source_sha256": row["source_sha256"],
                "item_id": row["item_id"],
                "semantic_full_match": outcome["semantic_full_match"],
                "semantic_dimension_mean": outcome["semantic_dimension_mean"],
            }
        )
    if len(cell_outcomes) != expected_cell_count:
        raise BlindedReviewError("semantic outcome cell mapping coverage differs")
    commitment_hashes = [
        str(commitment_1[COMMITMENT_HASH_FIELD]),
        str(commitment_2[COMMITMENT_HASH_FIELD]),
    ]
    return _with_self_hash(
        {
            "artifact_type": "q3_semantic_review_evidence",
            "schema_version": 1,
            "status": "completed",
            "semantic_rubric_sha256": expected_rubric_file_sha256,
            "independent_reviewer_count": 2,
            "independent_first_pass": True,
            "retained_first_pass_forms": True,
            "reviewer_commitment_sha256s": commitment_hashes,
            "bindings": {
                "packet_file_sha256": packet_file_sha256,
                "packet_sha256": packet[PACKET_HASH_FIELD],
                "private_mapping_file_sha256": mapping_file_sha256,
                "private_mapping_sha256": mapping[MAPPING_HASH_FIELD],
                "reviewer_commitment_file_sha256s": list(commitment_file_sha256s),
                "first_pass_form_file_sha256s": list(form_file_sha256s),
                "first_pass_form_sha256s": [
                    form_1[FORM_HASH_FIELD],
                    form_2[FORM_HASH_FIELD],
                ],
                "adjudication_file_sha256": adjudication_file_sha256,
                "adjudication_sha256": adjudication[ADJUDICATION_HASH_FIELD],
                "formal_campaign": copy.deepcopy(dict(mapping["formal_campaign_bindings"])),
            },
            "coverage": {
                "formal_cells_expected": expected_cell_count,
                "formal_cells_mapped": len(cell_outcomes),
                "blind_items": len(packet["items"]),
                "reviewer_1_items_scored": len(ratings_1),
                "reviewer_2_items_scored": len(ratings_2),
                "adjudicated_items": len(adjudicated_items),
                "missing_first_pass_items": 0,
                "missing_adjudications": 0,
            },
            "first_pass_agreement": agreement,
            "first_pass_raw_scores": raw_scores,
            "adjudicated_items": adjudicated_items,
            "analysis_cell_outcomes": cell_outcomes,
            "retained_review_chain": {
                "packet": copy.deepcopy(dict(packet)),
                "private_mapping": copy.deepcopy(dict(mapping)),
                "reviewer_commitments": [
                    copy.deepcopy(dict(commitment_1)),
                    copy.deepcopy(dict(commitment_2)),
                ],
                "first_pass_forms": [
                    copy.deepcopy(dict(form_1)),
                    copy.deepcopy(dict(form_2)),
                ],
                "adjudication": copy.deepcopy(dict(adjudication)),
            },
        },
        EVIDENCE_HASH_FIELD,
    )


def _validate_evidence_self_hash(evidence: Mapping[str, Any]) -> None:
    _validate_self_hash(evidence, EVIDENCE_HASH_FIELD, artifact_label="semantic review evidence")
    if (
        evidence.get("artifact_type") != "q3_semantic_review_evidence"
        or evidence.get("schema_version") != 1
        or evidence.get("status") != "completed"
        or evidence.get("independent_reviewer_count") != 2
        or evidence.get("independent_first_pass") is not True
        or evidence.get("retained_first_pass_forms") is not True
    ):
        raise BlindedReviewError("semantic review evidence contract differs")


def apply_evidence_to_analysis_input(
    analysis_input: Mapping[str, Any],
    evidence: Mapping[str, Any],
    *,
    evidence_file_sha256: str,
    expected_cell_count: int = FORMAL_CELL_COUNT,
) -> dict[str, Any]:
    """Return a new normalized analysis input with derived semantic outcomes."""

    _validate_evidence_self_hash(evidence)
    if not _is_sha256(evidence_file_sha256):
        raise BlindedReviewError("semantic review evidence actual file hash is invalid")
    raw_outcomes = evidence.get("analysis_cell_outcomes")
    raw_cells = analysis_input.get("cells")
    if not isinstance(raw_outcomes, list) or len(raw_outcomes) != expected_cell_count:
        raise BlindedReviewError("semantic evidence cell coverage differs")
    if not isinstance(raw_cells, list) or len(raw_cells) != expected_cell_count:
        raise BlindedReviewError("analysis input cell coverage differs")
    outcome_by_key: dict[tuple[str, str, int, str], Mapping[str, Any]] = {}
    for row in raw_outcomes:
        if not isinstance(row, Mapping):
            raise BlindedReviewError("semantic evidence contains a non-object cell")
        key = (
            str(row.get("task_id")),
            str(row.get("provider_id")),
            int(row.get("replicate")) if type(row.get("replicate")) is int else -1,
            str(row.get("arm")),
        )
        if key in outcome_by_key:
            raise BlindedReviewError(f"semantic evidence contains a duplicate cell: {key!r}")
        if (
            type(row.get("semantic_full_match")) is not bool
            or isinstance(row.get("semantic_dimension_mean"), bool)
            or not isinstance(row.get("semantic_dimension_mean"), (int, float))
            or not 0.0 <= float(row["semantic_dimension_mean"]) <= 1.0
            or not _is_sha256(row.get("terminal_source_sha256"))
        ):
            raise BlindedReviewError(f"semantic evidence outcome is invalid: {key!r}")
        outcome_by_key[key] = row
    result = copy.deepcopy(dict(analysis_input))
    result_cells = result.get("cells")
    assert isinstance(result_cells, list)
    observed: set[tuple[str, str, int, str]] = set()
    for row in result_cells:
        if not isinstance(row, dict):
            raise BlindedReviewError("analysis input contains a non-object cell")
        replicate = row.get("replicate")
        key = (
            str(row.get("task_id")),
            str(row.get("provider_id")),
            int(replicate) if type(replicate) is int else -1,
            str(row.get("arm")),
        )
        outcome = outcome_by_key.get(key)
        if key in observed or outcome is None:
            raise BlindedReviewError(f"analysis/evidence cell identity differs: {key!r}")
        observed.add(key)
        if row.get("terminal_source_sha256") != outcome.get("terminal_source_sha256"):
            raise BlindedReviewError(f"analysis/evidence source binding differs: {key!r}")
        if row.get("semantic_full_match") is not None or row.get(
            "semantic_dimension_mean"
        ) is not None:
            raise BlindedReviewError("refusing to replace existing semantic analysis outcomes")
        row["semantic_full_match"] = outcome["semantic_full_match"]
        row["semantic_dimension_mean"] = outcome["semantic_dimension_mean"]
    if observed != set(outcome_by_key):
        raise BlindedReviewError("analysis/evidence cell coverage differs")
    result["semantic_review_evidence"] = {
        "status": "completed",
        "semantic_rubric_sha256": evidence["semantic_rubric_sha256"],
        "independent_reviewer_count": 2,
        "independent_first_pass": True,
        "retained_first_pass_forms": True,
        "reviewer_commitment_sha256s": copy.deepcopy(
            list(evidence["reviewer_commitment_sha256s"])
        ),
        "semantic_review_evidence_file_sha256": evidence_file_sha256,
        "semantic_review_sha256": evidence[EVIDENCE_HASH_FIELD],
        "artifact": copy.deepcopy(dict(evidence)),
    }
    result.pop("analysis_input_sha256", None)
    result["analysis_input_sha256"] = _stable_hash(result)
    return result


def _load_packet(path: Path) -> tuple[dict[str, Any], str]:
    _validate_public_packet_filename(path)
    packet = read_strict_json(path)
    _validate_packet(
        packet,
        expected_rubric_file_sha256=official_analysis.FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
    )
    return packet, _sha256_file(path)


def _ratings_from_draft(path: Path) -> Any:
    draft = read_strict_json(path)
    if set(draft) != {"ratings"}:
        raise BlindedReviewError("first-pass draft must contain only ratings")
    return draft["ratings"]


def _decisions_from_draft(path: Path) -> Any:
    draft = read_strict_json(path)
    if set(draft) != {"decisions"}:
        raise BlindedReviewError("adjudication draft must contain only decisions")
    return draft["decisions"]


def _print_result(value: Mapping[str, Any]) -> None:
    print(json.dumps(dict(value), ensure_ascii=True, allow_nan=False, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    commit = commands.add_parser(
        "commit", help="freeze a reviewer commitment before packet access"
    )
    commit.add_argument("--reviewer-id", required=True)
    commit.add_argument("--identity-commitment-sha256", required=True)
    commit.add_argument("--public-key-fingerprint-sha256", required=True)
    commit.add_argument("--python-qualification", required=True)
    commit.add_argument("--quantitative-strategy-qualification", required=True)
    commit.add_argument("--design-fingerprint-sha256", required=True)
    commit.add_argument("--task-corpus-file-sha256", required=True)
    commit.add_argument("--semantic-rubric-file-sha256", required=True)
    commit.add_argument("--blinded-review-runner-file-sha256", required=True)
    commit.add_argument("--signed-at-utc", required=True)
    commit.add_argument(
        "--attest-not-manuscript-author", action="store_true", required=True
    )
    commit.add_argument(
        "--attest-no-study-development-contribution", action="store_true", required=True
    )
    commit.add_argument(
        "--attest-no-conflict-of-interest", action="store_true", required=True
    )
    commit.add_argument(
        "--attest-review-packet-not-accessed", action="store_true", required=True
    )
    commit.add_argument(
        "--attest-independent-first-pass", action="store_true", required=True
    )
    commit.add_argument(
        "--attest-no-discussion-before-first-pass", action="store_true", required=True
    )
    commit.add_argument("--output", type=Path, required=True)

    export = commands.add_parser(
        "export", help="validate a formal campaign and create blind material"
    )
    export.add_argument("--campaign-root", type=Path, required=True)
    export.add_argument("--packet", type=Path, required=True)
    export.add_argument("--mapping", type=Path, required=True)

    freeze = commands.add_parser("freeze-form", help="freeze one complete independent first pass")
    freeze.add_argument("--packet", type=Path, required=True)
    freeze.add_argument("--commitment", type=Path, required=True)
    freeze.add_argument("--ratings", type=Path, required=True)
    freeze.add_argument("--output", type=Path, required=True)

    adjudicate = commands.add_parser(
        "adjudicate", help="freeze decisions after both first-pass forms are frozen"
    )
    adjudicate.add_argument("--packet", type=Path, required=True)
    adjudicate.add_argument("--commitment-1", type=Path, required=True)
    adjudicate.add_argument("--commitment-2", type=Path, required=True)
    adjudicate.add_argument("--form-1", type=Path, required=True)
    adjudicate.add_argument("--form-2", type=Path, required=True)
    adjudicate.add_argument("--decisions", type=Path, required=True)
    adjudicate.add_argument("--output", type=Path, required=True)

    evidence_parser = commands.add_parser("evidence", help="derive self-hashed semantic evidence")
    evidence_parser.add_argument("--packet", type=Path, required=True)
    evidence_parser.add_argument("--mapping", type=Path, required=True)
    evidence_parser.add_argument("--commitment-1", type=Path, required=True)
    evidence_parser.add_argument("--commitment-2", type=Path, required=True)
    evidence_parser.add_argument("--form-1", type=Path, required=True)
    evidence_parser.add_argument("--form-2", type=Path, required=True)
    evidence_parser.add_argument("--adjudication", type=Path, required=True)
    evidence_parser.add_argument("--output", type=Path, required=True)

    apply_parser = commands.add_parser("apply", help="merge semantic outcomes into analysis input")
    apply_parser.add_argument("--analysis-input", type=Path, required=True)
    apply_parser.add_argument("--evidence", type=Path, required=True)
    apply_parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.command == "commit":
        payload = build_reviewer_commitment(
            args.reviewer_id,
            identity_commitment_sha256=args.identity_commitment_sha256,
            public_key_fingerprint_sha256=args.public_key_fingerprint_sha256,
            python_qualification=args.python_qualification,
            quantitative_strategy_qualification=args.quantitative_strategy_qualification,
            not_manuscript_author=args.attest_not_manuscript_author,
            no_study_development_contribution=args.attest_no_study_development_contribution,
            no_conflict_of_interest=args.attest_no_conflict_of_interest,
            design_fingerprint_sha256=args.design_fingerprint_sha256,
            task_corpus_file_sha256=args.task_corpus_file_sha256,
            rubric_file_sha256=args.semantic_rubric_file_sha256,
            blinded_review_runner_file_sha256=args.blinded_review_runner_file_sha256,
            review_packet_not_accessed_before_commitment=(
                args.attest_review_packet_not_accessed
            ),
            independent_first_pass=args.attest_independent_first_pass,
            discussion_before_first_pass_prohibited=(
                args.attest_no_discussion_before_first_pass
            ),
            signed_at_utc=args.signed_at_utc,
        )
        _immutable_write(args.output, payload)
        _print_result(
            {
                "output": str(args.output),
                COMMITMENT_HASH_FIELD: payload[COMMITMENT_HASH_FIELD],
            }
        )
        return 0
    if args.command == "export":
        packet, mapping = export_formal_campaign_review(
            args.campaign_root, args.packet, args.mapping
        )
        _print_result(
            {
                "packet": str(args.packet),
                "mapping": str(args.mapping),
                "blind_item_count": len(packet["items"]),
                "formal_cell_count": mapping["formal_cell_count"],
                PACKET_HASH_FIELD: packet[PACKET_HASH_FIELD],
                MAPPING_HASH_FIELD: mapping[MAPPING_HASH_FIELD],
            }
        )
        return 0

    packet, packet_file_hash = _load_packet(args.packet)
    if args.command == "freeze-form":
        commitment = read_strict_json(args.commitment)
        payload = build_first_pass_form(
            packet,
            commitment,
            _ratings_from_draft(args.ratings),
            packet_file_sha256=packet_file_hash,
            commitment_file_sha256=_sha256_file(args.commitment),
        )
        _immutable_write(args.output, payload)
        _print_result({"output": str(args.output), FORM_HASH_FIELD: payload[FORM_HASH_FIELD]})
        return 0

    commitment_1 = read_strict_json(args.commitment_1)
    commitment_2 = read_strict_json(args.commitment_2)
    form_1 = read_strict_json(args.form_1)
    form_2 = read_strict_json(args.form_2)
    commitment_file_hashes = (
        _sha256_file(args.commitment_1),
        _sha256_file(args.commitment_2),
    )
    form_file_hashes = (_sha256_file(args.form_1), _sha256_file(args.form_2))
    if args.command == "adjudicate":
        payload = build_adjudication(
            packet,
            commitment_1,
            commitment_2,
            form_1,
            form_2,
            _decisions_from_draft(args.decisions),
            packet_file_sha256=packet_file_hash,
            commitment_file_sha256s=commitment_file_hashes,
            form_file_sha256s=form_file_hashes,
        )
        _immutable_write(args.output, payload)
        _print_result(
            {"output": str(args.output), ADJUDICATION_HASH_FIELD: payload[ADJUDICATION_HASH_FIELD]}
        )
        return 0
    if args.command == "evidence":
        mapping = read_strict_json(args.mapping)
        adjudication = read_strict_json(args.adjudication)
        payload = build_semantic_review_evidence(
            packet=packet,
            mapping=mapping,
            commitment_1=commitment_1,
            commitment_2=commitment_2,
            form_1=form_1,
            form_2=form_2,
            adjudication=adjudication,
            packet_file_sha256=packet_file_hash,
            mapping_file_sha256=_sha256_file(args.mapping),
            commitment_file_sha256s=commitment_file_hashes,
            form_file_sha256s=form_file_hashes,
            adjudication_file_sha256=_sha256_file(args.adjudication),
        )
        _immutable_write(args.output, payload)
        _print_result(
            {"output": str(args.output), EVIDENCE_HASH_FIELD: payload[EVIDENCE_HASH_FIELD]}
        )
        return 0
    if args.command == "apply":
        # This branch is reached before commitment/form arguments are accessed.
        raise AssertionError("unreachable")
    raise AssertionError(f"unhandled command: {args.command}")


def _main_with_apply(argv: list[str] | None = None) -> int:
    # Keep apply independent of packet/form arguments while preserving one CLI entry point.
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] == "apply":
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("command", choices=("apply",))
        parser.add_argument("--analysis-input", type=Path, required=True)
        parser.add_argument("--evidence", type=Path, required=True)
        parser.add_argument("--output", type=Path, required=True)
        args = parser.parse_args(argv)
        contract = official_analysis.load_frozen_contract()
        analysis_input = read_strict_json(args.analysis_input)
        try:
            official_analysis.validate_analysis_input(analysis_input, contract)
        except official_analysis.OfficialAnalysisContractError as exc:
            raise BlindedReviewError(f"analysis input validation failed: {exc}") from exc
        evidence = read_strict_json(args.evidence)
        result = apply_evidence_to_analysis_input(
            analysis_input,
            evidence,
            evidence_file_sha256=_sha256_file(args.evidence),
        )
        try:
            official_analysis.validate_analysis_input(result, contract)
        except official_analysis.OfficialAnalysisContractError as exc:
            raise BlindedReviewError(f"semantic analysis input validation failed: {exc}") from exc
        _immutable_write(args.output, result)
        _print_result(
            {"output": str(args.output), "analysis_input_sha256": result["analysis_input_sha256"]}
        )
        return 0
    return main(argv)


if __name__ == "__main__":
    raise SystemExit(_main_with_apply())
