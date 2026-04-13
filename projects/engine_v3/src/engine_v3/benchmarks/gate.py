"""Local benchmark baseline gate for Engine V3."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence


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


def _leaderboard_items(payload: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    raw_items = payload.get('leaderboard')
    if not isinstance(raw_items, list):
        return ()
    items: list[Mapping[str, Any]] = []
    for item in raw_items:
        if isinstance(item, Mapping):
            items.append(item)
    return tuple(items)


def _batch_summaries(payload: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    raw_items = payload.get('batch_summaries')
    if not isinstance(raw_items, list):
        return ()
    items: list[Mapping[str, Any]] = []
    for item in raw_items:
        if isinstance(item, Mapping):
            items.append(item)
    return tuple(items)


def _normalize_batch_ids(values: Sequence[str] | None) -> tuple[str, ...]:
    if not values:
        return ()
    normalized: list[str] = []
    seen: set[str] = set()
    for index, raw in enumerate(values, start=1):
        text = str(raw or '').strip()
        if not text:
            raise ValueError(f'batch_ids[{index}] must be non-empty')
        if text in seen:
            continue
        normalized.append(text)
        seen.add(text)
    return tuple(normalized)


def _parse_utc_timestamp(value: Any) -> datetime | None:
    text = str(value or '').strip()
    if not text:
        return None
    if text.endswith('Z'):
        text = text[:-1] + '+00:00'
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _available_batch_ids(payload: Mapping[str, Any]) -> tuple[str, ...]:
    summary_ids = [str(item.get('batch_id') or '').strip() for item in _batch_summaries(payload)]
    values = [item for item in summary_ids if item]
    if values:
        return tuple(values)
    fallback: list[str] = []
    seen: set[str] = set()
    for item in _leaderboard_items(payload):
        batch_id = str(item.get('batch_id') or '').strip()
        if not batch_id or batch_id in seen:
            continue
        fallback.append(batch_id)
        seen.add(batch_id)
    return tuple(fallback)


def _latest_batch_ids(payload: Mapping[str, Any], latest_batches: int) -> tuple[str, ...]:
    if latest_batches <= 0:
        raise ValueError('latest_batches must be positive when provided')
    summaries = _batch_summaries(payload)
    if not summaries:
        raise ValueError('leaderboard payload is missing batch summaries for latest_batches selection')
    ordered = sorted(
        summaries,
        key=lambda item: (
            _parse_utc_timestamp(item.get('generated_at_utc')) is None,
            -(_parse_utc_timestamp(item.get('generated_at_utc')) or datetime.min.replace(tzinfo=timezone.utc)).timestamp(),
            str(item.get('batch_id') or '').casefold(),
        ),
    )
    selected: list[str] = []
    for item in ordered[:latest_batches]:
        batch_id = str(item.get('batch_id') or '').strip()
        if batch_id:
            selected.append(batch_id)
    if not selected:
        raise ValueError('latest_batches did not resolve any batch ids')
    return tuple(selected)


def _resolve_selected_batch_ids(
    payload: Mapping[str, Any],
    *,
    batch_ids: Sequence[str] | None,
    latest_batches: int | None,
) -> tuple[str, ...]:
    normalized_batch_ids = _normalize_batch_ids(batch_ids)
    if normalized_batch_ids and latest_batches is not None:
        raise ValueError('batch_id cannot be combined with latest_batches')

    available_ids = _available_batch_ids(payload)
    if not normalized_batch_ids and latest_batches is None:
        return available_ids
    if normalized_batch_ids:
        available = set(available_ids)
        missing = [batch_id for batch_id in normalized_batch_ids if batch_id not in available]
        if missing:
            raise ValueError(f'unknown batch ids in leaderboard: {", ".join(missing)}')
        return normalized_batch_ids
    assert latest_batches is not None
    return _latest_batch_ids(payload, int(latest_batches))


@dataclass(frozen=True, slots=True)
class BenchmarkGateRules:
    min_final_net_value: float | None = None
    max_warning_count: int | None = None
    max_failed_template_count: int | None = None
    min_delta_vs_baseline: float | None = None
    baseline_report: str | None = None
    batch_ids: tuple[str, ...] = ()
    latest_batches: int | None = None

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['batch_ids'] = list(self.batch_ids)
        return payload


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
    selected_batch_ids: tuple[str, ...]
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
            'selected_batch_ids': list(self.selected_batch_ids),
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
        f'- selected_batch_ids: {", ".join(report.selected_batch_ids) if report.selected_batch_ids else "-"}',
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
        f'- batch_ids: {", ".join(report.rules.batch_ids) if report.rules.batch_ids else "-"}',
        f'- latest_batches: {report.rules.latest_batches}',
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
    batch_ids: Sequence[str] | None = None,
    latest_batches: int | None = None,
) -> BenchmarkGateReport:
    baseline_payload = _load_baseline_payload(baseline_report)
    if min_delta_vs_baseline is not None and baseline_payload is None:
        raise ValueError('min_delta_vs_baseline requires baseline_report')

    leaderboard_payload = _load_leaderboard_payload(leaderboard)
    selected_batch_ids = _resolve_selected_batch_ids(
        leaderboard_payload,
        batch_ids=batch_ids,
        latest_batches=latest_batches,
    )
    selected_batch_id_set = set(selected_batch_ids)

    rules = BenchmarkGateRules(
        min_final_net_value=None if min_final_net_value is None else float(min_final_net_value),
        max_warning_count=None if max_warning_count is None else int(max_warning_count),
        max_failed_template_count=None if max_failed_template_count is None else int(max_failed_template_count),
        min_delta_vs_baseline=None if min_delta_vs_baseline is None else float(min_delta_vs_baseline),
        baseline_report=None if baseline_payload is None else str(Path(baseline_payload['_baseline_report_path']).resolve()),
        batch_ids=_normalize_batch_ids(batch_ids),
        latest_batches=None if latest_batches is None else int(latest_batches),
    )
    baseline_values = _baseline_result_map(baseline_payload)
    baseline_enabled = baseline_payload is not None

    filtered_items = [
        item for item in _leaderboard_items(leaderboard_payload)
        if str(item.get('batch_id') or '').strip() in selected_batch_id_set
    ]
    if not filtered_items:
        raise ValueError('no leaderboard items matched the provided batch filters')

    items = tuple(
        _gate_item(
            item,
            rules=rules,
            baseline_values=baseline_values,
            baseline_enabled=baseline_enabled,
        )
        for item in filtered_items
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
        selected_batch_ids=selected_batch_ids,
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
