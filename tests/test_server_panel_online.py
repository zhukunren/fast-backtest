from __future__ import annotations

import argparse
import json
import threading
from types import SimpleNamespace

import pandas as pd
import pytest

import tools.update_panel_online as online

pytestmark = pytest.mark.unit


def _cfg(tmp_path):
    return SimpleNamespace(
        tushare=SimpleNamespace(exchange="SSE", trade_cal_start="20240101", trade_cal_end="20240131"),
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(incomplete_ohlcv_policy="drop_warn"),
    )


def _args(output, *, mode="auto"):
    return argparse.Namespace(
        output=str(output),
        mode=mode,
        full_source="daily",
        include="",
        stock_limit=0,
        columns=",".join(online.DEFAULT_COLUMNS),
        workers="1",
        progress_every=100,
        tushare_timeout=None,
        calendar_start="",
        calendar_end="",
        start_date="",
        end_date="",
        quiet=True,
        verify=False,
        dry_run=False,
        json_out="",
    )


@pytest.mark.parametrize("workers", ["1", "2"])
def test_online_update_uses_daily_after_existing_manifest(monkeypatch, tmp_path, workers) -> None:
    output = tmp_path / "stock_daily.parquet"
    existing = pd.DataFrame(
        {
            "trade_date": ["20240102"],
            "stock_code": ["000001.SZ"],
            "open": [10.0],
            "high": [10.5],
            "low": [9.8],
            "close": [10.2],
            "volume": [100.0],
            "amount": [1000.0],
        }
    )
    existing.to_parquet(output, index=False)
    policy = "drop_warn"
    stats = online._stats(existing, incomplete_ohlcv_policy=policy)
    sidecars = {
        "stock_basic": {"file": "stock_basic.csv", "file_sha256": "", "rows": 1},
        "trade_calendar": {"file": "trade_calendar.csv", "file_sha256": "", "rows": 2},
    }
    online._write_manifest(
        output=output,
        stats=stats,
        sidecars=sidecars,
        source="tushare_pro_bar",
        mode="full",
        start_date="20240101",
        end_date="20240102",
    )

    monkeypatch.setattr(online, "get_config", lambda reload=True: _cfg(tmp_path))
    monkeypatch.setattr(online, "resolve_required_tushare_token", lambda cfg=None: "token")
    monkeypatch.setattr(online, "resolve_tushare_timeout", lambda value: 30.0)
    monkeypatch.setattr(online, "_client", lambda *args, **kwargs: object())
    monkeypatch.setattr(online, "_stock_basic", lambda *args, **kwargs: pd.DataFrame({"ts_code": ["000001.SZ"]}))
    monkeypatch.setattr(
        online,
        "_trade_calendar",
        lambda *args, **kwargs: pd.DataFrame({"cal_date": ["20240102", "20240103", "20240104"]}),
    )
    dates: list[str] = []

    def _daily(*args, trade_date, columns, token):
        del args, columns, token
        dates.append(trade_date)
        if trade_date == "20240104":
            return pd.DataFrame()
        return pd.DataFrame(
            {
                "trade_date": [trade_date],
                "stock_code": ["000001.SZ"],
                "open": [10.3],
                "high": [10.8],
                "low": [10.1],
                "close": [10.7],
                "volume": [120.0],
                "amount": [1300.0],
            }
        )

    monkeypatch.setattr(online, "_daily", _daily)

    args = _args(output)
    args.workers = workers
    args.progress_json = str(tmp_path / "progress.json")
    reports = []
    reporter = online._report_progress

    def report(*args, **kwargs):
        reporter(*args, **kwargs)
        reports.append(json.loads((tmp_path / "progress.json").read_text(encoding="utf-8")))

    monkeypatch.setattr(online, "_report_progress", report)
    result = online.update_panel(args)

    stored = pd.read_parquet(output)
    manifest = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert sorted(dates) == ["20240103", "20240104"]
    assert result["mode"] == "incremental"
    assert stored["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert manifest["source"] == "tushare_daily"
    assert manifest["mode"] == "incremental"
    assert [(item["completed"], item["total"]) for item in reports if item["stage"] == "downloading"] == [
        (0, 2),
        (1, 2),
        (2, 2),
    ]
    stages = [
        item["stage"]
        for index, item in enumerate(reports)
        if index == 0 or item["stage"] != reports[index - 1]["stage"]
    ]
    assert stages[-5:] == ["merging", "writing", "verifying", "publishing", "completed"]
    assert [item["stage"] for item in reports][:3] == ["preparing", "loading_history", "catalog"]
    assert reports[4]["last_trade_date"] in {"20240103", "20240104"}
    assert reports[5]["downloaded_rows"] == 1
    assert reports[-1]["completed"] == reports[-1]["total"] == 1
    assert manifest["max_trade_date"] == "2024-01-03"
    assert not list(tmp_path.glob(".progress.json.*.tmp"))


@pytest.mark.parametrize("workers", ["1", "2"])
@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize("requested_mode", ["auto", "full"])
def test_full_build_uses_daily_and_reports_trade_date_progress(monkeypatch, tmp_path, workers, dry_run, requested_mode):
    output = tmp_path / "stock_daily.parquet"
    args = _args(output, mode=requested_mode)
    args.workers = workers
    args.dry_run = dry_run
    args.progress_json = str(tmp_path / "progress.json")
    reports = []
    reporter = online._report_progress

    def report(*args, **kwargs):
        reporter(*args, **kwargs)
        reports.append(json.loads((tmp_path / "progress.json").read_text(encoding="utf-8")))

    dates: list[str] = []

    def fetch(*args, trade_date, columns, token):
        del args, token
        dates.append(trade_date)
        return pd.DataFrame(
            {
                "stock_code": ["000002.SZ", "000001.SZ"],
                "trade_date": [trade_date, trade_date],
                "open": [20.0, 10.0],
                "high": [20.5, 10.5],
                "low": [19.8, 9.8],
                "close": [20.2, 10.2],
                "volume": [200.0, 100.0],
                "amount": [2000.0, 1000.0],
            },
            columns=columns,
        )

    monkeypatch.setattr(online, "get_config", lambda reload=True: _cfg(tmp_path))
    monkeypatch.setattr(online, "resolve_required_tushare_token", lambda cfg=None: "token")
    monkeypatch.setattr(online, "resolve_tushare_timeout", lambda value: 30.0)
    monkeypatch.setattr(online, "_client", lambda *args, **kwargs: object())
    monkeypatch.setattr(
        online, "_stock_basic", lambda *args, **kwargs: pd.DataFrame({"ts_code": ["000001.SZ", "000002.SZ"]})
    )
    monkeypatch.setattr(
        online, "_trade_calendar", lambda *args, **kwargs: pd.DataFrame({"cal_date": ["20240102", "20240103"]})
    )
    monkeypatch.setattr(online, "_report_progress", report)
    monkeypatch.setattr(online, "_daily", fetch)
    result = online.update_panel(args)

    assert sorted(dates) == ["20240102", "20240103"]
    assert result["rows"] == 4
    assert result["source_table"] == "tushare_daily"
    assert result["mode"] == "full"
    assert [(item["completed"], item["total"]) for item in reports if item["stage"] == "downloading"] == [
        (0, 2),
        (1, 2),
        (2, 2),
    ]
    assert {item["unit"] for item in reports if item["stage"] == "downloading"} == {"trade_dates"}
    assert [item["downloaded_rows"] for item in reports if item["stage"] == "downloading"] == [0, 2, 4]
    assert all(item["dry_run"] is dry_run for item in reports)
    assert output.exists() is not dry_run
    cache = online.DailyFrameCache(
        output, columns=online._normalize_columns(list(online.DEFAULT_COLUMNS)), fields=online.TUSHARE_DAILY_FIELDS
    )
    assert cache.directory.exists() is dry_run
    if dry_run:
        assert cache.load("20240102") is not None
        assert cache.load("20240103") is not None
    if not dry_run:
        stored = pd.read_parquet(output)
        assert stored[["stock_code", "trade_date"]].astype(str).values.tolist() == [
            ["000001.SZ", "2024-01-02"],
            ["000001.SZ", "2024-01-03"],
            ["000002.SZ", "2024-01-02"],
            ["000002.SZ", "2024-01-03"],
        ]
        manifest = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
        assert manifest["source"] == "tushare_daily"
        assert manifest["source_table"] == "daily"


def test_parallel_daily_progress_does_not_wait_for_an_earlier_slow_date(monkeypatch, tmp_path):
    first_started = threading.Event()
    release_first = threading.Event()
    reports = []
    args = _args(tmp_path / "panel.parquet")
    args.workers = "2"
    args.progress_json = str(tmp_path / "progress.json")
    reporter = online._report_progress

    def fetch(*args, trade_date, **kwargs):
        if trade_date == "20240102":
            first_started.set()
            assert release_first.wait(5), "The completed second date must publish progress before the first finishes"
            return pd.DataFrame({"trade_date": [trade_date, trade_date]})
        assert first_started.wait(5)
        return pd.DataFrame({"trade_date": [trade_date]})

    def report(*args, **kwargs):
        reporter(*args, **kwargs)
        progress = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
        reports.append(progress)
        if progress["completed"] == 1:
            assert progress["last_trade_date"] == "20240103"
            assert progress["downloaded_rows"] == 1
            release_first.set()

    monkeypatch.setattr(online, "_daily", fetch)
    monkeypatch.setattr(online, "_report_progress", report)
    try:
        frame = online._download_daily_dates(
            args=args, pro=object(), token="token", dates=["20240102", "20240103"], columns=["trade_date"]
        )
    finally:
        release_first.set()

    assert [(item["completed"], item["downloaded_rows"]) for item in reports] == [(0, 0), (1, 1), (2, 3)]
    assert frame["trade_date"].tolist() == ["20240102", "20240102", "20240103"]


def test_daily_console_prints_each_date_without_a_progress_file(monkeypatch, tmp_path, capsys):
    args = _args(tmp_path / "panel.parquet")
    args.quiet = False
    monkeypatch.setattr(
        online, "_daily", lambda *args, trade_date, **kwargs: pd.DataFrame({"trade_date": [trade_date]})
    )
    online._report_progress(args, "loading_history")
    online._download_daily_dates(
        args=args, pro=object(), token="token", dates=["20240102", "20240103"], columns=["trade_date"]
    )
    online._report_progress(args, "merging")
    lines = capsys.readouterr().out.splitlines()
    assert "读取本地历史行情元数据" in lines[0]
    assert "0/2 个交易日 (0.0%)" in lines[1]
    assert "2024-01-02 · 本日 1 条 · 累计 1 条 · 1/2 个交易日 (50.0%)" in lines[2]
    assert "2024-01-03 · 本日 1 条 · 累计 2 条 · 2/2 个交易日 (100.0%)" in lines[3]
    assert "合并并整理行情" in lines[4]
    assert all(line.startswith("[") and "已耗时" in line for line in lines)


def test_main_reports_a_failed_update_in_console(monkeypatch, capsys):
    def fail(args):
        raise online.DataSourceError("daily 获取失败")

    monkeypatch.setattr(online, "update_panel", fail)
    assert online.main([]) == 1
    assert "行情更新失败 · daily 获取失败" in capsys.readouterr().err


def test_online_retry_retries_transient_tushare_failure(monkeypatch, capsys) -> None:
    attempts = 0

    def _operation():
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise RuntimeError("rate limited token=fake-tushare-token")
        return "ok"

    monkeypatch.setattr(online, "TUSHARE_RETRY_ATTEMPTS", 3)
    monkeypatch.setattr(online, "TUSHARE_RETRY_DELAY_SEC", 0.0)
    monkeypatch.setattr(online._CALL_LIMITER, "interval", 0.0)

    assert online._call_with_retry(_operation, label="daily", token="fake-tushare-token") == "ok"
    assert attempts == 3
    output = capsys.readouterr().out
    assert "第 1/3 次尝试" in output
    assert "第 2/3 次尝试" in output
    assert "fake-tushare-token" not in output


def test_online_fetch_uses_daily_full_market(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    class Pro:
        def daily(self, **kwargs):
            calls.append(kwargs)
            return pd.DataFrame(
                {
                    "ts_code": ["000001.SZ"],
                    "trade_date": ["20240102"],
                    "open": [10.0],
                    "high": [10.5],
                    "low": [9.8],
                    "close": [10.2],
                    "vol": [100.0],
                    "amount": [1000.0],
                }
            )

    monkeypatch.setattr(online, "TUSHARE_RETRY_DELAY_SEC", 0.0)
    monkeypatch.setattr(online._CALL_LIMITER, "interval", 0.0)

    frame = online._daily(Pro(), trade_date="20240102", columns=list(online.DEFAULT_COLUMNS), token="token")

    assert calls == [{"trade_date": "20240102", "fields": online.TUSHARE_DAILY_FIELDS}]
    assert frame["stock_code"].tolist() == ["000001.SZ"]
    assert frame["volume"].tolist() == [100.0]


def test_full_build_rejects_empty_daily_range(monkeypatch, tmp_path) -> None:
    output = tmp_path / "stock_daily.parquet"
    monkeypatch.setattr(online, "get_config", lambda reload=True: _cfg(tmp_path))
    monkeypatch.setattr(online, "resolve_required_tushare_token", lambda cfg=None: "token")
    monkeypatch.setattr(online, "resolve_tushare_timeout", lambda value: 30.0)
    monkeypatch.setattr(online, "_client", lambda *args, **kwargs: object())
    monkeypatch.setattr(online, "_stock_basic", lambda *args, **kwargs: pd.DataFrame({"ts_code": ["000001.SZ"]}))
    monkeypatch.setattr(online, "_trade_calendar", lambda *args, **kwargs: pd.DataFrame({"cal_date": ["20240102"]}))
    monkeypatch.setattr(online, "_daily", lambda *args, **kwargs: pd.DataFrame())

    with pytest.raises(online.DataSourceError, match="TuShare daily"):
        online.update_panel(_args(output, mode="full"))

    assert not output.exists()
