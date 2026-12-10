from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

import tools._support.data.panel_online_stream as streaming
from core.exceptions import DataSourceError, DataValidationError
from tools._support.data.panel_build_outputs import normalize_panel_frame, stats
from tools._support.data.panel_online_io import merge_frames

pytestmark = pytest.mark.unit


def _frame(rows):
    return pd.DataFrame(
        [
            {
                "trade_date": date,
                "stock_code": code,
                "open": value,
                "high": value + 1,
                "low": value - 1,
                "close": value + 0.5,
                "volume": 100.0,
                "amount": 1000.0,
            }
            for code, date, value in rows
        ],
        columns=["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    )


@pytest.mark.parametrize("batch_rows", [1, 2, 4, 100])
@pytest.mark.parametrize("dry_run", [False, True])
def test_streamed_merge_matches_whole_frame_across_boundaries(tmp_path, monkeypatch, batch_rows, dry_run):
    output = tmp_path / "history.parquet"
    existing = _frame(
        [
            ("000001.SZ", "20240102", 10.0),
            ("000001.SZ", "20240103", 11.0),
            ("000001.SZ", "20240103", 12.0),
            ("000001.SZ", "20240104", 13.0),
            ("000003.SZ", "20240102", 20.0),
            ("000003.SZ", "20240103", 21.0),
        ]
    )
    existing["name"] = "Historical name"
    existing.to_parquet(output, index=False, row_group_size=2)
    incoming = _frame(
        [
            ("000003.SZ", "20240102", 99.0),
            ("000002.SZ", "20240102", 30.0),
            ("000001.SZ", "20240103", 88.0),
            ("000004.SZ", "20240103", 45.0),
        ]
    )
    expected = normalize_panel_frame(merge_frames(normalize_panel_frame(existing), normalize_panel_frame(incoming)))
    before = output.read_bytes()
    reader = pd.read_parquet

    def forbid_whole_history(path, *args, **kwargs):
        if str(path) == str(output):
            raise AssertionError("The updater must not load the whole history into pandas")
        return reader(path, *args, **kwargs)

    monkeypatch.setattr(streaming.pd, "read_parquet", forbid_whole_history)
    progress = []
    actual, verified = streaming.stream_incremental_update(
        output,
        incoming,
        policy="drop_warn",
        dry_run=dry_run,
        verify=True,
        batch_rows=batch_rows,
        progress=lambda stage, **details: progress.append((stage, details)),
    )
    oracle = stats(expected)
    for field in ["rows", "stocks", "min_trade_date", "max_trade_date", "duplicate_keys", "columns", "symbol_coverage"]:
        assert getattr(actual, field) == getattr(oracle, field)
    merging = [details for stage, details in progress if stage == "merging"]
    assert merging[-1]["completed"] == len(existing)
    counts = [0, *[item["completed"] for item in merging]]
    assert all(right - left <= batch_rows for left, right in zip(counts, counts[1:]))
    if dry_run:
        assert verified is None
        assert output.read_bytes() == before
    else:
        pd.testing.assert_frame_equal(reader(output), expected)
        assert verified.rows == actual.rows
        assert verified.duplicate_keys == 0
    assert not list(tmp_path.glob(".history.parquet.online-*"))


def test_metadata_reads_no_history_rows(tmp_path, monkeypatch):
    output = tmp_path / "panel.parquet"
    _frame([("000001.SZ", "20240102", 10.0)]).to_parquet(output, index=False)
    output.with_suffix(".manifest.json").write_text(json.dumps({"max_trade_date": "2024-01-02"}))
    monkeypatch.setattr(pd, "read_parquet", lambda *args, **kwargs: pytest.fail("unexpected full read"))
    columns, manifest = streaming.load_existing_metadata(output)
    assert columns == list(_frame([]).columns)
    assert manifest["max_trade_date"] == "2024-01-02"


def test_incomplete_batch_is_dropped_without_losing_valid_other_batches(tmp_path):
    output = tmp_path / "panel.parquet"
    frame = _frame([("000001.SZ", "20240102", 10.0), ("000002.SZ", "20240102", 20.0)])
    frame.loc[0, "close"] = None
    frame.to_parquet(output, index=False)
    actual, _ = streaming.stream_incremental_update(
        output, _frame([]), policy="drop_warn", dry_run=False, verify=True, batch_rows=1
    )
    assert actual.rows == 1
    assert actual.incomplete_ohlcv["input_rows"] == 2
    assert actual.incomplete_ohlcv["dropped_rows"] == 1
    assert pd.read_parquet(output)["stock_code"].tolist() == ["000002.SZ"]


@pytest.mark.parametrize("failure", ["verification", "reject", "all_invalid", "unsorted"])
def test_failure_keeps_existing_file_and_removes_only_staging(tmp_path, monkeypatch, failure):
    output = tmp_path / "panel.parquet"
    frame = _frame([("000002.SZ", "20240102", 20.0), ("000003.SZ", "20240102", 30.0)])
    policy = "drop_warn"
    if failure in {"reject", "all_invalid"}:
        frame["close"] = None
        policy = "reject" if failure == "reject" else "drop_warn"
    if failure == "unsorted":
        frame = frame.iloc[::-1]
    frame.to_parquet(output, index=False)
    before = output.read_bytes()
    if failure == "verification":

        def fail(*args, **kwargs):
            raise DataValidationError("injected verification failure")

        monkeypatch.setattr(streaming, "verify_streamed_panel", fail)
    with pytest.raises((DataSourceError, DataValidationError)):
        streaming.stream_incremental_update(output, _frame([]), policy=policy, dry_run=False, verify=True, batch_rows=1)
    assert output.read_bytes() == before
    assert not list(tmp_path.glob(".panel.parquet.online-*"))


def test_verification_detects_duplicate_keys_across_batches(tmp_path):
    output = tmp_path / "panel.parquet"
    _frame([("000001.SZ", "20240102", 10.0), ("000001.SZ", "20240102", 11.0)]).to_parquet(output, index=False)
    with pytest.raises(DataValidationError, match="跨批次重复主键"):
        streaming.verify_streamed_panel(output, policy="drop_warn", batch_rows=1)


def test_verification_does_not_repair_unsorted_rows(tmp_path):
    output = tmp_path / "panel.parquet"
    frame = normalize_panel_frame(_frame([("000001.SZ", "20240102", 10.0), ("000002.SZ", "20240102", 11.0)]))
    frame.iloc[::-1].to_parquet(output, index=False)
    with pytest.raises(DataValidationError, match="行序错误"):
        streaming.verify_streamed_panel(output, policy="drop_warn", batch_rows=100)


def test_daily_bucket_merge_stays_bounded_and_matches_a_sorted_oracle(tmp_path, monkeypatch):
    import pyarrow.parquet as pq

    from tools._support.data.panel_daily_sink import DailyBucketSink
    from tools._support.data.panel_daily_sources import DEFAULT_STOCK_COLUMNS

    sink = DailyBucketSink(tmp_path / "buckets", columns=list(DEFAULT_STOCK_COLUMNS), max_bucket_rows=100)
    rows = [(f"{code:06d}.SZ", date, 10.0) for code in range(360) for date in ("20240104", "20240102", "20240103")]
    expected = normalize_panel_frame(_frame(rows)).reindex(columns=DEFAULT_STOCK_COLUMNS)
    for date in ("20240104", "20240102", "20240103"):
        sink.append(expected.loc[expected.trade_date.eq(pd.Timestamp(date))].iloc[::-1], incoming=True)
    read = pq.read_table

    def bounded(path, *args, **kwargs):
        paths = path if isinstance(path, list) else [path]
        assert sum(pq.read_metadata(item).num_rows for item in paths) <= 100
        return read(path, *args, **kwargs)

    monkeypatch.setattr(pq, "read_table", bounded)
    output = tmp_path / "daily.parquet"
    stats, _ = sink.finish(output, policy="reject")
    pd.testing.assert_frame_equal(read(output).to_pandas(), expected, check_dtype=False)
    assert stats.rows == len(expected) and stats.duplicate_keys == 0


def test_daily_bucket_rejects_duplicate_inputs_and_single_symbol_budget_overflow(tmp_path):
    from tools._support.data.panel_daily_sink import DailyBucketSink
    from tools._support.data.panel_daily_sources import DEFAULT_STOCK_COLUMNS

    for label, rows in (
        ("duplicate", [("000001.SZ", "20240102", 10.0)] * 2),
        ("budget", [("000001.SZ", date, 10.0) for date in pd.bdate_range("20240102", periods=150)]),
    ):
        sink = DailyBucketSink(tmp_path / label, columns=list(DEFAULT_STOCK_COLUMNS), max_bucket_rows=100)
        sink.append(_frame(rows).reindex(columns=DEFAULT_STOCK_COLUMNS), incoming=True)
        with pytest.raises(DataValidationError):
            sink.finish(tmp_path / f"{label}.parquet", policy="reject")


def test_bucket_segments_share_a_byte_budget_and_coalesce_date_files(tmp_path):
    import pyarrow.parquet as pq

    from tools._support.data.panel_daily_sink import DailyBucketSink
    from tools._support.data.panel_daily_sources import DEFAULT_STOCK_COLUMNS

    sink = DailyBucketSink(
        tmp_path / "buckets",
        columns=list(DEFAULT_STOCK_COLUMNS),
        buffer_bytes=16_384,
        segment_rows=1000,
        max_bucket_rows=10_000,
    )
    for date in pd.bdate_range("20200101", periods=200):
        data = _frame([(f"{code:06d}.SZ", date, 10.0) for code in range(10)]).reindex(columns=DEFAULT_STOCK_COLUMNS)
        data["stock_name"] = "普通股票"
        sink.append(data, incoming=True)
        assert sink.spool.buffered_bytes <= 16_384
    sink.close()
    segments = sorted(sink.root.rglob("*.parquet"), key=lambda path: str(path).casefold())
    assert len(segments) == 2
    assert sum(pq.read_metadata(path).num_row_groups for path in segments) < 50
    output = tmp_path / "panel.parquet"
    result, _ = sink.finish(output, policy="reject")
    assert result.rows == 2000 and sink.peak_buffer_bytes <= 16_384


def test_stock_market_suffix_partitioning_is_safe_on_windows(tmp_path):
    from tools._support.data.panel_daily_sink import DailyBucketSink
    from tools._support.data.panel_daily_sources import DEFAULT_STOCK_COLUMNS

    data = _frame(
        [(code, date, 10.0) for code in ("000001.SH", "000001.SZ") for date in pd.bdate_range("20200101", periods=75)]
    ).reindex(columns=DEFAULT_STOCK_COLUMNS)
    sink = DailyBucketSink(tmp_path / "buckets", columns=list(DEFAULT_STOCK_COLUMNS), max_bucket_rows=100)
    sink.append(data, incoming=True)
    output = tmp_path / "panel.parquet"
    result, _ = sink.finish(output, policy="reject")
    assert result.rows == 150 and result.stocks == 2
    assert set(pd.read_parquet(output).stock_code) == {"000001.SH", "000001.SZ"}


def test_incremental_uses_one_history_pass_and_never_sorts_old_rows(tmp_path, monkeypatch):
    import pyarrow.parquet as pq

    from tools._support.data.panel_daily_sink import DailyBucketSink
    from tools._support.data.panel_daily_sources import DEFAULT_STOCK_COLUMNS

    dates = pd.bdate_range("20200101", periods=120)
    old = normalize_panel_frame(_frame([(code, date, 10.0) for code in ("000002.SZ", "000004.SZ") for date in dates]))
    old = old.reindex(columns=DEFAULT_STOCK_COLUMNS)
    old["stock_name"], old["up_limit"], old["down_limit"], old["net_mf_amount"] = "旧名称", 11.0, 9.0, 1.0
    history, output = tmp_path / "old.parquet", tmp_path / "new.parquet"
    old.to_parquet(history, index=False, row_group_size=7)
    new = _frame(
        [
            ("000001.SZ", dates[0], 12.0),
            ("000002.SZ", dates[3], 20.0),
            ("000002.SZ", dates[-1], 21.0),
            ("000002.SZ", dates[-1] + pd.Timedelta(days=1), 22.0),
            ("000003.SZ", dates[0], 23.0),
            ("000005.SZ", dates[0], 24.0),
        ]
    ).reindex(columns=DEFAULT_STOCK_COLUMNS)
    new["stock_name"], new["up_limit"], new["down_limit"] = "新名称", 12.0, float("nan")
    expected = old.copy()
    for date, value in ((dates[3], 20.0), (dates[-1], 21.0)):
        mask = expected.stock_code.eq("000002.SZ") & expected.trade_date.eq(date)
        expected.loc[mask, ["open", "high", "low", "close", "stock_name"]] = [
            value,
            value + 1,
            value - 1,
            value + 0.5,
            "新名称",
        ]
    added = new.loc[~(new.stock_code.eq("000002.SZ") & new.trade_date.isin([dates[3], dates[-1]]))]
    expected = normalize_panel_frame(pd.concat([expected, added], ignore_index=True))
    parquet_file, read = pq.ParquetFile, pd.read_parquet
    history_passes = []

    class TrackingFile:
        def __init__(self, path, *args, **kwargs):
            self.path = Path(path)
            self.source = parquet_file(path, *args, **kwargs)

        def __getattr__(self, name):
            return getattr(self.source, name)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.source.close()

        def iter_batches(self, *args, **kwargs):
            if self.path == history:
                history_passes.append(kwargs["batch_size"])
            yield from self.source.iter_batches(*args, **kwargs)

    sort = pd.DataFrame.sort_values

    def no_history_sort(frame, *args, **kwargs):
        assert len(frame) <= len(new), "old history must not be sorted again"
        return sort(frame, *args, **kwargs)

    monkeypatch.setattr(pq, "ParquetFile", TrackingFile)
    monkeypatch.setattr(pd.DataFrame, "sort_values", no_history_sort)
    sink = DailyBucketSink(
        tmp_path / "buckets", columns=list(DEFAULT_STOCK_COLUMNS), existing_schema=pq.read_schema(history)
    )
    sink.append(new, incoming=True)
    progress = []
    result, _ = sink.finish(
        output, policy="reject", existing_path=history, progress=lambda stage, **info: progress.append(info)
    )
    assert len(history_passes) == 1 and result.rows == len(expected)
    assert progress[-1]["completed"] == progress[-1]["total"] == len(old) + len(new)
    pd.testing.assert_frame_equal(read(output), expected, check_dtype=False)


@pytest.mark.parametrize("batch_rows", [1, 2, 7])
def test_stream_merge_handles_interleaved_keys_and_cross_batch_updates(tmp_path, batch_rows):
    from tools._support.data.panel_daily_sink import merge_daily_batches

    old = normalize_panel_frame(
        _frame(
            [
                (code, date, 10.0)
                for code in ("000002.SZ", "000004.SZ")
                for date in ("20240102", "20240103", "20240104", "20240105")
            ]
        )
    )
    new = normalize_panel_frame(
        _frame(
            [
                ("000001.SZ", "20240101", 12.0),
                ("000002.SZ", "20240101", 13.0),
                ("000002.SZ", "20240103", 14.0),
                ("000002.SZ", "20240108", 15.0),
                ("000003.SZ", "20240103", 16.0),
                ("000004.SZ", "20240105", 17.0),
                ("000005.SZ", "20240103", 18.0),
            ]
        )
    )
    history = tmp_path / "old.parquet"
    old.to_parquet(history, index=False)
    incoming = (new.iloc[start : start + 2] for start in range(0, len(new), 2))
    output = pd.concat(
        streaming.iter_merged_panel(
            history,
            incoming,
            incoming_rows=len(new),
            batch_rows=batch_rows,
            merge_batch=lambda a, b: merge_daily_batches(a, b, columns=list(old.columns)),
        ),
        ignore_index=True,
    )
    expected = pd.concat([old, new], ignore_index=True).drop_duplicates(["stock_code", "trade_date"], keep="last")
    expected = normalize_panel_frame(expected)
    pd.testing.assert_frame_equal(output, expected)


def test_repair_discards_new_keys_and_clears_only_confirmed_name_conflicts(tmp_path):
    from tools._support.data.panel_daily_sink import merge_daily_batches

    old = normalize_panel_frame(_frame([("000001.SZ", "20240102", 10.0), ("000002.SZ", "20240103", 11.0)]))
    old["stock_name"] = "原名称"
    new = normalize_panel_frame(_frame([("000001.SZ", "20240102", 20.0), ("000001.SZ", "20240104", 21.0)]))
    new["stock_name"] = pd.NA
    new["stock_name_source"] = "tushare.namechange.conflict"
    history = tmp_path / "old.parquet"
    old.to_parquet(history, index=False)
    output = pd.concat(
        streaming.iter_merged_panel(
            history,
            iter([new]),
            incoming_rows=len(new),
            preserve_keys=True,
            batch_rows=1,
            merge_batch=lambda a, b: merge_daily_batches(a, b, columns=list(old.columns), preserve_keys=True),
        ),
        ignore_index=True,
    )
    assert len(output) == 2 and pd.isna(output.stock_name.iloc[0]) and output.stock_name.iloc[1] == "原名称"
    assert output.close.tolist() == [20.5, 11.5]


def test_streamed_repair_preserves_existing_arrow_types_and_other_columns(tmp_path):
    import numpy as np
    import pyarrow.parquet as pq

    from tools._support.data.panel_daily_sink import DailyBucketSink
    from tools._support.data.panel_daily_sources import DEFAULT_STOCK_COLUMNS

    old = normalize_panel_frame(_frame([("000001.SZ", "20240102", 10.0), ("000002.SZ", "20240103", 11.0)]))
    old = old.reindex(columns=DEFAULT_STOCK_COLUMNS)
    old["open"] = old["open"].astype("float32")
    old["adj_factor"] = pd.Series([1.25, 1.5], dtype="float32")
    old["extra_flag"] = pd.Series([7, 8], dtype="int16")
    old["stock_name"] = "原名称"
    history, output = tmp_path / "old.parquet", tmp_path / "new.parquet"
    old.to_parquet(history, index=False)
    schema = pq.read_schema(history)
    new = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "000003.SZ"],
            "trade_date": pd.to_datetime(["20240102", "20240102"]),
            "adj_factor": [2.5, 3.0],
        }
    )
    sink = DailyBucketSink(tmp_path / "buckets", columns=list(old.columns), existing_schema=schema)
    sink.append(new, incoming=True)
    sink.finish(output, policy="reject", existing_path=history, preserve_keys=True)
    actual = pd.read_parquet(output)
    assert pq.read_schema(output).remove_metadata().equals(schema.remove_metadata())
    expected = old.copy()
    expected.loc[0, "adj_factor"] = np.float32(2.5)
    pd.testing.assert_frame_equal(actual, expected, check_dtype=False)
    assert actual.open.dtype == old.open.dtype and actual.extra_flag.dtype == old.extra_flag.dtype


def test_batched_updates_do_not_mutate_the_original_frames():
    from tools._support.data.panel_daily_sink import merge_daily_batches

    old = normalize_panel_frame(_frame([("000001.SZ", "20240102", 10.0)]))
    new = normalize_panel_frame(_frame([("000001.SZ", "20240102", 20.0)]))
    before_old, before_new = old.copy(deep=True), new.copy(deep=True)
    result = merge_daily_batches(old, new, columns=list(old.columns))
    assert result.close.tolist() == [20.5]
    pd.testing.assert_frame_equal(old, before_old)
    pd.testing.assert_frame_equal(new, before_new)
