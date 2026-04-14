"""Artifact/report writer for Engine V3 batch research."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .batch import BatchResearchReport


@dataclass(frozen=True, slots=True)
class BatchArtifactPaths:
    batch_report_json: str
    top_results_json: str
    summary_md: str

    def as_dict(self) -> dict[str, str]:
        return {
            "batch_report_json": self.batch_report_json,
            "top_results_json": self.top_results_json,
            "summary_md": self.summary_md,
        }


def _build_summary_markdown(report: BatchResearchReport, *, top_n: int) -> str:
    top_results = report.as_dict(top_n=top_n)["top_results"]
    lines = [
        "# Engine V3 Fixture Batch Summary",
        "",
        f"- benchmark_id: `{report.benchmark_id}`",
        f"- dataset_id: `{report.dataset_id}`",
        f"- total_templates: {report.total_templates}",
        f"- completed_count: {report.completed_count}",
        f"- failed_count: {report.failed_count}",
        "",
        "## Top Results",
        "",
        "| Rank | Strategy | Final Net Value | Max Drawdown | Selected Rows |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    if top_results:
        for item in top_results:
            lines.append(
                f"| {item['rank']} | `{item['strategy_id']}` | {item['final_net_value']:.6f} | "
                f"{item['max_drawdown']:.6f} | {item['selected_row_count']} |"
            )
    else:
        lines.append("| - | - | - | - | - |")

    if report.failures:
        lines.extend(
            [
                "",
                "## Failures",
                "",
                "| Template Ref | Error Type | Error Message |",
                "| --- | --- | --- |",
            ]
        )
        for failure in report.failures:
            message = str(failure.error_message).replace("\n", " ").strip()
            lines.append(f"| `{failure.template_ref}` | `{failure.error_type}` | {message} |")
    return "\n".join(lines) + "\n"


def write_batch_report_artifacts(
    report: BatchResearchReport,
    output_dir: Path | str,
    *,
    top_n: int = 3,
) -> BatchArtifactPaths:
    target_dir = Path(output_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    batch_report_json = target_dir / "batch_report.json"
    top_results_json = target_dir / "top_results.json"
    summary_md = target_dir / "summary.md"

    batch_report_json.write_text(
        json.dumps(report.as_dict(), ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    top_results_json.write_text(
        json.dumps(report.as_dict(top_n=top_n)["top_results"], ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    summary_md.write_text(
        _build_summary_markdown(report, top_n=top_n),
        encoding="utf-8",
    )
    return BatchArtifactPaths(
        batch_report_json=str(batch_report_json),
        top_results_json=str(top_results_json),
        summary_md=str(summary_md),
    )
