from __future__ import annotations

import atexit
import os
from datetime import datetime
from pathlib import Path
from typing import TextIO

_LOG_HANDLE: TextIO | None = None
_LOG_PATH: str | None = None


def _close_log_handle() -> None:
    global _LOG_HANDLE, _LOG_PATH
    if _LOG_HANDLE is not None:
        try:
            _LOG_HANDLE.close()
        except Exception:
            pass
    _LOG_HANDLE = None
    _LOG_PATH = None


def _get_log_handle(log_path: str) -> TextIO:
    global _LOG_HANDLE, _LOG_PATH
    if _LOG_HANDLE is not None and _LOG_PATH == log_path:
        return _LOG_HANDLE
    _close_log_handle()
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    _LOG_HANDLE = open(log_path, "a", encoding="utf-8")
    _LOG_PATH = log_path
    return _LOG_HANDLE


atexit.register(_close_log_handle)


def _format_timestamp() -> str:
    now = datetime.now()
    base = now.strftime("%Y-%m-%d %H:%M:%S")
    ms = int(now.microsecond / 1000)
    return f"{base},{ms:03d}"


def _infer_level(tag: str) -> str:
    if tag in ("[WARN]", "[CALENDAR_GAP]"):
        return "WARNING"
    return "INFO"


def _extract_tag(msg: str) -> str:
    s = msg.lstrip()
    if not s.startswith("["):
        return ""
    end = s.find("]")
    if end <= 1:
        return ""
    return s[: end + 1]


def tag_print(msg: str) -> None:
    """
    Print tag messages to log file when TAG_LOG_PATH is set; otherwise fallback to print.
    """
    log_path = os.environ.get("TAG_LOG_PATH", "").strip()
    if not log_path:
        _close_log_handle()
        print(msg)
        return
    try:
        tag = _extract_tag(msg)
        level = _infer_level(tag)
        line = f"{_format_timestamp()} {level} print_tag {msg}\n"
        f = _get_log_handle(log_path)
        f.write(line)
        f.flush()
        return
    except Exception:
        _close_log_handle()
    print(msg)
