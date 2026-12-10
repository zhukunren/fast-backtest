"""Build and persist the completed run protocol artifact set."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from backtest.artifacts import ArtifactGenerationError, ArtifactSource, artifact_source_from_output_path
from backtest.artifacts.keys import ARTIFACT_MANIFEST, COMPILED_PLAN, EXPERIMENTS, RESEARCH_AUDIT, ROBUSTNESS_REPORT
from core.contracts.artifacts import ARTIFACT_MANIFEST_SCHEMA_VERSION, artifact_schema_fields

from .run_protocol.compiled_plan import _json_safe, build_compiled_plan
from .run_protocol.experiment_record import build_robustness_report, record_run_experiment
from .run_protocol.research_audit import build_research_audit
from .runtime import RuntimeContext

RUN_PROTOCOL_SCHEMA_VERSION = 2


_HASH_MAX_BYTES = 50 * 1024 * 1024
_ROWS_MAX_BYTES = 50 * 1024 * 1024
_REQUIRED_MANIFEST_ARTIFACTS = frozenset({"audit_research", "compiled_plan", "robustness", "run_metadata"})
_DYNAMIC_TARGET_WEIGHT_ARTIFACTS = frozenset(
    {"target_weight_program", "target_weight_targets", "target_weight_intents", "target_weight_positions"}
)


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(_json_safe(payload), ensure_ascii=True, indent=2, sort_keys=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))
    return path


def _hash_file(path: Path) -> str | None:
    try:
        if path.stat().st_size > _HASH_MAX_BYTES:
            return None
    except OSError:
        return None
    sha = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                sha.update(chunk)
    except OSError:
        return None
    return sha.hexdigest()


def _csv_rows(path: Path) -> int | None:
    try:
        if path.suffix.casefold() != ".csv" or path.stat().st_size > _ROWS_MAX_BYTES:
            return None
    except OSError:
        return None
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as handle:
            line_count = sum(1 for _ in handle)
    except OSError:
        return None
    return max(line_count - 1, 0)


def _file_entry(name: str, path: Path, *, required: bool = False) -> dict[str, Any]:
    entry: dict[str, Any] = {"name": str(name), "path": str(path), "exists": False, "required": bool(required)}
    try:
        stat = path.stat()
    except OSError:
        return entry
    entry.update(
        {
            "exists": True,
            "size_bytes": int(stat.st_size),
            "mtime": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            "sha256": _hash_file(path),
        }
    )
    rows = _csv_rows(path)
    if rows is not None:
        entry["rows"] = rows
    return entry


def _known_artifact_paths(ctx: RuntimeContext, paths: dict[str, Path]) -> dict[str, Path]:
    signal_dir = Path(ctx.cfg.paths.signal_data)
    output_root = Path(ctx.output_root)
    net_value_dir = Path(ctx.cfg.paths.net_value_unique_date)
    known = {
        "run_metadata": Path(ctx.run_meta_dir) / f"{ctx.run_id}.json",
        "backtest_summary": output_root / "backtest_summary.csv",
        "market_state": output_root / "market_state.json",
        "merged_signals": signal_dir / "merged_signals.csv",
        "merged_signals_candidates": signal_dir / "merged_signals_candidates.csv",
        "signal_input_report": signal_dir / "signal_input_report.csv",
        "signal_daily_summary": signal_dir / "signal_daily_summary.csv",
        "topn_trade_segments": signal_dir / "topn_trade_segments.csv",
        "topn_trade_segments_summary": signal_dir / "topn_trade_segments_summary.csv",
        "net_value": net_value_dir / "merged_net_value_with_sum.csv",
        "trade_segments_summary": net_value_dir / "trade_segments_summary.csv",
        "portfolio_orders": net_value_dir / "portfolio_orders.csv",
        "portfolio_fills": net_value_dir / "portfolio_fills.csv",
        "risk_control_summary": net_value_dir / "risk_control_summary.csv",
        "risk_control_events": net_value_dir / "risk_control_events.csv",
        "portfolio_daily_state": net_value_dir / "portfolio_daily_state.csv",
    }
    if getattr(ctx, "strategy_spec", None) is not None:
        known["strategy_spec"] = signal_dir / "strategy_spec.json"
    if ctx.execution is not None and ctx.execution.uses_strategy_weights:
        known.update(
            {
                "target_weight_program": signal_dir / "target_weight_program.json",
                "target_weight_targets": net_value_dir / "portfolio_targets.csv",
                "target_weight_intents": net_value_dir / "portfolio_intents.csv",
                "target_weight_positions": net_value_dir / "portfolio_positions.csv",
            }
        )
    known.update(paths)
    return known


def _required_artifacts(ctx: RuntimeContext) -> frozenset[str]:
    execution = ctx.execution
    if execution is None:
        raise ArtifactGenerationError("required artifact protocol needs resolved execution")
    return (
        _REQUIRED_MANIFEST_ARTIFACTS | _DYNAMIC_TARGET_WEIGHT_ARTIFACTS
        if execution.uses_strategy_weights
        else _REQUIRED_MANIFEST_ARTIFACTS
    )


def write_artifact_manifest(ctx: RuntimeContext, *, paths: dict[str, Path], require_complete: bool = False) -> Path:
    manifest_path = paths["artifact_manifest"]
    known = {name: path for name, path in _known_artifact_paths(ctx, paths).items() if name != "artifact_manifest"}
    required_artifacts = _required_artifacts(ctx)
    entries = [
        _file_entry(name, path, required=name in required_artifacts)
        for name, path in sorted(known.items(), key=lambda item: str(item[0]).casefold())
    ]
    missing_required = [
        entry["name"] for entry in entries if bool(entry.get("required")) and not bool(entry.get("exists"))
    ]
    missing_optional = [
        entry["name"] for entry in entries if not bool(entry.get("required")) and not bool(entry.get("exists"))
    ]
    payload = {
        **artifact_schema_fields("artifact_manifest", ARTIFACT_MANIFEST_SCHEMA_VERSION),
        "run_id": ctx.run_id,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "output_root": str(ctx.output_root),
        "required_artifacts": sorted(required_artifacts, key=str.casefold),
        "summary": {
            "total": len(entries),
            "existing": sum(1 for entry in entries if bool(entry.get("exists"))),
            "missing_required": missing_required,
            "missing_optional": missing_optional,
        },
        "artifacts": entries,
    }
    written = _write_json(manifest_path, payload)
    if require_complete and missing_required:
        raise ArtifactGenerationError(f"required execution artifacts are missing: {missing_required}")
    return written


def write_completed_run_protocol_artifacts(
    ctx: RuntimeContext, *, meta: dict[str, Any], result: object | None
) -> dict[str, ArtifactSource]:
    run_meta_dir = Path(ctx.run_meta_dir)
    output_paths = {
        "compiled_plan": run_meta_dir / f"{ctx.run_id}_compiled_plan.json",
        "audit_research": run_meta_dir / f"{ctx.run_id}_audit_research.json",
        "robustness": run_meta_dir / f"{ctx.run_id}_robustness.json",
        "artifact_manifest": run_meta_dir / f"{ctx.run_id}_artifact_manifest.json",
    }

    compiled_plan = build_compiled_plan(ctx, meta)
    audit_report = build_research_audit(ctx, meta, result)
    robustness_report = build_robustness_report(ctx, result)

    _write_json(output_paths["compiled_plan"], compiled_plan)
    _write_json(output_paths["audit_research"], audit_report)
    _write_json(output_paths["robustness"], robustness_report)

    experiment_result = record_run_experiment(
        ctx, result, audit_report, compiled_plan=compiled_plan, robustness_report=robustness_report
    )
    if isinstance(experiment_result, dict):
        experiments_jsonl = experiment_result.get("experiments_jsonl")
        best_candidates_json = experiment_result.get("best_candidates_json")
        if experiments_jsonl:
            output_paths["experiments_jsonl"] = Path(str(experiments_jsonl))
        if best_candidates_json:
            output_paths["best_candidates"] = Path(str(best_candidates_json))

    catalog_keys = {
        "compiled_plan": COMPILED_PLAN,
        "audit_research": RESEARCH_AUDIT,
        "robustness": ROBUSTNESS_REPORT,
        "artifact_manifest": ARTIFACT_MANIFEST,
        "experiments_jsonl": EXPERIMENTS,
        "best_candidates": EXPERIMENTS,
    }
    sources = {
        name: artifact_source_from_output_path(ctx.cfg, path, catalog_key=catalog_keys[name])
        for name, path in output_paths.items()
    }

    artifacts = meta.setdefault("artifacts", {})
    artifacts["compiled_plan_path"] = str(sources["compiled_plan"].path)
    artifacts["audit_research_path"] = str(sources["audit_research"].path)
    artifacts["robustness_path"] = str(sources["robustness"].path)
    artifacts["artifact_manifest_path"] = str(sources["artifact_manifest"].path)
    if "experiments_jsonl" in sources:
        artifacts["experiments_jsonl"] = str(sources["experiments_jsonl"].path)
    if "best_candidates" in sources:
        artifacts["best_candidates_json"] = str(sources["best_candidates"].path)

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
            "best_candidates_json": experiment_result.get("best_candidates_json", ""),
            "error": experiment_result.get("error", ""),
        }
    return sources


__all__ = [
    "RUN_PROTOCOL_SCHEMA_VERSION",
    "build_compiled_plan",
    "build_research_audit",
    "build_robustness_report",
    "write_artifact_manifest",
    "write_completed_run_protocol_artifacts",
]
