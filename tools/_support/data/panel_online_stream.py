"""Bounded reads and publication for an incremental, stock-major Panel."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from core.exceptions import DataSourceError, DataValidationError
from core.logging import log_warn
from data.incomplete_ohlcv import IncompleteOhlcvDataError, attach_incomplete_ohlcv_diagnostic
from data.panel_contract import PANEL_CONTRACT
from tools._support.data.panel_build_outputs import normalize_panel_frame
from tools._support.data.panel_build_sources import manifest_path
from tools._support.data.panel_build_stats import REQUIRED_COLUMNS, StatsAccumulator
from tools._support.data.panel_online_io import merge_frames

BATCH_ROWS = 65_536


def _sorted_frames(frames):
    previous = None
    for frame in frames:
        if frame.empty:
            continue
        if not pd.api.types.is_datetime64_any_dtype(frame["trade_date"].dtype):
            frame = frame.copy(deep=False)
            frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="raise")
        if frame["trade_date"].isna().any() or frame["stock_code"].isna().any():
            raise DataValidationError("sorted merge input contains missing stock/date keys")
        if not PANEL_CONTRACT.stock_date_keys_are_sorted_unique(frame):
            raise DataValidationError("sorted merge input contains duplicate or unsorted stock/date keys")
        first = (str(frame["stock_code"].iloc[0]), frame["trade_date"].iloc[0])
        if previous is not None and previous >= first:
            raise DataValidationError("sorted merge input contains duplicate or unsorted keys across batches")
        previous = (str(frame["stock_code"].iloc[-1]), frame["trade_date"].iloc[-1])
        yield frame


def _last_key(frame):
    return str(frame["stock_code"].iloc[-1]), frame["trade_date"].iloc[-1]


def _through_key(frame, key):
    return int(pd.MultiIndex.from_frame(frame[["stock_code", "trade_date"]]).get_slice_bound(key, "right"))


def iter_merged_panel(
    existing_path,
    incoming_frames,
    *,
    incoming_rows,
    merge_batch,
    preserve_keys=False,
    max_batch_rows=200_000,
    batch_rows=BATCH_ROWS,
    progress=None,
):
    """Merge bounded sorted ranges, reading old history once without sorting it."""
    with pq.ParquetFile(existing_path) as source:
        total = source.metadata.num_rows + incoming_rows
        history = _sorted_frames(
            batch.to_pandas()
            for batch in source.iter_batches(batch_size=min(batch_rows, max_batch_rows), use_threads=False)
        )
        incoming = _sorted_frames(incoming_frames)
        old, new = next(history, None), next(incoming, None)
        completed = reported = 0
        while old is not None or new is not None:
            if old is None:
                completed += len(new)
                if not preserve_keys:
                    yield new
                new = next(incoming, None)
            elif new is None:
                completed += len(old)
                yield old
                old = next(history, None)
            else:
                boundary = min(_last_key(old), _last_key(new))
                old_end, new_end = _through_key(old, boundary), _through_key(new, boundary)
                old_part, new_part = old.iloc[:old_end], new.iloc[:new_end]
                completed += old_end + new_end
                if old_part.empty:
                    if not preserve_keys:
                        yield new_part
                elif new_part.empty:
                    yield old_part
                else:
                    yield merge_batch(old_part, new_part)
                old = old.iloc[old_end:] if old_end < len(old) else next(history, None)
                new = new.iloc[new_end:] if new_end < len(new) else next(incoming, None)
            if progress and (completed - reported >= batch_rows or completed == total):
                progress("merging", completed=completed, total=total, unit="rows")
                reported = completed


def load_existing_metadata(output: Path) -> tuple[list[str], dict[str, object]]:
    metadata_path = manifest_path(output)
    if not output.is_file() or not metadata_path.is_file():
        raise DataSourceError("增量更新需要现有 Panel 和 manifest；请先构建本地行情")
    try:
        manifest = json.loads(metadata_path.read_text(encoding="utf-8"))
        with pq.ParquetFile(output) as source:
            columns = source.schema_arrow.names
            rows = source.metadata.num_rows
    except Exception as exc:
        raise DataSourceError(f"现有 Panel 元数据读取失败: {exc}") from exc
    if not isinstance(manifest, dict):
        raise DataValidationError(f"Panel manifest 格式无效: {metadata_path}")
    missing = sorted(set(REQUIRED_COLUMNS) - set(columns), key=str.casefold)
    if missing:
        raise DataValidationError(f"panel 缺少必要列: {missing}")
    if not rows:
        raise DataSourceError("现有 Panel 为空，无法增量更新")
    return columns, manifest


def _normalize_batch(frame: pd.DataFrame, *, policy: str) -> pd.DataFrame:
    try:
        return normalize_panel_frame(frame, incomplete_ohlcv_policy=policy)
    except IncompleteOhlcvDataError as exc:
        # A batch can be entirely incomplete while the dataset has valid rows.
        if policy != "drop_warn" or not exc.diagnostic.all_rows_invalid:
            raise
        log_warn(f"[OHLCV_INCOMPLETE] {json.dumps(exc.diagnostic.to_dict(), ensure_ascii=True, sort_keys=True)}")
        return attach_incomplete_ohlcv_diagnostic(frame.iloc[:0].copy(), exc.diagnostic)


def _history_stocks(source, *, policy, accumulator, progress, batch_rows):
    carry = None
    completed = 0
    kept = 0
    last_code = None
    total = source.metadata.num_rows
    for batch in source.iter_batches(batch_size=batch_rows, use_threads=False):
        frame = _normalize_batch(batch.to_pandas(), policy=policy)
        accumulator.add_incomplete_ohlcv(frame)
        kept += len(frame)
        completed += batch.num_rows
        if progress:
            progress("merging", completed=completed, total=total, unit="rows")
        if frame.empty:
            continue
        if carry is not None:
            frame = pd.concat([carry, frame], ignore_index=True)
            carry = None
        if not frame["stock_code"].is_monotonic_increasing:
            raise DataValidationError("历史 Panel 的股票行序不连续，无法分批合并；请重新构建本地行情")
        groups = iter(frame.groupby("stock_code", sort=False))
        current = next(groups)
        for following in groups:
            code, stock_frame = current
            if last_code is not None and code <= last_code:
                raise DataValidationError("历史 Panel 的股票行序不连续，无法分批合并")
            yield str(code), stock_frame
            last_code = code
            current = following
        carry = current[1].copy()
    if not kept:
        raise DataSourceError("现有 Panel 没有有效行情，无法增量更新")
    if carry is not None:
        code = str(carry["stock_code"].iloc[0])
        if last_code is not None and code <= last_code:
            raise DataValidationError("历史 Panel 的股票行序不连续，无法分批合并")
        yield code, carry


def _merged_stocks(history, incoming):
    old = next(history, None)
    new = next(incoming, None)
    while old is not None or new is not None:
        if new is None or (old is not None and old[0] < new[0]):
            yield (
                old[1]
                .drop_duplicates(["stock_code", "trade_date"], keep="last")
                .sort_values("trade_date", kind="mergesort")
            )
            old = next(history, None)
        elif old is None or new[0] < old[0]:
            yield new[1].drop_duplicates(["stock_code", "trade_date"], keep="last")
            new = next(incoming, None)
        else:
            yield merge_frames(old[1], new[1])
            old = next(history, None)
            new = next(incoming, None)


def _output_schema(source_schema, incoming, columns, *, policy):
    empty = source_schema.empty_table().to_pandas()
    for name in columns:
        if name not in empty:
            empty[name] = incoming[name].iloc[:0]
    schema = pa.Schema.from_pandas(_normalize_batch(empty, policy=policy), preserve_index=False)
    incoming_schema = pa.Schema.from_pandas(incoming, preserve_index=False)
    for index, field in enumerate(schema):
        if pa.types.is_null(field.type):
            fallback = (
                source_schema.field(field.name)
                if field.name in source_schema.names
                else incoming_schema.field(field.name)
            )
            schema = schema.set(index, field.with_type(fallback.type))
    return schema


def verify_streamed_panel(path, *, policy, progress=None, batch_rows=BATCH_ROWS):
    previous_key = None
    with pq.ParquetFile(path) as source:
        accumulator = StatsAccumulator(source.schema_arrow.names, incomplete_ohlcv_policy=policy)
        completed = 0
        for batch in source.iter_batches(batch_size=batch_rows, use_threads=False):
            raw = batch.to_pandas()
            if not PANEL_CONTRACT.stock_date_keys_are_sorted_unique(raw):
                raise DataValidationError("写入的 Panel 存在重复主键或行序错误")
            frame = _normalize_batch(raw, policy=policy)
            if len(frame) != batch.num_rows:
                raise DataValidationError("写入的 Panel 存在不完整行情")
            if not frame.empty:
                first_key = (str(frame["stock_code"].iloc[0]), frame["trade_date"].iloc[0])
                if previous_key is not None and previous_key >= first_key:
                    raise DataValidationError("写入的 Panel 存在跨批次重复主键或行序错误")
                previous_key = (str(frame["stock_code"].iloc[-1]), frame["trade_date"].iloc[-1])
                accumulator.add_incomplete_ohlcv(frame)
                accumulator.add(frame)
            completed += batch.num_rows
            if progress:
                progress("verifying", completed=completed, total=source.metadata.num_rows, unit="rows")
        return accumulator.snapshot()


def stream_incremental_update(
    output: Path,
    incoming: pd.DataFrame,
    *,
    policy: str,
    dry_run: bool,
    verify: bool,
    progress=None,
    batch_rows=BATCH_ROWS,
):
    temporary = output.with_name(f".{output.name}.online-{os.getpid()}-{time.time_ns()}")
    try:
        with pq.ParquetFile(output) as source:
            columns = list(dict.fromkeys([*source.schema_arrow.names, *incoming.columns]))
            accumulator = StatsAccumulator(columns, incomplete_ohlcv_policy=policy)
            normalized_incoming = _normalize_batch(incoming, policy=policy)
            accumulator.add_incomplete_ohlcv(normalized_incoming)
            schema = _output_schema(source.schema_arrow, normalized_incoming, columns, policy=policy)
            history = _history_stocks(
                source, policy=policy, accumulator=accumulator, progress=progress, batch_rows=batch_rows
            )
            incoming_stocks = iter(normalized_incoming.groupby("stock_code", sort=False))
            writer = pq.ParquetWriter(temporary, schema, compression="snappy") if not dry_run else None
            frame = None
            try:
                for frame in _merged_stocks(history, incoming_stocks):
                    frame = _normalize_batch(frame.reindex(columns=columns), policy=policy)
                    accumulator.add(frame)
                    if writer is not None:
                        writer.write_table(pa.Table.from_pandas(frame, schema=schema, preserve_index=False))
            finally:
                if writer is not None:
                    writer.close()
            stats = accumulator.snapshot()
            del frame, history, incoming_stocks, normalized_incoming
        if progress:
            progress("writing")
            progress("verifying")
        verified = (
            verify_streamed_panel(temporary, policy=policy, progress=progress, batch_rows=batch_rows)
            if verify and not dry_run
            else None
        )
        if verified is not None:
            expected, actual = asdict(stats), asdict(verified)
            expected.pop("incomplete_ohlcv")
            actual.pop("incomplete_ohlcv")
            if expected != actual:
                raise DataValidationError("写入的 Panel 与合并结果统计不一致，未发布新行情")
        if not dry_run:
            os.replace(temporary, output)
        return stats, verified
    finally:
        temporary.unlink(missing_ok=True)
