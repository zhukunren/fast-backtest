"""Local run-record writer for Engine V3 batch research."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .batch import BatchResearchReport
from .reporting import BatchArtifactPaths, write_batch_report_artifacts


def _slugify_token(value: str) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[^a-z0-9._-]+", "-", text)
    text = text.strip("-._")
    return text or "run"


def build_default_run_id(benchmark_id: str, *, now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    stamp = current.strftime("%Y%m%dT%H%M%SZ")
    return f"{_slugify_token(benchmark_id)}_{stamp}"


@dataclass(frozen=True, slots=True)
class BatchRunRecord:
    run_id: str
    benchmark_id: str
    dataset_id: str
    request_id_prefix: str
    ranking_metric: str
    total_templates: int
    completed_count: int
    failed_count: int
    top_n: int
    output_root: str
    run_dir: str
    generated_at_utc: str
    artifact_paths: Mapping[str, str]

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["artifact_paths"] = dict(self.artifact_paths)
        return payload


def write_batch_run_record(
    report: BatchResearchReport,
    output_root: Path | str,
    *,
    top_n: int = 3,
    run_id: str | None = None,
    now: datetime | None = None,
) -> BatchRunRecord:
    resolved_root = Path(output_root).resolve()
    resolved_root.mkdir(parents=True, exist_ok=True)
    current = now or datetime.now(timezone.utc)
    resolved_run_id = str(run_id or "").strip() or build_default_run_id(report.benchmark_id, now=current)
    run_dir = (resolved_root / resolved_run_id).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)

    artifact_paths: BatchArtifactPaths = write_batch_report_artifacts(report, run_dir, top_n=top_n)
    record = BatchRunRecord(
        run_id=resolved_run_id,
        benchmark_id=report.benchmark_id,
        dataset_id=report.dataset_id,
        request_id_prefix=report.request_id_prefix,
        ranking_metric="final_net_value_desc",
        total_templates=report.total_templates,
        completed_count=report.completed_count,
        failed_count=report.failed_count,
        top_n=int(top_n),
        output_root=str(resolved_root),
        run_dir=str(run_dir),
        generated_at_utc=current.strftime("%Y-%m-%dT%H:%M:%SZ"),
        artifact_paths=artifact_paths.as_dict(),
    )
    (run_dir / 'run_record.json').write_text(
        json.dumps(record.as_dict(), ensure_ascii=True, indent=2),
        encoding='utf-8',
    )
    return record
