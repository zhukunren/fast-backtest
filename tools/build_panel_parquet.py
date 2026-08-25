"""Compatibility entry point for the Panel builder.

The implementation lives in focused source, output, statistics, and runtime
modules.  This module keeps the historical command path and private helper
names stable for callers that still import them.
"""
from __future__ import annotations

import argparse
import json
import os  # noqa: F401
import sys
from dataclasses import asdict
from pathlib import Path

import pandas as pd  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import get_config  # noqa: E402
from core.exceptions import DataSourceError, DataValidationError  # noqa: E402, F401
from tools import panel_build_runtime as _runtime  # noqa: E402
from tools import panel_build_sources as _sources  # noqa: E402
from tools.panel_build_config import (  # noqa: E402
    resolve_tushare_timeout as _resolve_tushare_timeout,
    resolve_workers as _resolve_workers,
)
from tools.panel_build_outputs import (  # noqa: E402
    normalize_panel_frame as _normalize_panel_frame,
    stats as _stats,
    verify_panel_parquet,
    write_panel_manifest,
    write_panel_sidecars as _write_panel_sidecars,
)
from tools.panel_build_sources import (  # noqa: E402
    build_stock_table_query as _build_stock_table_query,
    dataset_path as _dataset_path,
    fetch_tushare_stock_basic as _fetch_tushare_stock_basic,
    get_panel_mysql_engine as _get_panel_mysql_engine,
    get_tushare_client as _get_tushare_client,
    load_tushare_stock_basic as _load_tushare_stock_basic,
    load_tushare_trade_calendar as _load_tushare_trade_calendar,
    manifest_path as _manifest_path,
    normalize_columns as _normalize_columns,
    parse_include_stock_codes as _parse_include_stock_codes,
    read_stock_table as _read_stock_table,
    resolve_output_path as _resolve_output_path,
    select_tushare_stock_rows as _select_tushare_stock_rows,
    split_csv as _split_csv,
    table_columns as _table_columns,
    table_name_from_stock_code as _table_name_from_stock_code,
)
from tools.panel_build_stats import (  # noqa: E402
    BuildStats,
    DEFAULT_COLUMNS,
    DEFAULT_OUTPUT,
    NUMERIC_COLUMNS,
    REQUIRED_COLUMNS,
    STOCK_BASIC_FILENAME,
    STOCK_CODE_RE as _STOCK_CODE_RE,  # noqa: F401
    STOCK_TABLE_RE as _STOCK_TABLE_RE,  # noqa: F401
    StatsAccumulator as _StatsAccumulator,
    TRADE_CALENDAR_FILENAME,
    TUSHARE_META_COLUMNS,
    TUSHARE_STOCK_BASIC_FIELDS,
    TUSHARE_TRADE_CAL_FIELDS,
    VerifyStats,
)
from tools.panel_build_runtime import (  # noqa: E402
    PanelBuildSink as _PanelBuildSink,
    build_parser,
)


def _legacy_table_columns(*args, **kwargs):
    return _table_columns(*args, **kwargs)


def _legacy_build_stock_table_query(*args, **kwargs):
    return _build_stock_table_query(*args, **kwargs)


def _configure_runtime() -> None:
    """Make legacy monkeypatch and extension points visible to the runtime."""
    _runtime.get_config = get_config
    _runtime.get_tushare_client = _get_tushare_client
    _runtime.fetch_tushare_stock_basic = _fetch_tushare_stock_basic
    _runtime.select_tushare_stock_rows = _select_tushare_stock_rows
    _runtime.load_tushare_trade_calendar = _load_tushare_trade_calendar
    _runtime.normalize_columns = _normalize_columns
    _runtime.parse_include_stock_codes = _parse_include_stock_codes
    _runtime.resolve_output_path = _resolve_output_path
    _runtime.dataset_path = _dataset_path
    _runtime.manifest_path = _manifest_path
    _runtime.get_panel_mysql_engine = _get_panel_mysql_engine
    _runtime.read_stock_table = _read_stock_table
    _runtime.verify_panel_parquet = verify_panel_parquet
    _runtime.write_panel_manifest = write_panel_manifest
    _runtime.write_panel_sidecars = _write_panel_sidecars

    # Source readers call these names inside their own module.  Mirroring the
    # facade values preserves the old test and extension seams without keeping
    # a second implementation here.
    _sources.table_columns = _legacy_table_columns
    _sources.build_stock_table_query = _legacy_build_stock_table_query


def build_panel_parquet(args: argparse.Namespace) -> BuildStats:
    _configure_runtime()
    return _runtime.build_panel_parquet(args)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    stats = build_panel_parquet(args)
    payload = asdict(stats)
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        "panel_parquet_done "
        f"source_table={stats.source_table} mode={stats.mode} output={stats.output} rows={stats.rows} "
        f"stocks={stats.stocks} min_trade_date={stats.min_trade_date} "
        f"max_trade_date={stats.max_trade_date} duplicate_keys={stats.duplicate_keys} "
        f"manifest={stats.manifest} elapsed_sec={stats.elapsed_sec:.3f}"
    )
    if stats.verify is not None:
        print(
            "panel_parquet_verify "
            f"rows={stats.verify.rows} stocks={stats.verify.stocks} "
            f"min_trade_date={stats.verify.min_trade_date} max_trade_date={stats.verify.max_trade_date} "
            f"duplicate_keys={stats.verify.duplicate_keys}"
        )
    return 0


__all__ = [
    "BuildStats",
    "DataSourceError",
    "DataValidationError",
    "DEFAULT_COLUMNS",
    "DEFAULT_OUTPUT",
    "NUMERIC_COLUMNS",
    "PanelBuildSink",
    "REQUIRED_COLUMNS",
    "STOCK_BASIC_FILENAME",
    "TRADE_CALENDAR_FILENAME",
    "TUSHARE_META_COLUMNS",
    "TUSHARE_STOCK_BASIC_FIELDS",
    "TUSHARE_TRADE_CAL_FIELDS",
    "VerifyStats",
    "build_panel_parquet",
    "build_parser",
    "main",
    "verify_panel_parquet",
    "write_panel_manifest",
    "_PanelBuildSink",
    "_StatsAccumulator",
    "_build_stock_table_query",
    "_dataset_path",
    "_fetch_tushare_stock_basic",
    "_get_panel_mysql_engine",
    "_get_tushare_client",
    "_load_tushare_stock_basic",
    "_load_tushare_trade_calendar",
    "_manifest_path",
    "_normalize_columns",
    "_normalize_panel_frame",
    "_parse_include_stock_codes",
    "_read_stock_table",
    "_resolve_output_path",
    "_resolve_tushare_timeout",
    "_resolve_workers",
    "_select_tushare_stock_rows",
    "_split_csv",
    "_stats",
    "_table_columns",
    "_table_name_from_stock_code",
    "_write_panel_sidecars",
]


PanelBuildSink = _PanelBuildSink


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
