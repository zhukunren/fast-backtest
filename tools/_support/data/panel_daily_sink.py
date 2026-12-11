"""Bounded bucket segments and streaming stock/date merges for the daily updater."""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from core.exceptions import DataValidationError
from data.incomplete_ohlcv import apply_incomplete_ohlcv_policy
from data.local_source import _coerce_trade_date_series
from data.panel_contract import PANEL_CONTRACT
from tools._support.data.panel_build_stats import StatsAccumulator
from tools._support.data.panel_online_io import merge_frames
from tools._support.data.panel_online_stream import iter_merged_panel

ROW_GROUP_ROWS = 65_536
SEGMENT_ROWS = 1_048_576


def merge_daily_frames(old: pd.DataFrame, new: pd.DataFrame, *, preserve_keys=False) -> pd.DataFrame:
    for frame in (old, new):
        if not frame.empty and frame.duplicated(["stock_code", "trade_date"]).any():
            raise DataValidationError("daily input contains duplicate stock/date keys")
    if preserve_keys and not new.empty:
        keys = pd.MultiIndex.from_frame(old[["stock_code", "trade_date"]])
        new = new.loc[pd.MultiIndex.from_frame(new[["stock_code", "trade_date"]]).isin(keys)].copy()
    limits = {"up_limit", "down_limit"}
    if not old.empty and not new.empty and limits.issubset(old.columns) and limits.issubset(new.columns):
        matched = old.set_index(["stock_code", "trade_date"]).reindex(
            pd.MultiIndex.from_frame(new[["stock_code", "trade_date"]])
        )
        keep = (
            new[["up_limit", "down_limit"]].isna().any(axis=1).to_numpy()
            & matched[["up_limit", "down_limit"]].notna().all(axis=1).to_numpy()
        )
        new = new.copy()
        for column in ("up_limit", "down_limit"):
            new.loc[keep, column] = matched[column].to_numpy()[keep]
    if old.empty or new.empty:
        merged = merge_frames(old, new)
    else:
        columns = list(dict.fromkeys([*old.columns, *new.columns]))
        merged = (
            new.set_index(["stock_code", "trade_date"])
            .combine_first(old.set_index(["stock_code", "trade_date"]))
            .reset_index()
        )
        merged = merged.reindex(columns=columns).sort_values(
            ["stock_code", "trade_date"], kind="mergesort", ignore_index=True
        )
    if not new.empty and {"stock_name", "stock_name_source"}.issubset(new.columns):
        resolved_missing = new["stock_name_source"].isin(("tushare.namechange", "tushare.namechange.conflict")) & (
            new["stock_name"].isna()
        )
        missing_keys = new.loc[resolved_missing, ["stock_code", "trade_date"]]
        if not missing_keys.empty:
            mask = pd.MultiIndex.from_frame(merged[["stock_code", "trade_date"]]).isin(
                pd.MultiIndex.from_frame(missing_keys)
            )
            merged.loc[mask, "stock_name"] = pd.NA
    for field in ("up_limit", "down_limit"):
        if field in merged and (merged[field].dropna() <= 0).any():
            raise DataValidationError(f"invalid {field} in merged panel")
    return merged


def merge_daily_batches(old, new, *, columns, preserve_keys=False):
    """Update matched rows and insert new sorted keys without sorting old rows."""
    old_keys = pd.MultiIndex.from_frame(old[["stock_code", "trade_date"]])
    new_keys = pd.MultiIndex.from_frame(new[["stock_code", "trade_date"]])
    positions = old_keys.get_indexer(new_keys)
    matched = positions >= 0
    current = old.reindex(columns=columns).reset_index(drop=True)
    if matched.any():
        changed = merge_daily_frames(old.iloc[positions[matched]], new.loc[matched])
        for column in columns:
            if column in changed:
                current.iloc[positions[matched], current.columns.get_loc(column)] = changed[column].to_numpy()
    if preserve_keys or matched.all():
        return current
    added = new.loc[~matched].reindex(columns=columns)
    insert_at = old_keys.searchsorted(new_keys[~matched], side="left") + np.arange(len(added))
    order = np.empty(len(current) + len(added), dtype=np.int64)
    original = np.ones(len(order), dtype=bool)
    original[insert_at] = False
    order[original] = np.arange(len(current))
    order[insert_at] = len(current) + np.arange(len(added))
    return pd.concat([current, added], ignore_index=True).iloc[order].reset_index(drop=True)


