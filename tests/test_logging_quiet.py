from __future__ import annotations

import io
import os
import sys
from contextlib import contextmanager, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.logging_utils import log_info, log_warn


@contextmanager
def _with_env(key: str, value: str | None):
    old_val = os.environ.get(key)
    try:
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
        yield
    finally:
        if old_val is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = old_val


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
