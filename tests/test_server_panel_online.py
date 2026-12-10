from __future__ import annotations

import json
import threading
from concurrent.futures import CancelledError
from types import SimpleNamespace

import pandas as pd
import pytest

import tools.update_panel_online as online
from tools._support.data.panel_daily_checkpoint import QueryCheckpoint

pytestmark = pytest.mark.unit


def test_cli_keeps_the_existing_web_update_command():
    options = online.build_parser().parse_args(
        ["--mode", "auto", "--full-source", "daily", "--output", "panel.parquet", "--verify", "--workers", "2"]
    )
    assert options.mode == "auto" and options.full_source == "daily" and options.verify
    assert online.build_parser().parse_args([]).output == "data/panel_cache/stock_daily.parquet"


def test_bounded_download_yields_a_completed_day_before_an_earlier_slow_day():
    release = threading.Event()

    def fetch(date):
        if date == "20240102":
            assert release.wait(5)
        return date

    iterator = online.bounded_dates(["20240102", "20240103", "20240104"], fetch, workers=2)
    try:
        assert next(iterator) == ("20240103", "20240103")
    finally:
        release.set()
    assert sorted(iterator) == [("20240102", "20240102"), ("20240104", "20240104")]


def test_progress_is_visible_in_console_and_in_the_web_progress_file(tmp_path, capsys):
    path = tmp_path / "progress.json"
    options = online.build_parser().parse_args(["--progress-json", str(path)])
    online.report_progress(
        options,
        "downloading",
        completed=1,
        total=2,
        unit="trade_dates",
        last_trade_date="20240103",
        downloaded_rows=123,
    )
    assert "downloading 1/2 trade_dates" in capsys.readouterr().out
    report = json.loads(path.read_text())
    assert report["last_trade_date"] == "20240103" and report["downloaded_rows"] == 123
    assert report["stage"] == "downloading"


def test_main_reports_a_failed_update_in_console(monkeypatch, capsys):
    def fail(args):
        raise online.DataSourceError("daily 获取失败")

    monkeypatch.setattr(online, "update_panel", fail)
    assert online.main([]) == 1
    assert "行情更新失败 · daily 获取失败" in capsys.readouterr().err


def test_transport_retries_and_redacts_credentials(monkeypatch, capsys):
    attempts = []

    class Pro:
        def daily(self, **query):
            attempts.append(query)
            if len(attempts) < 3:
                raise RuntimeError("rate limited token=fake-tushare-token")
            return "ok"

    monkeypatch.setenv("PANEL_TUSHARE_MIN_INTERVAL_SEC", "0")
    monkeypatch.setenv("PANEL_TUSHARE_RETRY_DELAY_SEC", "0")
    monkeypatch.setattr(online, "resolve_required_tushare_token", lambda **k: "fake-tushare-token")
    monkeypatch.setattr(online, "create_tushare_client", lambda *a, **k: Pro())
    request = online.VendorRequests(SimpleNamespace(), 30)
    assert request("daily", trade_date="20240102") == "ok"
    assert attempts == [{"trade_date": "20240102"}] * 3
    log = capsys.readouterr().out
    assert "1/3" in log and "2/3" in log and "fake-tushare-token" not in log


def test_transport_does_not_retry_after_another_task_cancels_the_update(monkeypatch, capsys):
    cancelled = threading.Event()
    attempts = []

    class Pro:
        def daily(self, **query):
            attempts.append(query)
            cancelled.set()
            raise RuntimeError("request timed out")

    monkeypatch.setenv("PANEL_TUSHARE_MIN_INTERVAL_SEC", "0")
    monkeypatch.setattr(online, "resolve_required_tushare_token", lambda **k: "test-token")
    monkeypatch.setattr(online, "create_tushare_client", lambda *a, **k: Pro())
    request = online.VendorRequests(SimpleNamespace(), 30, cancelled=cancelled)
    with pytest.raises(CancelledError):
        request("daily", trade_date="20240102")
    assert len(attempts) == 1
    assert "PANEL_RETRY" not in capsys.readouterr().out


def test_daily_fetch_preserves_reference_close_and_converts_volume_once(tmp_path):
    calls = []

    def request(endpoint, **query):
        calls.append((endpoint, query))
        return pd.DataFrame(
            {
                "ts_code": ["000001.SZ"],
                "trade_date": ["20240102"],
                "open": [10.0],
                "high": [10.5],
                "low": [9.8],
                "close": [10.2],
                "pre_close": [9.9],
                "vol": [100.0],
                "amount": [1000.0],
            }
        )

    checkpoint = QueryCheckpoint(tmp_path, protocol={"fields": ["pre_close"]})
    fetch = online.make_fetch(request, checkpoint)
    first = online.daily_bundle(fetch, "20240102", fields={"pre_close"}, force=False)
    second = online.daily_bundle(fetch, "20240102", fields={"pre_close"}, force=False)
    assert len(calls) == 1 and calls[0][0] == "daily"
    assert calls[0][1]["trade_date"] == "20240102"
    assert first.volume.tolist() == second.volume.tolist() == [10_000.0]
    assert first.pre_close.tolist() == [9.9]


def test_dry_run_needs_neither_credentials_nor_an_online_request(tmp_path):
    options = online.build_parser().parse_args(
        [
            "--mode",
            "full",
            "--start-date",
            "20240101",
            "--end-date",
            "20240103",
            "--output",
            str(tmp_path / "new" / "panel.parquet"),
            "--dry-run",
        ]
    )
    cfg = SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path), tushare=SimpleNamespace(trade_cal_start="20240101")
    )

    def no_request(*args, **kwargs):
        pytest.fail("dry run must not call the vendor")

    result = online.update_panel(options, cfg=cfg, request=no_request)
    assert result["dry_run"] and result["mode"] == "full"
    assert not (tmp_path / "new").exists()