def stock_schema(columns: list[str], *, existing: pa.Schema | None = None) -> pa.Schema:
    fields = []
    for column in columns:
        if existing is not None and column in existing.names:
            dtype = existing.field(column).type
        elif column == "trade_date":
            dtype = pa.timestamp("ns")
        elif column in {"stock_code", "stock_name", "stock_name_source"}:
            dtype = pa.string()
        else:
            dtype = pa.float64()
        fields.append(pa.field(column, dtype))
    return pa.schema(fields)


class _BucketSegments:
    """Share a byte budget across all buckets and cap open writer metadata."""

    def __init__(self, root, schema, *, buffer_bytes, segment_rows=SEGMENT_ROWS, max_writers=16):
        self.root, self.schema = root, schema
        self.buffer_bytes, self.segment_rows = max(1, buffer_bytes), max(1, segment_rows)
        self.max_writers = max_writers
        self.buffers, self.sizes, self.rows = {}, {}, {}
        self.writers = OrderedDict()
        self.sequences = {}
        self.buffered_bytes = self.peak_buffer_bytes = self.files_created = 0
        self.closed = False

    def append(self, prefix, source_flag, table):
        if self.closed:
            raise RuntimeError("bucket segment writer is closed")
        if not table.num_rows:
            return
        key = (str(prefix), str(source_flag))
        size = table.get_total_buffer_size()
        if size > self.buffer_bytes:
            self._flush(key)
            self._write(key, table)
            return
        while self.buffered_bytes + size > self.buffer_bytes:
            largest = max(self.sizes, key=lambda item: (self.sizes[item], item))
            self._flush(largest)
        self.buffers.setdefault(key, []).append(table)
        self.sizes[key] = self.sizes.get(key, 0) + size
        self.rows[key] = self.rows.get(key, 0) + table.num_rows
        self.buffered_bytes += size
        self.peak_buffer_bytes = max(self.peak_buffer_bytes, self.buffered_bytes)
        if self.rows[key] >= ROW_GROUP_ROWS:
            self._flush(key)

    def _flush(self, key):
        tables = self.buffers.pop(key, None)
        if not tables:
            return
        self.buffered_bytes -= self.sizes.pop(key)
        self.rows.pop(key)
        self._write(key, pa.concat_tables(tables))

    def _write(self, key, table):
        offset = 0
        while offset < table.num_rows:
            if key not in self.writers:
                if len(self.writers) >= self.max_writers:
                    _, state = self.writers.popitem(last=False)
                    state["writer"].close()
                directory = self.root / key[0].replace(".", "_")
                directory.mkdir(parents=True, exist_ok=True)
                sequence = self.sequences.get(key, 0)
                self.sequences[key] = sequence + 1
                writer = pq.ParquetWriter(
                    directory / f"{key[1]}-{sequence:06d}.parquet", self.schema, compression="snappy"
                )
                self.writers[key] = {"writer": writer, "rows": 0}
                self.files_created += 1
            state = self.writers[key]
            self.writers.move_to_end(key)
            count = min(table.num_rows - offset, self.segment_rows - state["rows"])
            state["writer"].write_table(table.slice(offset, count), row_group_size=ROW_GROUP_ROWS)
            state["rows"] += count
            offset += count
            if state["rows"] >= self.segment_rows:
                state["writer"].close()
                del self.writers[key]

    def close(self, *, discard=False):
        if self.closed:
            return
        error = None
        try:
            if not discard:
                for key in sorted(self.buffers):
                    self._flush(key)
        except BaseException as exc:
            error = exc
        for state in self.writers.values():
            try:
                state["writer"].close()
            except BaseException as exc:
                error = error or exc
        self.writers.clear()
        self.buffers.clear()
        self.sizes.clear()
        self.rows.clear()
        self.buffered_bytes = 0
        self.closed = True
        if error is not None:
            raise error


