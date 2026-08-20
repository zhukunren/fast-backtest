from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exceptions import DataSourceError, DataValidationError
from data.trade_calendar import (
    clear_trade_calendar_cache,
    create_trade_calendar_cache,
    get_trade_calendar,
    get_trade_calendar_cache_size,
    get_trade_days_cached,
)
from tests_support import temporary_env


pytestmark = pytest.mark.unit


def test_get_trade_calendar_reads_local_csv_with_trade_date_alias_and_sorts(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)
    pd.DataFrame({"trade_date": ["20240103", "20240102"]}).to_csv(local_dir / "trade_calendar.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        cal = get_trade_calendar("20240101", "20240131", cfg=None)

    assert cal["cal_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]


def test_get_trade_calendar_rejects_local_csv_without_supported_date_column(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)
    pd.DataFrame({"not_a_date": ["20240102"]}).to_csv(local_dir / "trade_calendar.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        with pytest.raises(DataValidationError, match="trade_calendar.csv 缺少 cal_date 列"):
            get_trade_calendar("20240101", "20240131", cfg=None)


def test_get_trade_calendar_reads_local_csv_with_date_alias(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)
    pd.DataFrame({"date": ["20240105", "20240102", "20240103"]}).to_csv(local_dir / "trade_calendar.csv", index=False)

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        cal = get_trade_calendar("20240101", "20240131", cfg=None)

    assert cal.columns.tolist() == ["cal_date"]
    assert cal["cal_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103", "20240105"]


def test_trade_days_cache_is_scoped_by_local_data_dir(tmp_path: Path) -> None:
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir(parents=True)
    second_dir.mkdir(parents=True)
    pd.DataFrame({"cal_date": ["20240102"]}).to_csv(first_dir / "trade_calendar.csv", index=False)
    pd.DataFrame({"cal_date": ["20240103"]}).to_csv(second_dir / "trade_calendar.csv", index=False)
    clear_trade_calendar_cache()

    with temporary_env({"LOCAL_DATA_DIR": str(first_dir)}, reload_config=False):
        first_days = get_trade_days_cached("20240101", "20240131", cfg=None)
    with temporary_env({"LOCAL_DATA_DIR": str(second_dir)}, reload_config=False):
        second_days = get_trade_days_cached("20240101", "20240131", cfg=None)

    assert [d.strftime("%Y%m%d") for d in first_days] == ["20240102"]
    assert [d.strftime("%Y%m%d") for d in second_days] == ["20240103"]


def test_trade_days_cache_can_be_isolated_per_call(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    local_dir.mkdir(parents=True)
    pd.DataFrame({"cal_date": ["20240102"]}).to_csv(local_dir / "trade_calendar.csv", index=False)
    isolated_cache = create_trade_calendar_cache()
    clear_trade_calendar_cache()

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        days = get_trade_days_cached("20240101", "20240131", cfg=None, calendar_cache=isolated_cache)

    assert [d.strftime("%Y%m%d") for d in days] == ["20240102"]
    assert get_trade_calendar_cache_size(cache=isolated_cache) == 1
    assert get_trade_calendar_cache_size() == 0


def test_get_trade_days_cached_accepts_injected_config_loader(monkeypatch: pytest.MonkeyPatch) -> None:
    loaded: list[str] = []

    def _load_cfg():
        loaded.append("called")
        return type("Cfg", (), {"tushare": type("Tushare", (), {"exchange": "SSE", "token": "token-a"})()})()

    def _fake_calendar(start_date, end_date, exchange="", *, cfg=None, config_loader=None, token=None):
        assert exchange == "SSE"
        assert token == "token-a"
        return pd.DataFrame({"cal_date": ["20240102", "20240103"]})

    monkeypatch.setattr("data.trade_calendar.get_trade_calendar", _fake_calendar)
    days = get_trade_days_cached(
        "20240101",
        "20240131",
        cfg=None,
        config_loader=_load_cfg,
        calendar_cache=create_trade_calendar_cache(),
    )

    assert loaded == ["called"]
    assert [d.strftime("%Y%m%d") for d in days] == ["20240102", "20240103"]


def test_online_trade_calendar_without_token_fails_before_sdk_call(monkeypatch) -> None:
    calls: list[object] = []
    fake_tushare = ModuleType("tushare")
    fake_tushare.pro_api = lambda token=None: calls.append(token) or SimpleNamespace()
    cfg = SimpleNamespace(tushare=SimpleNamespace(exchange="SSE", token=""))
    monkeypatch.setattr("data.trade_calendar._get_local_data_dir", lambda: None)
    monkeypatch.setitem(sys.modules, "tushare", fake_tushare)

    with pytest.raises(DataSourceError, match="tk.csv"):
        get_trade_calendar("20240101", "20240131", cfg=cfg)

    assert calls == []
