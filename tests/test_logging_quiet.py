from __future__ import annotations

import io
import sys
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from tests_support import temporary_env

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.logging import create_run_logger_facade, log_info, log_warn


@contextmanager
def _with_env(key: str, value: str | None):
    with temporary_env({key: value}, reload_config=False):
        yield


def _capture_stdout(fn) -> str:
    buf = io.StringIO()
    with redirect_stdout(buf):
        fn()
    return buf.getvalue()


def test_log_info_suppressed_when_run_quiet_enabled():
    with _with_env("RUN_QUIET", "1"), _with_env("TAG_LOG_PATH", None):
        out = _capture_stdout(lambda: log_info("quiet-info"))
    assert out == ""


def test_log_warn_not_suppressed_when_run_quiet_enabled():
    with _with_env("RUN_QUIET", "1"), _with_env("TAG_LOG_PATH", None):
        out = _capture_stdout(lambda: log_warn("keep-warn"))
    assert "[WARN]" in out


def test_log_info_prints_when_run_quiet_disabled():
    with _with_env("RUN_QUIET", "0"), _with_env("TAG_LOG_PATH", None):
        out = _capture_stdout(lambda: log_info("normal-info"))
    assert "normal-info" in out


def test_run_logger_facade_routes_events_and_spans() -> None:
    calls: list[tuple[str, object]] = []

    class _EventLogger:
        def emit(self, event: str, **fields) -> None:
            calls.append((event, fields))

        def span(self, stage: str, **fields):
            from contextlib import nullcontext

            calls.append(("span", (stage, fields)))
            return nullcontext()

    facade = create_run_logger_facade(event_logger=_EventLogger())
    facade.event("run_start", status="starting")
    with facade.span("load_data", stock_code="AAA.SZ"):
        pass

    assert calls == [
        ("run_start", {"status": "starting"}),
        ("span", ("load_data", {"stock_code": "AAA.SZ"})),
    ]
