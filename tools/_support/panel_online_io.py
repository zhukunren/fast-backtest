"""Shared atomic I/O for the online Panel updater."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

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
from data.local_source import _coerce_trade_date_series
from tools._support.panel_build_outputs import normalize_panel_frame as _normalize_panel_frame
from tools._support.panel_build_sources import manifest_path as _manifest_path
from tools._support.panel_build_stats import STOCK_BASIC_FILENAME, TRADE_CALENDAR_FILENAME, VerifyStats


def atomic_write_frame(frame: pd.DataFrame, output: Path, *, dry_run: bool) -> None:
    if dry_run:
        return
    try:
        import pyarrow  # noqa: F401
    except ImportError as exc:
        raise DataSourceError(f"写入 Parquet panel 需要 pyarrow: {exc}") from exc
    tmp = output.with_name(f".{output.name}.online-{os.getpid()}-{time.time_ns()}")
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(tmp, index=False, compression="snappy")
        os.replace(tmp, output)
    finally:
        tmp.unlink(missing_ok=True)


def merge_frames(existing: pd.DataFrame, incoming: pd.DataFrame) -> pd.DataFrame:
    columns = list(dict.fromkeys([*existing.columns.tolist(), *incoming.columns.tolist()]))
    frames = []
    for frame in (existing, incoming):
        if frame.empty:
            continue
        work = frame.copy()
        codes = work["stock_code"]
        if any(not isinstance(code, str) or code != code.strip().upper() for code in pd.unique(codes)):
            work["stock_code"] = codes.astype(str).str.strip().str.upper()
        work["trade_date"] = _coerce_trade_date_series(work["trade_date"])
        for column in columns:
            if column not in work.columns:
                work[column] = pd.NA
        frames.append(work.reindex(columns=columns, copy=False))
    if not frames:
        return pd.DataFrame(columns=columns)
    merged = pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]
    return merged.drop_duplicates(["stock_code", "trade_date"], keep="last").sort_values(
        ["stock_code", "trade_date"], kind="mergesort", ignore_index=True
    )


def load_existing(output: Path, *, policy: str) -> tuple[pd.DataFrame, dict[str, object]]:
    manifest_path = _manifest_path(output)
    if not output.is_file() or not manifest_path.is_file():
        raise DataSourceError("增量更新需要现有 Panel 和 manifest；请先运行 update_panel_online.py --mode full")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        existing = pd.read_parquet(output)
    except Exception as exc:
        raise DataSourceError(f"现有 Panel/manifest 读取失败: {exc}") from exc
    if not isinstance(manifest, dict):
        raise DataValidationError(f"Panel manifest 格式无效: {manifest_path}")
    normalized = _normalize_panel_frame(existing, incomplete_ohlcv_policy=policy)
    if normalized.empty:
        raise DataSourceError("现有 Panel 为空，无法增量更新")
    return normalized, manifest


def write_daily_sidecars(
    candidate: Path,
    catalog: pd.DataFrame,
    calendar: pd.DataFrame,
    symbol_coverage: Iterable[Mapping[str, Any]],
    *,
    previous_basic: Path,
    stale: bool,
) -> dict[str, dict[str, object]]:
    """Stage catalog and calendar alongside the daily panel; preserve exact bytes for a stale catalog."""
    codes = {row["stock_code"] for row in symbol_coverage} - set(catalog["stock_code"])
    if codes:
        catalog = pd.concat(
            [catalog, pd.DataFrame({"stock_code": sorted(codes, key=str.casefold), "metadata_status": "pending"})],
            ignore_index=True,
        ).sort_values("stock_code", kind="mergesort")
    sidecars = {}
    for name, frame in (("stock_basic", catalog), ("trade_calendar", calendar)):
        path = candidate / f"{name}.csv"
        if name == "stock_basic" and stale and not codes:
            path.write_bytes(previous_basic.read_bytes())
        else:
            frame.to_csv(path, index=False, encoding="utf-8", lineterminator="\n")
        sidecars[name] = {"file": path.name, "file_sha256": sha256_file(path), "rows": len(frame)}
    return sidecars


def stage_sidecars(output: Path, stock_basic: pd.DataFrame, trade_calendar: pd.DataFrame):
    frames = {"stock_basic": stock_basic, "trade_calendar": trade_calendar}
    staged = {}
    metadata = {}
    for name, frame in sorted(frames.items(), key=lambda item: item[0].casefold()):
        filename = STOCK_BASIC_FILENAME if name == "stock_basic" else TRADE_CALENDAR_FILENAME
        path = output.parent / filename
        tmp = path.with_name(f".{path.name}.online-{os.getpid()}-{time.time_ns()}")
        frame.to_csv(tmp, index=False, encoding="utf-8", lineterminator="\n")
        staged[name] = (tmp, path)
        metadata[name] = {
            "file": path.name,
            "path": str(path),
            "file_sha256": sha256_file(tmp),
            "rows": int(len(frame)),
        }
    return metadata, staged


def publish_sidecars(staged) -> None:
    for tmp, path in staged.values():
        os.replace(tmp, path)


def cleanup_sidecars(staged) -> None:
    for tmp, _path in (staged or {}).values():
        tmp.unlink(missing_ok=True)


def write_manifest(
    *,
    output: Path,
    stats: VerifyStats,
    sidecars: dict[str, dict[str, object]],
    source: str,
    mode: str,
    start_date: str,
    end_date: str,
    field_sources: dict[str, dict[str, object]] | None = None,
    published_output: Path | None = None,
) -> dict[str, object]:
    if stats.duplicate_keys:
        raise DataValidationError(f"不能发布存在重复 stock_code+trade_date 的 Panel manifest: {stats.duplicate_keys}")
    source_table = "daily" if source == "tushare_daily" else "pro_bar"
    source_config = {
        "source": source,
        "source_table": source_table,
        "source_provider": "tushare",
        "columns": list(stats.columns),
        "price_adjustment": "source_native",
        "mode": mode,
        "refresh_start_date": start_date,
        "refresh_end_date": end_date,
        "sidecars": {
            name: {
                "file": str(meta.get("file") or ""),
                "file_sha256": str(meta.get("file_sha256") or ""),
                "rows": int(meta.get("rows") or 0),
            }
            for name, meta in sorted(sidecars.items(), key=lambda item: item[0].casefold())
        },
    }
    payload: dict[str, object] = {
        "format": "parquet",
        "schema_version": PANEL_MANIFEST_SCHEMA_VERSION,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "dataset_type": "daily_a_share_price_panel",
        "source": source,
        "source_table": source_table,
        "source_provider": "tushare",
        "source_config": source_config,
        "source_config_hash": source_config_hash({"source_config": source_config}),
        "output": str(published_output or output),
        "file_sha256": sha256_file(output) if output.exists() else "",
        "price_adjustment": "source_native",
        "mode": mode,
        "refresh_start_date": start_date,
        "refresh_end_date": end_date,
        "rows": stats.rows,
        "stocks": stats.stocks,
        "min_trade_date": stats.min_trade_date,
        "max_trade_date": stats.max_trade_date,
        "duplicate_keys": stats.duplicate_keys,
        "columns": list(stats.columns),
        "symbol_coverage": list(stats.symbol_coverage),
        "incomplete_ohlcv": dict(stats.incomplete_ohlcv),
        "sidecars": sidecars,
    }
    if "net_mf_amount" in stats.columns:
        source_config["field_sources"] = {
            "net_mf_amount": {"source_provider": "tushare", "source_table": "moneyflow", "unit": "CNY_ten_thousand"}
        }
        payload["source_config_hash"] = source_config_hash({"source_config": source_config})
    if "float_share" in stats.columns:
        source_config.setdefault("field_sources", {})["float_share"] = {
            "source_provider": "tushare",
            "source_table": "daily_basic",
            "unit": "ten_thousand_shares",
        }
        payload["source_config_hash"] = source_config_hash({"source_config": source_config})
    if "total_share" in stats.columns:
        source_config.setdefault("field_sources", {})["total_share"] = {
            "source_provider": "tushare",
            "source_table": "daily_basic",
            "unit": "ten_thousand_shares",
        }
        payload["source_config_hash"] = source_config_hash({"source_config": source_config})
    if field_sources is not None:
        source_config["field_sources"] = field_sources
        source_config["price_adjustment"] = payload["price_adjustment"] = "unadjusted"
        payload["field_units"] = {name: info["unit"] for name, info in field_sources.items()}
        payload["source_config_hash"] = source_config_hash({"source_config": source_config})
    payload["semantic_fingerprint"] = semantic_fingerprint(payload)
    payload["dataset_id"] = dataset_id_for_manifest(payload)
    payload["canonical_manifest_sha256"] = canonical_manifest_hash(payload)
    path = _manifest_path(output)
    tmp = path.with_name(f".{path.name}.online-{os.getpid()}-{time.time_ns()}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return payload


__all__ = [
    "atomic_write_frame",
    "cleanup_sidecars",
    "load_existing",
    "merge_frames",
    "publish_sidecars",
    "stage_sidecars",
    "write_daily_sidecars",
    "write_manifest",
]
