from __future__ import annotations

import argparse
import json
from datetime import datetime

import pandas as pd
import pytest

import tools.update_panel_online as online
from core.exceptions import DataSourceError
from tools._support.panel_daily_cache import DailyFrameCache

pytestmark = pytest.mark.unit


def _frame(date):
    return pd.DataFrame({"trade_date": [date], "stock_code": ["000001.SZ"], "close": [10.0]})


def _cache(tmp_path):
    return DailyFrameCache(tmp_path / "panel.parquet", columns=list(_frame("").columns), fields="daily-fields")


def _args(workers="1"):
    return argparse.Namespace(workers=workers, quiet=True, dry_run=False, progress_json="")


def test_each_date_is_persisted_before_progress_and_next_request_and_reused_on_retry(tmp_path, monkeypatch):
    cache = _cache(tmp_path)
    calls, reports = [], []

    def fetch(*args, trade_date, **kwargs):
        calls.append(trade_date)
        if trade_date == "20240103":
            pd.testing.assert_frame_equal(cache.load("20240102"), _frame("20240102"))
            raise DataSourceError("interrupted")
        return _frame(trade_date)

    def report(args, stage, **details):
        if details.get("last_trade_date"):
            date = details["last_trade_date"]
            assert cache.load(date) is not None
            reports.append((date, details["cached"]))

    monkeypatch.setattr(online, "_daily", fetch)
    monkeypatch.setattr(online, "_report_progress", report)
    with pytest.raises(DataSourceError, match="interrupted"):
        online._download_daily_dates(
            args=_args(),
            pro=object(),
            token="token",
            dates=["20240102", "20240103"],
            columns=cache.columns,
            cache=cache,
        )
    assert reports == [("20240102", False)]

    monkeypatch.setattr(
        online, "_daily", lambda *args, trade_date, **kwargs: calls.append(trade_date) or _frame(trade_date)
    )
    frame = online._download_daily_dates(
        args=_args(), pro=object(), token="token", dates=["20240102", "20240103"], columns=cache.columns, cache=cache
    )
    assert calls == ["20240102", "20240103", "20240103"]
    assert reports[-2:] == [("20240102", True), ("20240103", False)]
    assert frame["trade_date"].tolist() == ["20240102", "20240103"]


@pytest.mark.parametrize("corruption", ["hash", "date", "columns", "count", "metadata", "parquet"])
def test_bad_checkpoint_is_rejected_and_refetched(tmp_path, monkeypatch, corruption):
    cache = _cache(tmp_path)
    date = "20240102"
    cache.save(date, _frame("20240103") if corruption == "date" else _frame(date))
    data_path, metadata_path = cache._paths(date)
    metadata = json.loads(metadata_path.read_text())
    if corruption in {"hash", "columns", "count"}:
        key, value = {"hash": ("file_sha256", "bad"), "columns": ("columns", []), "count": ("rows", 0)}[corruption]
        metadata[key] = value
        metadata_path.write_text(json.dumps(metadata))
    elif corruption == "metadata":
        metadata_path.write_text("not-json")
    elif corruption == "parquet":
        data_path.write_bytes(b"not-parquet")
        from core.research_identity import sha256_file

        metadata["file_sha256"] = sha256_file(data_path)
        metadata_path.write_text(json.dumps(metadata))
    assert cache.load(date) is None
    calls = []
    monkeypatch.setattr(
        online, "_daily", lambda *args, trade_date, **kwargs: calls.append(trade_date) or _frame(trade_date)
    )
    frame = online._download_daily_dates(
        args=_args(), pro=object(), token="token", dates=[date], columns=cache.columns, cache=cache
    )
    assert calls == [date]
    pd.testing.assert_frame_equal(frame, _frame(date))
    pd.testing.assert_frame_equal(cache.load(date), _frame(date))


def test_empty_and_current_day_checkpoints_are_not_reused(tmp_path):
    cache = _cache(tmp_path)
    cache.save("20240102", _frame("20240102").iloc[:0])
    assert cache.load("20240102") is None
    today = datetime.now().strftime("%Y%m%d")
    cache.save(today, _frame(today))
    assert cache.load(today) is None


def test_cleanup_removes_only_published_dates_in_same_request_schema(tmp_path):
    cache = _cache(tmp_path)
    cache.save("20240102", _frame("20240102"))
    cache.save("20240103", _frame("20240103"))
    other = DailyFrameCache(tmp_path / "panel.parquet", columns=cache.columns, fields="other-fields")
    other.save("20240102", _frame("20240102"))
    cache.cleanup(["20240102"])
    assert cache.load("20240102") is None
    assert cache.load("20240103") is not None
    assert other.load("20240102") is not None
