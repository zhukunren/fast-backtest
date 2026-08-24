from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exceptions import DataSourceError
from data.trade_calendar import (
    create_trade_calendar_cache,
    get_trade_calendar,
    get_trade_days_cached,
)
from tests_support import temporary_env


pytestmark = pytest.mark.unit


def _cfg(tmp_path: Path, *, token: str = "") -> SimpleNamespace:
    return SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(path="data/panel_cache/stock_daily.parquet"),
        tushare=SimpleNamespace(exchange="SSE", token=token),
    )


def _write_calendar(path: Path, dates: list[str], *, is_open: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, list[str]] = {"cal_date": dates}
    if is_open is not None:
        payload["is_open"] = is_open
    pd.DataFrame(payload).to_csv(path, index=False)


def test_trade_calendar_prefers_local_fixture_and_filters_open_days(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    _write_calendar(
        local_dir / "trade_calendar.csv",
        ["20240104", "20240102", "20240103"],
        is_open=["1", "1", "0"],
    )

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        calendar = get_trade_calendar("20240101", "20240131", cfg=_cfg(tmp_path))

    assert calendar["cal_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240104"]


def test_trade_calendar_filters_requested_exchange_when_sidecar_contains_multiple(
    tmp_path: Path,
) -> None:
    path = tmp_path / "data" / "panel_cache" / "trade_calendar.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "exchange": ["SSE", "SZSE", "SSE"],
            "cal_date": ["20240102", "20240102", "20240103"],
            "is_open": ["1", "1", "1"],
        }
    ).to_csv(path, index=False)

    calendar = get_trade_calendar(
        "20240101",
        "20240131",
        exchange="SSE",
        cfg=_cfg(tmp_path),
    )

    assert calendar["cal_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]


def test_trade_calendar_accepts_blank_exchange_metadata_for_configured_exchange(tmp_path: Path) -> None:
    path = tmp_path / "data" / "panel_cache" / "trade_calendar.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "exchange": ["", ""],
            "cal_date": ["20240102", "20240103"],
            "is_open": ["1", "1"],
        }
    ).to_csv(path, index=False)

    calendar = get_trade_calendar(
        "20240101",
        "20240131",
        exchange="SSE",
        cfg=_cfg(tmp_path),
    )

    assert calendar["cal_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]


def test_trade_calendar_accepts_exchange_aliases_and_case_insensitive_columns(
    tmp_path: Path,
) -> None:
    path = tmp_path / "data" / "panel_cache" / "trade_calendar.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "EXCHANGE": ["SSE", "SZSE"],
            "TRADE_DATE": ["20240102", "20240102"],
            "IS_OPEN": ["1.0", "0"],
        }
    ).to_csv(path, index=False)

    calendar = get_trade_calendar(
        "2024-01-01",
        "2024-01-31",
        exchange="SH",
        cfg=_cfg(tmp_path),
    )

    assert calendar["cal_date"].dt.strftime("%Y%m%d").tolist() == ["20240102"]


def test_trade_calendar_defaults_to_panel_sidecar_without_token(tmp_path: Path) -> None:
    sidecar = tmp_path / "data" / "panel_cache" / "trade_calendar.csv"
    _write_calendar(sidecar, ["20240102", "20240103"])

    with temporary_env(
        {
            "LOCAL_DATA_DIR": None,
            "SAMPLE_DATA_DIR": None,
            "TRADE_CALENDAR_PATH": None,
        },
        reload_config=False,
    ):
        calendar = get_trade_calendar("20240101", "20240131", cfg=_cfg(tmp_path, token=""))

    assert calendar["cal_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]


def test_trade_days_cache_accepts_injected_config_loader(tmp_path: Path) -> None:
    _write_calendar(
        tmp_path / "data" / "panel_cache" / "trade_calendar.csv",
        ["20240102", "20240103"],
    )
    loaded: list[str] = []

    def _load_cfg():
        loaded.append("called")
        return _cfg(tmp_path)

    with temporary_env(
        {"LOCAL_DATA_DIR": None, "SAMPLE_DATA_DIR": None, "TRADE_CALENDAR_PATH": None},
        reload_config=False,
    ):
        days = get_trade_days_cached(
            "20240101",
            "20240131",
            cfg=None,
            config_loader=_load_cfg,
            calendar_cache=create_trade_calendar_cache(),
        )

    assert loaded == ["called"]
    assert [day.strftime("%Y%m%d") for day in days] == ["20240102", "20240103"]


def test_trade_calendar_cache_reloads_when_sidecar_changes(tmp_path: Path) -> None:
    local_dir = tmp_path / "sample"
    sidecar = local_dir / "trade_calendar.csv"
    _write_calendar(sidecar, ["20240102"])
    cache = create_trade_calendar_cache()

    with temporary_env({"LOCAL_DATA_DIR": str(local_dir)}, reload_config=False):
        first = get_trade_days_cached(
            "20240101", "20240131", cfg=None, calendar_cache=cache
        )
        _write_calendar(sidecar, ["20240102", "20240103"])
        second = get_trade_days_cached(
            "20240101", "20240131", cfg=None, calendar_cache=cache
        )

    assert [day.strftime("%Y%m%d") for day in first] == ["20240102"]
    assert [day.strftime("%Y%m%d") for day in second] == ["20240102", "20240103"]
    assert cache.size() == 1


def test_missing_local_calendar_fails_without_importing_tushare(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls: list[object] = []
    fake_tushare = ModuleType("tushare")
    fake_tushare.pro_api = lambda token=None: calls.append(token) or SimpleNamespace()
    monkeypatch.setitem(sys.modules, "tushare", fake_tushare)

    with temporary_env(
        {"LOCAL_DATA_DIR": None, "SAMPLE_DATA_DIR": None, "TRADE_CALENDAR_PATH": None},
        reload_config=False,
    ), pytest.raises(DataSourceError, match="完整数据包"):
        get_trade_calendar("20240101", "20240131", cfg=_cfg(tmp_path))

    assert calls == []
