"""Local run record writer for Engine V3 fixture batch runs."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4

from .batch import BatchResearchReport
from .reporting import write_batch_report_artifacts


_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


@dataclass(frozen=True, slots=True)
class LocalRunRecord:
    run_id: str
    run_type: str
    created_at_utc: str
    run_dir: str
    benchmark_id: str
    dataset_id: str
    request_id_prefix: str
    ranking_metric: str
    total_templates: int
    completed_count: int
    failed_count: int
    artifact_paths: Mapping[str, str]
    metadata: Mapping[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "run_type": self.run_type,
            "created_at_utc": self.created_at_utc,
            "run_dir": self.run_dir,
            "benchmark_id": self.benchmark_id,
            "dataset_id": self.dataset_id,
            "request_id_prefix": self.request_id_prefix,
            "ranking_metric": self.ranking_metric,
            "total_templates": self.total_templates,
            "completed_count": self.completed_count,
            "failed_count": self.failed_count,
            "artifact_paths": dict(self.artifact_paths),
            "metadata": dict(self.metadata),
        }


def generate_local_run_id(now: datetime | None = None) -> str:
    timestamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"local_{timestamp}_{uuid4().hex[:8]}"


def normalize_run_id(run_id: str | None = None) -> str:
    candidate = str(run_id or "").strip()
    if not candidate:
        candidate = generate_local_run_id()
    if not _RUN_ID_RE.fullmatch(candidate):
        raise ValueError("run_id must start with an ASCII letter or digit and contain only letters, digits, '.', '_' or '-'")
    return candidate


def write_fixture_batch_run_record(
    report: BatchResearchReport,
    output_root: Path | str,
    *,
    run_id: str | None = None,
    top_n: int = 3,
    metadata: Mapping[str, Any] | None = None,
) -> LocalRunRecord:
    resolved_run_id = normalize_run_id(run_id)
    run_dir = (Path(output_root).resolve() / resolved_run_id)
    run_dir.mkdir(parents=True, exist_ok=True)

    artifacts = write_batch_report_artifacts(report, run_dir, top_n=top_n)
    run_record_json = run_dir / "run_record.json"
    artifact_paths = {
        **artifacts.as_dict(),
        "run_record_json": str(run_record_json),
    }
    record = LocalRunRecord(
        run_id=resolved_run_id,
        run_type="fixture_batch",
        created_at_utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        run_dir=str(run_dir),
        benchmark_id=report.benchmark_id,
        dataset_id=report.dataset_id,
        request_id_prefix=report.request_id_prefix,
        ranking_metric="final_net_value_desc",
        total_templates=report.total_templates,
        completed_count=report.completed_count,
        failed_count=report.failed_count,
        artifact_paths=artifact_paths,
        metadata={**dict(metadata or {}), "top_n": int(top_n)},
    )
    run_record_json.write_text(
        json.dumps(record.as_dict(), ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    return record
