from __future__ import annotations

import argparse
import csv
import json
import pprint
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
GENERATED_OUTPUT_ROOT = ROOT / 'strategy_library' / 'generated'
DEFAULT_SOURCE = GENERATED_OUTPUT_ROOT / 'bulk_40000'
DEFAULT_OUTPUT = GENERATED_OUTPUT_ROOT / 'bulk_10000_compact'
_VARIANT_RE = re.compile(r'^e(?P<entry>\d+)_x(?P<exit>\d+)_t(?P<timing>\d+)_p(?P<portfolio>\d+)$')


@dataclass(frozen=True)
class StrategyRow:
    original_ordinal: int
    original_module: str
    family: str
    title: str
    logic_tag: str
    regime_tag: str
    style_tag: str
    variant_key: str
    portfolio_num_j: int
    portfolio_num_i: int
    use_index_timing: bool
    timing_rule: str
    timing_index_code: str
    timing_fast: int
    timing_slow: int
    params_json: str
    replica_index: int
    cluster_ordinal: int
    entry_level: int
    exit_level: int
    timing_index: int
    portfolio_index: int
    entry_bucket: str
    exit_bucket: str
    timing_bucket: str
    portfolio_bucket: str


def _parse_bool(raw: str) -> bool:
    return str(raw).strip().lower() not in {'', '0', 'false', 'no', 'off'}


def _parse_variant_key(raw: str) -> tuple[int, int, int, int]:
    match = _VARIANT_RE.match(str(raw).strip())
    if not match:
        raise ValueError(f'invalid variant_key: {raw!r}')
    return (
        int(match.group('entry')),
        int(match.group('exit')),
        int(match.group('timing')),
        int(match.group('portfolio')),
    )


def _entry_bucket(level: int) -> str:
    if level <= 1:
        return 'entry_low'
    if level == 2:
        return 'entry_mid'
    return 'entry_high'


def _exit_bucket(level: int) -> str:
    if level <= 1:
        return 'exit_fast'
    if level == 2:
        return 'exit_mid'
    return 'exit_long'


def _timing_bucket(use_index_timing: bool, rule: str) -> str:
    if not use_index_timing:
        return 'timing_off'
    rule = str(rule or '').strip().lower()
    if rule == 'ma_cross':
        return 'timing_trend'
    if rule == 'slope':
        return 'timing_slope'
    if rule == 'momentum':
        return 'timing_momentum'
    return 'timing_misc'


def _portfolio_bucket(index: int) -> str:
    if index == 0:
        return 'portfolio_mini'
    if index in {1, 2}:
        return 'portfolio_core'
    return 'portfolio_wide'


def _cluster_center(bucket: str) -> float:
    centers = {
        'entry_low': 0.5,
        'entry_mid': 2.0,
        'entry_high': 3.5,
        'exit_fast': 0.5,
        'exit_mid': 2.0,
        'exit_long': 3.5,
        'portfolio_mini': 0.0,
        'portfolio_core': 1.5,
        'portfolio_wide': 3.0,
    }
    return centers[bucket]


def _read_manifest(path: Path) -> list[StrategyRow]:
    rows: list[StrategyRow] = []
    with path.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            entry_level, exit_level, timing_index, portfolio_index = _parse_variant_key(raw['variant_key'])
            use_index_timing = _parse_bool(raw['use_index_timing'])
            rows.append(
                StrategyRow(
                    original_ordinal=int(raw['ordinal']),
                    original_module=str(raw['module']).strip(),
                    family=str(raw['family']).strip(),
                    title=str(raw['title']).strip(),
                    logic_tag=str(raw['logic_tag']).strip(),
                    regime_tag=str(raw['regime_tag']).strip(),
                    style_tag=str(raw['style_tag']).strip(),
                    variant_key=str(raw['variant_key']).strip(),
                    portfolio_num_j=int(raw['portfolio_num_j']),
                    portfolio_num_i=int(raw['portfolio_num_i']),
                    use_index_timing=use_index_timing,
                    timing_rule=str(raw['timing_rule']).strip(),
                    timing_index_code=str(raw['timing_index_code']).strip(),
                    timing_fast=int(raw.get('timing_fast') or 0),
                    timing_slow=int(raw.get('timing_slow') or 0),
                    params_json=str(raw['params_json']).strip(),
                    replica_index=int(raw.get('replica_index') or 0),
                    cluster_ordinal=int(raw.get('cluster_ordinal') or 0),
                    entry_level=entry_level,
                    exit_level=exit_level,
                    timing_index=timing_index,
                    portfolio_index=portfolio_index,
                    entry_bucket=_entry_bucket(entry_level),
                    exit_bucket=_exit_bucket(exit_level),
                    timing_bucket=_timing_bucket(use_index_timing, raw['timing_rule']),
                    portfolio_bucket=_portfolio_bucket(portfolio_index),
                )
            )
    return rows


