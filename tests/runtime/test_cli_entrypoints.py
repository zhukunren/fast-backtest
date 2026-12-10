from __future__ import annotations

import runpy
import sys
import traceback
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app
import data.akshare_source as akshare_source
import main as main_module
from app.offline_smoke_service import (
    OFFLINE_SMOKE_BENCHMARK_CODE,
    materialize_offline_smoke_data,
    offline_smoke_environment,
)
from tests_support import stub_tushare_trade_calendar

pytestmark = pytest.mark.unit


def _install_offline_smoke_calendar(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_tushare_trade_calendar(monkeypatch, pd.bdate_range("2025-01-02", "2025-03-31"))


def test_main_entrypoint_loads_run_application_lazily(monkeypatch) -> None:
    seen = {"called": False}

    def _fake_run_application() -> int:
        seen["called"] = True
        return 7

    monkeypatch.setattr(app, "run_application", _fake_run_application)

    rc = main_module.main()

    assert seen["called"] is True
    assert rc == 7


def test_main_entrypoint_default_v1_offline_smoke(tmp_path: Path, monkeypatch) -> None:
    from app import backtest_session_service

    _install_offline_smoke_calendar(monkeypatch)
    remote_calls: list[str] = []

    def reject_remote_index(symbol_code, **kwargs):
        remote_calls.append(symbol_code)
        raise AssertionError("offline entrypoint must use local index data")

    monkeypatch.setattr(akshare_source, "read_index_daily_from_akshare", reject_remote_index)
    run_backtest_session = backtest_session_service.run_backtest_session
    captured: dict[str, str] = {}

    def _capturing_run_backtest_session(*args, **kwargs):
        try:
            return run_backtest_session(*args, **kwargs)
        except Exception:
            captured["traceback"] = traceback.format_exc()
            raise

    monkeypatch.setattr(backtest_session_service, "run_backtest_session", _capturing_run_backtest_session)

    sample_dir = tmp_path / "offline_smoke"
    materialize_offline_smoke_data(sample_dir)
    assert (sample_dir / f"{OFFLINE_SMOKE_BENCHMARK_CODE}.csv").is_file()
    with offline_smoke_environment(sample_dir):
        rc = main_module.main()

    assert rc == 0, captured.get("traceback", "")
    assert remote_calls == []


def test_web_module_entrypoint_starts_server(monkeypatch) -> None:
    server = ModuleType("web.server")
    main = Mock()
    monkeypatch.setattr(server, "main", main, raising=False)
    monkeypatch.setitem(sys.modules, "web.server", server)

    runpy.run_module("web", run_name="__main__")

    main.assert_called_once_with()
