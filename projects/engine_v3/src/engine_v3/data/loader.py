"""Lightweight tabular dataset loader for Engine V3 fixtures."""
from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from .catalog import DatasetCatalogEntry
from .materialization import build_materialized_slice_plan, build_materialization_plan


class UnsupportedDatasetSourceError(ValueError):
    """Raised when a dataset entry cannot be loaded by the lightweight loader."""


@dataclass(frozen=True, slots=True)
class TabularDataset:
    dataset_id: str
    rows: tuple[dict[str, Any], ...]
    fields: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MaterializedColumnarLoaderTarget:
    dataset_id: str
    snapshot_version: str
    target_manifest_path: str
    chosen_format: str
    artifact_relative_path: str
    artifact_resolved_path: str
    artifact_exists: bool
    requested_fields: tuple[str, ...]
    projected_fields: tuple[str, ...]
    missing_fields: tuple[str, ...]
    window_requested: Mapping[str, Any]
    window_available: Mapping[str, Any]
    window_within_snapshot: bool | None
    notes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["requested_fields"] = list(self.requested_fields)
        payload["projected_fields"] = list(self.projected_fields)
        payload["missing_fields"] = list(self.missing_fields)
        payload["window_requested"] = dict(self.window_requested)
        payload["window_available"] = dict(self.window_available)
        payload["notes"] = list(self.notes)
        return payload


def _coerce_value(raw: str) -> Any:
    text = str(raw)
    if text == "":
        return ""
    try:
        return float(text)
    except ValueError:
        return text


def _resolve_dataset_path(entry: DatasetCatalogEntry, *, project_root: Path | None = None) -> Path:
    raw_path = str(entry.payload.get("path") or "").strip()
    if not raw_path:
        raise UnsupportedDatasetSourceError(f"dataset {entry.dataset_id} is missing payload.path")
    path = Path(raw_path)
    if path.is_absolute():
        return path
    if project_root is not None:
        return (project_root / path).resolve()
    return path.resolve()


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def _normalize_string_sequence(values: Sequence[str] | None) -> tuple[str, ...]:
    if not values:
        return ()
    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        text = _normalize_text(raw)
        if not text or text in seen:
            continue
        result.append(text)
        seen.add(text)
    return tuple(result)


def _load_materialized_manifest_payload(target_manifest_path: str) -> dict[str, Any]:
    return dict(json.loads(Path(target_manifest_path).resolve().read_text(encoding="utf-8")))


def _resolve_artifact_path(manifest_path: str, artifact_path: str) -> Path:
    candidate = Path(artifact_path)
    if candidate.is_absolute():
        return candidate.resolve()
    return (Path(manifest_path).resolve().parent / candidate).resolve()


def _select_artifact(payload: Mapping[str, Any], chosen_format: str) -> tuple[str, str]:
    raw_artifacts = payload.get("artifacts")
    if not isinstance(raw_artifacts, list) or not raw_artifacts:
        raise ValueError("materialized snapshot manifest is missing artifacts")
    normalized_format = _normalize_text(chosen_format)
    for item in raw_artifacts:
        if not isinstance(item, Mapping):
            continue
        artifact_format = _normalize_text(item.get("format"))
        artifact_path = _normalize_text(item.get("path"))
        if not artifact_format or not artifact_path:
            raise ValueError("materialized snapshot manifest artifacts entries must include format and path")
        if artifact_format.casefold() == normalized_format.casefold():
            return artifact_format, artifact_path
    raise ValueError(f"materialized snapshot manifest has no artifact for chosen format: {chosen_format}")


def load_tabular_dataset(entry: DatasetCatalogEntry, *, project_root: Path | None = None) -> TabularDataset:
    if entry.source_type not in {"csv_fixture", "csv"}:
        raise UnsupportedDatasetSourceError(
            f"dataset {entry.dataset_id} source_type={entry.source_type} is not supported by the lightweight loader."
        )
    path = _resolve_dataset_path(entry, project_root=project_root)
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = []
        for row in reader:
            normalized = {str(key): _coerce_value(value) for key, value in row.items()}
            rows.append(normalized)
    if not rows:
        raise UnsupportedDatasetSourceError(f"dataset {entry.dataset_id} has no rows: {path}")
    fields = tuple(str(name) for name in rows[0].keys())
    return TabularDataset(dataset_id=entry.dataset_id, rows=tuple(rows), fields=fields)


def resolve_materialized_columnar_loader_target(
    entry: DatasetCatalogEntry,
    *,
    project_root: Path | None = None,
    requested_fields: Sequence[str] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    preferred_formats: Sequence[str] | None = None,
) -> MaterializedColumnarLoaderTarget:
    plan = build_materialization_plan(entry, project_root=project_root)
    if plan is None or not plan.ready:
        raise ValueError(f"dataset {entry.dataset_id} does not have a ready materialized snapshot")

    slice_plan = build_materialized_slice_plan(
        entry,
        project_root=project_root,
        requested_fields=requested_fields,
        start_date=start_date,
        end_date=end_date,
        preferred_formats=preferred_formats,
    )
    payload = _load_materialized_manifest_payload(plan.target_manifest_path)
    resolved_format, artifact_relative_path = _select_artifact(payload, slice_plan.chosen_format)
    artifact_resolved_path = _resolve_artifact_path(plan.target_manifest_path, artifact_relative_path)
    if not artifact_resolved_path.exists():
        raise FileNotFoundError(f"materialized snapshot artifact does not exist: {artifact_resolved_path}")

    snapshot_version = _normalize_text(payload.get("snapshot_version"))
    if not snapshot_version:
        raise ValueError("materialized snapshot manifest is missing snapshot_version")

    notes = list(slice_plan.notes)
    notes.append("This is a columnar loader skeleton target; file content is not loaded yet.")
    return MaterializedColumnarLoaderTarget(
        dataset_id=entry.dataset_id,
        snapshot_version=snapshot_version,
        target_manifest_path=plan.target_manifest_path,
        chosen_format=resolved_format,
        artifact_relative_path=artifact_relative_path,
        artifact_resolved_path=str(artifact_resolved_path),
        artifact_exists=True,
        requested_fields=_normalize_string_sequence(requested_fields),
        projected_fields=tuple(slice_plan.projected_fields),
        missing_fields=tuple(slice_plan.missing_fields),
        window_requested=dict(slice_plan.window_requested),
        window_available=dict(slice_plan.window_available),
        window_within_snapshot=slice_plan.window_within_snapshot,
        notes=tuple(notes),
    )
