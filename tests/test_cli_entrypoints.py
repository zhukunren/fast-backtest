from __future__ import annotations

import sys
import traceback
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app
import data.akshare_source as akshare_source
import main as main_module
import web.__main__ as web_main_module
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

    monkeypatch.setattr(main_module, "_load_run_application", lambda: _fake_run_application)

    rc = main_module.main()

    assert seen["called"] is True
    assert rc == 7


def test_main_entrypoint_default_v1_offline_smoke(tmp_path: Path, monkeypatch) -> None:
    _install_offline_smoke_calendar(monkeypatch)
    remote_calls: list[str] = []

    def reject_remote_index(symbol_code, **kwargs):
        remote_calls.append(symbol_code)
        raise AssertionError("offline entrypoint must use local index data")

    monkeypatch.setattr(akshare_source, "read_index_daily_from_akshare", reject_remote_index)
    get_config, run_backtest_session, read_status, read_reason = app._load_run_application_deps()
    captured: dict[str, str] = {}

    def _capturing_run_backtest_session(*args, **kwargs):
        try:
            return run_backtest_session(*args, **kwargs)
        except Exception:
            captured["traceback"] = traceback.format_exc()
            raise

    monkeypatch.setattr(
        app,
        "_load_run_application_deps",
        lambda: (get_config, _capturing_run_backtest_session, read_status, read_reason),
    )

    sample_dir = tmp_path / "offline_smoke"
    materialize_offline_smoke_data(sample_dir)
    assert (sample_dir / f"{OFFLINE_SMOKE_BENCHMARK_CODE}.csv").is_file()
    with offline_smoke_environment(sample_dir):
        rc = main_module.main()

    assert rc == 0, captured.get("traceback", "")
    assert remote_calls == []


def test_web_module_entrypoint_loads_server_main_lazily(monkeypatch) -> None:
    seen = {"called": False}

    def _fake_web_main() -> None:
        seen["called"] = True

    monkeypatch.setattr(web_main_module, "_load_web_server_main", lambda: _fake_web_main)

    web_main_module._load_web_server_main()()

    assert seen["called"] is True
