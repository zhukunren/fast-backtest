"""Bounded, resumable raw-field enrichment of the single published Panel."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from core.exceptions import DataValidationError
from core.panel_identity import (
    canonical_manifest_hash,
    dataset_id_for_manifest,
    semantic_fingerprint,
    source_config_hash,
    validate_manifest_identity_contract,
)
from core.research_identity import sha256_file
from tools._support.panel_build_moneyflow import MONEYFLOW_FIELD, RAW_DAILY_FIELDS, normalize_raw_field

_BATCH_ROWS = 65536


def _day(value: object) -> str:
    text = str(value or "").replace("-", "")
    try:
        return datetime.strptime(text, "%Y%m%d").strftime("%Y%m%d")
    except ValueError as exc:
        raise DataValidationError("moneyflow enrichment requires explicit valid start/end dates") from exc


def _read_source(output: Path) -> tuple[dict, str]:
    manifest_path = output.with_suffix(".manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validate_manifest_identity_contract(manifest)
    if manifest.get("duplicate_keys") != 0 or sha256_file(output) != manifest["file_sha256"]:
        raise DataValidationError("published Panel keys/content identity is invalid")
    _validate_sidecars(output, manifest)
    return manifest, sha256_file(manifest_path)


def _validate_sidecars(output: Path, manifest: dict) -> None:
    for metadata in manifest["sidecars"].values():
        name = str(metadata["file"])
        if Path(name).name != name or sha256_file(output.parent / name) != metadata["file_sha256"]:
            raise DataValidationError("published Panel sidecar identity is invalid")


def _calendar_dates(output: Path, manifest: dict, start: str, end: str) -> list[str]:
    calendar = pd.read_csv(output.parent / manifest["sidecars"]["trade_calendar"]["file"], dtype=str)
    raw_dates = calendar["cal_date"].str.replace("-", "", regex=False)
    parsed = pd.to_datetime(raw_dates, format="%Y%m%d", errors="coerce")
    if parsed.isna().any():
        raise DataValidationError("trade_calendar contains invalid dates")
    mask = raw_dates.between(start, end)
    if "is_open" in calendar:
        mask &= calendar["is_open"].eq("1")
    dates = sorted(set(raw_dates.loc[mask]))
    if not dates:
        raise DataValidationError("moneyflow enrichment range has no open trading dates")
    return dates


def _open_stage(path: Path, start: str, end: str, field: str) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA cache_size=-65536")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    connection.execute(
        "CREATE TABLE IF NOT EXISTS raw_values (ts_code TEXT, trade_date TEXT, value REAL, "
        "PRIMARY KEY(ts_code,trade_date))"
    )
    connection.execute("CREATE TABLE IF NOT EXISTS completed (trade_date TEXT PRIMARY KEY, rows INTEGER)")
    expected = json.dumps(
        {"version": 2, "source": f"tushare.{RAW_DAILY_FIELDS[field][0]}", "field": field, "start": start, "end": end},
        sort_keys=True,
    )
    prior = connection.execute("SELECT value FROM metadata WHERE key='contract'").fetchone()
    if prior is not None and prior[0] != expected:
        connection.close()
        raise DataValidationError("moneyflow staging contract differs; cannot reuse this checkpoint")
    connection.execute("INSERT OR IGNORE INTO metadata VALUES ('contract',?)", (expected,))
    connection.commit()
    return connection


def _fetch_dates(connection, dates, fetch_day, *, field: str, progress_every: int, quiet: bool) -> None:
    done = {row[0] for row in connection.execute("SELECT trade_date FROM completed")}
    for number, date in enumerate(dates, start=1):
        if date not in done:
            frame = normalize_raw_field(fetch_day(date), field=field, trade_date=date)
            if frame.empty:
                raise DataValidationError("moneyflow enrichment cannot checkpoint an empty market date")
            records = [
                (code, day, None if pd.isna(value) else float(value))
                for code, day, value in frame.itertuples(index=False, name=None)
            ]
            with connection:
                connection.executemany("INSERT INTO raw_values VALUES (?,?,?)", records)
                connection.execute("INSERT INTO completed VALUES (?,?)", (date, len(records)))
        if not quiet and (number == 1 or number % progress_every == 0 or number == len(dates)):
            print(f"{field}_fetch completed={number} total={len(dates)} date={date}", flush=True)


def _lookup(connection, frame: pd.DataFrame, start: str, end: str, field: str) -> tuple[np.ndarray, int]:
    dates = pd.to_datetime(frame["trade_date"], errors="raise").dt.strftime("%Y%m%d")
    in_range = dates.between(start, end).to_numpy()
    codes = frame["stock_code"].astype(str)
    wanted = set(zip(codes.loc[in_range], dates.loc[in_range]))
    selected_codes = sorted({key[0] for key in wanted}, key=str.casefold)
    found = {}
    for offset in range(0, len(selected_codes), 32):
        chunk = selected_codes[offset : offset + 32]
        placeholders = ",".join("?" for _ in chunk)
        query = (
            f"SELECT ts_code,trade_date,value FROM raw_values WHERE ts_code IN ({placeholders}) "
            "AND trade_date>=? AND trade_date<=?"
        )
        for code, day, value in connection.execute(query, [*chunk, start, end]):
            if (code, day) in wanted:
                found[(code, day)] = value
    if field in frame:
        values = frame[field].to_numpy(dtype=float, copy=True)
    else:
        values = np.full(len(frame), np.nan)
    positions = np.flatnonzero(in_range)
    for position in positions:
        value = found.get((codes.iloc[position], dates.iloc[position]))
        values[position] = np.nan if value is None else value
    return values, int(in_range.sum())


def _rewrite(output: Path, candidate: Path, connection, start: str, end: str, field: str) -> dict:
    matched = requested = rows = 0
    writer = None
    with pq.ParquetFile(output) as original:
        preserved = [name for name in original.schema_arrow.names if name != field]
        try:
            for batch in original.iter_batches(batch_size=_BATCH_ROWS):
                frame = batch.to_pandas()
                values, request_count = _lookup(connection, frame, start, end, field)
                requested += request_count
                dates = (
                    pd.to_datetime(frame["trade_date"], errors="raise")
                    .dt.strftime("%Y%m%d")
                    .between(start, end)
                    .to_numpy()
                )
                matched += int(np.isfinite(values[dates]).sum())
                table = pa.Table.from_batches([batch])
                array = pa.array(values, type=pa.float64(), from_pandas=True)
                index = table.schema.get_field_index(field)
                table = table.append_column(field, array) if index < 0 else table.set_column(index, field, array)
                if writer is None:
                    writer = pq.ParquetWriter(candidate, table.schema, compression="snappy")
                writer.write_table(table, row_group_size=len(table))
                rows += len(table)
        finally:
            if writer is not None:
                writer.close()
    _verify_preserved(output, candidate, preserved)
    return {
        "rows": rows,
        "requested_price_rows": requested,
        "matched_non_null_rows": matched,
        "preserved_columns": preserved,
    }


def _verify_preserved(output: Path, candidate: Path, columns: list[str]) -> None:
    with pq.ParquetFile(output) as original, pq.ParquetFile(candidate) as enriched:
        if original.metadata.num_rows != enriched.metadata.num_rows:
            raise DataValidationError("enrichment changed Panel row count")
        if original.metadata.num_rows == 0:
            raise DataValidationError("cannot enrich an empty Panel")
        for index, before in enumerate(original.iter_batches(batch_size=_BATCH_ROWS)):
            after = enriched.read_row_group(index, columns=columns)
            old = pa.Table.from_batches([before]).select(columns)
            if old.schema != after.schema:
                raise DataValidationError("enrichment changed original column types")
            pd.testing.assert_frame_equal(old.to_pandas(), after.to_pandas(), check_exact=True, check_dtype=True)
        if index + 1 != enriched.metadata.num_row_groups:
            raise DataValidationError("enrichment changed original row order/grouping")


def _enriched_manifest(original: dict, candidate: Path, start: str, end: str, verification: dict, field: str) -> dict:
    result = json.loads(json.dumps(original))
    with pq.ParquetFile(candidate) as reader:
        columns = list(reader.schema_arrow.names)
    result["columns"] = columns
    result["file_sha256"] = sha256_file(candidate)
    if "content_sha256" in result:
        result["content_sha256"] = result["file_sha256"]
    result["created_at_utc"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    source = result["source_config"]
    source["columns"] = columns
    source.setdefault("field_sources", {})[field] = {
        "source_provider": "tushare",
        "source_table": RAW_DAILY_FIELDS[field][0],
        "unit": RAW_DAILY_FIELDS[field][1],
        "start_date": start,
        "end_date": end,
        "matched_non_null_rows": verification["matched_non_null_rows"],
        "requested_price_rows": verification["requested_price_rows"],
    }
    result.setdefault("provenance", {})["enrichment_parent_dataset_id"] = original["dataset_id"]
    result["source_config_hash"] = source_config_hash(result)
    result["semantic_fingerprint"] = semantic_fingerprint(result)
    result["dataset_id"] = dataset_id_for_manifest(result)
    result["canonical_manifest_sha256"] = canonical_manifest_hash(result)
    validate_manifest_identity_contract(result)
    return result


def _publish(output: Path, candidate: Path, new_manifest: dict, old_manifest: dict, manifest_sha: str) -> None:
    path = output.with_suffix(".manifest.json")
    if sha256_file(output) != old_manifest["file_sha256"] or sha256_file(path) != manifest_sha:
        raise DataValidationError("published Panel changed during enrichment; publication refused")
    _validate_sidecars(output, old_manifest)
    backup = candidate.with_suffix(".original")
    staged_manifest = candidate.with_suffix(".manifest.json")
    published = False
    cleanup_backup = True
    try:
        try:
            os.link(output, backup)
        except OSError:
            shutil.copy2(output, backup)
        staged_manifest.write_text(
            json.dumps(new_manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        os.replace(candidate, output)
        published = True
        os.replace(staged_manifest, path)
    except Exception:
        if published:
            try:
                os.replace(backup, output)
            except OSError as exc:
                cleanup_backup = False
                raise DataValidationError(f"enrichment rollback failed; original retained at {backup}") from exc
        raise
    finally:
        if cleanup_backup:
            staged_manifest.unlink(missing_ok=True)
            backup.unlink(missing_ok=True)


def enrich_raw_field(args, *, output: Path, fetch_day, field: str) -> dict:
    if field not in RAW_DAILY_FIELDS:
        raise DataValidationError("unsupported raw daily field")
    started = time.perf_counter()
    start, end = _day(args.start_date), _day(args.end_date)
    manifest, manifest_sha = _read_source(output)
    if start > end or end > _day(manifest["max_trade_date"]):
        raise DataValidationError("enrichment dates exceed the published price-data cutoff")
    dates = _calendar_dates(output, manifest, start, end)
    result = {
        "source_table": RAW_DAILY_FIELDS[field][0],
        "mode": "enrich-moneyflow" if field == MONEYFLOW_FIELD else f"enrich-{field.replace('_', '-')}",
        "output": str(output),
        "rows": manifest["rows"],
        "stocks": manifest["stocks"],
        "min_trade_date": manifest["min_trade_date"],
        "max_trade_date": manifest["max_trade_date"],
        "duplicate_keys": 0,
        "manifest": str(output.with_suffix(".manifest.json")),
        "request_count": len(dates),
        "added_columns": [field],
        "dry_run": bool(args.dry_run),
    }
    if not args.dry_run:
        stage = output.with_name(f".{output.stem}.raw-{field}-v2-{start}-{end}.sqlite")
        candidate = output.with_name(f".{output.name}.{field}-{os.getpid()}-{time.time_ns()}.tmp")
        connection = _open_stage(stage, start, end, field)
        try:
            _fetch_dates(
                connection,
                dates,
                fetch_day,
                field=field,
                progress_every=max(1, int(args.progress_every)),
                quiet=args.quiet,
            )
            verification = _rewrite(output, candidate, connection, start, end, field)
            if verification["rows"] != manifest["rows"]:
                raise DataValidationError("enrichment changed published row statistics")
            new_manifest = _enriched_manifest(manifest, candidate, start, end, verification, field)
            _publish(output, candidate, new_manifest, manifest, manifest_sha)
            result.update(
                verify={**verification, "base_columns_exact": True},
                dataset_id=new_manifest["dataset_id"],
                checkpoint=str(stage),
            )
        finally:
            connection.close()
            candidate.unlink(missing_ok=True)
    result["elapsed_sec"] = round(time.perf_counter() - started, 3)
    if args.json_out:
        report = Path(args.json_out)
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def enrich_moneyflow(args, *, output: Path, fetch_day) -> dict:
    return enrich_raw_field(args, output=output, fetch_day=fetch_day, field=MONEYFLOW_FIELD)
