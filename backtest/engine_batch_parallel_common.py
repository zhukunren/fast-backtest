"""Shared resource accounting for bounded panel worker waves.

Owns worker planning, memory estimates, and reservation commits. Partition
execution is separate and consumes the same planning contract.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

_LARGE_PANEL_ROW_THRESHOLD = 100_000
_MAX_PARTITIONS = 32
_PARALLEL_MEMORY_GUARD_ROWS = 1_000_000
_PARALLEL_PARENT_MEMORY_RESERVE = 1 * 1024**3
_PARALLEL_WORKER_MEMORY_RESERVE = 2 * 1024**3


@dataclass(frozen=True, slots=True)
class ParallelExecutionPlan:
    """One deterministic worker decision for a panel execution wave."""

    requested_workers: int
    actual_workers: int
    cpu_tokens: int
    scratch_bytes: int
    additional_cpu_tokens: int = 0
    additional_memory_bytes: int = 0
    reason: str | None = None


def _panel_frame_memory_bytes(frame: pd.DataFrame) -> int:
    total = int(frame.index.memory_usage(deep=True))
    for _column_name, column in frame.items():
        if column.dtype == np.dtype(object):
            values = column.to_numpy(copy=False)
            if not values.flags.writeable:
                column = pd.Series(values.copy(), dtype=values.dtype, copy=False)
        total += int(column.memory_usage(index=False, deep=True))
    return total


def _memory_safe_kernel_threads(
    panel_row_count: int,
    requested_threads: int,
    *,
    panel_frame: pd.DataFrame | None = None,
    stock_count: int | None = None,
    max_partitions: int | None = None,
    scratch_bytes_per_row: int = 0,
) -> tuple[int, str | None]:
    """Limit in-process workers when panel scratch buffers may exhaust RAM."""
    requested = max(1, int(requested_threads))
    if requested <= 1:
        return requested, None
    try:
        import psutil

        available = int(psutil.virtual_memory().available)
    except Exception:
        return 1, "无法读取可用内存，已关闭 panel 并行分区"

    if panel_frame is None:
        if int(panel_row_count) < _PARALLEL_MEMORY_GUARD_ROWS:
            return requested, None
        parent_reserve = _PARALLEL_PARENT_MEMORY_RESERVE
        worker_reserve = _PARALLEL_WORKER_MEMORY_RESERVE // 4
        safe = min(requested, (available - parent_reserve) // worker_reserve)
    else:
        try:
            panel_bytes = max(0, _panel_frame_memory_bytes(panel_frame))
        except Exception:
            return 1, "无法估算 panel 内存，已关闭 panel 并行分区"
        parent_reserve = (_PARALLEL_PARENT_MEMORY_RESERVE // 2) + panel_bytes
        units = max(1, int(stock_count or requested))
        configured_max = max(2, int(max_partitions or requested))
        safe = 1
        for candidate in range(requested, 1, -1):
            partition_count = max(1, min(candidate, units, configured_max))
            partition_bytes = (panel_bytes + partition_count - 1) // partition_count
            scratch_bytes = max(0, int(scratch_bytes_per_row)) * max(
                1,
                (int(panel_row_count) + partition_count - 1) // partition_count,
            )
            worker_reserve = max(256 * 1024**2, partition_bytes * 2 + scratch_bytes)
            required = parent_reserve + candidate * worker_reserve
            if available >= required:
                safe = candidate
                break

    if safe < 2:
        return 1, (
            "可用内存不足以安全启动 panel worker "
            f"(available_mb={available // 1024**2}, "
            f"required_parent_mb={parent_reserve // 1024**2})"
        )
    if safe < requested:
        return int(safe), (
            f"按可用内存将 panel worker 从 {requested} 限制为 {safe} "
            f"(available_mb={available // 1024**2}, "
            f"reserved_parent_mb={parent_reserve // 1024**2})"
        )
    return requested, None


def _parallel_worker_scratch_bytes(
    *,
    panel_bytes: int,
    row_count: int,
    partition_count: int,
    scratch_bytes_per_row: int,
) -> int:
    partition_rows = max(
        1,
        (int(row_count) + int(partition_count) - 1) // int(partition_count),
    )
    partition_bytes = max(
        0,
        (int(panel_bytes) + int(partition_count) - 1) // int(partition_count),
    )
    declared_scratch = max(0, int(scratch_bytes_per_row)) * partition_rows
    return max(256 * 1024**2, partition_bytes * 2 + declared_scratch)


def _runtime_resource_handles(runtime_resources: Any):
    if runtime_resources is None:
        return None, None
    host = getattr(runtime_resources, "host", None)
    budget = getattr(host, "resource_budget", None)
    reservation = getattr(runtime_resources, "reservation", None)
    if budget is None or reservation is None:
        return None, None
    return budget, reservation


def _resolve_parallel_capacity(
    *,
    panel_row_count: int,
    units: int,
    requested: int,
    panel_frame: Any,
    max_partitions: int,
    scratch_bytes_per_row: int,
    runtime_resources: Any,
) -> tuple[int, str | None, int, int | None, int | None, int, int]:
    panel_bytes = 0
    if panel_frame is not None:
        try:
            panel_bytes = _panel_frame_memory_bytes(panel_frame)
        except Exception:
            panel_bytes = 0
    budget, reservation = _runtime_resource_handles(runtime_resources)
    if budget is not None or int(panel_row_count) < _PARALLEL_MEMORY_GUARD_ROWS:
        memory_safe, memory_reason = requested, None
    else:
        memory_safe, memory_reason = _memory_safe_kernel_threads(
            panel_row_count,
            requested,
            panel_frame=panel_frame,
            stock_count=units,
            max_partitions=max_partitions,
            scratch_bytes_per_row=scratch_bytes_per_row,
        )
    candidate_limit = min(requested, max(1, int(memory_safe)), units)
    resource_request = (
        getattr(getattr(runtime_resources, "request", None), "resource_request", None)
        if runtime_resources is not None
        else None
    )
    request_scratch = int(getattr(resource_request, "scratch_bytes", 0))
    budget_snapshot = budget.snapshot() if budget is not None else None
    available_cpu = None
    available_memory = None
    current_cpu = int(getattr(reservation, "cpu_tokens", 0)) if reservation is not None else 0
    if budget_snapshot is not None:
        available_cpu = max(
            0,
            int(budget_snapshot.capacity_cpu_tokens)
            - int(budget_snapshot.active_cpu_tokens)
            + current_cpu,
        )
        if budget_snapshot.capacity_memory_bytes is not None:
            available_memory = max(
                0,
                int(budget_snapshot.capacity_memory_bytes)
                - int(budget_snapshot.used_memory_bytes)
                + int(getattr(reservation, "memory_bytes", 0)),
            )
    return (
        candidate_limit,
        memory_reason,
        panel_bytes,
        available_cpu,
        available_memory,
        request_scratch,
        current_cpu,
    )


def _choose_parallel_candidate(
    *,
    candidate_limit: int,
    units: int,
    max_partitions: int,
    panel_bytes: int,
    panel_row_count: int,
    scratch_bytes_per_row: int,
    inner: int,
    current_cpu: int,
    request_scratch: int,
    available_cpu: int | None,
    available_memory: int | None,
) -> tuple[tuple[int, int, int, int] | None, int]:
    for candidate in range(candidate_limit, 1, -1):
        partition_count = max(1, min(candidate, units, int(max_partitions)))
        worker_scratch = _parallel_worker_scratch_bytes(
            panel_bytes=panel_bytes,
            row_count=panel_row_count,
            partition_count=partition_count,
            scratch_bytes_per_row=scratch_bytes_per_row,
        )
        scratch_bytes = int(candidate) * int(worker_scratch)
        cpu_tokens = int(candidate) * inner
        additional_cpu = max(0, cpu_tokens - current_cpu)
        additional_memory = max(0, scratch_bytes - request_scratch)
        if available_cpu is not None and cpu_tokens > available_cpu:
            continue
        if available_memory is not None and additional_memory > available_memory:
            continue
        return (candidate, cpu_tokens, scratch_bytes, additional_cpu), additional_memory
    return None, 0


def _parallel_plan_failure_reason(
    *,
    memory_reason: str | None,
    available_cpu: int | None,
    available_memory: int | None,
    inner: int,
    candidate_limit: int,
) -> str:
    reason_parts = []
    if memory_reason:
        reason_parts.append(memory_reason)
    if available_cpu is not None:
        reason_parts.append(
            f"host CPU budget allows {available_cpu} token(s), requested {inner * max(2, candidate_limit)}"
        )
    if available_memory is not None:
        reason_parts.append(f"host scratch budget has {available_memory // 1024**2} MiB available")
    return "; ".join(reason_parts) or "panel resource budget kept the wave serial"


def _parallel_plan_reason(
    *,
    memory_reason: str | None,
    actual: int,
    requested: int,
    inner: int,
    available_cpu: int | None,
    available_memory: int | None,
    chosen_memory: int,
    scratch_bytes: int,
) -> str | None:
    reasons = []
    if memory_reason:
        reasons.append(memory_reason)
    if actual < requested:
        reasons.append(f"worker request limited to {actual}")
    if available_cpu is not None and actual * inner < requested * inner:
        reasons.append(f"host CPU budget limited workers to {actual}")
    if available_memory is not None and chosen_memory > 0:
        reasons.append(f"reserved scratch={scratch_bytes} bytes")
    return "; ".join(reasons) or None


def _resolve_parallel_execution_plan(
    requested_workers: int,
    *,
    panel_row_count: int,
    units: int,
    panel_frame: pd.DataFrame | None,
    max_partitions: int,
    scratch_bytes_per_row: int = 0,
    threshold: int = _LARGE_PANEL_ROW_THRESHOLD,
    runtime_resources=None,
    inner_threads: int = 1,
    auto_mode: bool = False,
    observed_seconds: float | None = None,
) -> ParallelExecutionPlan:
    """Plan a bounded worker wave without changing the host reservation.

    The execution entrypoint resolves worker configuration once. Callers reserve
    CPU and scratch only after confirming a stage uses the wave.
    """
    requested = max(1, min(requested_workers, max(1, int(max_partitions))))
    units = max(1, int(units))
    threshold = max(0, int(threshold))
    inner = max(1, int(inner_threads))
    if requested <= 1:
        return ParallelExecutionPlan(requested, 1, inner, 0, reason="requested workers <= 1")
    if int(panel_row_count) < threshold:
        return ParallelExecutionPlan(
            requested,
            1,
            inner,
            0,
            reason=f"panel rows {panel_row_count} below threshold {threshold}",
        )
    if units <= 1:
        return ParallelExecutionPlan(requested, 1, inner, 0, reason="panel has one execution unit")
    if auto_mode and observed_seconds is not None and float(observed_seconds) < 0.05:
        return ParallelExecutionPlan(
            requested,
            1,
            inner,
            0,
            reason="auto scheduler kept a low-cost wave serial",
        )
    return resolve_parallel_execution_plan(
        requested,
        panel_row_count=panel_row_count,
        units=units,
        panel_frame=panel_frame,
        max_partitions=max_partitions,
        scratch_bytes_per_row=scratch_bytes_per_row,
        runtime_resources=runtime_resources,
        inner=inner,
    )


def _reserve_parallel_execution_plan(plan: ParallelExecutionPlan, runtime_resources) -> None:
    if runtime_resources is None or plan.actual_workers <= 1:
        return
    reservation = getattr(runtime_resources, "reservation", None)
    if reservation is None:
        return
    reservation.expand(
        memory_bytes=plan.additional_memory_bytes,
        cpu_tokens=plan.additional_cpu_tokens,
    )


def resolve_parallel_execution_plan(
    requested: int,
    *,
    panel_row_count: int,
    units: int,
    panel_frame: Any,
    max_partitions: int,
    scratch_bytes_per_row: int,
    runtime_resources: Any,
    inner: int,
) -> ParallelExecutionPlan:
    (
        candidate_limit,
        memory_reason,
        panel_bytes,
        available_cpu,
        available_memory,
        request_scratch,
        current_cpu,
    ) = _resolve_parallel_capacity(
        panel_row_count=panel_row_count,
        units=units,
        requested=requested,
        panel_frame=panel_frame,
        max_partitions=max_partitions,
        scratch_bytes_per_row=scratch_bytes_per_row,
        runtime_resources=runtime_resources,
    )
    chosen, chosen_memory = _choose_parallel_candidate(
        candidate_limit=candidate_limit,
        units=units,
        max_partitions=max_partitions,
        panel_bytes=panel_bytes,
        panel_row_count=panel_row_count,
        scratch_bytes_per_row=scratch_bytes_per_row,
        inner=inner,
        current_cpu=current_cpu,
        request_scratch=request_scratch,
        available_cpu=available_cpu,
        available_memory=available_memory,
    )
    if chosen is None:
        return ParallelExecutionPlan(
            requested,
            1,
            inner,
            0,
            reason=_parallel_plan_failure_reason(
                memory_reason=memory_reason,
                available_cpu=available_cpu,
                available_memory=available_memory,
                inner=inner,
                candidate_limit=candidate_limit,
            ),
        )
    actual, cpu_tokens, scratch_bytes, additional_cpu = chosen
    return ParallelExecutionPlan(
        requested,
        actual,
        cpu_tokens,
        scratch_bytes,
        additional_cpu_tokens=additional_cpu,
        additional_memory_bytes=chosen_memory,
        reason=_parallel_plan_reason(
            memory_reason=memory_reason,
            actual=actual,
            requested=requested,
            inner=inner,
            available_cpu=available_cpu,
            available_memory=available_memory,
            chosen_memory=chosen_memory,
            scratch_bytes=scratch_bytes,
        ),
    )


__all__ = [
    "ParallelExecutionPlan",
    "resolve_parallel_execution_plan",
    "_memory_safe_kernel_threads",
    "_panel_frame_memory_bytes",
    "_parallel_worker_scratch_bytes",
    "_runtime_resource_handles",
    "_resolve_parallel_execution_plan",
    "_reserve_parallel_execution_plan",
]