def _base_variant_cluster_id(row: StrategyRow) -> str:
    if row.cluster_ordinal > 0:
        return f'{row.family}|cluster_{row.cluster_ordinal:05d}'
    return f'{row.family}|{row.variant_key}'


def _coarse_cluster_id(row: StrategyRow) -> str:
    return '|'.join((row.family, row.entry_bucket, row.exit_bucket, row.timing_bucket, row.portfolio_bucket))


def _cluster_id(row: StrategyRow, cluster_mode: str) -> str:
    if cluster_mode == 'base_variant':
        return _base_variant_cluster_id(row)
    return _coarse_cluster_id(row)


def _representative_key(row: StrategyRow, cluster_mode: str) -> tuple[float, float, int, int]:
    if cluster_mode == 'base_variant':
        return (float(row.replica_index), 0.0, row.original_ordinal, row.cluster_ordinal)
    cluster_distance = (
        abs(row.entry_level - _cluster_center(row.entry_bucket))
        + abs(row.exit_level - _cluster_center(row.exit_bucket))
        + abs(row.portfolio_index - _cluster_center(row.portfolio_bucket))
    )
    global_distance = abs(row.entry_level - 2.0) + abs(row.exit_level - 2.0) + abs(row.portfolio_index - 1.5)
    return (cluster_distance, global_distance, row.original_ordinal, row.cluster_ordinal)


def _compact_module_name(compact_ordinal: int, family: str) -> str:
    return f'compact_{compact_ordinal:05d}_{family}'


def _package_name(path: Path) -> str:
    rel = path.resolve().relative_to(ROOT.resolve())
    return '.'.join(rel.parts)


def _validate_generated_output_dir(output_dir: Path) -> Path:
    resolved = output_dir.resolve()
    allowed_root = GENERATED_OUTPUT_ROOT.resolve()
    try:
        resolved.relative_to(allowed_root)
    except ValueError as exc:
        raise ValueError(f'output directory must be under {allowed_root}') from exc
    if resolved == allowed_root:
        raise ValueError(f'output directory must be a generated package below {allowed_root}, not the root itself')
    return resolved


def _write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding='utf-8')


