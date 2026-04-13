"""Benchmark workload selector for Engine V3."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .runner import BenchmarkRunnerSkeleton, BenchmarkWorkloadEntry


@dataclass(frozen=True, slots=True)
class BenchmarkWorkloadSelectionCriteria:
    runner_status: str | None = None
    workload_status: str | None = None
    dataset_ref: str | None = None
    max_priority: int | None = None
    limit: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BenchmarkWorkloadSelectionItem:
    workload_id: str
    name: str
    priority: int
    status: str
    runner_status: str
    dataset_refs: tuple[str, ...]

    @classmethod
    def from_entry(cls, entry: BenchmarkWorkloadEntry) -> 'BenchmarkWorkloadSelectionItem':
        return cls(
            workload_id=entry.workload_id,
            name=entry.name,
            priority=int(entry.priority),
            status=entry.status,
            runner_status=entry.runner_status,
            dataset_refs=tuple(entry.dataset_refs),
        )

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['dataset_refs'] = list(self.dataset_refs)
        return payload


@dataclass(frozen=True, slots=True)
class BenchmarkWorkloadSelectionResult:
    criteria: BenchmarkWorkloadSelectionCriteria
    selected_workload_ids: tuple[str, ...]
    items: tuple[BenchmarkWorkloadSelectionItem, ...]

    @property
    def selected_count(self) -> int:
        return len(self.selected_workload_ids)

    def as_dict(self) -> dict[str, Any]:
        return {
            'criteria': self.criteria.as_dict(),
            'selected_count': self.selected_count,
            'selected_workload_ids': list(self.selected_workload_ids),
            'items': [item.as_dict() for item in self.items],
        }


def _normalize_text(value: str | None) -> str | None:
    text = str(value or '').strip()
    return text or None


def _ordered_entries(runner: BenchmarkRunnerSkeleton) -> tuple[BenchmarkWorkloadEntry, ...]:
    return tuple(sorted(runner.entries, key=lambda item: (int(item.priority), str(item.workload_id).casefold())))


def select_benchmark_workloads(
    runner: BenchmarkRunnerSkeleton,
    *,
    runner_status: str | None = None,
    workload_status: str | None = None,
    dataset_ref: str | None = None,
    max_priority: int | None = None,
    limit: int | None = None,
) -> BenchmarkWorkloadSelectionResult:
    normalized_runner_status = _normalize_text(runner_status)
    normalized_workload_status = _normalize_text(workload_status)
    normalized_dataset_ref = _normalize_text(dataset_ref)
    resolved_max_priority = None if max_priority is None else int(max_priority)
    resolved_limit = None if limit is None else int(limit)
    if resolved_max_priority is not None and resolved_max_priority <= 0:
        raise ValueError('max_priority must be positive when provided')
    if resolved_limit is not None and resolved_limit <= 0:
        raise ValueError('limit must be positive when provided')

    selected: list[BenchmarkWorkloadEntry] = []
    for entry in _ordered_entries(runner):
        if normalized_runner_status is not None and entry.runner_status != normalized_runner_status:
            continue
        if normalized_workload_status is not None and entry.status != normalized_workload_status:
            continue
        if normalized_dataset_ref is not None and normalized_dataset_ref not in entry.dataset_refs:
            continue
        if resolved_max_priority is not None and int(entry.priority) > resolved_max_priority:
            continue
        selected.append(entry)
        if resolved_limit is not None and len(selected) >= resolved_limit:
            break

    items = tuple(BenchmarkWorkloadSelectionItem.from_entry(entry) for entry in selected)
    return BenchmarkWorkloadSelectionResult(
        criteria=BenchmarkWorkloadSelectionCriteria(
            runner_status=normalized_runner_status,
            workload_status=normalized_workload_status,
            dataset_ref=normalized_dataset_ref,
            max_priority=resolved_max_priority,
            limit=resolved_limit,
        ),
        selected_workload_ids=tuple(item.workload_id for item in items),
        items=items,
    )
