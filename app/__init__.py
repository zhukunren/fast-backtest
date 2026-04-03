"""Application layer entry points."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def _load_run_application_deps() -> tuple[Callable[..., Any], Callable[..., Any]]:
    from config import get_config

    from .backtest_session_service import run_backtest_session

    return get_config, run_backtest_session


def run_application() -> None:
    get_config, run_backtest_session = _load_run_application_deps()
    run_backtest_session(
        get_config(),
        raw_print=print,
        print_summary=True,
    )

__all__ = ["run_application"]

