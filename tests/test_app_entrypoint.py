from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app


pytestmark = pytest.mark.unit


def test_run_application_loads_default_deps_and_runs_session(monkeypatch) -> None:
    seen: dict[str, object] = {}

    def _fake_get_config():
        seen["get_config_called"] = True
        return "cfg-object"

    def _fake_run_backtest_session(cfg, *, raw_print, print_summary):
        seen["cfg"] = cfg
        seen["raw_print"] = raw_print
        seen["print_summary"] = print_summary

    monkeypatch.setattr(
        app,
        "_load_run_application_deps",
        lambda: (_fake_get_config, _fake_run_backtest_session),
    )

    app.run_application()

    assert seen["get_config_called"] is True
    assert seen["cfg"] == "cfg-object"
    assert seen["raw_print"] is print
    assert seen["print_summary"] is True
