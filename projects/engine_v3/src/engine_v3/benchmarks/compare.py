"""Local benchmark batch compare for Engine V3."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class BenchmarkBatchCompareArtifactPaths:
    benchmark_compare_json: str
    summary_md: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BenchmarkBatchCompareItem:
    workload_id: str
    result: str
    base_dataset_id: str | None
    target_dataset_id: str | None
    base_top_strategy_id: str | None
    target_top_strategy_id: str | None
    base_final_net_value: float | None
    target_final_net_value: float | None
    delta_final_net_value: float | None
    base_warning_count: int
    target_warning_count: int
    warning_delta: int

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BenchmarkBatchCompareReport:
    base_batch_id: str
    target_batch_id: str
    base_batch_dir: str
    target_batch_dir: str
    compared_count: int
    changed_count: int
    unchanged_count: int
    added_workloads: tuple[str, ...]
    removed_workloads: tuple[str, ...]
    changed_workloads: tuple[str, ...]
    unchanged_workloads: tuple[str, ...]
    base_failure_workloads: tuple[str, ...]
    target_failure_workloads: tuple[str, ...]
    items: tuple[BenchmarkBatchCompareItem, ...]
    artifact_paths: BenchmarkBatchCompareArtifactPaths

    def as_dict(self) -> dict[str, Any]:
        return {
            "base_batch_id": self.base_batch_id,
            "target_batch_id": self.target_batch_id,
            "base_batch_dir": self.base_batch_dir,
            "target_batch_dir": self.target_batch_dir,
            "compared_count": self.compared_count,
            "changed_count": self.changed_count,
            "unchanged_count": self.unchanged_count,
            "added_workloads": list(self.added_workloads),
            "removed_workloads": list(self.removed_workloads),
            "changed_workloads": list(self.changed_workloads),
            "unchanged_workloads": list(self.unchanged_workloads),
            "base_failure_workloads": list(self.base_failure_workloads),
            "target_failure_workloads": list(self.target_failure_workloads),
            "items": [item.as_dict() for item in self.items],
            "artifact_paths": self.artifact_paths.as_dict(),
        }


def _resolve_batch_index_path(path: Path | str) -> Path:
    candidate = Path(path).resolve()
    if candidate.is_dir():
        candidate = candidate / 'batch_index.json'
    if not candidate.exists():
        raise FileNotFoundError(f'batch compare input does not exist: {candidate}')
    if candidate.name.casefold() != 'batch_index.json':
        raise ValueError(f'batch compare expects a batch directory or batch_index.json: {candidate}')
    return candidate


def _load_payload(path: Path | str) -> dict[str, Any]:
    resolved = _resolve_batch_index_path(path)
    payload = json.loads(resolved.read_text(encoding='utf-8'))
    payload['_batch_index_path'] = str(resolved)
    payload['_batch_dir'] = str(resolved.parent)
    return payload


def _items_by_workload(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    result: dict[str, Mapping[str, Any]] = {}
    raw_items = payload.get('items')
    if not isinstance(raw_items, list):
        return result
    for item in raw_items:
        if not isinstance(item, Mapping):
            continue
        workload_id = str(item.get('workload_id') or '').strip()
        if workload_id:
            result[workload_id] = item
    return result


def _failure_workloads(payload: Mapping[str, Any]) -> tuple[str, ...]:
    values: list[str] = []
    raw_failures = payload.get('failures')
    if not isinstance(raw_failures, list):
        return ()
    for item in raw_failures:
        if not isinstance(item, Mapping):
            continue
        workload_id = str(item.get('workload_id') or '').strip()
        if workload_id:
            values.append(workload_id)
    return tuple(values)


def _as_optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _build_item(workload_id: str, base_item: Mapping[str, Any], target_item: Mapping[str, Any]) -> BenchmarkBatchCompareItem:
    base_dataset_id = str(base_item.get('dataset_id') or '').strip() or None
    target_dataset_id = str(target_item.get('dataset_id') or '').strip() or None
    base_top_strategy_id = str(base_item.get('top_strategy_id') or '').strip() or None
    target_top_strategy_id = str(target_item.get('top_strategy_id') or '').strip() or None
    base_final_net_value = _as_optional_float(base_item.get('top_final_net_value'))
    target_final_net_value = _as_optional_float(target_item.get('top_final_net_value'))
    delta_final_net_value = None
    if base_final_net_value is not None and target_final_net_value is not None:
        delta_final_net_value = target_final_net_value - base_final_net_value
    base_warning_count = int(base_item.get('warning_count') or 0)
    target_warning_count = int(target_item.get('warning_count') or 0)
    changed = (
        base_dataset_id != target_dataset_id
        or base_top_strategy_id != target_top_strategy_id
        or base_final_net_value != target_final_net_value
        or base_warning_count != target_warning_count
        or int(base_item.get('completed_template_count') or 0) != int(target_item.get('completed_template_count') or 0)
        or int(base_item.get('failed_template_count') or 0) != int(target_item.get('failed_template_count') or 0)
    )
    return BenchmarkBatchCompareItem(
        workload_id=workload_id,
        result='changed' if changed else 'unchanged',
        base_dataset_id=base_dataset_id,
        target_dataset_id=target_dataset_id,
        base_top_strategy_id=base_top_strategy_id,
        target_top_strategy_id=target_top_strategy_id,
        base_final_net_value=base_final_net_value,
        target_final_net_value=target_final_net_value,
        delta_final_net_value=delta_final_net_value,
        base_warning_count=base_warning_count,
        target_warning_count=target_warning_count,
        warning_delta=target_warning_count - base_warning_count,
    )


def _build_summary_markdown(report: BenchmarkBatchCompareReport) -> str:
    lines = [
        '# Engine V3 Benchmark Batch Compare',
        '',
        f'- base_batch_id: `{report.base_batch_id}`',
        f'- target_batch_id: `{report.target_batch_id}`',
        f'- compared_count: {report.compared_count}',
        f'- changed_count: {report.changed_count}',
        f'- unchanged_count: {report.unchanged_count}',
        f'- added_workloads: {len(report.added_workloads)}',
        f'- removed_workloads: {len(report.removed_workloads)}',
        '',
        '## Compared Workloads',
        '',
        '| Workload | Result | Base Strategy | Target Strategy | Delta Net Value |',
        '| --- | --- | --- | --- | ---: |',
    ]
    if report.items:
        for item in report.items:
            base_strategy = '-' if item.base_top_strategy_id is None else f'`{item.base_top_strategy_id}`'
            target_strategy = '-' if item.target_top_strategy_id is None else f'`{item.target_top_strategy_id}`'
            delta_value = '-' if item.delta_final_net_value is None else f'{item.delta_final_net_value:.6f}'
            lines.append(
                f'| `{item.workload_id}` | {item.result} | {base_strategy} | {target_strategy} | {delta_value} |'
            )
    else:
        lines.append('| - | - | - | - | - |')

    if report.added_workloads:
        lines.extend(['', '## Added Workloads', ''])
        for workload_id in report.added_workloads:
            lines.append(f'- `{workload_id}`')
    if report.removed_workloads:
        lines.extend(['', '## Removed Workloads', ''])
        for workload_id in report.removed_workloads:
            lines.append(f'- `{workload_id}`')
    return "\n".join(lines) + "\n"


def compare_local_benchmark_batches(
    base_batch: Path | str,
    target_batch: Path | str,
    output_dir: Path | str,
) -> BenchmarkBatchCompareReport:
    base_payload = _load_payload(base_batch)
    target_payload = _load_payload(target_batch)

    base_items = _items_by_workload(base_payload)
    target_items = _items_by_workload(target_payload)
    base_ids = set(base_items)
    target_ids = set(target_items)

    common_ids = tuple(sorted(base_ids & target_ids, key=str.casefold))
    added_workloads = tuple(sorted(target_ids - base_ids, key=str.casefold))
    removed_workloads = tuple(sorted(base_ids - target_ids, key=str.casefold))

    items = tuple(_build_item(workload_id, base_items[workload_id], target_items[workload_id]) for workload_id in common_ids)
    changed_workloads = tuple(item.workload_id for item in items if item.result == 'changed')
    unchanged_workloads = tuple(item.workload_id for item in items if item.result == 'unchanged')

    resolved_output_dir = Path(output_dir).resolve()
    resolved_output_dir.mkdir(parents=True, exist_ok=True)
    artifact_paths = BenchmarkBatchCompareArtifactPaths(
        benchmark_compare_json=str((resolved_output_dir / 'benchmark_compare.json').resolve()),
        summary_md=str((resolved_output_dir / 'summary.md').resolve()),
    )
    report = BenchmarkBatchCompareReport(
        base_batch_id=str(base_payload.get('batch_id') or '').strip(),
        target_batch_id=str(target_payload.get('batch_id') or '').strip(),
        base_batch_dir=str(base_payload.get('_batch_dir') or '').strip(),
        target_batch_dir=str(target_payload.get('_batch_dir') or '').strip(),
        compared_count=len(items),
        changed_count=len(changed_workloads),
        unchanged_count=len(unchanged_workloads),
        added_workloads=added_workloads,
        removed_workloads=removed_workloads,
        changed_workloads=changed_workloads,
        unchanged_workloads=unchanged_workloads,
        base_failure_workloads=_failure_workloads(base_payload),
        target_failure_workloads=_failure_workloads(target_payload),
        items=items,
        artifact_paths=artifact_paths,
    )
    Path(artifact_paths.benchmark_compare_json).write_text(
        json.dumps(report.as_dict(), ensure_ascii=True, indent=2),
        encoding='utf-8',
    )
    Path(artifact_paths.summary_md).write_text(
        _build_summary_markdown(report),
        encoding='utf-8',
    )
    return report
