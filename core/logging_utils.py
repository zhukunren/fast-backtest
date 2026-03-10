from __future__ import annotations

import os
from typing import Any

from core.tag_logger import tag_print


def _maybe_tag(msg: str, tag: str) -> str:
    stripped = msg.lstrip()
    if stripped.startswith("["):
        return msg
    return f"{tag} {msg}"


def _is_quiet_mode() -> bool:
    val = str(os.environ.get("RUN_QUIET", "")).strip().lower()
    return val in {"1", "true", "yes", "y", "on"}


def log_info(msg: str, logger: Any = None) -> None:
    quiet = _is_quiet_mode()
    tagged = msg.lstrip().startswith("[")
    tag_log_path = os.environ.get("TAG_LOG_PATH", "").strip()
    if logger is not None and (not tagged or not tag_log_path):
        try:
            logger.info(msg)
        except Exception:
            pass
    if tagged:
        if quiet and not tag_log_path:
            return
        tag_print(msg)
    else:
        if quiet:
            return
        print(msg)


def log_warn(msg: str, logger: Any = None) -> None:
    tagged_msg = _maybe_tag(msg, "[WARN]")
    tag_log_path = os.environ.get("TAG_LOG_PATH", "").strip()
    if logger is not None and not tag_log_path:
        try:
            logger.warning(tagged_msg)
        except Exception:
            pass
    tag_print(tagged_msg)


def log_error(msg: str, logger: Any = None) -> None:
    tagged_msg = _maybe_tag(msg, "[ERROR]")
    tag_log_path = os.environ.get("TAG_LOG_PATH", "").strip()
    if logger is not None and not tag_log_path:
        try:
            logger.error(tagged_msg)
        except Exception:
            pass
    tag_print(tagged_msg)


def log_metric(name: str, logger: Any = None, **kwargs) -> None:
    items = " ".join(f"{k}={v}" for k, v in kwargs.items())
    msg = f"[METRIC] {name}"
    if items:
        msg = f"{msg} {items}"
    log_info(msg, logger)


def log_stage(stage: str, status: str, *, logger: Any = None, duration_ms: float | None = None) -> None:
    msg = f"[STAGE] {stage} {status}"
    if duration_ms is not None:
        msg = f"{msg} ({duration_ms:.0f}ms)"
    log_info(msg, logger)
