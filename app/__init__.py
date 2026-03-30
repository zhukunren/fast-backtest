"""Application layer entry points."""

from config import get_config

from .backtest_session_service import run_backtest_session


def run_application() -> None:
    run_backtest_session(
        get_config(),
        raw_print=print,
        print_summary=True,
    )

__all__ = ["run_application"]

