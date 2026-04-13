"""Local benchmark execution entry for Engine V3."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from engine_v3.data import DatasetCatalogEntry, UnsupportedDatasetSourceError
from engine_v3.research import BatchRunRecord, BatchResearchReport, BatchTemplateInput, run_fixture_batch, write_batch_run_record

from .runner import BenchmarkRunPlan, BenchmarkRunnerSkeleton, BenchmarkWorkloadEntry


def _require_text(field_name: str, value: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{field_name} must be non-empty.")
    return text


def _copy_mapping(value: Mapping[str, Any] | None) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError("workload window must be a mapping.")
    return dict(value)


def _infer_project_root(manifest_path: str) -> Path:
    path = Path(manifest_path).resolve()
    if path.parent.name.casefold() == 'specs' and path.parent.parent.name.casefold() == 'benchmarks':
        return path.parent.parent.parent
    return path.parent


def _resolve_window(workload: BenchmarkWorkloadEntry) -> tuple[str, str]:
    window = _copy_mapping(workload.payload.get('window'))
    start_date = _require_text(f'workload {workload.workload_id} window.start_time', window.get('start_time', ''))
    end_date = _require_text(f'workload {workload.workload_id} window.end_time', window.get('end_time', ''))
    return start_date, end_date


def _resolve_dataset(plan: BenchmarkRunPlan, dataset_id: str | None) -> DatasetCatalogEntry:
    wanted = str(dataset_id or '').strip()
    if wanted:
        for entry in plan.datasets:
            if entry.dataset_id == wanted:
                return entry
        raise KeyError(f'dataset {wanted} is not referenced by workload {plan.workload.workload_id}')
    if len(plan.datasets) == 1:
        return plan.datasets[0]
    if not plan.datasets:
        raise ValueError(f'workload {plan.workload.workload_id} has no dataset_refs')
    raise ValueError(f'workload {plan.workload.workload_id} references multiple datasets; dataset_id is required')


@dataclass(frozen=True, slots=True)
class LocalBenchmarkExecution:
    workload_id: str
    workload_name: str
    dataset_id: str
    dataset_source_type: str
    start_date: str
    end_date: str
    warnings: tuple[str, ...]
    report: BatchResearchReport
    run_record: BatchRunRecord

    def as_dict(self, *, top_n: int = 3) -> dict[str, Any]:
        payload = self.report.as_dict(top_n=top_n)
        payload['workload_id'] = self.workload_id
        payload['workload_name'] = self.workload_name
        payload['dataset_id'] = self.dataset_id
        payload['dataset_source_type'] = self.dataset_source_type
        payload['window'] = {
            'start_date': self.start_date,
            'end_date': self.end_date,
        }
        payload['warnings'] = list(self.warnings)
        payload['artifact_paths'] = dict(self.run_record.artifact_paths)
        payload['run_record'] = self.run_record.as_dict()
        return payload


def execute_local_benchmark_workload(
    runner: BenchmarkRunnerSkeleton,
    workload_id: str,
    template_inputs: Sequence[BatchTemplateInput],
    output_root: Path | str,
    *,
    dataset_id: str | None = None,
    request_id_prefix: str | None = None,
    forward_return_field: str = 'next_ret_1',
    top_n: int = 3,
    run_id: str | None = None,
    project_root: Path | None = None,
) -> LocalBenchmarkExecution:
    if not template_inputs:
        raise ValueError('template_inputs must be non-empty')

    plan = runner.plan_workload(workload_id)
    if plan.workload.runner_status != 'available_now':
        raise ValueError(
            f'workload {plan.workload.workload_id} runner_status={plan.workload.runner_status} is not executable '
            'by the local benchmark entry'
        )

    dataset_entry = _resolve_dataset(plan, dataset_id)
    if dataset_entry.source_type not in {'csv_fixture', 'csv'}:
        raise UnsupportedDatasetSourceError(
            f'local benchmark execution currently supports only csv_fixture/csv datasets; '
            f'got dataset {dataset_entry.dataset_id} source_type={dataset_entry.source_type}'
        )

    start_date, end_date = _resolve_window(plan.workload)
    resolved_project_root = Path(project_root) if project_root is not None else _infer_project_root(runner.dataset_catalog.manifest_path)
    resolved_request_prefix = str(request_id_prefix or '').strip() or plan.workload.workload_id
    report = run_fixture_batch(
        template_inputs,
        dataset_catalog=runner.dataset_catalog,
        dataset_id=dataset_entry.dataset_id,
        start_date=start_date,
        end_date=end_date,
        benchmark_id=plan.workload.workload_id,
        forward_return_field=forward_return_field,
        request_id_prefix=resolved_request_prefix,
        project_root=resolved_project_root,
    )
    run_record = write_batch_run_record(
        report,
        output_root,
        top_n=top_n,
        run_id=run_id,
    )
    return LocalBenchmarkExecution(
        workload_id=plan.workload.workload_id,
        workload_name=plan.workload.name,
        dataset_id=dataset_entry.dataset_id,
        dataset_source_type=dataset_entry.source_type,
        start_date=start_date,
        end_date=end_date,
        warnings=tuple(plan.warnings),
        report=report,
        run_record=run_record,
    )
