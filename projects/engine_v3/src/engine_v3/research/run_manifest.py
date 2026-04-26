"""Manifest-backed fixture batch run helpers for Engine V3."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from engine_v3.data import DatasetCatalog, inspect_dataset_entry

from .batch import BatchResearchReport, BatchTemplateInput, run_fixture_batch
from .run_record import LocalRunRecord, write_fixture_batch_run_record


class InvalidFixtureBatchRunManifestError(ValueError):
    """Raised when a fixture batch run manifest cannot be used."""


def _require_text(field_name: str, value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise InvalidFixtureBatchRunManifestError(f"{field_name} must be non-empty.")
    return text


def _optional_text(value: Any) -> str:
    return str(value or "").strip()


def _resolve_path(raw_path: str, *, base_dir: Path) -> Path:
    path = Path(_require_text("path", raw_path))
    if path.is_absolute():
        return path.resolve()
    return (base_dir / path).resolve()


def _load_template_inputs_from_dir(path: Path) -> tuple[BatchTemplateInput, ...]:
    if not path.is_dir():
        raise InvalidFixtureBatchRunManifestError(f"template_dir does not exist: {path}")
    template_paths = sorted(path.glob("*.json"), key=lambda item: item.name.casefold())
    if not template_paths:
        raise InvalidFixtureBatchRunManifestError(f"template_dir has no json files: {path}")
    inputs: list[BatchTemplateInput] = []
    for template_path in template_paths:
        payload = json.loads(template_path.read_text(encoding="utf-8"))
        if not isinstance(payload, Mapping):
            raise InvalidFixtureBatchRunManifestError(f"template file must contain a JSON object: {template_path}")
        inputs.append(BatchTemplateInput(template_ref=template_path.name, payload=dict(payload)))
    return tuple(inputs)


@dataclass(frozen=True, slots=True)
class FixtureBatchRunManifest:
    version: str
    run_kind: str
    workload_id: str
    benchmark_id: str
    dataset_manifest_path: str
    dataset_project_root: str
    dataset_id: str
    template_dir: str
    request_id_prefix: str
    start_date: str
    end_date: str
    forward_return_field: str
    top_n: int
    output_root: str
    run_id: str
    manifest_path: str

    @classmethod
    def from_path(cls, path: Path | str) -> "FixtureBatchRunManifest":
        manifest_path = Path(path).resolve()
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(payload, Mapping):
            raise InvalidFixtureBatchRunManifestError("run manifest must contain a JSON object.")
        return cls.from_mapping(payload, manifest_path=manifest_path)

    @classmethod
    def from_mapping(
        cls,
        payload: Mapping[str, Any],
        *,
        manifest_path: Path | str | None = None,
    ) -> "FixtureBatchRunManifest":
        base_path = Path(manifest_path).resolve() if manifest_path is not None else Path.cwd() / "run_manifest.json"
        base_dir = base_path.parent
        run_kind = _require_text("run_kind", payload.get("run_kind"))
        if run_kind != "fixture_batch":
            raise InvalidFixtureBatchRunManifestError(f"unsupported run_kind: {run_kind}")

        dataset_manifest = _resolve_path(
            _require_text("dataset_manifest", payload.get("dataset_manifest")),
            base_dir=base_dir,
        )
        raw_dataset_project_root = _optional_text(payload.get("dataset_project_root"))
        dataset_project_root = (
            _resolve_path(raw_dataset_project_root, base_dir=base_dir)
            if raw_dataset_project_root
            else dataset_manifest.parent.resolve()
        )
        top_n = int(payload.get("top_n", 0) or 0)
        if top_n <= 0:
            raise InvalidFixtureBatchRunManifestError("top_n must be positive.")

        return cls(
            version=_require_text("version", payload.get("version")),
            run_kind=run_kind,
            workload_id=_require_text("workload_id", payload.get("workload_id")),
            benchmark_id=_require_text("benchmark_id", payload.get("benchmark_id")),
            dataset_manifest_path=str(dataset_manifest),
            dataset_project_root=str(dataset_project_root),
            dataset_id=_require_text("dataset_id", payload.get("dataset_id")),
            template_dir=str(_resolve_path(_require_text("template_dir", payload.get("template_dir")), base_dir=base_dir)),
            request_id_prefix=_require_text("request_id_prefix", payload.get("request_id_prefix")),
            start_date=_require_text("start_date", payload.get("start_date")),
            end_date=_require_text("end_date", payload.get("end_date")),
            forward_return_field=_require_text("forward_return_field", payload.get("forward_return_field")),
            top_n=top_n,
            output_root=str(_resolve_path(_require_text("output_root", payload.get("output_root")), base_dir=base_dir)),
            run_id=_optional_text(payload.get("run_id")),
            manifest_path=str(base_path),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "run_kind": self.run_kind,
            "workload_id": self.workload_id,
            "benchmark_id": self.benchmark_id,
            "dataset_manifest_path": self.dataset_manifest_path,
            "dataset_project_root": self.dataset_project_root,
            "dataset_id": self.dataset_id,
            "template_dir": self.template_dir,
            "request_id_prefix": self.request_id_prefix,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "forward_return_field": self.forward_return_field,
            "top_n": self.top_n,
            "output_root": self.output_root,
            "run_id": self.run_id,
            "manifest_path": self.manifest_path,
        }


@dataclass(frozen=True, slots=True)
class FixtureBatchRunPreflight:
    manifest: FixtureBatchRunManifest
    ready: bool
    blockers: tuple[str, ...]
    warnings: tuple[str, ...]
    dataset_inspection: Mapping[str, Any] | None
    template_count: int
    template_refs: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "ready": self.ready,
            "blockers": list(self.blockers),
            "warnings": list(self.warnings),
            "manifest": self.manifest.as_dict(),
            "dataset_inspection": None if self.dataset_inspection is None else dict(self.dataset_inspection),
            "template_count": self.template_count,
            "template_refs": list(self.template_refs),
        }


@dataclass(frozen=True, slots=True)
class FixtureBatchManifestRunResult:
    report: BatchResearchReport
    run_record: LocalRunRecord
    preflight: FixtureBatchRunPreflight

    def as_dict(self) -> dict[str, Any]:
        payload = self.report.as_dict(top_n=self.run_record.metadata.get("top_n"))
        payload["artifact_paths"] = dict(self.run_record.artifact_paths)
        payload["run_record"] = self.run_record.as_dict()
        payload["preflight"] = self.preflight.as_dict()
        return payload


def preflight_fixture_batch_run_manifest(manifest: FixtureBatchRunManifest) -> FixtureBatchRunPreflight:
    blockers: list[str] = []
    warnings: list[str] = []
    dataset_inspection: Mapping[str, Any] | None = None
    template_refs: tuple[str, ...] = ()

    dataset_manifest_path = Path(manifest.dataset_manifest_path)
    if not dataset_manifest_path.exists():
        blockers.append(f"dataset_manifest does not exist: {dataset_manifest_path}")
    else:
        try:
            catalog = DatasetCatalog.from_manifest_path(dataset_manifest_path)
            entry = catalog.require(manifest.dataset_id)
            inspection = inspect_dataset_entry(entry, project_root=Path(manifest.dataset_project_root))
            dataset_inspection = inspection.as_dict()
            if not inspection.ready:
                blockers.append(f"dataset {manifest.dataset_id} is not ready.")
            if entry.source_type not in {"csv", "csv_fixture", "csv_panel_snapshot"}:
                blockers.append(
                    f"dataset {manifest.dataset_id} source_type={entry.source_type} is not supported by fixture batch."
                )
        except Exception as exc:
            blockers.append(f"dataset inspection failed: {type(exc).__name__}: {exc}")

    template_dir = Path(manifest.template_dir)
    if not template_dir.is_dir():
        blockers.append(f"template_dir does not exist: {template_dir}")
    else:
        template_paths = sorted(template_dir.glob("*.json"), key=lambda item: item.name.casefold())
        template_refs = tuple(item.name for item in template_paths)
        if not template_refs:
            blockers.append(f"template_dir has no json files: {template_dir}")

    output_root = Path(manifest.output_root)
    if not output_root.exists():
        warnings.append(f"output_root will be created: {output_root}")

    return FixtureBatchRunPreflight(
        manifest=manifest,
        ready=not blockers,
        blockers=tuple(blockers),
        warnings=tuple(warnings),
        dataset_inspection=dataset_inspection,
        template_count=len(template_refs),
        template_refs=template_refs,
    )


def execute_fixture_batch_run_manifest(
    manifest: FixtureBatchRunManifest,
    *,
    output_root: Path | str | None = None,
    run_id: str | None = None,
) -> FixtureBatchManifestRunResult:
    preflight = preflight_fixture_batch_run_manifest(manifest)
    if not preflight.ready:
        raise InvalidFixtureBatchRunManifestError("preflight blockers: " + "; ".join(preflight.blockers))

    catalog = DatasetCatalog.from_manifest_path(manifest.dataset_manifest_path)
    template_inputs = _load_template_inputs_from_dir(Path(manifest.template_dir))
    report = run_fixture_batch(
        template_inputs,
        dataset_catalog=catalog,
        dataset_id=manifest.dataset_id,
        start_date=manifest.start_date,
        end_date=manifest.end_date,
        benchmark_id=manifest.benchmark_id,
        forward_return_field=manifest.forward_return_field,
        request_id_prefix=manifest.request_id_prefix,
        project_root=Path(manifest.dataset_project_root),
    )
    run_record = write_fixture_batch_run_record(
        report,
        Path(output_root).resolve() if output_root is not None else manifest.output_root,
        run_id=_optional_text(run_id) or manifest.run_id or None,
        top_n=manifest.top_n,
        metadata={
            "workload_id": manifest.workload_id,
            "run_manifest_path": manifest.manifest_path,
            "dataset_manifest_path": manifest.dataset_manifest_path,
            "dataset_project_root": manifest.dataset_project_root,
            "template_dir": manifest.template_dir,
            "start_date": manifest.start_date,
            "end_date": manifest.end_date,
            "forward_return_field": manifest.forward_return_field,
        },
    )
    return FixtureBatchManifestRunResult(report=report, run_record=run_record, preflight=preflight)
