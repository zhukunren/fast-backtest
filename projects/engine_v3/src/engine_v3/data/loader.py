"""Lightweight tabular dataset loader for Engine V3 fixtures."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .catalog import DatasetCatalogEntry


class UnsupportedDatasetSourceError(ValueError):
    """Raised when a dataset entry cannot be loaded by the lightweight loader."""


@dataclass(frozen=True, slots=True)
class TabularDataset:
    dataset_id: str
    rows: tuple[dict[str, Any], ...]
    fields: tuple[str, ...]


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


def load_tabular_dataset(entry: DatasetCatalogEntry, *, project_root: Path | None = None) -> TabularDataset:
    if entry.source_type not in {"csv_fixture", "csv", "csv_panel_snapshot"}:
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
