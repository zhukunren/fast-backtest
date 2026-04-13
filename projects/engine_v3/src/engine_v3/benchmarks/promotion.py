"""Promotion candidate export for Engine V3."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping


def _resolve_gate_path(path: Path | str) -> Path:
    candidate = Path(path).resolve()
    if candidate.is_dir():
        candidate = candidate / 'benchmark_gate.json'
    if not candidate.exists():
        raise FileNotFoundError(f'promotion input does not exist: {candidate}')
    if candidate.name.casefold() != 'benchmark_gate.json':
        raise ValueError(f'promotion export expects a gate directory or benchmark_gate.json: {candidate}')
    return candidate


def _load_gate_payload(path: Path | str) -> dict[str, Any]:
    resolved = _resolve_gate_path(path)
    payload = json.loads(resolved.read_text(encoding='utf-8'))
    payload['_gate_path'] = str(resolved)
    payload['_gate_dir'] = str(resolved.parent)
    return payload


@dataclass(frozen=True, slots=True)
class PromotionCandidateArtifactPaths:
    promotion_candidates_json: str
    summary_md: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class PromotionCandidateItem:
    rank: int
    batch_id: str
    workload_id: str
    top_strategy_id: str | None
    current_final_net_value: float | None
    baseline_final_net_value: float | None
    delta_vs_baseline: float | None
    warning_count: int
    failed_template_count: int

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class PromotionCandidatesReport:
    gate_path: str
    gate_dir: str
    output_dir: str
    selected_batch_ids: tuple[str, ...]
    total_passed_in_gate: int
    candidate_count: int
    applied_top_n: int | None
    items: tuple[PromotionCandidateItem, ...]
    artifact_paths: PromotionCandidateArtifactPaths

    def as_dict(self) -> dict[str, Any]:
        return {
            'gate_path': self.gate_path,
            'gate_dir': self.gate_dir,
            'output_dir': self.output_dir,
            'selected_batch_ids': list(self.selected_batch_ids),
            'total_passed_in_gate': self.total_passed_in_gate,
            'candidate_count': self.candidate_count,
            'applied_top_n': self.applied_top_n,
            'items': [item.as_dict() for item in self.items],
            'artifact_paths': self.artifact_paths.as_dict(),
        }


def _as_optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _promotion_sort_key(item: PromotionCandidateItem) -> tuple[int, str, str]:
    rank = item.rank if item.rank > 0 else 10**9
    return (rank, item.batch_id.casefold(), item.workload_id.casefold())


def _build_item(payload: Mapping[str, Any]) -> PromotionCandidateItem:
    return PromotionCandidateItem(
        rank=int(payload.get('rank') or 0),
        batch_id=str(payload.get('batch_id') or '').strip(),
        workload_id=str(payload.get('workload_id') or '').strip(),
        top_strategy_id=str(payload.get('top_strategy_id') or '').strip() or None,
        current_final_net_value=_as_optional_float(payload.get('current_final_net_value')),
        baseline_final_net_value=_as_optional_float(payload.get('baseline_final_net_value')),
        delta_vs_baseline=_as_optional_float(payload.get('delta_vs_baseline')),
        warning_count=int(payload.get('warning_count') or 0),
        failed_template_count=int(payload.get('failed_template_count') or 0),
    )


def _build_summary_markdown(report: PromotionCandidatesReport) -> str:
    lines = [
        '# Engine V3 Promotion Candidates',
        '',
        f'- gate_path: `{report.gate_path}`',
        f'- selected_batch_ids: {", ".join(report.selected_batch_ids) if report.selected_batch_ids else "-"}',
        f'- total_passed_in_gate: {report.total_passed_in_gate}',
        f'- candidate_count: {report.candidate_count}',
        f'- applied_top_n: {report.applied_top_n}',
        '',
        '## Candidates',
        '',
        '| Rank | Batch | Workload | Strategy | Final Net Value | Delta vs Baseline |',
        '| ---: | --- | --- | --- | ---: | ---: |',
    ]
    if report.items:
        for item in report.items:
            strategy = '-' if item.top_strategy_id is None else f'`{item.top_strategy_id}`'
            final_value = '-' if item.current_final_net_value is None else f'{item.current_final_net_value:.6f}'
            delta = '-' if item.delta_vs_baseline is None else f'{item.delta_vs_baseline:.6f}'
            lines.append(
                f'| {item.rank} | `{item.batch_id}` | `{item.workload_id}` | {strategy} | {final_value} | {delta} |'
            )
    else:
        lines.append('| - | - | - | - | - | - |')
    return '\n'.join(lines) + '\n'


def export_promotion_candidates(
    gate: Path | str,
    output_dir: Path | str,
    *,
    top_n: int | None = None,
) -> PromotionCandidatesReport:
    gate_payload = _load_gate_payload(gate)
    resolved_top_n = None if top_n is None else int(top_n)
    if resolved_top_n is not None and resolved_top_n <= 0:
        raise ValueError('top_n must be positive when provided')

    raw_items = gate_payload.get('items')
    if not isinstance(raw_items, list):
        raise ValueError('gate payload is missing items')

    passed_items = [
        _build_item(item)
        for item in raw_items
        if isinstance(item, Mapping) and str(item.get('verdict') or '').strip() == 'passed'
    ]
    if not passed_items:
        raise ValueError('gate payload has no passed items')

    ordered = sorted(passed_items, key=_promotion_sort_key)
    selected = ordered if resolved_top_n is None else ordered[:resolved_top_n]

    resolved_output_dir = Path(output_dir).resolve()
    resolved_output_dir.mkdir(parents=True, exist_ok=True)
    artifact_paths = PromotionCandidateArtifactPaths(
        promotion_candidates_json=str((resolved_output_dir / 'promotion_candidates.json').resolve()),
        summary_md=str((resolved_output_dir / 'summary.md').resolve()),
    )
    report = PromotionCandidatesReport(
        gate_path=str(gate_payload['_gate_path']),
        gate_dir=str(gate_payload['_gate_dir']),
        output_dir=str(resolved_output_dir),
        selected_batch_ids=tuple(str(item).strip() for item in list(gate_payload.get('selected_batch_ids') or []) if str(item).strip()),
        total_passed_in_gate=len(ordered),
        candidate_count=len(selected),
        applied_top_n=resolved_top_n,
        items=tuple(selected),
        artifact_paths=artifact_paths,
    )
    Path(artifact_paths.promotion_candidates_json).write_text(
        json.dumps(report.as_dict(), ensure_ascii=True, indent=2),
        encoding='utf-8',
    )
    Path(artifact_paths.summary_md).write_text(
        _build_summary_markdown(report),
        encoding='utf-8',
    )
    return report