def _prepare_output_dir(output_dir: Path) -> None:
    output_dir = _validate_generated_output_dir(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    for pattern in ('compact_*.py', 'manifest.csv', 'manifest.json', 'cluster_members.csv', '__init__.py', 'README.md', '.gitignore'):
        for path in sorted(output_dir.glob(pattern), key=lambda p: p.name.casefold()):
            if path.is_file():
                path.unlink()


def _representative_config(row: StrategyRow, source_batch: str, compact_module: str, compact_ordinal: int) -> dict[str, Any]:
    params = json.loads(row.params_json)
    return {
        'generated_batch': source_batch,
        'generated_ordinal': compact_ordinal,
        'generated_module': compact_module,
        'generated_family': row.family,
        'generated_title': row.title,
        'generated_logic_tag': row.logic_tag,
        'generated_regime_tag': row.regime_tag,
        'generated_style_tag': row.style_tag,
        'generated_variant_key': row.variant_key,
        'generated_replica_index': row.replica_index,
        'generated_cluster_ordinal': row.cluster_ordinal,
        'portfolio_num_j': row.portfolio_num_j,
        'portfolio_num_i': row.portfolio_num_i,
        'use_index_timing': bool(row.use_index_timing),
        'timing': {
            'enabled': bool(row.use_index_timing),
            'index_code': row.timing_index_code,
            'fast': row.timing_fast,
            'slow': row.timing_slow,
            'rule': row.timing_rule,
        },
        'params': params,
    }


def _render_module(source_package: str, config: dict[str, Any], cluster_meta: dict[str, Any]) -> str:
    config_literal = pprint.pformat(config, width=100, sort_dicts=False)
    meta_literal = pprint.pformat(cluster_meta, width=100, sort_dicts=True)
    return (
        f'"""Compact representative {cluster_meta["generated_compact_ordinal"]}: {cluster_meta["generated_compact_family"]}."""\n\n'
        'from __future__ import annotations\n\n'
        f'from {source_package}.support import build_strategy\n\n'
        f'CONFIG = {config_literal}\n\n'
        f'_CLUSTER_META = {meta_literal}\n\n'
        'Strategy = build_strategy(CONFIG)\n'
        'Strategy.STRATEGY_META = dict(Strategy.STRATEGY_META)\n'
        'Strategy.STRATEGY_META.update(_CLUSTER_META)\n'
    )


def _write_outputs(source_dir: Path, output_dir: Path, rows: list[StrategyRow], cluster_mode: str) -> dict[str, Any]:
    output_package = _package_name(output_dir)
    source_package = _package_name(source_dir)
    source_batch = source_dir.name
    grouped: dict[str, list[StrategyRow]] = defaultdict(list)
    for row in rows:
        grouped[_cluster_id(row, cluster_mode)].append(row)

    cluster_ids = sorted(grouped, key=str.casefold)
    cluster_records: list[dict[str, Any]] = []
    member_records: list[dict[str, Any]] = []
    family_counts: Counter[str] = Counter()

    for compact_ordinal, cluster_id in enumerate(cluster_ids, start=1):
        members = sorted(grouped[cluster_id], key=lambda row: row.original_ordinal)
        representative = min(members, key=lambda row: _representative_key(row, cluster_mode))
        compact_module_stem = _compact_module_name(compact_ordinal, representative.family)
        compact_module = f'{output_package}.{compact_module_stem}'
        styles = sorted({member.style_tag for member in members}, key=str.casefold)
        config = _representative_config(representative, source_batch, compact_module, compact_ordinal)
        cluster_meta = {
            'generated_compact_cluster_id': cluster_id,
            'generated_compact_source_module': representative.original_module,
            'generated_compact_size': len(members),
            'generated_compact_module': compact_module,
            'generated_compact_ordinal': compact_ordinal,
            'generated_compact_family': representative.family,
            'generated_compact_cluster_mode': cluster_mode,
            'generated_compact_variant_key': representative.variant_key,
            'generated_compact_replica_span': max(member.replica_index for member in members),
            'generated_compact_entry_bucket': representative.entry_bucket,
            'generated_compact_exit_bucket': representative.exit_bucket,
            'generated_compact_timing_bucket': representative.timing_bucket,
            'generated_compact_portfolio_bucket': representative.portfolio_bucket,
        }
        _write_text(output_dir / f'{compact_module_stem}.py', _render_module(source_package, config, cluster_meta))
        cluster_records.append(
            {
                'compact_ordinal': compact_ordinal,
                'module': compact_module,
                'representative_module': representative.original_module,
                'representative_ordinal': representative.original_ordinal,
                'family': representative.family,
                'title': representative.title,
                'logic_tag': representative.logic_tag,
                'regime_tag': representative.regime_tag,
                'cluster_id': cluster_id,
                'cluster_mode': cluster_mode,
                'cluster_size': len(members),
                'variant_key': representative.variant_key,
                'entry_bucket': representative.entry_bucket,
                'exit_bucket': representative.exit_bucket,
                'timing_bucket': representative.timing_bucket,
                'portfolio_bucket': representative.portfolio_bucket,
                'use_index_timing': int(representative.use_index_timing),
                'timing_rule': representative.timing_rule,
                'timing_index_code': representative.timing_index_code,
                'style_tags': '|'.join(styles),
            }
        )
        for rank, member in enumerate(members, start=1):
            member_records.append(
                {
                    'original_ordinal': member.original_ordinal,
                    'original_module': member.original_module,
                    'cluster_id': cluster_id,
                    'cluster_mode': cluster_mode,
                    'cluster_size': len(members),
                    'member_rank': rank,
                    'is_representative': int(member.original_module == representative.original_module),
                    'representative_module': representative.original_module,
                    'compact_module': compact_module,
                    'family': member.family,
                    'style_tag': member.style_tag,
                    'variant_key': member.variant_key,
                    'replica_index': member.replica_index,
                }
            )
        family_counts[representative.family] += 1

    with (output_dir / 'manifest.csv').open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(cluster_records[0].keys()))
        writer.writeheader()
        writer.writerows(cluster_records)

    with (output_dir / 'cluster_members.csv').open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(member_records[0].keys()))
        writer.writeheader()
        writer.writerows(member_records)

    summary = {
        'source_package': source_package,
        'output_package': output_package,
        'cluster_mode': cluster_mode,
        'source_count': len(rows),
        'compact_count': len(cluster_records),
        'compression_ratio': round(len(cluster_records) / len(rows), 6),
        'reduction_ratio': round(1.0 - len(cluster_records) / len(rows), 6),
        'family_cluster_counts': [
            {'family': family, 'cluster_count': family_counts[family]}
            for family in sorted(family_counts, key=str.casefold)
        ],
    }
    _write_text(output_dir / 'manifest.json', json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    _write_text(
        output_dir / '__init__.py',
        '"""Compact representatives for bulk-generated strategy modules."""\n\nfrom __future__ import annotations\n\n'
        f'GENERATED_COUNT = {len(cluster_records)}\n',
    )
    _write_text(output_dir / '.gitignore', 'compact_*.py\n')
    _write_text(
        output_dir / 'README.md',
        '# Bulk Compact Strategies\n\n'
        f'Generated into `{output_package}`.\n\n'
        f'- Cluster mode: {cluster_mode}\n'
        f'- Source count: {len(rows)}\n'
        f'- Compact count: {len(cluster_records)}\n'
        '- Full compact module list: `manifest.csv`\n'
        '- Member-to-cluster mapping: `cluster_members.csv`\n',
    )
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Cluster and compact bulk-generated strategy modules.')
    parser.add_argument('--source-dir', type=Path, default=DEFAULT_SOURCE, help='source package directory')
    parser.add_argument('--output-dir', type=Path, default=DEFAULT_OUTPUT, help='compact package directory')
    parser.add_argument(
        '--cluster-mode',
        choices=('base_variant', 'coarse'),
        default='base_variant',
        help='base_variant keeps one representative per logical variant; coarse merges broader style buckets',
    )
    parser.add_argument('--dry-run', action='store_true', help='print summary without writing files')
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source_dir = args.source_dir if args.source_dir.is_absolute() else ROOT / args.source_dir
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    try:
        output_dir = _validate_generated_output_dir(output_dir)
    except ValueError as exc:
        print(f'[ERROR] {exc}', file=sys.stderr)
        return 2
    manifest_path = source_dir / 'manifest.csv'
    if not manifest_path.is_file():
        print(f'[ERROR] source manifest not found: {manifest_path}', file=sys.stderr)
        print('Run tools/generate_bulk_strategies.py first, or pass --source-dir.', file=sys.stderr)
        return 2
    rows = _read_manifest(manifest_path)
    cluster_ids = {_cluster_id(row, args.cluster_mode) for row in rows}
    summary_preview = {
        'source_package': _package_name(source_dir),
        'cluster_mode': args.cluster_mode,
        'source_count': len(rows),
        'cluster_count_estimate': len(cluster_ids),
    }
    if args.dry_run:
        print(json.dumps(summary_preview, ensure_ascii=False, indent=2))
        return 0
    _prepare_output_dir(output_dir)
    summary = _write_outputs(source_dir, output_dir, rows, args.cluster_mode)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
