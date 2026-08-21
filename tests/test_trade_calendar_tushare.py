from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import data.trade_calendar as trade_calendar
from core.exceptions import DataSourceError
from data.trade_calendar import (
    compute_trade_date_offset,
    create_trade_calendar_cache,
    get_trade_calendar,
    get_trade_days_cached,
)
from tests_support import temporary_env


pytestmark = pytest.mark.unit


def _cfg(token: str = "token-a") -> SimpleNamespace:
    return SimpleNamespace(tushare=SimpleNamespace(exchange="SSE", token=token))


def test_trade_calendar_ignores_local_csv_and_uses_configured_tushare(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir()
    pd.DataFrame({"cal_date": ["20240102"]}).to_csv(local_dir / "trade_calendar.csv", index=False)
    calls: list[dict[str, object]] = []

    class _Client:
        def trade_cal(self, **kwargs):
            calls.append(kwargs)
            return pd.DataFrame({"cal_date": ["20240104", "20240103"]})

    monkeypatch.setattr(trade_calendar, "create_tushare_client", lambda token: _Client())
    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        calendar = get_trade_calendar("20240101", "20240131", cfg=_cfg())

    assert calendar["cal_date"].dt.strftime("%Y%m%d").tolist() == ["20240103", "20240104"]
    assert calls == [
        {
            "exchange": "SSE",
            "start_date": "20240101",
            "end_date": "20240131",
            "is_open": "1",
        }
    ]


def test_local_calendar_cannot_bypass_missing_tushare_token(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir()
    pd.DataFrame({"cal_date": ["20240102"]}).to_csv(local_dir / "trade_calendar.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        with pytest.raises(DataSourceError, match="tk.csv"):
            get_trade_calendar("20240101", "20240131", cfg=_cfg(token=""))
        with pytest.raises(DataSourceError, match="tk.csv"):
            get_trade_days_cached(
                "20240101",
                "20240131",
                cfg=_cfg(token=""),
                calendar_cache=create_trade_calendar_cache(),
            )
        with pytest.raises(DataSourceError, match="tk.csv"):
            compute_trade_date_offset(
                "20240102",
                "20240131",
                1,
                cfg=_cfg(token=""),
                calendar_cache=create_trade_calendar_cache(),
            )


def test_trade_days_cache_accepts_injected_config_loader(monkeypatch: pytest.MonkeyPatch) -> None:
    loaded: list[str] = []

    def _load_cfg():
        loaded.append("called")
        return _cfg()

    def _fake_calendar(start_date, end_date, exchange="", *, cfg=None, config_loader=None, token=None):
        assert exchange == "SSE"
        assert token == "token-a"
        return pd.DataFrame({"cal_date": ["20240102", "20240103"]})

    monkeypatch.setattr(trade_calendar, "get_trade_calendar", _fake_calendar)
    days = get_trade_days_cached(
        "20240101",
        "20240131",
        cfg=None,
        config_loader=_load_cfg,
        calendar_cache=create_trade_calendar_cache(),
    )

    assert loaded == ["called"]
    assert [day.strftime("%Y%m%d") for day in days] == ["20240102", "20240103"]


def test_trade_calendar_without_token_fails_before_sdk_call(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []
    fake_tushare = ModuleType("tushare")
    fake_tushare.pro_api = lambda token=None: calls.append(token) or SimpleNamespace()
    monkeypatch.setitem(sys.modules, "tushare", fake_tushare)

    with pytest.raises(DataSourceError, match="tk.csv"):
        get_trade_calendar("20240101", "20240131", cfg=_cfg(token=""))

    assert calls == []
