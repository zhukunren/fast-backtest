"""Benchmark runner skeleton for Engine V3."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

from engine_v3.data import DatasetCatalog, DatasetCatalogEntry


class InvalidBenchmarkManifestError(ValueError):
    """Raised when the workload manifest is invalid."""


def _require_text(field_name: str, value: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise InvalidBenchmarkManifestError(f"{field_name} must be non-empty.")
    return text


def _normalize_string_tuple(field_name: str, values: Iterable[str]) -> tuple[str, ...]:
    items: list[str] = []
    for index, raw in enumerate(values, start=1):
        text = str(raw or "").strip()
        if not text:
            raise InvalidBenchmarkManifestError(f"{field_name}[{index}] must be non-empty.")
        items.append(text)
    return tuple(items)


def _copy_mapping(field_name: str, value: Mapping[str, Any] | None) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise InvalidBenchmarkManifestError(f"{field_name} must be a mapping.")
    return dict(value)


@dataclass(frozen=True, slots=True)
class BenchmarkWorkloadEntry:
    workload_id: str
    name: str
    priority: int
    status: str
    runner_status: str
    dataset_refs: tuple[str, ...]
    repro_commands: tuple[str, ...]
    payload: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "workload_id", _require_text("BenchmarkWorkloadEntry.workload_id", self.workload_id))
        object.__setattr__(self, "name", _require_text("BenchmarkWorkloadEntry.name", self.name))
        object.__setattr__(self, "status", _require_text("BenchmarkWorkloadEntry.status", self.status))
        object.__setattr__(
            self,
            "runner_status",
            _require_text("BenchmarkWorkloadEntry.runner_status", self.runner_status),
        )
        object.__setattr__(
            self,
            "dataset_refs",
            _normalize_string_tuple("BenchmarkWorkloadEntry.dataset_refs", self.dataset_refs),
        )
        object.__setattr__(
            self,
            "repro_commands",
            _normalize_string_tuple("BenchmarkWorkloadEntry.repro_commands", self.repro_commands),
        )
        object.__setattr__(self, "payload", _copy_mapping("BenchmarkWorkloadEntry.payload", self.payload))
        if int(self.priority) <= 0:
            raise InvalidBenchmarkManifestError("BenchmarkWorkloadEntry.priority must be positive.")

    @classmethod
    def from_manifest_item(cls, item: Mapping[str, Any]) -> "BenchmarkWorkloadEntry":
        payload = dict(item)
        workload_id = payload.pop("id", "")
        name = payload.pop("name", "")
        priority = int(payload.pop("priority", 0) or 0)
        status = payload.pop("status", "")
        runner_status = payload.pop("runner_status", "")
        dataset_refs = tuple(payload.pop("dataset_refs", ()) or ())
        repro_commands = tuple(payload.pop("repro_commands", ()) or ())
        return cls(
            workload_id=workload_id,
            name=name,
            priority=priority,
            status=status,
            runner_status=runner_status,
            dataset_refs=dataset_refs,
            repro_commands=repro_commands,
            payload=payload,
        )

    def as_dict(self) -> dict[str, Any]:
        result = asdict(self)
        payload = dict(result.pop("payload"))
        result["id"] = result.pop("workload_id")
        result.update(payload)
        return result


@dataclass(frozen=True, slots=True)
class BenchmarkRunPlan:
    workload: BenchmarkWorkloadEntry
    datasets: tuple[DatasetCatalogEntry, ...]
    warnings: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "workload": self.workload.as_dict(),
            "datasets": [entry.as_dict() for entry in self.datasets],
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True, slots=True)
class BenchmarkRunnerSkeleton:
    version: str
    status: str
    manifest_path: str
    dataset_catalog: DatasetCatalog
    entries: tuple[BenchmarkWorkloadEntry, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "version", _require_text("BenchmarkRunnerSkeleton.version", self.version))
        object.__setattr__(self, "status", _require_text("BenchmarkRunnerSkeleton.status", self.status))
        object.__setattr__(
            self,
            "manifest_path",
            _require_text("BenchmarkRunnerSkeleton.manifest_path", self.manifest_path),
        )
        workload_ids = [entry.workload_id for entry in self.entries]
        if len(workload_ids) != len(set(workload_ids)):
            raise InvalidBenchmarkManifestError("Benchmark runner entries must use unique workload ids.")

    @classmethod
    def from_manifest_path(
        cls,
        path: Path | str,
        *,
        dataset_catalog: DatasetCatalog | None = None,
    ) -> "BenchmarkRunnerSkeleton":
        manifest_path = Path(path).resolve()
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        workloads = payload.get("workloads")
        if not isinstance(workloads, list):
            raise InvalidBenchmarkManifestError("workloads.json must contain a top-level workloads list.")
        resolved_catalog = dataset_catalog or DatasetCatalog.load_default(project_root=manifest_path.parents[2])
        entries = tuple(BenchmarkWorkloadEntry.from_manifest_item(item) for item in workloads)
        return cls(
            version=payload.get("version", ""),
            status=payload.get("status", ""),
            manifest_path=str(manifest_path),
            dataset_catalog=resolved_catalog,
            entries=entries,
        )

    @classmethod
    def load_default(cls, project_root: Path | None = None) -> "BenchmarkRunnerSkeleton":
        root = Path(project_root) if project_root is not None else Path(__file__).resolve().parents[3]
        dataset_catalog = DatasetCatalog.load_default(project_root=root)
        return cls.from_manifest_path(
            root / "benchmarks" / "specs" / "workloads.json",
            dataset_catalog=dataset_catalog,
        )

    def ids(self) -> tuple[str, ...]:
        return tuple(entry.workload_id for entry in self.entries)

    def get(self, workload_id: str) -> BenchmarkWorkloadEntry | None:
        key = str(workload_id or "").strip()
        if not key:
            return None
        for entry in self.entries:
            if entry.workload_id == key:
                return entry
        return None

    def require(self, workload_id: str) -> BenchmarkWorkloadEntry:
        entry = self.get(workload_id)
        if entry is None:
            raise KeyError(f"workload not found: {workload_id}")
        return entry

    def plan_workload(self, workload_id: str) -> BenchmarkRunPlan:
        workload = self.require(workload_id)
        datasets = tuple(self.dataset_catalog.require(dataset_id) for dataset_id in workload.dataset_refs)
        warnings: list[str] = []
        if workload.runner_status != "available_now":
            warnings.append(
                f"workload {workload.workload_id} runner_status={workload.runner_status}; dry-run only for now."
            )
        if not workload.repro_commands:
            warnings.append(f"workload {workload.workload_id} has no repro_commands.")
        for dataset in datasets:
            if dataset.status == "logical_snapshot_pending_export":
                warnings.append(
                    f"dataset {dataset.dataset_id} is logical_snapshot_pending_export; frozen boundary exists but export is pending."
                )
        return BenchmarkRunPlan(workload=workload, datasets=datasets, warnings=tuple(warnings))

    def dry_run(self, workload_id: str) -> dict[str, Any]:
        plan = self.plan_workload(workload_id)
        return {
            "version": self.version,
            "status": self.status,
            "manifest_path": self.manifest_path,
            "workload_id": plan.workload.workload_id,
            "dataset_ids": [dataset.dataset_id for dataset in plan.datasets],
            "repro_commands": list(plan.workload.repro_commands),
            "warnings": list(plan.warnings),
        }

