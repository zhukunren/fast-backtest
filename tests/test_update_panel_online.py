from __future__ import annotations

import argparse
import json
import weakref
from dataclasses import replace
from types import SimpleNamespace

import pandas as pd
import pytest
import tushare

import tools.update_panel_online as online
from core.exceptions import DataValidationError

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


def test_fetch_many_reports_progress_and_preserves_input_order(monkeypatch) -> None:
    class _Progress:
        def __init__(self, **kwargs) -> None:
            self.total = kwargs["total"]
            self.updates = 0
            self.labels: list[str] = []

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def update(self, count=1):
            self.updates += count

        def set_postfix_str(self, label, *, refresh):
            self.labels.append(label)

    progress = _Progress(total=3)
    monkeypatch.setattr(online, "tqdm", lambda **kwargs: progress)

    result = online._fetch_many(
        ["20240103", "20240104", "20240105"],
        lambda date: f"frame:{date}",
        workers=2,
        description="TuShare daily",
        unit="date",
        quiet=False,
        progress_every=1,
        item_label=str,
    )

    assert result == ["frame:20240103", "frame:20240104", "frame:20240105"]
    assert progress.total == progress.updates == 3
    assert sorted(progress.labels) == ["20240103", "20240104", "20240105"]


@pytest.mark.parametrize("verify", [False, True])
@pytest.mark.parametrize("new_rows", [True, False])
def test_online_update_uses_daily_after_existing_manifest(monkeypatch, tmp_path, verify, new_rows) -> None:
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
    if not new_rows:
        # Legacy panels can contain duplicate keys even when no new daily data arrives.
        pd.concat([existing, existing], ignore_index=True).to_parquet(output, index=False)

    monkeypatch.setattr(online, "get_config", lambda reload=True: _cfg(tmp_path))
    monkeypatch.setattr(online, "resolve_required_tushare_token", lambda cfg=None: "token")
    monkeypatch.setattr(online, "resolve_tushare_timeout", lambda value: 30.0)
    monkeypatch.setattr(online, "_client", lambda *args, **kwargs: object())
    monkeypatch.setattr(online, "_stock_basic", lambda *args, **kwargs: pd.DataFrame({"ts_code": ["000001.SZ"]}))
    monkeypatch.setattr(
        online, "_trade_calendar", lambda *args, **kwargs: pd.DataFrame({"cal_date": ["20240102", "20240103"]})
    )
    dates: list[str] = []

    def _daily(*args, trade_date, columns, token):
        del args, columns, token
        dates.append(trade_date)
        if not new_rows:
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

    frame_refs = []
    for name in ("_load_existing", "_merge", "_normalize_panel_frame"):
        original = getattr(online, name)

        def track_frame(*args, _original=original, **kwargs):
            result = _original(*args, **kwargs)
            frame_refs.append(weakref.ref(result[0] if isinstance(result, tuple) else result))
            return result

        monkeypatch.setattr(online, name, track_frame)
    original_verify = online.verify_panel_parquet

    def verify_after_release(*args, **kwargs):
        assert len(frame_refs) == 3
        assert all(reference() is None for reference in frame_refs)
        return original_verify(*args, **kwargs)

    monkeypatch.setattr(online, "verify_panel_parquet", verify_after_release)
    args = _args(output)
    args.verify = verify
    result = online.update_panel(args)

    stored = pd.read_parquet(output)
    manifest = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert dates == ["20240103"]
    assert result["mode"] == "incremental"
    expected_dates = ["20240102", "20240103"] if new_rows else ["20240102"]
    assert stored["trade_date"].dt.strftime("%Y%m%d").tolist() == expected_dates
    assert result["duplicate_keys"] == manifest["duplicate_keys"] == 0
    assert manifest["source"] == "tushare_daily"
    assert manifest["mode"] == "incremental"
    if verify:
        assert result["verify"]["rows"] == len(expected_dates)
    else:
        assert result["verify"] is None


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

    assert calls == [
        {
            "api": pro,
            "ts_code": "000001.SZ",
            "start_date": "20240101",
            "end_date": "20240131",
            "freq": "D",
            "asset": "E",
        }
    ]
    assert frame["volume"].tolist() == [100.0]


@pytest.mark.parametrize("incoming_date", ["20240102", "2024-01-02", pd.Timestamp("2024-01-02")])
def test_online_merge_deduplicates_canonical_keys_and_keeps_incoming_values(incoming_date) -> None:
    existing = pd.DataFrame(
        {"stock_code": ["000001.SZ", "600000.SH"], "trade_date": pd.to_datetime(["20240102"] * 2), "close": [10.0, 8.0]}
    )
    incoming = pd.DataFrame({"stock_code": [" 000001.sz "], "trade_date": [incoming_date], "close": [10.5]})
    before = existing.copy()
    merged = online._merge(existing, incoming)

    assert len(merged) == 2
    assert merged["stock_code"].tolist() == ["000001.SZ", "600000.SH"]
    assert merged["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240102"]
    assert merged["close"].tolist() == [10.5, 8.0]
    pd.testing.assert_frame_equal(existing, before)
    assert incoming["stock_code"].tolist() == [" 000001.sz "]


def test_online_manifest_rejects_duplicates_before_replacing_existing_manifest(tmp_path) -> None:
    output = tmp_path / "stock_daily.parquet"
    manifest_path = output.with_suffix(".manifest.json")
    manifest_path.write_text("original", encoding="utf-8")
    stats = replace(online._stats(pd.DataFrame(columns=online.DEFAULT_COLUMNS)), duplicate_keys=1)

    with pytest.raises(DataValidationError, match="重复"):
        online._write_manifest(
            output=output,
            stats=stats,
            sidecars={},
            source="tushare_daily",
            mode="incremental",
            start_date="20240101",
            end_date="20240102",
        )
    assert manifest_path.read_text(encoding="utf-8") == "original"


def test_online_full_build_rejects_duplicate_keys_before_replacing_panel(monkeypatch, tmp_path) -> None:
    output = tmp_path / "stock_daily.parquet"
    output.write_bytes(b"original")
    frame = pd.DataFrame({"stock_code": ["000001.SZ"] * 2, "trade_date": ["20240102"] * 2, "close": [10.0] * 2})
    monkeypatch.setattr(online, "_pro_bar_range", lambda *args, **kwargs: frame)

    with pytest.raises(DataValidationError, match="重复"):
        online._full_build(
            args=_args(output),
            cfg=_cfg(tmp_path),
            pro=object(),
            token="token",
            stock_rows=[{"ts_code": "000001.SZ"}],
            columns=list(frame.columns),
            output=output,
            start_date="20240101",
            end_date="20240102",
        )
    assert output.read_bytes() == b"original"
