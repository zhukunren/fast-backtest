from __future__ import annotations

import argparse
import json
from types import SimpleNamespace

import pandas as pd
import pytest
import tushare

import tools.update_panel_online as online


pytestmark = pytest.mark.unit


def _cfg(tmp_path):
    return SimpleNamespace(
        tushare=SimpleNamespace(
            exchange="SSE",
            trade_cal_start="20240101",
            trade_cal_end="20240131",
        ),
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(incomplete_ohlcv_policy="drop_warn"),
    )


def _args(output, *, mode="auto"):
    return argparse.Namespace(
        output=str(output),
        mode=mode,
        columns=",".join(online.DEFAULT_COLUMNS),
        include="",
        stock_limit=0,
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


def test_online_update_uses_daily_after_existing_manifest(monkeypatch, tmp_path) -> None:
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
    sidecars = {"stock_basic": {"file": "stock_basic.csv", "file_sha256": "", "rows": 1}, "trade_calendar": {"file": "trade_calendar.csv", "file_sha256": "", "rows": 2}}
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
    monkeypatch.setattr(
        online,
        "_stock_basic",
        lambda *args, **kwargs: pd.DataFrame({"ts_code": ["000001.SZ"]}),
    )
    monkeypatch.setattr(
        online,
        "_trade_calendar",
        lambda *args, **kwargs: pd.DataFrame({"cal_date": ["20240102", "20240103"]}),
    )
    dates: list[str] = []

    def _daily(*args, trade_date, columns, token):
        del args, columns, token
        dates.append(trade_date)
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

    result = online.update_panel(_args(output))

    stored = pd.read_parquet(output)
    manifest = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert dates == ["20240103"]
    assert result["mode"] == "incremental"
    assert stored["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert manifest["source"] == "tushare_daily"
    assert manifest["mode"] == "incremental"


def test_online_retry_retries_transient_tushare_failure(monkeypatch) -> None:
    attempts = 0

    def _operation():
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise RuntimeError("rate limited")
        return "ok"

    monkeypatch.setattr(online, "TUSHARE_RETRY_ATTEMPTS", 3)
    monkeypatch.setattr(online, "TUSHARE_RETRY_DELAY_SEC", 0.0)
    monkeypatch.setattr(online._CALL_LIMITER, "interval", 0.0)

    assert online._call_with_retry(_operation, label="daily", token="token") == "ok"
    assert attempts == 3


def test_online_full_fetch_uses_pro_bar(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    def _pro_bar(**kwargs):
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

    monkeypatch.setattr(tushare, "pro_bar", _pro_bar)
    monkeypatch.setattr(online, "TUSHARE_RETRY_DELAY_SEC", 0.0)
    monkeypatch.setattr(online._CALL_LIMITER, "interval", 0.0)

    pro = object()
    frame = online._pro_bar(
        pro,
        stock_code="000001.SZ",
        start_date="20240101",
        end_date="20240131",
        columns=list(online.DEFAULT_COLUMNS),
        token="token",
    )

    assert calls == [{
        "api": pro,
        "ts_code": "000001.SZ",
        "start_date": "20240101",
        "end_date": "20240131",
        "freq": "D",
        "asset": "E",
    }]
    assert frame["volume"].tolist() == [100.0]
