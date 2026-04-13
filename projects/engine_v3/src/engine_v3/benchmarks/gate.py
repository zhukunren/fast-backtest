"""Local benchmark baseline gate for Engine V3."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping


def _as_optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _resolve_leaderboard_path(path: Path | str) -> Path:
    candidate = Path(path).resolve()
    if candidate.is_dir():
        candidate = candidate / 'benchmark_leaderboard.json'
    if not candidate.exists():
        raise FileNotFoundError(f'benchmark gate input does not exist: {candidate}')
    if candidate.name.casefold() != 'benchmark_leaderboard.json':
        raise ValueError(f'benchmark gate expects a leaderboard directory or benchmark_leaderboard.json: {candidate}')
    return candidate


def _load_leaderboard_payload(path: Path | str) -> dict[str, Any]:
    resolved = _resolve_leaderboard_path(path)
    payload = json.loads(resolved.read_text(encoding='utf-8'))
    payload['_leaderboard_path'] = str(resolved)
    payload['_leaderboard_dir'] = str(resolved.parent)
    return payload


def _load_baseline_payload(path: Path | str | None) -> dict[str, Any] | None:
    if path is None:
        return None
    candidate = Path(path).resolve()
    if not candidate.exists():
        raise FileNotFoundError(f'baseline report does not exist: {candidate}')
    payload = json.loads(candidate.read_text(encoding='utf-8'))
    payload['_baseline_report_path'] = str(candidate)
    return payload


def _baseline_result_map(payload: Mapping[str, Any] | None) -> dict[str, float | None]:
    if payload is None:
        return {}
    values: dict[str, float | None] = {}
    workloads = payload.get('workloads')
    if not isinstance(workloads, list):
        return values
    for item in workloads:
        if not isinstance(item, Mapping):
            continue
        workload_id = str(item.get('workload_id') or '').strip()
        if not workload_id:
            continue
        result = item.get('result')
        if not isinstance(result, Mapping):
            values[workload_id] = None
            continue
        values[workload_id] = _as_optional_float(result.get('final_net_value'))
    return values


@dataclass(frozen=True, slots=True)
class BenchmarkGateRules:
    min_final_net_value: float | None = None
    max_warning_count: int | None = None
    max_failed_template_count: int | None = None
    min_delta_vs_baseline: float | None = None
    baseline_report: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BenchmarkGateArtifactPaths:
    benchmark_gate_json: str
    summary_md: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BenchmarkGateItem:
    rank: int
    batch_id: str
    workload_id: str
    verdict: str
    reasons: tuple[str, ...]
    top_strategy_id: str | None
    current_final_net_value: float | None
    baseline_final_net_value: float | None
    delta_vs_baseline: float | None
    warning_count: int
    failed_template_count: int

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['reasons'] = list(self.reasons)
        return payload


@dataclass(frozen=True, slots=True)
class BenchmarkGateReport:
    leaderboard_path: str
    leaderboard_dir: str
    output_dir: str
    rules: BenchmarkGateRules
    total_count: int
    passed_count: int
    failed_count: int
    no_baseline_match_count: int
    baseline_matched_count: int
    items: tuple[BenchmarkGateItem, ...]
    artifact_paths: BenchmarkGateArtifactPaths

    def as_dict(self) -> dict[str, Any]:
        return {
            'leaderboard_path': self.leaderboard_path,
            'leaderboard_dir': self.leaderboard_dir,
            'output_dir': self.output_dir,
            'rules': self.rules.as_dict(),
            'total_count': self.total_count,
            'passed_count': self.passed_count,
            'failed_count': self.failed_count,
            'no_baseline_match_count': self.no_baseline_match_count,
            'baseline_matched_count': self.baseline_matched_count,
            'items': [item.as_dict() for item in self.items],
            'artifact_paths': self.artifact_paths.as_dict(),
        }


def _gate_item(
    item: Mapping[str, Any],
    *,
    rules: BenchmarkGateRules,
    baseline_values: Mapping[str, float | None],
    baseline_enabled: bool,
) -> BenchmarkGateItem:
    workload_id = str(item.get('workload_id') or '').strip()
    batch_id = str(item.get('batch_id') or '').strip()
    current_final_net_value = _as_optional_float(item.get('top_final_net_value'))
    baseline_final_net_value = baseline_values.get(workload_id)
    delta_vs_baseline = None
    reasons: list[str] = []
    verdict = 'passed'

    if rules.min_final_net_value is not None:
        if current_final_net_value is None or current_final_net_value < rules.min_final_net_value:
            reasons.append(f'final_net_value < {rules.min_final_net_value:.6f}')

    warning_count = int(item.get('warning_count') or 0)
    if rules.max_warning_count is not None and warning_count > rules.max_warning_count:
        reasons.append(f'warning_count > {rules.max_warning_count}')

    failed_template_count = int(item.get('failed_template_count') or 0)
    if rules.max_failed_template_count is not None and failed_template_count > rules.max_failed_template_count:
        reasons.append(f'failed_template_count > {rules.max_failed_template_count}')

    if baseline_enabled:
        if workload_id not in baseline_values:
            verdict = 'no_baseline_match'
            reasons.append('baseline match missing')
        else:
            if current_final_net_value is not None and baseline_final_net_value is not None:
                delta_vs_baseline = current_final_net_value - baseline_final_net_value
            if rules.min_delta_vs_baseline is not None:
                if delta_vs_baseline is None or delta_vs_baseline < rules.min_delta_vs_baseline:
                    reasons.append(f'delta_vs_baseline < {rules.min_delta_vs_baseline:.6f}')

    if verdict != 'no_baseline_match':
        verdict = 'passed' if not reasons else 'failed'

    return BenchmarkGateItem(
        rank=int(item.get('rank') or 0),
        batch_id=batch_id,
        workload_id=workload_id,
        verdict=verdict,
        reasons=tuple(reasons),
        top_strategy_id=str(item.get('top_strategy_id') or '').strip() or None,
        current_final_net_value=current_final_net_value,
        baseline_final_net_value=baseline_final_net_value,
        delta_vs_baseline=delta_vs_baseline,
        warning_count=warning_count,
        failed_template_count=failed_template_count,
    )


def _build_summary_markdown(report: BenchmarkGateReport) -> str:
    lines = [
        '# Engine V3 Local Benchmark Gate',
        '',
        f'- leaderboard_path: `{report.leaderboard_path}`',
        f'- total_count: {report.total_count}',
        f'- passed_count: {report.passed_count}',
        f'- failed_count: {report.failed_count}',
        f'- no_baseline_match_count: {report.no_baseline_match_count}',
        f'- baseline_matched_count: {report.baseline_matched_count}',
        '',
        '## Rules',
        '',
        f'- min_final_net_value: {report.rules.min_final_net_value}',
        f'- max_warning_count: {report.rules.max_warning_count}',
        f'- max_failed_template_count: {report.rules.max_failed_template_count}',
        f'- min_delta_vs_baseline: {report.rules.min_delta_vs_baseline}',
        f'- baseline_report: `{report.rules.baseline_report}`' if report.rules.baseline_report else '- baseline_report: -',
        '',
        '## Gate Items',
        '',
        '| Rank | Batch | Workload | Verdict | Final Net Value | Baseline | Delta | Reasons |',
        '| ---: | --- | --- | --- | ---: | ---: | ---: | --- |',
    ]
    if report.items:
        for item in report.items:
            current_value = '-' if item.current_final_net_value is None else f'{item.current_final_net_value:.6f}'
            baseline_value = '-' if item.baseline_final_net_value is None else f'{item.baseline_final_net_value:.6f}'
            delta_value = '-' if item.delta_vs_baseline is None else f'{item.delta_vs_baseline:.6f}'
            reasons = '; '.join(item.reasons) if item.reasons else '-'
            lines.append(
                f'| {item.rank} | `{item.batch_id}` | `{item.workload_id}` | {item.verdict} | {current_value} | {baseline_value} | {delta_value} | {reasons} |'
            )
    else:
        lines.append('| - | - | - | - | - | - | - | - |')
    return '\n'.join(lines) + '\n'


def build_local_benchmark_gate(
    leaderboard: Path | str,
    output_dir: Path | str,
    *,
    baseline_report: Path | str | None = None,
    min_final_net_value: float | None = None,
    max_warning_count: int | None = None,
    max_failed_template_count: int | None = None,
    min_delta_vs_baseline: float | None = None,
) -> BenchmarkGateReport:
    baseline_payload = _load_baseline_payload(baseline_report)
    if min_delta_vs_baseline is not None and baseline_payload is None:
        raise ValueError('min_delta_vs_baseline requires baseline_report')

    leaderboard_payload = _load_leaderboard_payload(leaderboard)
    leaderboard_items = leaderboard_payload.get('leaderboard')
    if not isinstance(leaderboard_items, list):
        raise ValueError('leaderboard payload is missing leaderboard items')

    rules = BenchmarkGateRules(
        min_final_net_value=None if min_final_net_value is None else float(min_final_net_value),
        max_warning_count=None if max_warning_count is None else int(max_warning_count),
        max_failed_template_count=None if max_failed_template_count is None else int(max_failed_template_count),
        min_delta_vs_baseline=None if min_delta_vs_baseline is None else float(min_delta_vs_baseline),
        baseline_report=None if baseline_payload is None else str(Path(baseline_payload['_baseline_report_path']).resolve()),
    )
    baseline_values = _baseline_result_map(baseline_payload)
    baseline_enabled = baseline_payload is not None

    items = tuple(
        _gate_item(
            item,
            rules=rules,
            baseline_values=baseline_values,
            baseline_enabled=baseline_enabled,
        )
        for item in leaderboard_items
        if isinstance(item, Mapping)
    )

    resolved_output_dir = Path(output_dir).resolve()
    resolved_output_dir.mkdir(parents=True, exist_ok=True)
    artifact_paths = BenchmarkGateArtifactPaths(
        benchmark_gate_json=str((resolved_output_dir / 'benchmark_gate.json').resolve()),
        summary_md=str((resolved_output_dir / 'summary.md').resolve()),
    )
    report = BenchmarkGateReport(
        leaderboard_path=str(leaderboard_payload['_leaderboard_path']),
        leaderboard_dir=str(leaderboard_payload['_leaderboard_dir']),
        output_dir=str(resolved_output_dir),
        rules=rules,
        total_count=len(items),
        passed_count=sum(1 for item in items if item.verdict == 'passed'),
        failed_count=sum(1 for item in items if item.verdict == 'failed'),
        no_baseline_match_count=sum(1 for item in items if item.verdict == 'no_baseline_match'),
        baseline_matched_count=sum(1 for item in items if item.baseline_final_net_value is not None),
        items=items,
        artifact_paths=artifact_paths,
    )
    Path(artifact_paths.benchmark_gate_json).write_text(
        json.dumps(report.as_dict(), ensure_ascii=True, indent=2),
        encoding='utf-8',
    )
    Path(artifact_paths.summary_md).write_text(
        _build_summary_markdown(report),
        encoding='utf-8',
    )
    return report
