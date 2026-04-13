"""Dataset inspection and materialization planning for Engine V3."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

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
class MaterializedSnapshotSummary:
    dataset_id: str
    status: str
    snapshot_version: str
    target_format: tuple[str, ...] = ()
    partition_fields: tuple[str, ...] = ()
    field_names: tuple[str, ...] = ()
    row_count: int | None = None
    file_count: int | None = None
    window: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["target_format"] = list(self.target_format)
        payload["partition_fields"] = list(self.partition_fields)
        payload["field_names"] = list(self.field_names)
        payload["window"] = dict(self.window)
        return payload


@dataclass(frozen=True, slots=True)
class MaterializedSlicePlan:
    dataset_id: str
    snapshot_version: str
    target_manifest_path: str
    chosen_format: str
    available_formats: tuple[str, ...] = ()
    partition_fields: tuple[str, ...] = ()
    requested_fields: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    missing_fields: tuple[str, ...] = ()
    window_requested: Mapping[str, Any] = field(default_factory=dict)
    window_available: Mapping[str, Any] = field(default_factory=dict)
    window_within_snapshot: bool | None = None
    notes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["available_formats"] = list(self.available_formats)
        payload["partition_fields"] = list(self.partition_fields)
        payload["requested_fields"] = list(self.requested_fields)
        payload["projected_fields"] = list(self.projected_fields)
        payload["missing_fields"] = list(self.missing_fields)
        payload["window_requested"] = dict(self.window_requested)
        payload["window_available"] = dict(self.window_available)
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
    materialized_snapshot_summary: MaterializedSnapshotSummary | None = None
    materialized_slice_plan: MaterializedSlicePlan | None = None
    materialized_loader_target: Mapping[str, Any] | None = None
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
            "materialized_snapshot_summary": None
            if self.materialized_snapshot_summary is None
            else self.materialized_snapshot_summary.as_dict(),
            "materialized_slice_plan": None
            if self.materialized_slice_plan is None
            else self.materialized_slice_plan.as_dict(),
            "materialized_loader_target": None
            if self.materialized_loader_target is None
            else dict(self.materialized_loader_target),
            "notes": list(self.notes),
        }


def _require_manifest_text(field_name: str, value: Any) -> str:
    text = _normalize_text(value)
    if not text:
        raise ValueError(f"materialized snapshot manifest is missing {field_name}")
    return text


def _manifest_string_list(field_name: str, value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError(f"materialized snapshot manifest {field_name} must be a list")
    items = tuple(_normalize_text(item) for item in value if _normalize_text(item))
    if not items:
        raise ValueError(f"materialized snapshot manifest {field_name} must be non-empty")
    return items


def _manifest_field_names(fields: Any) -> tuple[str, ...]:
    if not isinstance(fields, list):
        raise ValueError("materialized snapshot manifest fields must be a list")
    values: list[str] = []
    for item in fields:
        if isinstance(item, Mapping):
            name = _normalize_text(item.get("name"))
        else:
            name = _normalize_text(item)
        if not name:
            raise ValueError("materialized snapshot manifest fields entries must expose a non-empty name")
        values.append(name)
    if not values:
        raise ValueError("materialized snapshot manifest fields must be non-empty")
    return tuple(values)


def _manifest_optional_int(field_name: str, value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"materialized snapshot manifest {field_name} must be an integer") from exc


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


def _choose_target_format(
    available_formats: Sequence[str],
    preferred_formats: Sequence[str] | None,
) -> str:
    normalized_available = _normalize_string_sequence(available_formats)
    if not normalized_available:
        raise ValueError("materialized snapshot summary has no available target formats")
    normalized_preferred = _normalize_string_sequence(preferred_formats)
    if normalized_preferred:
        available_lookup = {item.casefold(): item for item in normalized_available}
        for preferred in normalized_preferred:
            matched = available_lookup.get(preferred.casefold())
            if matched is not None:
                return matched
    if "parquet" in {item.casefold() for item in normalized_available}:
        for item in normalized_available:
            if item.casefold() == "parquet":
                return item
    if "arrow" in {item.casefold() for item in normalized_available}:
        for item in normalized_available:
            if item.casefold() == "arrow":
                return item
    return normalized_available[0]


def _resolved_window(
    available_window: Mapping[str, Any],
    *,
    start_date: str | None,
    end_date: str | None,
) -> tuple[dict[str, str], bool | None, tuple[str, ...]]:
    notes: list[str] = []
    available_start = _normalize_text(available_window.get("start_time"))
    available_end = _normalize_text(available_window.get("end_time"))
    resolved_start = _normalize_text(start_date) or available_start
    resolved_end = _normalize_text(end_date) or available_end

    if not _normalize_text(start_date) and available_start:
        notes.append("Requested start_date omitted; using snapshot window.start_time.")
    if not _normalize_text(end_date) and available_end:
        notes.append("Requested end_date omitted; using snapshot window.end_time.")

    requested_window = {
        "start_date": resolved_start,
        "end_date": resolved_end,
    }
    if not resolved_start or not resolved_end:
        return requested_window, None, tuple(notes)

    if available_start and available_end:
        within_snapshot = available_start <= resolved_start <= resolved_end <= available_end
        if not within_snapshot:
            notes.append("Requested window extends beyond the materialized snapshot window.")
        return requested_window, within_snapshot, tuple(notes)
    return requested_window, None, tuple(notes)


def load_materialized_snapshot_summary(
    entry: DatasetCatalogEntry,
    plan: DatasetMaterializationPlan,
) -> MaterializedSnapshotSummary:
    manifest_path = Path(plan.target_manifest_path).resolve()
    payload = _copy_mapping(json.loads(manifest_path.read_text(encoding="utf-8")))
    dataset_id = _require_manifest_text("dataset_id", payload.get("dataset_id"))
    if dataset_id != entry.dataset_id:
        raise ValueError(
            f"materialized snapshot manifest dataset_id mismatch: expected {entry.dataset_id}, got {dataset_id}"
        )
    status = _require_manifest_text("status", payload.get("status"))
    snapshot_version = _require_manifest_text("snapshot_version", payload.get("snapshot_version"))
    target_format = _manifest_string_list("target_format", payload.get("target_format"))
    partition_fields = _manifest_string_list("partition_fields", payload.get("partition_fields"))
    field_names = _manifest_field_names(payload.get("fields"))
    window = _copy_mapping(payload.get("window"))

    return MaterializedSnapshotSummary(
        dataset_id=dataset_id,
        status=status,
        snapshot_version=snapshot_version,
        target_format=target_format,
        partition_fields=partition_fields,
        field_names=field_names,
        row_count=_manifest_optional_int("row_count", payload.get("row_count")),
        file_count=_manifest_optional_int("file_count", payload.get("file_count")),
        window=window,
    )


def build_materialized_slice_plan(
    entry: DatasetCatalogEntry,
    *,
    project_root: Path | None = None,
    requested_fields: Sequence[str] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    preferred_formats: Sequence[str] | None = None,
) -> MaterializedSlicePlan:
    plan = build_materialization_plan(entry, project_root=project_root)
    if plan is None or not plan.ready:
        raise ValueError(f"dataset {entry.dataset_id} does not have a ready materialized snapshot")
    summary = load_materialized_snapshot_summary(entry, plan)
    normalized_requested_fields = _normalize_string_sequence(requested_fields)
    available_field_lookup = {field.casefold(): field for field in summary.field_names}

    existing_requested_fields: list[str] = []
    missing_fields: list[str] = []
    for field_name in normalized_requested_fields:
        matched = available_field_lookup.get(field_name.casefold())
        if matched is None:
            missing_fields.append(field_name)
        else:
            existing_requested_fields.append(matched)

    projected_fields: list[str]
    notes: list[str] = []
    if existing_requested_fields:
        projected_fields = list(existing_requested_fields)
    else:
        projected_fields = list(summary.field_names)
        if not normalized_requested_fields:
            notes.append("No requested fields provided; defaulting to all manifest fields.")
        else:
            notes.append("No requested fields matched the manifest; projected_fields falls back to manifest fields.")

    projected_seen = {field.casefold() for field in projected_fields}
    appended_partition_fields: list[str] = []
    for partition_field in summary.partition_fields:
        if partition_field.casefold() in projected_seen:
            continue
        projected_fields.append(partition_field)
        projected_seen.add(partition_field.casefold())
        appended_partition_fields.append(partition_field)
    if appended_partition_fields:
        notes.append("Partition fields were added to projected_fields for sliceability.")
    if missing_fields:
        notes.append("Some requested fields are missing from the materialized snapshot manifest.")

    resolved_window, window_within_snapshot, window_notes = _resolved_window(
        summary.window,
        start_date=start_date,
        end_date=end_date,
    )
    notes.extend(list(window_notes))

    return MaterializedSlicePlan(
        dataset_id=entry.dataset_id,
        snapshot_version=summary.snapshot_version,
        target_manifest_path=plan.target_manifest_path,
        chosen_format=_choose_target_format(summary.target_format, preferred_formats),
        available_formats=summary.target_format,
        partition_fields=summary.partition_fields,
        requested_fields=normalized_requested_fields,
        projected_fields=tuple(projected_fields),
        missing_fields=tuple(missing_fields),
        window_requested=resolved_window,
        window_available=summary.window,
        window_within_snapshot=window_within_snapshot,
        notes=tuple(notes),
    )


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
    requested_fields: Sequence[str] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    preferred_formats: Sequence[str] | None = None,
    resolve_loader_target: bool = False,
) -> DatasetInspection:
    notes = list(_copy_notes(entry))
    resolved_path: str | None = None
    source_exists = False
    materialization_plan: DatasetMaterializationPlan | None = None
    materialized_snapshot_summary: MaterializedSnapshotSummary | None = None
    materialized_slice_plan: MaterializedSlicePlan | None = None
    materialized_loader_target: Mapping[str, Any] | None = None

    if entry.source_type in {"csv_fixture", "csv", "json_protocol"}:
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
        if materialization_plan.ready:
            materialized_snapshot_summary = load_materialized_snapshot_summary(entry, materialization_plan)
            if requested_fields or _normalize_text(start_date) or _normalize_text(end_date) or preferred_formats:
                materialized_slice_plan = build_materialized_slice_plan(
                    entry,
                    project_root=project_root,
                    requested_fields=requested_fields,
                    start_date=start_date,
                    end_date=end_date,
                    preferred_formats=preferred_formats,
                )
            if resolve_loader_target:
                from .loader import resolve_materialized_columnar_loader_target

                materialized_loader_target = resolve_materialized_columnar_loader_target(
                    entry,
                    project_root=project_root,
                    requested_fields=requested_fields,
                    start_date=start_date,
                    end_date=end_date,
                    preferred_formats=preferred_formats,
                ).as_dict()
        else:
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
        materialized_snapshot_summary=materialized_snapshot_summary,
        materialized_slice_plan=materialized_slice_plan,
        materialized_loader_target=materialized_loader_target,
        notes=tuple(notes),
    )
