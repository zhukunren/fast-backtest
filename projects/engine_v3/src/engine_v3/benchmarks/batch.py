"""Local benchmark batch orchestration for Engine V3."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from engine_v3.research import BatchTemplateInput

from .execution import LocalBenchmarkExecution, execute_local_benchmark_workload
from .runner import BenchmarkRunnerSkeleton


def _slugify_token(value: str) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[^a-z0-9._-]+", "-", text)
    text = text.strip("-._")
    return text or "batch"


def _normalize_workload_ids(workload_ids: Sequence[str]) -> tuple[str, ...]:
    normalized: list[str] = []
    seen: set[str] = set()
    for index, raw in enumerate(workload_ids, start=1):
        text = str(raw or "").strip()
        if not text:
            raise ValueError(f"workload_ids[{index}] must be non-empty")
        if text in seen:
            raise ValueError(f"duplicate workload id: {text}")
        normalized.append(text)
        seen.add(text)
    if not normalized:
        raise ValueError("workload_ids must be non-empty")
    return tuple(normalized)


def build_default_batch_id(*, now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    return f"benchmark_batch_{current.strftime('%Y%m%dT%H%M%SZ')}"


def _build_request_prefix(base_prefix: str | None, workload_id: str, *, index: int) -> str:
    prefix = str(base_prefix or "").strip()
    if not prefix:
        return workload_id
    return f"{prefix}_{index:02d}_{_slugify_token(workload_id)}"


@dataclass(frozen=True, slots=True)
class LocalBenchmarkBatchArtifactPaths:
    batch_index_json: str
    summary_md: str
    runs_root: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class LocalBenchmarkBatchItem:
    workload_id: str
    workload_name: str
    dataset_id: str
    status: str
    run_id: str
    run_dir: str
    top_strategy_id: str | None
    top_final_net_value: float | None
    completed_template_count: int
    failed_template_count: int
    warning_count: int
    warnings: tuple[str, ...]
    artifact_paths: Mapping[str, str]

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["warnings"] = list(self.warnings)
        payload["artifact_paths"] = dict(self.artifact_paths)
        return payload


@dataclass(frozen=True, slots=True)
class LocalBenchmarkBatchFailure:
    workload_id: str
    error_type: str
    error_message: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class LocalBenchmarkBatchReport:
    batch_id: str
    output_root: str
    batch_dir: str
    generated_at_utc: str
    requested_workload_ids: tuple[str, ...]
    completed_count: int
    failed_count: int
    items: tuple[LocalBenchmarkBatchItem, ...]
    failures: tuple[LocalBenchmarkBatchFailure, ...]
    artifact_paths: LocalBenchmarkBatchArtifactPaths

    def as_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "output_root": self.output_root,
            "batch_dir": self.batch_dir,
            "generated_at_utc": self.generated_at_utc,
            "requested_workload_ids": list(self.requested_workload_ids),
            "completed_count": self.completed_count,
            "failed_count": self.failed_count,
            "items": [item.as_dict() for item in self.items],
            "failures": [failure.as_dict() for failure in self.failures],
            "artifact_paths": self.artifact_paths.as_dict(),
        }


def _summarize_execution(execution: LocalBenchmarkExecution) -> LocalBenchmarkBatchItem:
    top_item = execution.report.ranked_results[0] if execution.report.ranked_results else None
    return LocalBenchmarkBatchItem(
        workload_id=execution.workload_id,
        workload_name=execution.workload_name,
        dataset_id=execution.dataset_id,
        status="completed",
        run_id=execution.run_record.run_id,
        run_dir=execution.run_record.run_dir,
        top_strategy_id=None if top_item is None else top_item.strategy_id,
        top_final_net_value=None if top_item is None else float(top_item.final_net_value),
        completed_template_count=execution.report.completed_count,
        failed_template_count=execution.report.failed_count,
        warning_count=len(execution.warnings),
        warnings=tuple(execution.warnings),
        artifact_paths=dict(execution.run_record.artifact_paths),
    )


def _build_summary_markdown(report: LocalBenchmarkBatchReport) -> str:
    lines = [
        "# Engine V3 Local Benchmark Batch Summary",
        "",
        f"- batch_id: `{report.batch_id}`",
        f"- completed_count: {report.completed_count}",
        f"- failed_count: {report.failed_count}",
        f"- generated_at_utc: `{report.generated_at_utc}`",
        "",
        "## Workloads",
        "",
        "| Workload | Status | Dataset | Top Strategy | Final Net Value | Warnings |",
        "| --- | --- | --- | --- | ---: | ---: |",
    ]
    if report.items:
        for item in report.items:
            top_strategy = "-" if item.top_strategy_id is None else f"`{item.top_strategy_id}`"
            top_value = "-" if item.top_final_net_value is None else f"{item.top_final_net_value:.6f}"
            lines.append(
                f"| `{item.workload_id}` | {item.status} | `{item.dataset_id}` | {top_strategy} | {top_value} | {item.warning_count} |"
            )
    else:
        lines.append("| - | - | - | - | - | - |")

    if report.failures:
        lines.extend(
            [
                "",
                "## Failures",
                "",
                "| Workload | Error Type | Error Message |",
                "| --- | --- | --- |",
            ]
        )
        for failure in report.failures:
            message = str(failure.error_message).replace("\n", " ").strip()
            lines.append(f"| `{failure.workload_id}` | `{failure.error_type}` | {message} |")
    return "\n".join(lines) + "\n"


def execute_local_benchmark_batch(
    runner: BenchmarkRunnerSkeleton,
    workload_ids: Sequence[str],
    template_inputs: Sequence[BatchTemplateInput],
    output_root: Path | str,
    *,
    dataset_id: str | None = None,
    request_id_prefix: str | None = None,
    forward_return_field: str = "next_ret_1",
    top_n: int = 3,
    batch_id: str | None = None,
    project_root: Path | None = None,
    now: datetime | None = None,
) -> LocalBenchmarkBatchReport:
    normalized_ids = _normalize_workload_ids(workload_ids)
    if not template_inputs:
        raise ValueError("template_inputs must be non-empty")

    current = now or datetime.now(timezone.utc)
    resolved_output_root = Path(output_root).resolve()
    resolved_output_root.mkdir(parents=True, exist_ok=True)
    resolved_batch_id = str(batch_id or "").strip() or build_default_batch_id(now=current)
    batch_dir = (resolved_output_root / resolved_batch_id).resolve()
    batch_dir.mkdir(parents=True, exist_ok=True)
    runs_root = (batch_dir / "runs").resolve()
    runs_root.mkdir(parents=True, exist_ok=True)

    items: list[LocalBenchmarkBatchItem] = []
    failures: list[LocalBenchmarkBatchFailure] = []

    for index, workload_id in enumerate(normalized_ids, start=1):
        try:
            execution = execute_local_benchmark_workload(
                runner,
                workload_id,
                template_inputs,
                runs_root,
                dataset_id=dataset_id,
                request_id_prefix=_build_request_prefix(request_id_prefix, workload_id, index=index),
                forward_return_field=forward_return_field,
                top_n=top_n,
                run_id=workload_id,
                project_root=project_root,
            )
            items.append(_summarize_execution(execution))
        except Exception as exc:
            failures.append(
                LocalBenchmarkBatchFailure(
                    workload_id=workload_id,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                )
            )

    artifact_paths = LocalBenchmarkBatchArtifactPaths(
        batch_index_json=str((batch_dir / "batch_index.json").resolve()),
        summary_md=str((batch_dir / "summary.md").resolve()),
        runs_root=str(runs_root),
    )
    report = LocalBenchmarkBatchReport(
        batch_id=resolved_batch_id,
        output_root=str(resolved_output_root),
        batch_dir=str(batch_dir),
        generated_at_utc=current.strftime("%Y-%m-%dT%H:%M:%SZ"),
        requested_workload_ids=normalized_ids,
        completed_count=len(items),
        failed_count=len(failures),
        items=tuple(items),
        failures=tuple(failures),
        artifact_paths=artifact_paths,
    )
    Path(artifact_paths.batch_index_json).write_text(
        json.dumps(report.as_dict(), ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    Path(artifact_paths.summary_md).write_text(
        _build_summary_markdown(report),
        encoding="utf-8",
    )
    return report
