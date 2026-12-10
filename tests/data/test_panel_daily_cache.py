from __future__ import annotations

import json
from datetime import datetime

import pandas as pd
import pytest

import tools.update_panel_online as online
from core.exceptions import DataSourceError
from core.research_identity import sha256_file
from tools._support.data.panel_daily_checkpoint import QueryCheckpoint

pytestmark = pytest.mark.unit


def _raw(date):
    return pd.DataFrame({"ts_code": ["000001.SZ"], "trade_date": [date], "adj_factor": [1.0]})


def test_each_query_is_persisted_before_return_and_reused_after_an_interruption(tmp_path):
    checkpoint = QueryCheckpoint(tmp_path, protocol={"fields": ["adj_factor"]})
    calls = []

    def request(endpoint, **query):
        date = query["trade_date"]
        calls.append(date)
        if date == "20240103" and len(calls) == 2:
            assert checkpoint.load("adj_factor", {"trade_date": "20240102"}) is not None
            raise DataSourceError("interrupted")
        return _raw(date)

    fetch = online.make_fetch(request, checkpoint)
    fetch("adj_factor", {"trade_date": "20240102"})
    with pytest.raises(DataSourceError, match="interrupted"):
        fetch("adj_factor", {"trade_date": "20240103"})
    first, _ = fetch("adj_factor", {"trade_date": "20240102"})
    second, _ = fetch("adj_factor", {"trade_date": "20240103"})
    assert calls == ["20240102", "20240103", "20240103"]
    assert first.trade_date.tolist() == ["20240102"] and second.trade_date.tolist() == ["20240103"]
    pd.testing.assert_frame_equal(first.drop(columns="trade_date"), second.drop(columns="trade_date"))


@pytest.mark.parametrize("corruption", ["hash", "date", "columns", "count", "metadata", "parquet"])
def test_bad_checkpoint_is_rejected_and_refetched(tmp_path, corruption):
    checkpoint = QueryCheckpoint(tmp_path, protocol={"fields": ["adj_factor"]})
    date, query = "20240102", {"trade_date": "20240102"}
    calls = []

    def request(endpoint, **query):
        calls.append(query["trade_date"])
        return _raw(query["trade_date"])

    fetch = online.make_fetch(request, checkpoint)
    fetch("adj_factor", query)
    data_path, metadata_path = checkpoint.paths("adj_factor", query)
    metadata = json.loads(metadata_path.read_text())
    if corruption in {"hash", "columns", "count"}:
        key, value = {"hash": ("file_sha256", "bad"), "columns": ("columns", []), "count": ("rows", 0)}[corruption]
        metadata[key] = value
    elif corruption == "metadata":
        metadata_path.write_text("not-json")
    elif corruption == "parquet":
        data_path.write_bytes(b"not-parquet")
        metadata["file_sha256"] = sha256_file(data_path)
    else:
        _raw("20240103").to_parquet(data_path, index=False)
        metadata["file_sha256"] = sha256_file(data_path)
    if corruption != "metadata":
        metadata_path.write_text(json.dumps(metadata))
    actual, _ = fetch("adj_factor", query)
    assert calls == [date, date]
    assert actual.trade_date.tolist() == [date]


def test_empty_and_current_day_daily_checkpoints_are_not_reused(tmp_path):
    queries = QueryCheckpoint(tmp_path / "queries", protocol={})
    pending = {"trade_date": "20240102"}
    queries.failure("daily", pending, status="not_ready", message="empty price response after retry")
    assert queries.load("daily", pending) is None
    today = datetime.now().strftime("%Y%m%d")
    queries.save("adj_factor", {"trade_date": today}, _raw(today), {"request_status": "complete"})
    assert queries.load("adj_factor", {"trade_date": today}) is None


def test_queries_are_isolated_by_request_protocol(tmp_path):
    original = QueryCheckpoint(tmp_path, protocol={"fields": ["adj_factor"]})
    other = QueryCheckpoint(tmp_path, protocol={"fields": ["adj_factor"], "revision": 2})
    query = {"trade_date": "20240102"}
    original.save("adj_factor", query, _raw("20240102"), {"request_status": "complete"})
    assert other.load("adj_factor", query) is None
    changed = _raw("20240102")
    changed["adj_factor"] = 2.0
    other.save("adj_factor", query, changed, {"request_status": "complete"})
    assert original.load("adj_factor", query)[0]["adj_factor"].tolist() == [1.0]
    assert other.load("adj_factor", query)[0]["adj_factor"].tolist() == [2.0]
