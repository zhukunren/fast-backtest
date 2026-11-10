"""Validated runtime options for the panel builder."""

from __future__ import annotations

import os

from core.exceptions import DataValidationError


def resolve_tushare_timeout(raw: object) -> float:
    text = str(raw if raw is not None else os.getenv("TUSHARE_TIMEOUT_SEC", "30")).strip() or "30"
    try:
        timeout = float(text)
    except ValueError as exc:
        raise DataValidationError(f"--tushare-timeout 必须是正数: {raw!r}") from exc
    if timeout <= 0:
        raise DataValidationError(f"--tushare-timeout 必须是正数: {raw!r}")
    return timeout


__all__ = ["resolve_tushare_timeout"]
