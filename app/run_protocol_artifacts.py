"""Build and persist the completed run protocol artifact set."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .run_protocol.artifact_manifest import _write_json, write_artifact_manifest
from .run_protocol.compiled_plan import build_compiled_plan
from .run_protocol.experiment_record import (
    build_robustness_report,
    record_run_experiment,
)
from .run_protocol.research_audit import build_research_audit
from .runtime import RuntimeContext


RUN_PROTOCOL_SCHEMA_VERSION = 2


def write_completed_run_protocol_artifacts(
    ctx: RuntimeContext,
    *,
    meta: dict[str, Any],
    result: object | None,
) -> dict[str, Path]:
    run_meta_dir = Path(ctx.run_meta_dir)
    paths = {
        "compiled_plan": run_meta_dir / f"{ctx.run_id}_compiled_plan.json",
        "audit_research": run_meta_dir / f"{ctx.run_id}_audit_research.json",
        "robustness": run_meta_dir / f"{ctx.run_id}_robustness.json",
        "artifact_manifest": run_meta_dir / f"{ctx.run_id}_artifact_manifest.json",
    }

    compiled_plan = build_compiled_plan(ctx, meta)
    audit_report = build_research_audit(ctx, meta, result)
    robustness_report = build_robustness_report(ctx, result)

    _write_json(paths["compiled_plan"], compiled_plan)
    _write_json(paths["audit_research"], audit_report)
    _write_json(paths["robustness"], robustness_report)

    experiment_result = record_run_experiment(
        ctx,
        result,
        audit_report,
        compiled_plan=compiled_plan,
        robustness_report=robustness_report,
    )
    if isinstance(experiment_result, dict):
        experiments_jsonl = experiment_result.get("experiments_jsonl")
        best_candidates_json = experiment_result.get("best_candidates_json")
        if experiments_jsonl:
            paths["experiments_jsonl"] = Path(str(experiments_jsonl))
        if best_candidates_json:
            paths["best_candidates"] = Path(str(best_candidates_json))

    artifacts = meta.setdefault("artifacts", {})
    artifacts["compiled_plan_path"] = str(paths["compiled_plan"])
    artifacts["audit_research_path"] = str(paths["audit_research"])
    artifacts["robustness_path"] = str(paths["robustness"])
    artifacts["artifact_manifest_path"] = str(paths["artifact_manifest"])
    if "experiments_jsonl" in paths:
        artifacts["experiments_jsonl"] = str(paths["experiments_jsonl"])
    if "best_candidates" in paths:
        artifacts["best_candidates_json"] = str(paths["best_candidates"])

    meta["audit"] = {
        "status": audit_report.get("status"),
        "issue_count": audit_report.get("issue_count"),
        "warning_count": audit_report.get("warning_count"),
        "error_count": audit_report.get("error_count"),
        "sections": {
            str(item.get("name")): {
                "status": item.get("status"),
                "issue_count": item.get("issue_count"),
                "warning_count": item.get("warning_count"),
                "error_count": item.get("error_count"),
            }
            for item in audit_report.get("section_summary", [])
            if isinstance(item, dict) and str(item.get("name") or "").strip()
        },
    }
    meta["robustness"] = {
        "status": robustness_report.get("status"),
        "multi_start_enabled": robustness_report.get("multi_start_enabled"),
        "robust_score": (
            robustness_report.get("multi_start", {}).get("robust_score")
            if isinstance(robustness_report.get("multi_start"), dict)
            else None
        ),
    }
    if isinstance(experiment_result, dict):
        meta["experiment_registry"] = {
            "ok": bool(experiment_result.get("ok")),
            "experiments_jsonl": experiment_result.get("experiments_jsonl", ""),
            "best_candidates_json": experiment_result.get(
                "best_candidates_json",
                "",
            ),
            "error": experiment_result.get("error", ""),
        }
    return paths


__all__ = [
    "RUN_PROTOCOL_SCHEMA_VERSION",
    "build_compiled_plan",
    "build_research_audit",
    "build_robustness_report",
    "write_artifact_manifest",
    "write_completed_run_protocol_artifacts",
]
