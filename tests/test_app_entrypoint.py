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


@pytest.mark.parametrize("status", ["completed", "failed"])
def test_completion_notice_follows_the_successful_session_return(monkeypatch, status) -> None:
    events = []

    def run_session(cfg, **kwargs):
        events.append("session_returned")
        return SimpleNamespace(ctx=SimpleNamespace(meta={"extra": {"status": status}}), result=object())

    monkeypatch.setattr(
        app,
        "_load_run_application_deps",
        lambda: (lambda: object(), run_session, lambda meta: meta["extra"]["status"], lambda meta: "failure"),
    )
    monkeypatch.setattr("builtins.print", lambda *args, **kwargs: events.append(" ".join(map(str, args))))
    assert app.run_application() == (0 if status == "completed" else 4)
    assert events == (["session_returned", "全部任务完成"] if status == "completed" else ["session_returned"])


def test_completion_notice_failure_does_not_reverse_a_committed_session(monkeypatch) -> None:
    def run_session(cfg, **kwargs):
        return SimpleNamespace(ctx=SimpleNamespace(meta={"extra": {"status": "completed"}}), result=object())

    def broken_stdout(*args, **kwargs):
        raise BrokenPipeError("closed output")

    monkeypatch.setattr(
        app,
        "_load_run_application_deps",
        lambda: (lambda: object(), run_session, lambda meta: meta["extra"]["status"], lambda meta: ""),
    )
    monkeypatch.setattr("builtins.print", broken_stdout)
    assert app.run_application() == 0


def test_run_application_loads_default_deps_and_runs_session(monkeypatch) -> None:
    seen: dict[str, object] = {}

    def _fake_get_config():
        seen["get_config_called"] = True
        return "cfg-object"

    def _fake_run_backtest_session(request, *, raw_print, print_summary):
        cfg = request.config
        seen["cfg"] = cfg
        seen["raw_print"] = raw_print
        seen["print_summary"] = print_summary
        return SimpleNamespace(ctx=SimpleNamespace(meta={"extra": {"status": "completed"}}), result=object())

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
    assert callable(seen["raw_print"])
    assert seen["print_summary"] is True
    assert rc == 0


@pytest.mark.parametrize("status", ["error", "cancelled"])
def test_run_application_does_not_treat_error_metadata_with_result_as_success(monkeypatch, status) -> None:
    def _fake_run_backtest_session(request, *, raw_print, print_summary):
        cfg = request.config
        _ = cfg, raw_print, print_summary
        return SimpleNamespace(
            ctx=SimpleNamespace(meta={"extra": {"status": status, "reason": "execution error"}}), result=object()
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

    assert app.run_application() == (130 if status == "cancelled" else 4)


@pytest.mark.parametrize("already_reported", [False, True])
def test_run_application_reports_cancellation_once_and_returns_interruption_code(monkeypatch, capsys, already_reported):
    from app.runtime_resources import RuntimeCancelledError

    def cancel(cfg, *, raw_print, print_summary):
        if already_reported:
            raw_print("[CANCELLED] 回测已取消")
        raise RuntimeCancelledError("cancelled")

    monkeypatch.setattr(
        app, "_load_run_application_deps", lambda: (lambda: object(), cancel, lambda _: "", lambda _: "")
    )
    assert app.run_application() == 130
    output = capsys.readouterr().out
    assert output.count("[CANCELLED]") == 1
    assert "[ERROR]" not in output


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
    def _fake_run_backtest_session(request, *, raw_print, print_summary):
        cfg = request.config
        _ = cfg, raw_print, print_summary
        return SimpleNamespace(ctx=SimpleNamespace(meta={"extra": {"status": "failed", "reason": reason}}), result=None)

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


def test_run_application_returns_execution_failure_code_when_session_raises(monkeypatch, capsys) -> None:
    def _fake_run_backtest_session(request, *, raw_print, print_summary):
        cfg = request.config
        _ = cfg, raw_print, print_summary
        raise RuntimeError("execution failed")

    monkeypatch.setattr(
        app,
        "_load_run_application_deps",
        lambda: (lambda: "cfg-object", _fake_run_backtest_session, lambda meta: "", lambda meta: ""),
    )

    assert app.run_application() == 4
    assert "[ERROR] 回测启动或执行失败: RuntimeError: execution failed" in capsys.readouterr().out


def test_run_application_does_not_repeat_session_error(monkeypatch, capsys) -> None:
    def _fake_run_backtest_session(request, *, raw_print, print_summary):
        cfg = request.config
        _ = cfg, print_summary
        raw_print("[ERROR] 回测失败: database offline")
        raise RuntimeError("database offline")

    monkeypatch.setattr(
        app,
        "_load_run_application_deps",
        lambda: (lambda: "cfg-object", _fake_run_backtest_session, lambda meta: "", lambda meta: ""),
    )

    assert app.run_application() == 4
    assert capsys.readouterr().out.splitlines() == ["[ERROR] 回测失败: database offline"]
