"""Validation payload export for Engine V3."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping

VALIDATION_PAYLOAD_SCHEMA_VERSION = "engine_v3.validation_payload.v1"


def _as_optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_optional_text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _resolve_candidates_path(path: Path | str) -> Path:
    candidate = Path(path).resolve()
    if candidate.is_dir():
        candidate = candidate / "promotion_candidates.json"
    if not candidate.exists():
        raise FileNotFoundError(f"validation payload input does not exist: {candidate}")
    if candidate.name.casefold() != "promotion_candidates.json":
        raise ValueError(f"validation payload expects a candidates directory or promotion_candidates.json: {candidate}")
    return candidate


def _resolve_gate_path(path: Path | str) -> Path:
    candidate = Path(path).resolve()
    if candidate.is_dir():
        candidate = candidate / "benchmark_gate.json"
    if not candidate.exists():
        raise FileNotFoundError(f"validation payload gate does not exist: {candidate}")
    if candidate.name.casefold() != "benchmark_gate.json":
        raise ValueError(f"validation payload expects benchmark_gate.json: {candidate}")
    return candidate


def _resolve_leaderboard_path(path: Path | str) -> Path:
    candidate = Path(path).resolve()
    if candidate.is_dir():
        candidate = candidate / "benchmark_leaderboard.json"
    if not candidate.exists():
        raise FileNotFoundError(f"validation payload leaderboard does not exist: {candidate}")
    if candidate.name.casefold() != "benchmark_leaderboard.json":
        raise ValueError(f"validation payload expects benchmark_leaderboard.json: {candidate}")
    return candidate


def _load_candidates_payload(path: Path | str) -> dict[str, Any]:
    resolved = _resolve_candidates_path(path)
    payload = json.loads(resolved.read_text(encoding="utf-8"))
    payload["_candidates_path"] = str(resolved)
    payload["_promotion_dir"] = str(resolved.parent)
    return payload


def _load_gate_payload(path: Path | str) -> dict[str, Any]:
    resolved = _resolve_gate_path(path)
    payload = json.loads(resolved.read_text(encoding="utf-8"))
    payload["_gate_path"] = str(resolved)
    payload["_gate_dir"] = str(resolved.parent)
    return payload


def _load_leaderboard_payload(path: Path | str) -> dict[str, Any]:
    resolved = _resolve_leaderboard_path(path)
    payload = json.loads(resolved.read_text(encoding="utf-8"))
    payload["_leaderboard_path"] = str(resolved)
    payload["_leaderboard_dir"] = str(resolved.parent)
    return payload


def _leaderboard_items(payload: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    raw_items = payload.get("leaderboard")
    if not isinstance(raw_items, list):
        return ()
    items: list[Mapping[str, Any]] = []
    for item in raw_items:
        if isinstance(item, Mapping):
            items.append(item)
    return tuple(items)


def _leaderboard_item_map(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    values: dict[tuple[str, str], Mapping[str, Any]] = {}
    for item in _leaderboard_items(payload):
        batch_id = str(item.get("batch_id") or "").strip()
        workload_id = str(item.get("workload_id") or "").strip()
        if not batch_id or not workload_id:
            continue
        key = (batch_id, workload_id)
        if key in values:
            raise ValueError(f"duplicate leaderboard item for batch/workload: {batch_id} / {workload_id}")
        values[key] = item
    return values


@dataclass(frozen=True, slots=True)
class ValidationArtifactPaths:
    validation_payload_json: str
    summary_md: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ValidationRunArtifactPaths:
    run_record_json: str
    batch_report_json: str
    top_results_json: str
    summary_md: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ValidationTopResultSummary:
    template_ref: str
    request_id: str
    strategy_id: str
    template_id: str
    final_net_value: float
    max_drawdown: float
    selected_row_count: int
    num_days: int
    elapsed_sec: float
    status: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ValidationPayloadItem:
    rank: int
    batch_id: str
    workload_id: str
    dataset_id: str | None
    batch_dir: str | None
    run_id: str | None
    run_dir: str
    top_strategy_id: str | None
    current_final_net_value: float | None
    baseline_final_net_value: float | None
    delta_vs_baseline: float | None
    warning_count: int
    failed_template_count: int
    run_artifact_paths: ValidationRunArtifactPaths
    top_result_summary: ValidationTopResultSummary

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["run_artifact_paths"] = self.run_artifact_paths.as_dict()
        payload["top_result_summary"] = self.top_result_summary.as_dict()
        return payload


@dataclass(frozen=True, slots=True)
class ValidationPayloadReport:
    schema_version: str
    bridge: str
    status: str
    candidates_path: str
    promotion_dir: str
    gate_path: str
    gate_dir: str
    leaderboard_path: str
    leaderboard_dir: str
    output_dir: str
    selected_batch_ids: tuple[str, ...]
    candidate_count: int
    items: tuple[ValidationPayloadItem, ...]
    artifact_paths: ValidationArtifactPaths
    notes: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "bridge": self.bridge,
            "status": self.status,
            "candidates_path": self.candidates_path,
            "promotion_dir": self.promotion_dir,
            "gate_path": self.gate_path,
            "gate_dir": self.gate_dir,
            "leaderboard_path": self.leaderboard_path,
            "leaderboard_dir": self.leaderboard_dir,
            "output_dir": self.output_dir,
            "selected_batch_ids": list(self.selected_batch_ids),
            "candidate_count": self.candidate_count,
            "items": [item.as_dict() for item in self.items],
            "artifact_paths": self.artifact_paths.as_dict(),
            "notes": list(self.notes),
        }


def _build_run_artifact_paths(run_dir: str) -> ValidationRunArtifactPaths:
    resolved_run_dir = Path(run_dir).resolve()
    if not resolved_run_dir.exists():
        raise FileNotFoundError(f"validation payload run_dir does not exist: {resolved_run_dir}")

    paths = ValidationRunArtifactPaths(
        run_record_json=str((resolved_run_dir / "run_record.json").resolve()),
        batch_report_json=str((resolved_run_dir / "batch_report.json").resolve()),
        top_results_json=str((resolved_run_dir / "top_results.json").resolve()),
        summary_md=str((resolved_run_dir / "summary.md").resolve()),
    )
    for artifact_path in (
        paths.run_record_json,
        paths.batch_report_json,
        paths.top_results_json,
        paths.summary_md,
    ):
        if not Path(artifact_path).exists():
            raise FileNotFoundError(f"validation payload missing run artifact: {artifact_path}")
    return paths


def _load_top_result_summary(
    top_results_json: str,
    *,
    top_strategy_id: str | None,
    batch_id: str,
    workload_id: str,
) -> ValidationTopResultSummary:
    payload = json.loads(Path(top_results_json).read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not payload:
        raise ValueError(f"validation payload top_results is empty: {top_results_json}")

    selected_item: Mapping[str, Any] | None = None
    for item in payload:
        if not isinstance(item, Mapping):
            continue
        strategy_id = str(item.get("strategy_id") or "").strip()
        if top_strategy_id is not None and strategy_id == top_strategy_id:
            selected_item = item
            break
    if selected_item is None:
        first_item = payload[0]
        if not isinstance(first_item, Mapping):
            raise ValueError(f"validation payload top_results has invalid first item: {top_results_json}")
        selected_item = first_item
        selected_strategy_id = str(selected_item.get("strategy_id") or "").strip()
        if top_strategy_id is not None and selected_strategy_id != top_strategy_id:
            raise ValueError(
                "validation payload top result does not match promoted strategy: "
                f"{batch_id} / {workload_id} / {top_strategy_id}"
            )

    return ValidationTopResultSummary(
        template_ref=str(selected_item.get("template_ref") or "").strip(),
        request_id=str(selected_item.get("request_id") or "").strip(),
        strategy_id=str(selected_item.get("strategy_id") or "").strip(),
        template_id=str(selected_item.get("template_id") or "").strip(),
        final_net_value=float(selected_item.get("final_net_value") or 0.0),
        max_drawdown=float(selected_item.get("max_drawdown") or 0.0),
        selected_row_count=int(selected_item.get("selected_row_count") or 0),
        num_days=int(selected_item.get("num_days") or 0),
        elapsed_sec=float(selected_item.get("elapsed_sec") or 0.0),
        status=str(selected_item.get("status") or "").strip(),
    )


def _build_item(
    candidate_item: Mapping[str, Any],
    leaderboard_item: Mapping[str, Any],
) -> ValidationPayloadItem:
    batch_id = str(candidate_item.get("batch_id") or "").strip()
    workload_id = str(candidate_item.get("workload_id") or "").strip()
    run_dir = _as_optional_text(leaderboard_item.get("run_dir"))
    if run_dir is None:
        raise ValueError(f"validation payload candidate is missing run_dir: {batch_id} / {workload_id}")

    run_artifact_paths = _build_run_artifact_paths(run_dir)
    top_strategy_id = _as_optional_text(candidate_item.get("top_strategy_id"))
    top_result_summary = _load_top_result_summary(
        run_artifact_paths.top_results_json,
        top_strategy_id=top_strategy_id,
        batch_id=batch_id,
        workload_id=workload_id,
    )

    return ValidationPayloadItem(
        rank=int(candidate_item.get("rank") or 0),
        batch_id=batch_id,
        workload_id=workload_id,
        dataset_id=_as_optional_text(leaderboard_item.get("dataset_id")),
        batch_dir=_as_optional_text(leaderboard_item.get("batch_dir")),
        run_id=_as_optional_text(leaderboard_item.get("run_id")),
        run_dir=run_dir,
        top_strategy_id=top_strategy_id,
        current_final_net_value=_as_optional_float(candidate_item.get("current_final_net_value")),
        baseline_final_net_value=_as_optional_float(candidate_item.get("baseline_final_net_value")),
        delta_vs_baseline=_as_optional_float(candidate_item.get("delta_vs_baseline")),
        warning_count=int(candidate_item.get("warning_count") or 0),
        failed_template_count=int(candidate_item.get("failed_template_count") or 0),
        run_artifact_paths=run_artifact_paths,
        top_result_summary=top_result_summary,
    )


def _build_summary_markdown(report: ValidationPayloadReport) -> str:
    lines = [
        "# Engine V3 Validation Payload",
        "",
        f"- schema_version: `{report.schema_version}`",
        f"- bridge: `{report.bridge}`",
        f"- status: {report.status}",
        f"- candidates_path: `{report.candidates_path}`",
        f"- gate_path: `{report.gate_path}`",
        f"- leaderboard_path: `{report.leaderboard_path}`",
        f"- selected_batch_ids: {', '.join(report.selected_batch_ids) if report.selected_batch_ids else '-'}",
        f"- candidate_count: {report.candidate_count}",
        "",
        "## Candidate Items",
        "",
        "| Rank | Batch | Workload | Strategy | Template | Run ID | Final Net Value | Delta |",
        "| ---: | --- | --- | --- | --- | --- | ---: | ---: |",
    ]
    if report.items:
        for item in report.items:
            current_value = "-" if item.current_final_net_value is None else f"{item.current_final_net_value:.6f}"
            delta_value = "-" if item.delta_vs_baseline is None else f"{item.delta_vs_baseline:.6f}"
            lines.append(
                f"| {item.rank} | `{item.batch_id}` | `{item.workload_id}` | "
                f"`{item.top_result_summary.strategy_id}` | `{item.top_result_summary.template_id}` | "
                f"`{item.run_id or '-'}` | {current_value} | {delta_value} |"
            )
    else:
        lines.append("| - | - | - | - | - | - | - | - |")
    return "\n".join(lines) + "\n"


def export_validation_payload(
    candidates: Path | str,
    output_dir: Path | str,
) -> ValidationPayloadReport:
    candidates_payload = _load_candidates_payload(candidates)
    gate_path = _as_optional_text(candidates_payload.get("gate_path"))
    if gate_path is None:
        raise ValueError("promotion candidates payload is missing gate_path")
    gate_payload = _load_gate_payload(gate_path)

    leaderboard_path = _as_optional_text(gate_payload.get("leaderboard_path"))
    if leaderboard_path is None:
        raise ValueError("benchmark gate payload is missing leaderboard_path")
    leaderboard_payload = _load_leaderboard_payload(leaderboard_path)
    leaderboard_map = _leaderboard_item_map(leaderboard_payload)

    raw_items = candidates_payload.get("items")
    if not isinstance(raw_items, list):
        raise ValueError("promotion candidates payload is missing items")
    if not raw_items:
        raise ValueError("promotion candidates payload has no items")

    items: list[ValidationPayloadItem] = []
    for raw_item in raw_items:
        if not isinstance(raw_item, Mapping):
            continue
        batch_id = str(raw_item.get("batch_id") or "").strip()
        workload_id = str(raw_item.get("workload_id") or "").strip()
        key = (batch_id, workload_id)
        leaderboard_item = leaderboard_map.get(key)
        if leaderboard_item is None:
            raise ValueError(f"validation payload cannot match leaderboard item: {batch_id} / {workload_id}")
        items.append(_build_item(raw_item, leaderboard_item))
    if not items:
        raise ValueError("promotion candidates payload has no valid items")

    resolved_output_dir = Path(output_dir).resolve()
    resolved_output_dir.mkdir(parents=True, exist_ok=True)
    artifact_paths = ValidationArtifactPaths(
        validation_payload_json=str((resolved_output_dir / "validation_payload.json").resolve()),
        summary_md=str((resolved_output_dir / "summary.md").resolve()),
    )
    report = ValidationPayloadReport(
        schema_version=VALIDATION_PAYLOAD_SCHEMA_VERSION,
        bridge="engine_v3_promotion_to_validation_placeholder",
        status="not_executed",
        candidates_path=str(candidates_payload["_candidates_path"]),
        promotion_dir=str(candidates_payload["_promotion_dir"]),
        gate_path=str(gate_payload["_gate_path"]),
        gate_dir=str(gate_payload["_gate_dir"]),
        leaderboard_path=str(leaderboard_payload["_leaderboard_path"]),
        leaderboard_dir=str(leaderboard_payload["_leaderboard_dir"]),
        output_dir=str(resolved_output_dir),
        selected_batch_ids=tuple(
            str(item).strip() for item in list(candidates_payload.get("selected_batch_ids") or []) if str(item).strip()
        ),
        candidate_count=len(items),
        items=tuple(items),
        artifact_paths=artifact_paths,
        notes=(
            "This payload is a placeholder planning artifact; it does not execute Engine V2.",
            "Use it as a thin handoff artifact between promotion candidates and a future validation adapter.",
        ),
    )
    Path(artifact_paths.validation_payload_json).write_text(
        json.dumps(report.as_dict(), ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    Path(artifact_paths.summary_md).write_text(
        _build_summary_markdown(report),
        encoding="utf-8",
    )
    return report
