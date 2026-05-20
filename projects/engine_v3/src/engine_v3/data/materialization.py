"""Dataset inspection and materialization planning for Engine V3."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping

from .catalog import DatasetCatalogEntry


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def _copy_mapping(value: Mapping[str, Any] | None) -> dict[str, Any]:
    if value is None:
        return {}
    return dict(value)


def _copy_notes(entry: DatasetCatalogEntry) -> tuple[str, ...]:
    raw_notes = entry.payload.get("notes")
    if not isinstance(raw_notes, list):
        return ()
    return tuple(_normalize_text(item) for item in raw_notes if _normalize_text(item))


def _resolve_path(raw_path: str, *, project_root: Path | None = None) -> Path:
    path = Path(raw_path)
    if path.is_absolute():
        return path
    if project_root is not None:
        normalized = str(raw_path).replace("\\", "/")
        prefix = "projects/engine_v3/"
        if project_root.name == "engine_v3" and normalized.startswith(prefix):
            return (project_root / normalized[len(prefix) :]).resolve()
        return (project_root / path).resolve()
    return path.resolve()


@dataclass(frozen=True, slots=True)
class DatasetMaterializationPlan:
    dataset_id: str
    source_type: str
    ready: bool
    target_root: str
    target_manifest_path: str
    target_formats: tuple[str, ...] = ()
    window: Mapping[str, Any] = field(default_factory=dict)
    logical_source: Mapping[str, Any] = field(default_factory=dict)
    notes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["window"] = dict(self.window)
        payload["logical_source"] = dict(self.logical_source)
        payload["target_formats"] = list(self.target_formats)
        payload["notes"] = list(self.notes)
        return payload


@dataclass(frozen=True, slots=True)
class DatasetInspection:
    dataset_id: str
    name: str
    status: str
    source_type: str
    ready: bool
    source_exists: bool
    resolved_path: str | None = None
    materialization_plan: DatasetMaterializationPlan | None = None
    notes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "name": self.name,
            "status": self.status,
            "source_type": self.source_type,
            "ready": self.ready,
            "source_exists": self.source_exists,
            "resolved_path": self.resolved_path,
            "materialization_plan": None if self.materialization_plan is None else self.materialization_plan.as_dict(),
            "notes": list(self.notes),
        }


def build_materialization_plan(
    entry: DatasetCatalogEntry,
    *,
    project_root: Path | None = None,
) -> DatasetMaterializationPlan | None:
    if entry.source_type != "mysql_logical_snapshot":
        return None
    export_payload = _copy_mapping(entry.payload.get("columnar_export"))
    target_location = _normalize_text(export_payload.get("target_location"))
    if not target_location:
        raise ValueError(f"dataset {entry.dataset_id} is missing columnar_export.target_location")
    base_target = _resolve_path(target_location, project_root=project_root)
    target_root = (base_target / entry.dataset_id).resolve()
    target_manifest_path = (target_root / "manifest.json").resolve()
    target_formats = export_payload.get("target_format")
    if not isinstance(target_formats, list):
        target_formats = []
    return DatasetMaterializationPlan(
        dataset_id=entry.dataset_id,
        source_type=entry.source_type,
        ready=target_manifest_path.exists(),
        target_root=str(target_root),
        target_manifest_path=str(target_manifest_path),
        target_formats=tuple(_normalize_text(item) for item in target_formats if _normalize_text(item)),
        window=_copy_mapping(entry.payload.get("window")),
        logical_source=_copy_mapping(entry.payload.get("logical_source")),
        notes=_copy_notes(entry),
    )


def inspect_dataset_entry(
    entry: DatasetCatalogEntry,
    *,
    project_root: Path | None = None,
) -> DatasetInspection:
    notes = list(_copy_notes(entry))
    resolved_path: str | None = None
    source_exists = False
    materialization_plan: DatasetMaterializationPlan | None = None

    if entry.source_type in {"csv_fixture", "csv", "csv_panel_snapshot", "json_protocol"}:
        raw_path = _normalize_text(entry.payload.get("path"))
        if raw_path:
            path = _resolve_path(raw_path, project_root=project_root)
            resolved_path = str(path)
            source_exists = path.exists()
    elif entry.source_type in {"python_module_directory", "validation_report_directory"}:
        raw_path = _normalize_text(entry.payload.get("root_path"))
        if raw_path:
            path = _resolve_path(raw_path, project_root=project_root)
            resolved_path = str(path)
            source_exists = path.exists()
    elif entry.source_type == "mysql_logical_snapshot":
        materialization_plan = build_materialization_plan(entry, project_root=project_root)
        source_exists = materialization_plan.ready
        if not materialization_plan.ready:
            notes.append("Logical snapshot boundary is frozen, but the local materialized dataset is not ready yet.")
    else:
        notes.append(f"Unsupported source_type for direct inspection: {entry.source_type}")

    ready = source_exists or (materialization_plan.ready if materialization_plan is not None else False)
    return DatasetInspection(
        dataset_id=entry.dataset_id,
        name=entry.name,
        status=entry.status,
        source_type=entry.source_type,
        ready=ready,
        source_exists=source_exists,
        resolved_path=resolved_path,
        materialization_plan=materialization_plan,
        notes=tuple(notes),
    )
