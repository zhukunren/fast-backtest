from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from core.runtime_flags import get_tag_log_path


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
    log_path = get_tag_log_path()
    if log_path:
        try:
            Path(log_path).parent.mkdir(parents=True, exist_ok=True)
            tag = _extract_tag(msg)
            level = _infer_level(tag)
            line = f"{_format_timestamp()} {level} print_tag {msg}\n"
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(line)
            return
        except Exception:
            pass
    print(msg)