class _PanelWriter:
    """Write canonical frames in bounded row groups without sorting them again."""

    def __init__(self, path, schema, *, buffer_bytes, policy):
        self.schema, self.policy = schema, policy
        self.buffer_bytes = buffer_bytes
        self.writer = pq.ParquetWriter(path, schema, compression="snappy")
        self.tables = []
        self.buffered_bytes = self.buffered_rows = 0
        self.previous_key = None
        self.accumulator = StatsAccumulator(schema.names, incomplete_ohlcv_policy=policy)
        self.coverage = {"names_missing": 0, "fields_missing": {}}

    def append(self, frame):
        if frame.empty:
            return
        frame = frame.reindex(columns=self.schema.names)
        if (
            frame["trade_date"].isna().any()
            or frame["stock_code"].isna().any()
            or not PANEL_CONTRACT.stock_date_keys_are_sorted_unique(frame)
        ):
            raise DataValidationError("merged panel contains invalid, duplicate or unsorted stock/date keys")
        first = (str(frame.stock_code.iloc[0]), frame.trade_date.iloc[0])
        if self.previous_key is not None and self.previous_key >= first:
            raise DataValidationError("merged panel keys overlap across output batches")
        self.previous_key = (str(frame.stock_code.iloc[-1]), frame.trade_date.iloc[-1])
        frame, _ = apply_incomplete_ohlcv_policy(frame, policy=self.policy, source="tools.update_panel_online")
        self.accumulator.add(frame)
        if "stock_name" in frame:
            self.coverage["names_missing"] += int(frame["stock_name"].isna().sum())
        for column in self.schema.names:
            self.coverage["fields_missing"][column] = self.coverage["fields_missing"].get(column, 0) + int(
                frame[column].isna().sum()
            )
        table = pa.Table.from_pandas(frame, schema=self.schema, preserve_index=False)
        size = table.get_total_buffer_size()
        if self.buffered_bytes + size > self.buffer_bytes:
            self.flush()
        if size > self.buffer_bytes:
            self.writer.write_table(table, row_group_size=ROW_GROUP_ROWS)
        else:
            self.tables.append(table)
            self.buffered_bytes += size
            self.buffered_rows += table.num_rows
            if self.buffered_rows >= ROW_GROUP_ROWS:
                self.flush()

    def flush(self):
        if self.tables:
            self.writer.write_table(pa.concat_tables(self.tables), row_group_size=ROW_GROUP_ROWS)
            self.tables.clear()
            self.buffered_bytes = self.buffered_rows = 0

    def close(self, *, discard=False):
        try:
            if not discard:
                self.flush()
        finally:
            self.tables.clear()
            self.writer.close()


