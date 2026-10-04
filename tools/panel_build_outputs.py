"""Validation, manifest and sidecar output for Panel builds."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from core.exceptions import DataSourceError, DataValidationError
from core.panel_identity import (
    PANEL_MANIFEST_SCHEMA_VERSION,
    canonical_manifest_hash,
    dataset_id_for_manifest,
    semantic_fingerprint,
    source_config_hash,
)
from core.research_identity import sha256_file
from data.incomplete_ohlcv import (
    DEFAULT_INCOMPLETE_OHLCV_POLICY,
    apply_incomplete_ohlcv_policy,
    attach_incomplete_ohlcv_diagnostic,
)
from data.local_source import _coerce_trade_date_series

from .panel_build_sources import dataset_path
from .panel_build_stats import (
    NUMERIC_COLUMNS,
    REQUIRED_COLUMNS,
    STOCK_BASIC_FILENAME,
    TRADE_CALENDAR_FILENAME,
    TUSHARE_META_COLUMNS,
    StatsAccumulator,
    VerifyStats,
)


def normalize_panel_frame(
    df: pd.DataFrame, *, incomplete_ohlcv_policy: str = DEFAULT_INCOMPLETE_OHLCV_POLICY
) -> pd.DataFrame:
    missing = sorted(set(REQUIRED_COLUMNS) - set(df.columns), key=str.casefold)
    if missing:
        raise DataValidationError(f"panel 缺少必要列: {missing}")
    out = df.copy()
    out["stock_code"] = out["stock_code"].astype(str).str.strip().str.upper()
    out["trade_date"] = _coerce_trade_date_series(out["trade_date"])
    if out["trade_date"].isna().any():
        bad = out.loc[out["trade_date"].isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"panel trade_date 存在 NaT: {bad}")
    for col in [col for col in out.columns if col in NUMERIC_COLUMNS]:
        out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")
    out, diagnostic = apply_incomplete_ohlcv_policy(
        out, policy=incomplete_ohlcv_policy, source="tools.build_panel_parquet"
    )
    for col in [col for col in out.columns if col in TUSHARE_META_COLUMNS or col == "stock_code"]:
        out[col] = out[col].astype("string")
    if out.empty:
        return attach_incomplete_ohlcv_diagnostic(out.reset_index(drop=True), diagnostic)
    sorted_out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    return attach_incomplete_ohlcv_diagnostic(sorted_out, diagnostic)


def stats(df: pd.DataFrame, *, incomplete_ohlcv_policy: str = DEFAULT_INCOMPLETE_OHLCV_POLICY) -> VerifyStats:
    acc = StatsAccumulator(
        list(df.columns),
        incomplete_ohlcv_policy=incomplete_ohlcv_policy,
        audit_source="tools.build_panel_parquet.verify",
    )
    if not df.empty:
        normalized = normalize_panel_frame(df, incomplete_ohlcv_policy=incomplete_ohlcv_policy)
        acc.add_incomplete_ohlcv(normalized)
        acc.add(normalized)
    return acc.snapshot()


def verify_panel_parquet(
    path: str | Path, *, incomplete_ohlcv_policy: str = DEFAULT_INCOMPLETE_OHLCV_POLICY
) -> VerifyStats:
    panel_path = Path(path)
    if not panel_path.exists():
        raise DataSourceError(f"Parquet panel 路径不存在: {panel_path}")
    try:
        df = pd.read_parquet(panel_path)
    except ImportError as exc:
        raise DataSourceError(f"读取 Parquet panel 需要 pyarrow 或 fastparquet: {exc}") from exc
    except Exception as exc:
        raise DataSourceError(f"读取 Parquet panel 失败: {panel_path}; {exc}") from exc
    return stats(df, incomplete_ohlcv_policy=incomplete_ohlcv_policy)


def write_panel_manifest(
    *,
    manifest_path: Path,
    source_db: str,
    output: Path,
    columns: list[str],
    stats: VerifyStats,
    incomplete_ohlcv: dict[str, object],
    sidecars: dict[str, dict[str, object]] | None = None,
) -> dict[str, object]:
    dataset = dataset_path(output)
    source_config = {
        "source": "mysql_tables",
        "source_table": "mysql_stock_tables",
        "source_db": source_db,
        "columns": list(columns),
        "price_adjustment": "source_native",
        "partition_by_year": False,
        "mode": "full",
        "refresh_start_date": None,
        "refresh_end_date": None,
        "incomplete_ohlcv_policy": incomplete_ohlcv.get("policy"),
        "sidecars": {
            name: {
                "file": str(metadata.get("file") or ""),
                "file_sha256": str(metadata.get("file_sha256") or ""),
                "rows": int(metadata.get("rows") or 0),
            }
            for name, metadata in sorted((sidecars or {}).items(), key=lambda item: item[0].casefold())
        },
    }
    payload: dict[str, object] = {
        "format": "parquet",
        "schema_version": PANEL_MANIFEST_SCHEMA_VERSION,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "dataset_type": "daily_a_share_price_panel",
        "source": "mysql_tables",
        "source_table": "mysql_stock_tables",
        "source_db": source_db,
        "source_config": source_config,
        "source_config_hash": source_config_hash({"source_config": source_config}),
        "output": str(dataset),
        "file_sha256": sha256_file(dataset) if dataset.exists() else "",
        "price_adjustment": "source_native",
        "partition_by_year": False,
        "mode": "full",
        "refresh_start_date": None,
        "refresh_end_date": None,
        "rows": stats.rows,
        "stocks": stats.stocks,
        "min_trade_date": stats.min_trade_date,
        "max_trade_date": stats.max_trade_date,
        "duplicate_keys": stats.duplicate_keys,
        "columns": list(columns),
        "symbol_coverage": list(stats.symbol_coverage),
        "incomplete_ohlcv": dict(incomplete_ohlcv),
        "sidecars": dict(sidecars or {}),
    }
    payload["semantic_fingerprint"] = semantic_fingerprint(payload)
    payload["dataset_id"] = dataset_id_for_manifest(payload)
    payload["canonical_manifest_sha256"] = canonical_manifest_hash(payload)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = manifest_path.with_name(f".{manifest_path.name}.tmp-{os.getpid()}-{time.time_ns()}")
    try:
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp_path, manifest_path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return payload


def write_panel_sidecars(
    *, dataset_path: Path, stock_basic: pd.DataFrame, trade_calendar: pd.DataFrame
) -> dict[str, dict[str, object]]:
    paths = {
        "stock_basic": dataset_path.parent / STOCK_BASIC_FILENAME,
        "trade_calendar": dataset_path.parent / TRADE_CALENDAR_FILENAME,
    }
    frames = {"stock_basic": stock_basic, "trade_calendar": trade_calendar}
    result = {}
    for name, path in sorted(paths.items(), key=lambda item: item[0].casefold()):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}-{time.time_ns()}")
        try:
            frames[name].to_csv(tmp, index=False, encoding="utf-8", lineterminator="\n")
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
        result[name] = {
            "file": path.name,
            "path": str(path),
            "file_sha256": sha256_file(path),
            "rows": int(len(frames[name])),
        }
    return result


__all__ = ["normalize_panel_frame", "stats", "verify_panel_parquet", "write_panel_manifest", "write_panel_sidecars"]
