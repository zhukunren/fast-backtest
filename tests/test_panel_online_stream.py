from __future__ import annotations

import json

import pandas as pd
import pytest

import tools._support.panel_online_stream as streaming
from core.exceptions import DataSourceError, DataValidationError
from tools._support.panel_build_outputs import normalize_panel_frame, stats
from tools._support.panel_online_io import merge_frames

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