class DailyBucketSink:
    """Spool date batches into large segments; materialize only bounded leaves."""

    def __init__(
        self,
        root: Path,
        *,
        columns: list[str],
        max_bucket_rows: int = 200_000,
        existing_schema: pa.Schema | None = None,
        buffer_bytes: int = 64 * 1024**2,
        segment_rows: int = SEGMENT_ROWS,
    ):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.columns = columns
        self.max_bucket_rows = max(100, int(max_bucket_rows))
        self.buffer_bytes = max(1, int(buffer_bytes))
        self.segment_rows = segment_rows
        self.schema = stock_schema(columns, existing=existing_schema)
        self.input_rows = self.processed_rows = 0
        self.spool = _BucketSegments(root, self.schema, buffer_bytes=self.buffer_bytes, segment_rows=segment_rows)
        self.peak_buffer_bytes = self.temporary_files = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close(discard=exc_type is not None)

    def close(self, *, discard=False):
        self.spool.close(discard=discard)
        self.peak_buffer_bytes = max(self.peak_buffer_bytes, self.spool.peak_buffer_bytes)
        self.temporary_files = max(self.temporary_files, self.spool.files_created)

    @staticmethod
    def _parts(table, length):
        prefixes = pc.utf8_slice_codeunits(table.column("stock_code"), start=0, stop=length)
        for prefix in sorted(pc.unique(prefixes).to_pylist(), key=str.casefold):
            yield prefix, table.filter(pc.equal(prefixes, prefix))

    def append(self, frame: pd.DataFrame, *, incoming: bool) -> None:
        if frame.empty:
            return
        work = frame.reset_index(drop=True).copy()
        work["stock_code"] = work["stock_code"].astype("string").str.strip().str.upper()
        work["trade_date"] = _coerce_trade_date_series(work["trade_date"])
        work = work.reindex(columns=self.schema.names)
        for field in self.schema:
            if pa.types.is_timestamp(field.type):
                work[field.name] = pd.to_datetime(work[field.name])
            elif pa.types.is_string(field.type) or pa.types.is_large_string(field.type):
                work[field.name] = work[field.name].astype("string")
        table = pa.Table.from_pandas(work, schema=self.schema, preserve_index=False)
        for prefix, part in self._parts(table, 2):
            self.spool.append(prefix, int(incoming), part)
        self.input_rows += len(frame)

    def _split_file(self, path, prefix, spool):
        with pq.ParquetFile(path) as source:
            for batch in source.iter_batches(batch_size=min(self.max_bucket_rows, ROW_GROUP_ROWS), use_threads=False):
                for subprefix, part in self._parts(pa.Table.from_batches([batch]), len(prefix) + 1):
                    if subprefix == prefix:
                        raise DataValidationError(f"single-symbol history exceeds memory row budget: {prefix}")
                    spool.append(subprefix, path.name[0], part)

    def _leaves(self, directory: Path, prefix: str):
        files = sorted(directory.glob("*.parquet"), key=lambda path: path.name.casefold())
        count = sum(pq.read_metadata(path).num_rows for path in files)
        if count <= self.max_bucket_rows:
            if files:
                yield files
            return
        spool = _BucketSegments(
            directory, self.schema, buffer_bytes=max(1, self.buffer_bytes // 2), segment_rows=self.segment_rows
        )
        try:
            for path in files:
                self._split_file(path, prefix, spool)
                path.unlink()
            spool.close()
        except BaseException:
            spool.close(discard=True)
            raise
        self.peak_buffer_bytes = max(self.peak_buffer_bytes, spool.peak_buffer_bytes)
        self.temporary_files += spool.files_created
        for child in sorted(
            (path for path in directory.iterdir() if path.is_dir()), key=lambda path: path.name.casefold()
        ):
            yield from self._leaves(child, child.name.replace("_", "."))

    def iter_frames(self, *, names=None, preserve_keys=False):
        self.close()
        directories = sorted(
            (path for path in self.root.iterdir() if path.is_dir()), key=lambda path: path.name.casefold()
        )
        for directory in directories:
            for files in self._leaves(directory, directory.name):
                groups = []
                for flag in ("0", "1"):
                    paths = [path for path in files if path.name.startswith(flag + "-")]
                    groups.append(
                        pq.read_table(paths, use_threads=False).to_pandas()
                        if paths
                        else pd.DataFrame(columns=self.schema.names)
                    )
                old, new = groups
                self.processed_rows += len(old) + len(new)
                if names is not None and not new.empty:
                    new = names.align(new)
                yield merge_daily_frames(old, new, preserve_keys=preserve_keys)

    def finish(
        self,
        panel_path: Path,
        *,
        policy: str,
        preserve_keys: bool = False,
        names=None,
        progress=None,
        existing_path=None,
    ):
        frames = self.iter_frames(names=names, preserve_keys=preserve_keys if existing_path is None else False)
        if existing_path is not None:
            frames = iter_merged_panel(
                existing_path,
                frames,
                incoming_rows=self.input_rows,
                merge_batch=lambda old, new: merge_daily_batches(
                    old, new, columns=self.columns, preserve_keys=preserve_keys
                ),
                preserve_keys=preserve_keys,
                max_batch_rows=self.max_bucket_rows,
                progress=progress,
            )
        writer = _PanelWriter(panel_path, self.schema, buffer_bytes=max(1, self.buffer_bytes // 2), policy=policy)
        try:
            for frame in frames:
                writer.append(frame)
                if progress and existing_path is None:
                    progress("merging", completed=self.processed_rows, total=self.input_rows, unit="rows")
            writer.close()
        except BaseException:
            writer.close(discard=True)
            raise
        finally:
            frames.close()
        return writer.accumulator.snapshot(), writer.coverage
