from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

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
        return SimpleNamespace(
            ctx=SimpleNamespace(meta={"extra": {"status": "completed"}}),
            result=object(),
        )

    def _fake_read_session_meta_status(meta):
        return str((meta or {}).get("extra", {}).get("status") or "")

    def _fake_read_session_meta_reason(meta):
        return str((meta or {}).get("extra", {}).get("reason") or "")

    monkeypatch.setattr(
        app,
        "_load_run_application_deps",
        lambda: (
            _fake_get_config,
            _fake_run_backtest_session,
            _fake_read_session_meta_status,
            _fake_read_session_meta_reason,
        ),
    )

    rc = app.run_application()

    assert seen["get_config_called"] is True
    assert seen["cfg"] == "cfg-object"
    assert seen["raw_print"] is print
    assert seen["print_summary"] is True
    assert rc == 0


@pytest.mark.parametrize(
    ("reason", "expected_rc"),
    [
        ("config_validation", 2),
        ("config_validation: missing strategy.module", 2),
        ("load_strategy: broken.module", 3),
        ("backtest_failed", 4),
    ],
)
def test_run_application_maps_failed_metadata_to_exit_codes(monkeypatch, reason: str, expected_rc: int) -> None:
    def _fake_run_backtest_session(cfg, *, raw_print, print_summary):
        _ = cfg, raw_print, print_summary
        return SimpleNamespace(
            ctx=SimpleNamespace(meta={"extra": {"status": "failed", "reason": reason}}),
            result=None,
        )

    monkeypatch.setattr(
        app,
        "_load_run_application_deps",
        lambda: (
            lambda: "cfg-object",
            _fake_run_backtest_session,
            lambda meta: str((meta or {}).get("extra", {}).get("status") or ""),
            lambda meta: str((meta or {}).get("extra", {}).get("reason") or ""),
        ),
    )

    assert app.run_application() == expected_rc


def test_run_application_reports_execution_failure_when_session_raises(monkeypatch, capsys) -> None:
    def _fake_run_backtest_session(cfg, *, raw_print, print_summary):
        _ = cfg, raw_print, print_summary
        raise RuntimeError("execution failed")

    monkeypatch.setattr(
        app,
        "_load_run_application_deps",
        lambda: (
            lambda: "cfg-object",
            _fake_run_backtest_session,
            lambda meta: "",
            lambda meta: "",
        ),
    )

    assert app.run_application() == 4
    assert "[ERROR] application failed: RuntimeError: execution failed" in capsys.readouterr().out
