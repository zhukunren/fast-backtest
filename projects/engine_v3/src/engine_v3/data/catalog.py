"""Dataset catalog loader for Engine V3."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping


class InvalidDatasetCatalogError(ValueError):
    """Raised when the dataset catalog manifest is invalid."""


def _require_text(field_name: str, value: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise InvalidDatasetCatalogError(f"{field_name} must be non-empty.")
    return text


def _copy_mapping(field_name: str, value: Mapping[str, Any] | None) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise InvalidDatasetCatalogError(f"{field_name} must be a mapping.")
    return dict(value)


@dataclass(frozen=True, slots=True)
class DatasetCatalogEntry:
    dataset_id: str
    name: str
    status: str
    source_type: str
    payload: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "dataset_id", _require_text("DatasetCatalogEntry.dataset_id", self.dataset_id))
        object.__setattr__(self, "name", _require_text("DatasetCatalogEntry.name", self.name))
        object.__setattr__(self, "status", _require_text("DatasetCatalogEntry.status", self.status))
        object.__setattr__(self, "source_type", _require_text("DatasetCatalogEntry.source_type", self.source_type))
        object.__setattr__(self, "payload", _copy_mapping("DatasetCatalogEntry.payload", self.payload))

    @classmethod
    def from_manifest_item(cls, item: Mapping[str, Any]) -> "DatasetCatalogEntry":
        payload = dict(item)
        dataset_id = payload.pop("id", "")
        name = payload.pop("name", "")
        status = payload.pop("status", "")
        source_type = payload.pop("source_type", "")
        return cls(
            dataset_id=dataset_id,
            name=name,
            status=status,
            source_type=source_type,
            payload=payload,
        )

    def as_dict(self) -> dict[str, Any]:
        result = asdict(self)
        payload = dict(result.pop("payload"))
        result["id"] = result.pop("dataset_id")
        result.update(payload)
        return result


@dataclass(frozen=True, slots=True)
class DatasetCatalog:
    version: str
    status: str
    manifest_path: str
    entries: tuple[DatasetCatalogEntry, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "version", _require_text("DatasetCatalog.version", self.version))
        object.__setattr__(self, "status", _require_text("DatasetCatalog.status", self.status))
        object.__setattr__(self, "manifest_path", _require_text("DatasetCatalog.manifest_path", self.manifest_path))
        dataset_ids = [entry.dataset_id for entry in self.entries]
        if len(dataset_ids) != len(set(dataset_ids)):
            raise InvalidDatasetCatalogError("DatasetCatalog entries must use unique dataset ids.")

    @classmethod
    def from_manifest_path(cls, path: Path | str) -> "DatasetCatalog":
        manifest_path = Path(path).resolve()
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        version = payload.get("version", "")
        status = payload.get("status", "")
        datasets = payload.get("datasets")
        if not isinstance(datasets, list):
            raise InvalidDatasetCatalogError("datasets.json must contain a top-level datasets list.")
        entries = tuple(DatasetCatalogEntry.from_manifest_item(item) for item in datasets)
        return cls(
            version=version,
            status=status,
            manifest_path=str(manifest_path),
            entries=entries,
        )

    @classmethod
    def load_default(cls, project_root: Path | None = None) -> "DatasetCatalog":
        root = Path(project_root) if project_root is not None else Path(__file__).resolve().parents[3]
        return cls.from_manifest_path(root / "benchmarks" / "specs" / "datasets.json")

    def ids(self) -> tuple[str, ...]:
        return tuple(entry.dataset_id for entry in self.entries)

    def get(self, dataset_id: str) -> DatasetCatalogEntry | None:
        key = str(dataset_id or "").strip()
        if not key:
            return None
        for entry in self.entries:
            if entry.dataset_id == key:
                return entry
        return None

    def require(self, dataset_id: str) -> DatasetCatalogEntry:
        entry = self.get(dataset_id)
        if entry is None:
            raise KeyError(f"dataset not found: {dataset_id}")
        return entry

    def find_by_status(self, status: str) -> tuple[DatasetCatalogEntry, ...]:
        wanted = str(status or "").strip()
        if not wanted:
            return ()
        return tuple(entry for entry in self.entries if entry.status == wanted)

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "status": self.status,
            "manifest_path": self.manifest_path,
            "datasets": [entry.as_dict() for entry in self.entries],
        }

